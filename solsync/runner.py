"""One sync run, start to finish. See README.md for the step-by-step workflow."""
from __future__ import annotations

import json
import logging
import os
import uuid
from dataclasses import dataclass, field

from . import gitsync, platforms, readme
from .config import Config, RepoConfig, manila_day, manila_now
from .ledger import Ledger, is_due, retry_after
from .lock import AlreadyRunning, RunLock
from .matching import classify, sha256
from .models import (AMBIGUOUS, CONFLICT, DEFERRED, ELIGIBLE, MISSING_SOURCE,
                     NEEDS_REVIEW, NEEDS_SOURCE, PRESENT, RETRIEVAL_FAILED,
                     UPLOAD_FAILED, UPLOADED, Candidate)

log = logging.getLogger("solsync")
MAX_ATTEMPTS = 5
EXIT_OK, EXIT_PARTIAL, EXIT_FAILED, EXIT_LOCKED = 0, 1, 2, 3


def active(cfg: Config) -> list[str]:
    """The configured platforms, in rotation order."""
    return [p for p in platforms.ORDER if p in cfg.repos]


def rotation(names, first: str) -> list[str]:
    """names in order, starting at `first` (or at the start if `first` is not among them)."""
    names = list(names)
    i = names.index(first) if first in names else 0
    return names[i:] + names[:i]


def next_after(platform: str, names) -> str:
    """Whose turn it is after `platform` uploads; with two platforms, simply the other one."""
    order = rotation(names, platform)
    return order[1] if len(order) > 1 else order[0]


@dataclass
class PlatformState:
    access: str = "not checked"
    repo_ok: bool = False
    problems: list[str] = field(default_factory=list)       # repository problems: block uploads
    notices: list[str] = field(default_factory=list)        # source warnings: reported only
    user_changes: list[str] = field(default_factory=list)
    records_seen: int = 0
    candidates: list[Candidate] = field(default_factory=list)
    remote_files: dict[str, str] = field(default_factory=dict)
    failures: int = 0


# ---------------------------------------------------------------- selection
def select(eligible: dict[str, list[Candidate]], remaining: int, first: str,
           names=None) -> tuple[list[Candidate], list[Candidate]]:
    """Take turns between platforms, starting with `first`, until the quota is used.

    `names` is the rotation order (default: platforms.ORDER, limited to those in `eligible`
    plus `first`). An exercise is only taken if ALL its files fit in the remaining quota.
    A platform with nothing (that fits) simply passes its turn to the next.
    """
    if names is None:
        names = [p for p in platforms.ORDER if p in eligible or p == first]
    order = rotation(names, first)
    queues = {p: list(eligible.get(p, [])) for p in order}
    selected: list[Candidate] = []
    turn = 0
    while remaining > 0 and any(queues.values()):
        q = queues[order[turn % len(order)]]
        turn += 1
        for i, c in enumerate(q):
            if len(c.dest_paths) <= remaining:
                selected.append(q.pop(i))
                remaining -= len(c.dest_paths)
                break
        else:
            q.clear()  # nothing from this platform fits today
    deferred = [c for p in order for c in eligible.get(p, []) if c not in selected]
    return selected, deferred


# ---------------------------------------------------------------- git steps
def _verify_and_record(repo: RepoConfig, ledger: Ledger, batches: list[dict]) -> int:
    """Mark batches verified if GitHub has their commit. Returns number verified."""
    head = gitsync.remote_head(repo.path, repo.branch)
    gitsync.git(repo.path, "fetch", "--quiet", "origin",
                f"refs/heads/{repo.branch}:refs/remotes/origin/{repo.branch}")
    done = 0
    for b in batches:
        if gitsync.is_ancestor(repo.path, b["commit_sha"], head):
            ledger.set_batch(b["batch_id"], "verified")
            done += 1
            log.info("Verified on GitHub: %s (%s)", b["item_key"], b["commit_sha"][:7])
    return done


