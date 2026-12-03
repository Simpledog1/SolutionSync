"""Local dashboard: a small web server on 127.0.0.1 plus one HTML page.

The dashboard never uploads or counts anything itself. Every action runs the same
`py -m solsync ...` command the scheduled task runs, so the daily limit, the run
lock and every Git safety check stay in one place (the engine).

    py -m solsync dashboard                # opens http://127.0.0.1:8765
"""
from __future__ import annotations

import contextlib
import ctypes
import io
import json
import os
import subprocess
import sys
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import __version__, platforms
from .config import (DEFAULT_THEME, FROZEN, MANILA, PROJECT_ROOT, ConfigError, data_root,
                     load_config, manila_day, manila_now, save_daily_limit, save_theme)
from .ledger import Ledger

TASK_NAME = "SolutionSync Daily"
HIGH_LIMIT_WARNING = 8   # saving more than this asks for confirmation first
PAGE = Path(__file__).with_name("dashboard.html")

PUBLISHED, READY, NEEDS_YOU, PENDING, FAILED, UNVERIFIED = (
    "Published", "Ready to publish", "Needs you", "Pending", "Failed", "Unable to Verify")
STATUSES = (PUBLISHED, READY, NEEDS_YOU, PENDING, FAILED, UNVERIFIED)
FAILED_STATES = {"upload_failed", "retrieval_failed", "missing_source"}
PUBLISHED_STATES = {"already_present", "uploaded_verified"}
# Not on GitHub yet, and the engine uploads these by itself as the daily limit allows.
# Everything else that is not on GitHub (review, conflict, ambiguous match) waits for you.
READY_STATES = {"eligible", "deferred_quota", "needs_source"}


# ---------------------------------------------------------------- data
def github_status(item_status: str, pending: bool, check: dict | None) -> str:
    """Publication status for one solution. Never "not on GitHub" without a successful remote check."""
    if pending:
        return PENDING
    if item_status in FAILED_STATES:
        return FAILED
    if not check or not check.get("repo_ok"):
        return UNVERIFIED  # GitHub unreachable, auth failed, or never checked
    if item_status in PUBLISHED_STATES:
        return PUBLISHED
    return READY if item_status in READY_STATES else NEEDS_YOU


def next_reset(now: datetime | None = None) -> str:
    now = (now or manila_now()).astimezone(MANILA)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight.isoformat(timespec="seconds")


def _pid_alive(pid: int) -> bool:
    if os.name != "nt":
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
    if not handle:
        return False
    code = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(handle)
    return code.value == 259  # STILL_ACTIVE


def current_run(state_dir: Path) -> dict | None:
    """The engine run in progress (scheduled or manual), if any."""
    try:
        info = json.loads((state_dir / "current_run.json").read_text())
    except (OSError, ValueError):
        return None
    return info if _pid_alive(int(info.get("pid", 0))) else None


_task_cache: dict = {"at": 0.0, "info": None, "refreshing": False}
_task_lock = threading.Lock()
TASK_TTL = 60   # seconds; reading Task Scheduler starts PowerShell, which takes 1-3 s


def task_info() -> dict:
    """Windows Task Scheduler state of the daily task.

    Asking Task Scheduler means starting PowerShell, which is slow. So after the first
    answer, a request never waits for it: an answer older than TASK_TTL is returned as is
    while a fresh one is read in the background for the next request.
    """
    with _task_lock:
        info = _task_cache["info"]
        if info is not None:
            if time.time() - _task_cache["at"] >= TASK_TTL and not _task_cache["refreshing"]:
                _task_cache["refreshing"] = True
                threading.Thread(target=_refresh_task_info, daemon=True).start()
            return info
    return _refresh_task_info()   # first request: nothing to show yet


def _refresh_task_info() -> dict:
    try:
        info = _read_task_info()
        _task_cache.update(at=time.time(), info=info)
        return info
    finally:
        _task_cache["refreshing"] = False