def push_pending(cfg: Config, repo: RepoConfig, ledger: Ledger, today: str) -> list[str]:
    """Push our committed-but-unpushed batches. Returns problems (empty = fine)."""
    pending = [b for b in ledger.open_batches(repo.platform) if b["status"] == "committed"]
    ahead, behind = gitsync.ahead_behind(repo.path, repo.branch)
    ours = {b["commit_sha"] for b in pending} | readme.pending_commits(ledger, repo.platform)
    if not ahead:
        return []
    if not set(ahead) <= ours:
        return ["local branch has commits that were not made by this tool; not pushing "
                "(push or remove them yourself)"]
    if behind:
        return ["local and GitHub histories have diverged; not pushing (see docs/TROUBLESHOOTING.md)"]
    to_push = [b for b in pending if b["commit_sha"] in set(ahead)]
    # A retry on a later day is charged to today's quota; wait if today is full.
    for b in to_push:
        if not ledger.move_batch_to_day(b["batch_id"], today, cfg.daily_limit):
            return [f"{b['item_key']} is committed locally but today's quota is full; "
                    "it will be pushed on a later day"]
    try:
        gitsync.push(repo.path, repo.branch)
    except gitsync.GitError as exc:
        log.warning("Push failed: %s (will check GitHub before retrying)", exc)
    if _verify_and_record(repo, ledger, to_push) < len(to_push):
        for b in to_push:
            ledger.set_batch(b["batch_id"], "committed", error="push not confirmed")
        return ["push did not reach GitHub; the commit is kept and will be retried"]
    return []


def reconcile(cfg: Config, repo: RepoConfig, ledger: Ledger, today: str) -> list[str]:
    """Finish or roll back uploads that an earlier run left unfinished."""
    batches = ledger.open_batches(repo.platform)
    if not batches:
        return []
    log.info("%s: reconciling %d unfinished upload(s)", repo.platform, len(batches))
    problems: list[str] = []
    for b in batches:
        paths = [p for p, _ in b["files"]]
        if b["status"] == "failed":
            # Shared mode: this device's claim ran out while it was away, so another device may
            # have taken the solution over. GitHub decides what is true.
            # A claim only expires 90 minutes after its run started, and runs stop after 60, so this
            # device cannot have pushed it; if the file is on GitHub, another device uploaded it.
            gitsync.git(repo.path, "fetch", "--quiet", "origin",
                        f"refs/heads/{repo.branch}:refs/remotes/origin/{repo.branch}")
            on_github = gitsync.git(repo.path, "ls-tree", "--name-only",
                                    f"refs/remotes/origin/{repo.branch}", "--", paths[0])
            if on_github:
                gitsync.unstage_and_remove(repo.path, dict(b["files"]))   # only our uncommitted leftovers
                ledger.set_batch(b["batch_id"], "failed", error="claim expired; already on GitHub")
            elif gitsync.git(repo.path, "ls-tree", "--name-only", "HEAD", "--", paths[0]):
                problems.append(f"{b['item_key']}: a local commit was made for an upload whose claim "
                                "expired; it is not pushed (see docs/MULTI_DEVICE_SETUP.md, troubleshooting)")
            else:
                gitsync.unstage_and_remove(repo.path, dict(b["files"]))
                ledger.set_batch(b["batch_id"], "failed", error="claim expired; local files cleaned up")
            continue
        if not b["commit_sha"]:
            # Crashed after reserving quota but before recording a commit.
            in_head = gitsync.git(repo.path, "ls-tree", "--name-only", "HEAD", "--", paths[0])
            if in_head:
                sha = gitsync.git(repo.path, "log", "-1", "--format=%H",
                                  f"refs/heads/{repo.branch}", "--", paths[0])
                ledger.set_batch(b["batch_id"], "committed", commit_sha=sha)
                b["commit_sha"], b["status"] = sha, "committed"
            else:
                gitsync.unstage_and_remove(repo.path, dict(b["files"]))
                ledger.set_batch(b["batch_id"], "failed", error="interrupted before commit")
                continue
        try:
            gitsync.git(repo.path, "fetch", "--quiet", "origin",
                        f"refs/heads/{repo.branch}:refs/remotes/origin/{repo.branch}")
        except gitsync.GitError as exc:
            return [f"cannot fetch from GitHub: {exc}"]
        if gitsync.is_ancestor(repo.path, b["commit_sha"], f"refs/remotes/origin/{repo.branch}"):
            ledger.set_batch(b["batch_id"], "verified")  # pushed earlier; state was not saved
        elif not gitsync.is_ancestor(repo.path, b["commit_sha"], f"refs/heads/{repo.branch}"):
            ledger.set_batch(b["batch_id"], "failed", error="commit no longer on the branch")
    return problems + push_pending(cfg, repo, ledger, today)


def commit_message(title: str, url: str | None) -> str:
    # Conventional Commits subject, all lowercase: "feat: add lasagna solution"
    return f"feat: add {title.lower()} solution\n\n" + (f"Source: {url}\n" if url else "") + "Uploaded by SolutionSync"


def upload(cfg: Config, repo: RepoConfig, ledger: Ledger, c: Candidate, today: str) -> None:
    """Write, commit, push and verify one exercise. Sets c.status."""
    root = repo.path.resolve()
    pairs = list(zip(sorted(c.files), c.dest_paths))
    for _, rel in pairs:
        if root not in (root / rel).resolve().parents or not gitsync.path_is_free(repo.path, rel):
            c.status, c.note = CONFLICT, f"{rel} already exists locally or is outside the repo"
            return
    ahead, behind = gitsync.ahead_behind(repo.path, repo.branch)
    if ahead or behind:
        c.status, c.note = UPLOAD_FAILED, "branch not in sync with GitHub"
        return
    hashes = {rel: sha256(c.files[name]) for name, rel in pairs}
    batch = ledger.reserve(today, cfg.daily_limit, c.platform, c.key, list(hashes.items()))
    if not batch:
        c.status, c.note = DEFERRED, ledger.refusal
        return
    created: dict[str, str] = {}
    try:
        for name, rel in pairs:
            full = repo.path / rel
            full.parent.mkdir(parents=True, exist_ok=True)
            with open(full, "xb") as fh:  # "x" = fail rather than overwrite
                fh.write(c.files[name])
            created[rel] = hashes[rel]
        sha = gitsync.commit_new_files(repo.path, [rel for _, rel in pairs], commit_message(c.title, c.url))
    except Exception as exc:
        gitsync.unstage_and_remove(repo.path, created)
        ledger.set_batch(batch, "failed", error=str(exc))
        c.status, c.note = UPLOAD_FAILED, f"commit failed: {exc}"
        log.error("%s: %s", c.key, c.note)
        return
    ledger.set_batch(batch, "committed", commit_sha=sha)
    log.info("Committed %s as %s", c.key, sha[:7])
    problems = push_pending(cfg, repo, ledger, today)
    if ledger.batch_status(batch) == "verified":
        c.status, c.note = UPLOADED, f"commit {sha[:7]} verified on GitHub"
    else:
        c.status, c.note = UPLOAD_FAILED, "; ".join(problems) or "push not verified"


# ---------------------------------------------------------------- discovery
def discover(cfg: Config, st: dict[str, PlatformState]) -> dict[str, object]:
    """Ask each platform in `st` for its completed solutions. Returns the clients that
    deferred platforms need to download source later."""
    clients = {}
    for p, s in st.items():
        client = platforms.get(p).discover(cfg, s)
        if client is not None:
            clients[p] = client
    return clients


def fetch_sources(cfg: Config, ledger: Ledger, client, cands: list[Candidate],
                  state: PlatformState, save: bool, adapter: platforms.Adapter | None = None) -> None:
    """Download source for unmatched solutions of a deferred platform, within the run's budget."""
    adapter = adapter or platforms.get("exercism")
    budget = cfg.max_downloads_per_run
    # Never-seen items first, so old stuck items (conflicts, failed checks) can't
    # use up the whole download budget every run and starve newer solutions.
    for c in sorted(cands, key=lambda c: ledger.item(c.key) is not None):
        if c.status != NEEDS_SOURCE:
            continue
        prev = ledger.item(c.key)
        if prev and prev["attempts"] >= MAX_ATTEMPTS:
            c.status, c.note = RETRIEVAL_FAILED, "gave up after repeated failures; run reset-item"
            continue
        if prev and not is_due(prev["next_retry"]):
            c.status, c.note = RETRIEVAL_FAILED, f"waiting to retry after {prev['next_retry']}"
            continue
        if client is None or budget <= 0:
            c.note = "source not downloaded this run (download limit)"
            continue
        budget -= 1
        try:
            c.files = adapter.fetch(client, c)
        except adapter.auth_error as exc:
            c.status, c.note = RETRIEVAL_FAILED, str(exc)
            client = None  # stop; do not hammer the API with a bad token
        except Exception as exc:
            transient = isinstance(exc, adapter.transient_error)
            c.status = RETRIEVAL_FAILED if transient else MISSING_SOURCE
            c.note = str(exc)
            state.failures += 1
            if save:
                attempts = (prev["attempts"] if prev else 0) + 1
                ledger.save_item(c, attempts_delta=1, next_retry=retry_after(attempts))
                c.note += " (saved for retry)"