def _read_task_info() -> dict:
    ps = (f"$t = Get-ScheduledTask -TaskName '{TASK_NAME}' -ErrorAction SilentlyContinue; "
          "if (-not $t) { '{\"configured\": false}'; exit }; $i = $t | Get-ScheduledTaskInfo; "
          "[pscustomobject]@{configured=$true; state=[string]$t.State; "
          "next=$(if ($i.NextRunTime) { $i.NextRunTime.ToString('s') } else { $null }); "
          "last=$(if ($i.LastRunTime) { $i.LastRunTime.ToString('s') } else { $null }); "
          "result=$i.LastTaskResult} | ConvertTo-Json -Compress")
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True,
                             text=True, timeout=30, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        info = json.loads(out.stdout.strip() or '{"configured": false}')
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        info = {"configured": None, "error": f"could not read Task Scheduler: {exc}"}
    return info


def set_automation(paused: bool) -> tuple[bool, str]:
    verb = "Disable" if paused else "Enable"
    out = subprocess.run(["powershell", "-NoProfile", "-Command",
                          f"{verb}-ScheduledTask -TaskName '{TASK_NAME}' | Out-Null"],
                         capture_output=True, text=True, timeout=60,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    _refresh_task_info()   # the next overview shows the new state, not a cached one
    if out.returncode != 0:
        return False, (out.stderr.strip().splitlines() or ["Task Scheduler refused the change"])[-1]
    return True, "Automation paused" if paused else "Automation resumed"


_shared_cache: dict[str, dict] = {}
SHARED_TTL = 5          # seconds; overview and solutions requests arrive together
DELAYED_AFTER = 600     # a failure within 10 minutes of the last success reads "Delayed", not "Offline"


def shared_view(cfg, ledger: Ledger) -> tuple[dict | None, dict]:
    """(shared state, sync status) for the dashboard. Shared mode off: (None, {"enabled": False}).

    The state is the live answer from the shared service, or, while it can't be reached, the
    last confirmed snapshot (sync["stale"] is then True and the page says so).
    """
    if not cfg.shared_url:
        return None, {"enabled": False}
    from .shared import SharedError, apply_settings, make_shared
    c = _shared_cache.setdefault(str(cfg.root), {"at": 0.0, "state": None, "error": "",
                                                 "last_ok": ledger.get_meta("shared:last_ok", "")})
    if time.monotonic() - c["at"] > SHARED_TTL:
        c["at"] = time.monotonic()
        try:
            st = make_shared(cfg).state()
            apply_settings(cfg, st["settings"])   # also refuses a device pointed at other repositories
            c.update(state=st, error="", last_ok=manila_now().isoformat(timespec="seconds"))
            ledger.set_meta("shared:snapshot", json.dumps(st))
            ledger.set_meta("shared:last_ok", c["last_ok"])
        except SharedError as exc:
            c.update(state=None, error=str(exc))
    st, stale = c["state"], c["state"] is None
    if stale:
        snap = ledger.get_meta("shared:snapshot", "")
        st = json.loads(snap) if snap else None
    if st:
        try:
            apply_settings(cfg, st["settings"])   # cfg is re-read from config.json on every request
        except SharedError:
            pass
    if not stale:
        state = "syncing" if st.get("run") else "synced"
        message = f"{st['run']['device']} is running a sync" if st.get("run") else "Connected and up to date"
    else:
        recent = c["last_ok"] and (manila_now() - datetime.fromisoformat(c["last_ok"])).total_seconds() < DELAYED_AFTER
        state, message = ("delayed" if recent else "offline"), c["error"]
    return st, {"enabled": True, "state": state, "message": message, "last_ok": c["last_ok"], "stale": stale}


def _local_tree(path: Path) -> tuple[set[str], set[str]]:
    """Every file and folder in a local repository, as "a/b/c" paths (one walk, not one
    stat per solution: that cost ~0.2 s per request at 1,500 solutions)."""
    files: set[str] = set()
    dirs: set[str] = set()
    for here, subdirs, names in os.walk(path):
        subdirs[:] = [d for d in subdirs if d != ".git"]
        rel = os.path.relpath(here, path).replace(os.sep, "/")
        prefix = "" if rel == "." else rel + "/"
        dirs.update(_fold(prefix + d) for d in subdirs)
        files.update(_fold(prefix + n) for n in names)
    return files, dirs


def _fold(path: str) -> str:
    """Windows paths ignore letter case."""
    return path.lower() if os.name == "nt" else path


def solutions(cfg, ledger: Ledger, shared_state: dict | None = None) -> list[dict]:
    if cfg.shared_url:   # this device's unfinished uploads, as the shared service last confirmed them
        pending = {c["item_key"] for c in (shared_state or {}).get("claims", []) if c["me"]}
    else:
        pending = {b["item_key"] for p in cfg.repos for b in ledger.open_batches(p)}
    checks = {p: json.loads(ledger.get_meta(f"check:{p}", "null")) for p in cfg.repos}
    trees = {p: _local_tree(r.path) for p, r in cfg.repos.items()}
    rows = []
    for r in ledger.db.execute("SELECT * FROM items ORDER BY platform, title"):
        repo = cfg.repos.get(r["platform"])
        if not repo:
            continue
        status = github_status(r["status"] or "", r["item_key"] in pending, checks.get(r["platform"]))
        dests = [d for d in (r["dest"] or "").split(";") if d]
        files, dirs = trees[r["platform"]]
        local = [os.path.join(repo.path, d.replace("/", os.sep)) for d in dests]
        remote = repo.remote_url.removesuffix(".git").rstrip("/")
        link = None
        if status == PUBLISHED and dests:
            kind = "tree" if _fold(dests[0]) in dirs else "blob"
            link = f"{remote}/{kind}/{repo.branch}/{urllib.parse.quote(dests[0])}"
        rows.append({
            "key": r["item_key"], "platform": r["platform"], "title": r["title"],
            "language": r["language"], "github_status": status, "engine_status": r["status"],
            "local_status": ("Present" if dests and all(_fold(d) in files or _fold(d) in dirs for d in dests)
                             else "Not in local copy" if dests else "Unknown"),
            "local_paths": local, "remote_paths": dests,
            "repository": remote, "github_url": link, "last_checked": r["last_seen"],
            "note": r["note"] or "", "source_url": r["url"] or "", "evidence": r["evidence"] or "",
        })
    return rows


def daily_history(ledger: Ledger, days: int, today: datetime | None = None) -> list[dict]:
    """Verified uploads per Manila day for the last `days` days, oldest first (zeros included)."""
    end = (today or manila_now()).astimezone(MANILA).date()
    counts = dict(ledger.db.execute(
        "SELECT day, COUNT(*) FROM uploads WHERE status='verified' GROUP BY day").fetchall())
    return [{"day": str(d), "verified": counts.get(str(d), 0)}
            for d in (end - timedelta(days=i) for i in range(days - 1, -1, -1))]


PLACEHOLDER = "YOUR-USERNAME"   # what config.example.json ships with


def setup_steps(cfg, ledger: Ledger, task: dict) -> list[dict]:
    """The first-run checklist. Every step is read from real state, never assumed.
    "how" says what to do; "cmd" marks it as a PowerShell command to type."""
    from .credentials import credential_exists
    from .hackerrank_source import newest_export
    repos = list(cfg.repos.values())
    checks = [json.loads(ledger.get_meta(f"check:{p}", "null")) for p in cfg.repos]
    inbox = cfg.hackerrank_inbox
    schedule = ("Run install_task.ps1 with -Exe (see docs/DESKTOP.md)" if FROZEN else
                "powershell -ExecutionPolicy Bypass -File scripts\\install_task.ps1 -Time 06:00")
    steps = [
        {"id": "config", "label": "Point config.json at your GitHub repositories",
         "done": all(PLACEHOLDER not in r.remote_url for r in repos),
         "how": f"Edit {cfg.root / 'config.json'}"},
        {"id": "clone", "label": "Clone each repository to this PC",
         "done": all((r.path / ".git").exists() for r in repos),
         "how": "Use git clone <repository URL> to put each one in the folders named in config.json"},
        {"id": "token", "label": "Store your Exercism API token",
         "done": credential_exists(cfg.exercism_credential_target),
         "how": f"cmdkey /generic:{cfg.exercism_credential_target} /user:exercism /pass", "cmd": True},
        {"id": "export", "label": "Add your HackerRank data export",
         "done": inbox.is_dir() and newest_export(inbox) is not None,
         "how": f"Put the downloaded file in {inbox}"},
    ]
    if "codeforces" in cfg.repos:   # optional platform: a step only when it is configured
        target = cfg.codeforces_credential_target
        steps.append({"id": "codeforces", "label": "Store your Codeforces API key",
                      "done": credential_exists(target),
                      "how": f"cmdkey /generic:{target} /user:YOUR-API-KEY /pass", "cmd": True})
    if "inbox" in cfg.repos:
        steps.append({"id": "inbox", "label": "Create your local inbox folder",
                      "done": cfg.inbox_folder.is_dir(),
                      "how": f"New-Item -ItemType Directory -Force '{cfg.inbox_folder}'", "cmd": True})
    return steps + [
        {"id": "scan", "label": "Scan once with every repository verified",
         "done": bool(checks) and all(c and c.get("repo_ok") for c in checks),
         "how": "Use Scan solutions above, then check every repository shows OK"},
        {"id": "uploads", "label": "Turn on uploads",
         "done": cfg.uploads_enabled, "how": 'Set "uploads_enabled": true in config.json'},
        {"id": "schedule", "label": "Schedule the daily run",
         "done": bool(task.get("configured")), "how": schedule, "cmd": not FROZEN},
    ]


def overview(cfg, ledger: Ledger, rows: list[dict], shared_state: dict | None = None,
             sync: dict | None = None) -> dict:
    today = manila_day()
    sync = sync or {"enabled": False}
    st = shared_state if sync["enabled"] else None
    if st and st["day"] != today and sync.get("stale"):
        st = None   # yesterday's snapshot says nothing about today's shared count
    if sync["enabled"]:
        used, verified = (st["used_today"], st["verified_today"]) if st else (0, 0)
        today_uploads = st["today_uploads"] if st else []
        end = datetime.fromisoformat(st["day"]).date() if st else manila_now().astimezone(MANILA).date()
        hist = (st or {}).get("history", {})
        history = [{"day": str(d), "verified": hist.get(str(d), 0)}
                   for d in (end - timedelta(days=i) for i in range(13, -1, -1))]
    else:
        used, verified = ledger.used_on(today), ledger.verified_on(today)
        today_uploads = [dict(r) for r in ledger.db.execute(
            "SELECT updated_at AS ts, platform, item_key, file_path FROM uploads"
            " WHERE day=? AND status='verified' ORDER BY updated_at", (today,))]
        history = daily_history(ledger, 14)
    counts = {s: sum(r["github_status"] == s for r in rows) for s in STATUSES}
    task = task_info()
    run = current_run(cfg.state_dir)
    if run:
        state = "Running now"
    elif not task.get("configured"):
        state = "Not scheduled"
    elif task.get("state") == "Disabled":
        state = "Paused"
    else:
        state = "Enabled"
    return {
        "total": len(rows), "counts": counts,
        "quota": {"limit": cfg.daily_limit, "max": cfg.max_daily_limit,
                  "high_warning": HIGH_LIMIT_WARNING, "uploaded_today": verified,
                  "in_progress_today": used - verified, "used_today": used,
                  "remaining": max(0, cfg.daily_limit - used), "day": today,
                  "next_reset": next_reset()},
        "today_uploads": today_uploads,
        "history": history,
        "recent": ledger.events(8),
        "last_scan": ledger.get_meta("last_scan", ""),
        "last_upload": ((st or {}).get("recent") or [{}])[0].get("ts", "") if sync["enabled"]
                       else ledger.get_meta("last_success", ""),
        "automation": {"state": state, "task": task, "running": run,
                       "uploads_enabled": cfg.uploads_enabled},
        "checks": {p: json.loads(ledger.get_meta(f"check:{p}", "null")) for p in cfg.repos},
        "platforms": {p: platforms.display_name(p) for p in platforms.ORDER if p in cfg.repos},
        "statuses": list(STATUSES),
        # where a first upload would land, so a new user can check the layout before it happens
        "examples": {p: platforms.get(p).example_path(r) for p, r in cfg.repos.items()},
        "repositories": {p: r.remote_url.strip().removesuffix(".git").rstrip("/").removeprefix("https://github.com/")
                         for p, r in cfg.repos.items()},
        "theme": cfg.theme,
        "setup": setup_steps(cfg, ledger, task),
        "shared": {**sync, **({
            "me": st["device"]["name"], "devices": st["devices"], "run": st.get("run"),
            "claims": st["claims"], "recent": st["recent"], "settings_version": st["settings"]["version"],
            "settings_by": st["settings"].get("updated_by")} if st else {})},
    }


# ---------------------------------------------------------------- jobs
class JobRunner:
    """Runs one engine command at a time; repeated clicks cannot start a second one."""

    COMMANDS = {"scan": ["run", "--dry-run"], "refresh": ["run", "--dry-run"], "sync": ["run"]}

    def __init__(self, root: Path | None = None, python: str = sys.executable):
        self.root, self.python = root or data_root(), python
        self.lock = threading.Lock()
        self.job: dict | None = None

    def start(self, kind: str) -> tuple[bool, str]:
        if kind not in self.COMMANDS:
            return False, f"unknown job '{kind}'"
        with self.lock:
            if self.job and self.job["state"] == "running":
                return False, f"a {self.job['kind']} is already running"
            self.job = {"kind": kind, "state": "running", "started": manila_now().isoformat(
                timespec="seconds"), "output": "", "exit_code": None}
        threading.Thread(target=self._run, args=(self.job,), daemon=True).start()
        return True, f"{kind} started"

    def _run(self, job: dict) -> None:
        try:
            if FROZEN:
                # The packaged app has no separate Python to call, so the same engine
                # runs here; its run lock and quota ledger still guard against overlap.
                job["exit_code"], job["output"] = self._run_in_process(job["kind"])
            else:
                out = subprocess.run([self.python, "-m", "solsync", *self.COMMANDS[job["kind"]]],
                                     cwd=PROJECT_ROOT, env={**os.environ, "SOLSYNC_HOME": str(self.root)},
                                     capture_output=True, text=True, timeout=3600,
                                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                job["output"] = (out.stdout + out.stderr)[-6000:]
                job["exit_code"] = out.returncode
        except Exception as exc:  # timeout, cannot start Python...
            job["output"], job["exit_code"] = str(exc), -1
        job["finished"] = manila_now().isoformat(timespec="seconds")
        job["state"] = "finished"

    def _run_in_process(self, kind: str) -> tuple[int, str]:
        from . import runner
        from .__main__ import print_summary
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code, summary = runner.run(load_config(root=self.root), dry_run=kind != "sync")
            print_summary(summary)
        return code, buf.getvalue()[-6000:]

    def running(self) -> bool:
        return bool(self.job and self.job["state"] == "running")


# ---------------------------------------------------------------- HTTP
def make_handler(root: Path, jobs: JobRunner, port: int):
    allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}

    class Handler(BaseHTTPRequestHandler):
        # Headers and body go out as separate writes; with Nagle's algorithm on, Windows' delayed
        # ACK held the body back about 200 ms on every request.
        disable_nagle_algorithm = True

        def log_message(self, *args):  # keep the console quiet
            pass

        def _send(self, code: int, body, ctype: str = "application/json") -> None:
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def _allowed(self) -> bool:
            # Host check blocks DNS-rebinding; the custom header blocks other websites,
            # because browsers cannot send it cross-site without a preflight we never answer.
            if self.headers.get("Host") not in allowed_hosts:
                return False
            return not self.path.startswith("/api/") or self.headers.get("X-SolSync") == "1"

        def _data(self):
            cfg = load_config(root=root)
            ledger = Ledger(cfg.state_dir / "solsync.db")
            return cfg, ledger

        def do_GET(self) -> None:
            if not self._allowed():
                return self._send(403, {"error": "forbidden"})
            path = urllib.parse.urlsplit(self.path).path
            if path == "/":
                try:
                    theme = load_config(root=root).theme  # already one of THEMES
                except ConfigError:
                    theme = DEFAULT_THEME  # the page itself reports the config problem
                # set before first paint, so the saved theme never flashes the default
                page = PAGE.read_bytes().replace(b'<html lang="en">',
                                                 f'<html lang="en" data-theme="{theme}">'.encode(), 1)
                return self._send(200, page, "text/html; charset=utf-8")
            if path == "/api/ping":  # lets the desktop app recognise a SolutionSync server
                return self._send(200, {"app": "SolutionSync", "version": __version__,
                                        "data_root": str(root), "pid": os.getpid()})
            try:
                cfg, ledger = self._data()
            except ConfigError as exc:
                return self._send(500, {"error": f"config.json problem: {exc}"})
            try:
                if path == "/api/overview":
                    st, sync = shared_view(cfg, ledger)
                    rows = solutions(cfg, ledger, st)
                    return self._send(200, {**overview(cfg, ledger, rows, st, sync), "job": jobs.job})
                if path == "/api/solutions":
                    return self._send(200, solutions(cfg, ledger, shared_view(cfg, ledger)[0]))
                if path == "/api/events":
                    return self._send(200, ledger.events(500))
                return self._send(404, {"error": "not found"})
            finally:
                ledger.close()

        def do_POST(self) -> None:
            if not self._allowed() or self.headers.get("Content-Type") != "application/json":
                # Read (and drop) a small body first: on Windows, closing with unread data resets
                # the connection and the caller may never see the 403.
                length = self.headers.get("Content-Length", "0")
                if length.isdigit() and int(length) <= 65536:
                    self.rfile.read(int(length))
                return self._send(403, {"error": "forbidden"})
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0)) or 2))
            except ValueError:
                return self._send(400, {"error": "invalid JSON"})
            path = urllib.parse.urlsplit(self.path).path
            if path == "/api/jobs":
                ok, msg = jobs.start(str(body.get("kind")))
                return self._send(202 if ok else 409, {"ok": ok, "message": msg, "job": jobs.job})
            if path == "/api/settings":
                return self._settings(body)
            if path == "/api/device":
                return self._rename(body)
            if path == "/api/automation":
                ok, msg = set_automation(body.get("action") == "pause")
                cfg, ledger = self._data()
                ledger.event("automation", "success" if ok else "error", msg)
                ledger.close()
                return self._send(200 if ok else 500, {"ok": ok, "message": msg})
            return self._send(404, {"error": "not found"})

        def _settings(self, body: dict) -> None:
            if "theme" in body:  # appearance only: never touches the limit, quota or jobs
                try:
                    return self._send(200, {"ok": True, "theme": save_theme(body["theme"], root / "config.json")})
                except ConfigError as exc:
                    return self._send(400, {"ok": False, "message": str(exc)})
                except (OSError, ValueError) as exc:
                    return self._send(500, {"ok": False, "message": f"could not save the theme: {exc}"})
            cfg, ledger = self._data()
            try:
                value = body.get("daily_limit")
                if isinstance(value, int) and not isinstance(value, bool) \
                        and value > HIGH_LIMIT_WARNING and not body.get("confirm"):
                    return self._send(409, {"ok": False, "needs_confirm": True, "message":
                                            f"{value} files per day is unusually high. Confirm to save."})
                if cfg.shared_url:
                    return self._shared_limit(cfg, ledger, value, body.get("version"))
                try:
                    new = save_daily_limit(value, root / "config.json")
                except ConfigError as exc:
                    return self._send(400, {"ok": False, "message": str(exc)})
                except (OSError, ValueError) as exc:
                    return self._send(500, {"ok": False, "message": f"could not save settings: {exc}; "
                                            f"the previous limit ({cfg.daily_limit}) is still in use"})
                ledger.event("settings", "success",
                             f"Daily upload limit changed from {cfg.daily_limit} to {new}")
                return self._send(200, {"ok": True, "daily_limit": new})
            finally:
                ledger.close()

        def _shared_error(self, exc, what: str) -> None:
            text = str(exc)
            if "(HTTP 400)" in text:   # the database rejected the value; its message says why
                return self._send(400, {"ok": False, "message": f"{text.split('): ', 1)[-1]}; {what}"})
            return self._send(503, {"ok": False, "message": f"{text}; {what}"})

        def _shared_limit(self, cfg, ledger, value, version) -> None:
            """Multi-device mode: the limit lives in the shared database, for every device."""
            from .shared import SharedError, make_shared
            if isinstance(value, bool) or not isinstance(value, int):
                return self._send(400, {"ok": False, "message": "Daily upload limit must be a whole number "
                                        "(no decimals or text)."})
            try:
                sh = make_shared(cfg)
                cur = sh.hello(__version__)["settings"]
                r = sh.set_limit(value, version if isinstance(version, int) else cur["version"])
            except SharedError as exc:
                return self._shared_error(exc, "the shared limit was not changed")
            if not r["ok"]:
                s = r["settings"]
                return self._send(409, {"ok": False, "message": (
                    f"The limit was just changed on {s.get('updated_by') or 'another device'} (it is now "
                    f"{s['daily_limit']}). Nothing was saved; check the value and save again.")})
            new = r["settings"]["daily_limit"]
            try:   # keep the local file in step, for if multi-device mode is ever turned off
                save_daily_limit(new, root / "config.json")
            except (ConfigError, OSError, ValueError):
                pass
            _shared_cache.get(str(cfg.root), {})["at"] = 0.0
            ledger.event("settings", "success",
                         f"Shared daily upload limit changed from {cur['daily_limit']} to {new} (all devices)")
            return self._send(200, {"ok": True, "daily_limit": new})

        def _rename(self, body: dict) -> None:
            from .shared import SharedError, make_shared
            cfg, ledger = self._data()
            try:
                if not cfg.shared_url:
                    return self._send(400, {"ok": False, "message": "multi-device mode is off"})
                try:
                    name = make_shared(cfg).rename(str(body.get("name") or ""))["name"]
                except SharedError as exc:
                    return self._shared_error(exc, "the name was not changed")
                _shared_cache.get(str(cfg.root), {})["at"] = 0.0
                ledger.event("settings", "success", f"This device is now called {name}")
                return self._send(200, {"ok": True, "name": name})
            finally:
                ledger.close()

    return Handler


def make_server(root: Path, port: int) -> tuple[ThreadingHTTPServer, JobRunner]:
    """Bind 127.0.0.1:port (0 = any free port) and wire the handler to the real port."""
    jobs = JobRunner(root)
    server = ThreadingHTTPServer(("127.0.0.1", port), BaseHTTPRequestHandler)
    server.RequestHandlerClass = make_handler(root, jobs, server.server_address[1])
    # read Task Scheduler while the page is still opening, so the first overview doesn't wait
    threading.Thread(target=task_info, daemon=True).start()
    return server, jobs


def serve(port: int = 8765, open_browser: bool = True, root: Path | None = None) -> None:
    server, jobs = make_server(root or data_root(), port)
    url = f"http://127.0.0.1:{port}/"
    print(f"SolutionSync dashboard: {url}\nPress Ctrl+C in this window to stop it.")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        print("Dashboard stopped.")