# ---------------------------------------------------------------- main run
def run(cfg: Config, dry_run: bool) -> tuple[int, dict]:
    run_id = uuid.uuid4().hex[:8]
    started = manila_now()
    today = manila_day(started)
    live = cfg.uploads_enabled and not dry_run
    mode = "live" if live else ("dry-run" if dry_run else "dry-run (uploads_enabled is false)")
    summary: dict = {"run_id": run_id, "mode": mode, "started": started.isoformat(timespec="seconds"),
                     "manila_day": today}
    try:
        with RunLock(cfg.state_dir / "run.lock"):
            code = _run_locked(cfg, live, today, summary)
    except AlreadyRunning as exc:
        summary["status"], code = f"skipped: {exc}", EXIT_LOCKED
    except Exception as exc:
        log.exception("Run failed")
        summary["status"], code = f"failed: {exc}", EXIT_FAILED
    summary["finished"] = manila_now().isoformat(timespec="seconds")
    summary["exit_code"] = code
    for p, info in summary.get("platforms", {}).items():
        log.info("%s: access=%s repo_ok=%s problems=%s", p, info["access"], info["repo_ok"],
                 info["repo_problems"])
        for it in info["items"]:
            log.info("  %s %s %s %s", it["status"], it["item"], it["dest"], it["note"])
    log.info("Run %s finished: status=%s exit=%s counts=%s quota=%s", run_id,
             summary.get("status"), code, summary.get("counts"), summary.get("quota"))
    try:
        cfg.state_dir.mkdir(parents=True, exist_ok=True)
        name = "last_run.json" if live else "last_dry_run.json"
        (cfg.state_dir / name).write_text(json.dumps(summary, indent=2), encoding="utf-8")
    except OSError:
        log.exception("Could not write run summary")
    return code, summary


def _run_locked(cfg: Config, live: bool, today: str, summary: dict) -> int:
    shared, lease = None, False
    if cfg.shared_url:
        from . import __version__
        from .shared import SharedError, apply_settings, make_shared
        try:
            shared = make_shared(cfg)
            hello = shared.hello(__version__)
            apply_settings(cfg, hello["settings"])        # shared limit and repositories
            today = summary["manila_day"] = hello["day"]  # the server's Manila day, not this PC's clock
            summary["device"] = hello["device"]["name"]
        except SharedError as exc:
            if live:   # never upload on this device's own counters
                raise SharedError(f"{exc}; no uploads were attempted") from None
            shared = None
            summary["note"] = f"shared service unavailable ({exc}); this scan shows this device's data only"
        if live:
            got = shared.acquire_run(summary["run_id"])
            if not got["ok"]:
                summary["status"] = (f"skipped: {got['device']} is running a sync right now "
                                     f"(its lease ends {got['until'][:16]} UTC)")
                return EXIT_LOCKED
            lease = True
    ledger = Ledger(cfg.state_dir / "solsync.db", shared=shared, run_id=summary["run_id"])
    try:
        return _run_with_ledger(cfg, live, today, summary, ledger)
    finally:
        ledger.close()
        if lease:
            try:
                shared.release_run(summary["run_id"], str(summary.get("status") or "failed"))
            except SharedError as exc:   # the lease simply expires on its own
                log.warning("Could not release the shared run lease: %s", exc)


def _run_with_ledger(cfg: Config, live: bool, today: str, summary: dict, ledger: Ledger) -> int:
    st = {p: PlatformState() for p in active(cfg)}
    log.info("Run %s started (%s), Manila day %s", summary["run_id"], summary["mode"], today)

    # The task also starts at sign-in and unlock; once today's uploads are done (and
    # nothing is unfinished) there is no work, so skip the platform requests entirely.
    unfinished = any(ledger.open_batches(p) for p in st)
    if live and not unfinished and ledger.used_on(today) >= cfg.daily_limit:
        summary["status"] = "success"
        summary["note"] = "today's upload limit is already used; nothing to do"
        summary["quota"] = {"limit": cfg.daily_limit, "used_today": ledger.used_on(today),
                            "remaining_today": 0}
        return EXIT_OK

    op = "sync" if live else "scan"
    marker = cfg.state_dir / "current_run.json"  # lets the dashboard show "running"
    marker.write_text(json.dumps({"pid": os.getpid(), "run_id": summary["run_id"],
                                  "mode": summary["mode"], "started": summary["started"]}))
    ledger.event(op, "info", f"{op.capitalize()} started ({summary['mode']})")
    try:
        return _work(cfg, live, today, summary, ledger, st, op)
    finally:
        marker.unlink(missing_ok=True)


def _work(cfg: Config, live: bool, today: str, summary: dict, ledger: Ledger,
          st: dict[str, PlatformState], op: str) -> int:

    # 1. Repositories: check, finish earlier uploads, read what is on GitHub.
    for p in st:
        repo, s = cfg.repos[p], st[p]
        s.problems = gitsync.inspect_repo(repo.path, repo.remote_url, repo.branch)
        if s.problems:
            continue
        s.user_changes = gitsync.user_changes(repo.path)
        try:
            if live:
                readme.retry_pending(repo, ledger, op)
                s.problems += reconcile(cfg, repo, ledger, today)
            s.remote_files, _ = gitsync.remote_files(repo.path, repo.remote_url, repo.branch,
                                                     may_fetch=live)
            if live and not s.problems:
                ahead, behind = gitsync.ahead_behind(repo.path, repo.branch)
                if ahead and behind:
                    s.problems.append("local and GitHub histories have diverged")
                elif ahead:
                    s.problems.append("local branch has unpushed commits not made by this tool")
                elif behind:
                    gitsync.fast_forward(repo.path, repo.branch)
                    log.info("%s: fast-forwarded %d commit(s) from GitHub", p, behind)
        except Exception as exc:  # network down, auth, ff refused because of your edits...
            s.problems.append(f"repository check failed: {exc}")
        s.repo_ok = not s.problems

    # 2. Discover completed solutions on each platform.
    clients = discover(cfg, st) or {}
    now = manila_now().isoformat(timespec="seconds")
    for p in st:
        s = st[p]
        # Remembered so the dashboard can say "Unable to verify" instead of "Missing".
        ledger.set_meta(f"check:{p}", json.dumps({"time": now, "repo_ok": s.repo_ok,
                                                  "problems": s.problems, "access": s.access}))
        if s.problems:
            ledger.event(op, "error", "GitHub/repository check failed: " + "; ".join(s.problems), p)
        for n in s.notices:
            ledger.event(op, "warning", n, p)
        if not s.access.startswith("ok"):
            bad = "auth" in s.access or "unavailable" in s.access or "unreadable" in s.access
            ledger.event(op, "error" if bad else "warning", f"Platform access: {s.access}", p)

    # 3. Compare with GitHub; download source only for unmatched ones.
    open_keys = {b["item_key"] for p in st for b in ledger.open_batches(p)}
    elsewhere = ledger.claimed_elsewhere()   # shared mode: another device is uploading these
    for p in st:
        s, repo, adapter = st[p], cfg.repos[p], platforms.get(p)
        s.candidates = [c for c in s.candidates if c.key not in open_keys]
        for c in s.candidates:
            classify(c, s.remote_files, repo.language_dirs)
            if c.key in elsewhere and c.status in (ELIGIBLE, NEEDS_SOURCE):
                c.status, c.note = DEFERRED, elsewhere[c.key]
        if adapter.deferred:
            fetch_sources(cfg, ledger, clients.get(p), s.candidates, s, save=live, adapter=adapter)
            for c in s.candidates:
                if c.files is not None and c.status == NEEDS_SOURCE:
                    classify(c, s.remote_files, repo.language_dirs)
        else:
            for c in s.candidates:   # the listing carried the source; none came for these
                if c.status == NEEDS_SOURCE:
                    c.status, c.note = MISSING_SOURCE, adapter.no_source_note

    # 4. Pick at most the remaining quota, platforms taking turns fairly.
    used = ledger.used_on(today)
    remaining = max(0, cfg.daily_limit - used)
    first = ledger.get_meta("next_platform", "hackerrank")
    eligible = {p: [c for c in st[p].candidates if c.status == ELIGIBLE]
                for p in st if st[p].repo_ok}
    for p in st:
        cands = st[p].candidates
        if cands or st[p].access.startswith("ok"):
            n_present = sum(c.status == PRESENT for c in cands)
            n_missing = sum(c.status in (ELIGIBLE, NEEDS_SOURCE) for c in cands)
            ledger.event(op, "info", f"Found {len(cands)} completed: {n_present} already on "
                         f"GitHub, {n_missing} missing", p)
    selected, deferred = select(eligible, remaining, first, list(st))
    for c in deferred:
        c.status, c.note = DEFERRED, "daily quota reached; queued for a later day"
    if deferred and live:
        ledger.event(op, "warning", f"Daily upload limit reached ({cfg.daily_limit}); "
                     f"{len(deferred)} waiting for a later day")

    # 5. Upload (live) or describe (dry run).
    plan = []
    for c in selected:
        repo = cfg.repos[c.platform]
        if live:
            ledger.event("upload", "info", f"Upload started: {c.title} -> {', '.join(c.dest_paths)}",
                         c.platform)
            upload(cfg, repo, ledger, c, today)
            if c.status == UPLOADED:
                ledger.set_meta("next_platform", next_after(c.platform, st))
                ledger.set_meta("last_success", manila_now().isoformat(timespec="seconds"))
                ledger.event("upload", "success", f"Published and verified on GitHub: {c.title} "
                             f"({c.note})", c.platform)
            else:
                ledger.event("upload", "error", f"Upload not completed: {c.title}: "
                             f"{c.status} {c.note}", c.platform)
        plan.append({"item": c.key, "platform": c.platform, "files": c.dest_paths,
                     "result": c.status if live else "would upload",
                     "git": ("git add -- <files>; git commit --only -- <files>; "
                             f"git push origin {repo.branch}; verify with git ls-remote")})
    # 6. README section: its own commit after verified uploads; no quota (docs/USAGE.md).
    for p in st:
        if live and cfg.readme_enabled and st[p].repo_ok:
            readme.sync_readme(cfg, cfg.repos[p], ledger, today, live, op)
    # Scans record what they found too (statuses only; no repo changes, no quota).
    for p in st:
        for c in st[p].candidates:
            ledger.save_item(c)
    ledger.set_meta("last_scan", manila_now().isoformat(timespec="seconds"))

    code = _summarize(cfg, st, ledger, today, first, plan, summary, live)
    ledger.event(op, "success" if code == EXIT_OK else "warning",
                 f"{op.capitalize()} finished: {summary['status']}; "
                 f"{summary['counts']['uploaded_verified']} uploaded, "
                 f"{summary['quota']['remaining_today']} left today")
    return code


def _summarize(cfg, st, ledger, today, first, plan, summary, live) -> int:
    def count(status: str) -> int:
        return sum(1 for p in st for c in st[p].candidates if c.status == status)

    per_platform = {}
    for p in st:
        s = st[p]
        per_platform[p] = {
            "access": s.access, "repo_ok": s.repo_ok, "repo_problems": s.problems,
            "notices": s.notices,
            "your_uncommitted_changes": s.user_changes,
            "records_seen": s.records_seen, "completed_found": len(s.candidates),
            "items": [{"item": c.key, "title": c.title, "status": c.status, "note": c.note,
                       "dest": c.dest_paths, "evidence": c.evidence}
                      for c in s.candidates if c.status != PRESENT],
        }
    uploaded = count(UPLOADED)
    failures = (count(RETRIEVAL_FAILED) + count(MISSING_SOURCE) + count(UPLOAD_FAILED)
                + sum(s.failures for s in st.values()))
    blocked = any(not s.repo_ok or not s.access.startswith("ok") for s in st.values())
    summary.update({
        "platforms": per_platform,
        "counts": {
            "completed_found": sum(len(s.candidates) for s in st.values()),
            "source_retrieved": sum(1 for s in st.values() for c in s.candidates if c.files),
            "already_present": count(PRESENT),
            "new_candidates": count(DEFERRED) + len(plan),
            "selected": len(plan),
            "uploaded_verified": uploaded,
            "deferred": count(DEFERRED),
            "conflicts_or_ambiguous": count(CONFLICT) + count(AMBIGUOUS),
            "needs_review": count(NEEDS_REVIEW),
            "failures": failures,
        },
        "fairness": f"started with {first}, taking turns; next run starts with "
                    f"{ledger.get_meta('next_platform', 'hackerrank')}",
        "quota": {"limit": cfg.daily_limit, "used_today": ledger.used_on(today),
                  "remaining_today": max(0, cfg.daily_limit - ledger.used_on(today))},
        "plan": plan,
    })
    if failures or blocked or (live and uploaded < len(plan)):
        summary["status"] = "partial"
        return EXIT_PARTIAL
    summary["status"] = "success"
    return EXIT_OK
