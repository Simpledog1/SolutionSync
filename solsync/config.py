"""Load and validate config.json, and handle Philippine (Asia/Manila) time."""
from __future__ import annotations

import json
import os
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    MANILA = ZoneInfo("Asia/Manila")
except Exception:
    # Windows Python often ships without tz data. Manila is UTC+8 with no daylight
    # saving since 1978, so a fixed offset gives the same calendar day.
    MANILA = timezone(timedelta(hours=8), "Asia/Manila")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
FROZEN = bool(getattr(sys, "frozen", False))  # running as the packaged desktop app


def location_file() -> Path:
    """Where the desktop app remembers which data folder to use (one line: a path)."""
    return Path(os.environ.get("APPDATA") or Path.home()) / "SolutionSync" / "data-location.txt"


def data_root() -> Path:
    """The one folder holding config.json, state/, logs/ and inbox/.

    The web dashboard, the desktop app and the scheduled task all resolve it the same
    way, so they share one config, one upload ledger and one daily quota:
    SOLSYNC_HOME, else the saved data-location.txt, else the source folder
    (or %APPDATA%\\SolutionSync for the packaged app, whose install folder is read-only).
    """
    env = os.environ.get("SOLSYNC_HOME", "").strip()
    if env:
        return Path(env)
    try:
        saved = location_file().read_text(encoding="utf-8-sig").strip()
        if saved:
            return Path(saved)
    except OSError:
        pass
    return location_file().parent if FROZEN else PROJECT_ROOT


def manila_now() -> datetime:
    return datetime.now(MANILA)


def manila_day(moment: datetime | None = None) -> str:
    """Philippine calendar date as 'YYYY-MM-DD'. Used for the daily quota."""
    moment = moment or manila_now()
    return moment.astimezone(MANILA).strftime("%Y-%m-%d")


@dataclass
class RepoConfig:
    platform: str
    path: Path
    remote_url: str
    branch: str
    # Maps a language (Exercism track slug, Codeforces language family) to the repo's top folder.
    language_dirs: dict[str, str]


@dataclass
class Config:
    root: Path
    daily_limit: int
    uploads_enabled: bool
    repos: dict[str, RepoConfig]
    exercism_api_base: str
    exercism_credential_target: str
    hackerrank_inbox: Path
    max_downloads_per_run: int = 10
    # Codeforces is optional: it takes part only when repos.codeforces is set.
    codeforces_handle: str = ""
    codeforces_credential_target: str = "SolutionSync-Codeforces"
    # The local inbox is optional too: it takes part only when repos.inbox is set.
    inbox_folder: Path = Path("inbox/solutions")
    # Optional: with a username, the inbox's Codewars folder is checked against your completed
    # katas on Codewars (docs/platforms/CODEWARS.md). Empty = no check.
    codewars_username: str = ""
    max_daily_limit: int = 20
    theme: str = "harbor"
    # Generated README section in each solution repository (docs/CONFIGURATION.md). Off by default.
    readme_enabled: bool = False
    # Multi-device mode (docs/MULTI_DEVICE_SETUP.md). Empty url = this device works alone, as before.
    shared_url: str = ""
    shared_key: str = ""
    shared_credential: str = "SolutionSync-Device"
    state_dir: Path = field(init=False)
    log_dir: Path = field(init=False)

    def __post_init__(self) -> None:
        self.state_dir = self.root / "state"
        self.log_dir = self.root / "logs"


class ConfigError(Exception):
    pass


DEFAULT_LIMIT = 4        # files per Manila day, all platforms combined
DEFAULT_MAX_LIMIT = 20   # safety cap; change "max_daily_limit" in config.json to move it


def validate_limit(value, max_limit: int) -> int:
    """Accept only a whole number from 0 to max_limit (0 = no new uploads)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ConfigError("Daily upload limit must be a whole number (no decimals or text).")
    if value < 0:
        raise ConfigError("Daily upload limit cannot be negative.")
    if value > max_limit:
        raise ConfigError(f"Daily upload limit cannot be more than {max_limit} "
                          "(the safety maximum, 'max_daily_limit' in config.json).")
    return value


THEMES = ("harbor", "midnight", "paper", "forest")  # dashboard color themes, exactly four
DEFAULT_THEME = "harbor"
_save_lock = threading.Lock()  # one dashboard saving the limit and the theme at once


def _update_config(path: Path, key: str, check) -> object:
    """Set one key in config.json, atomically, keeping every other setting as it is.

    `check(raw)` returns the validated value or raises ConfigError. On any error the file
    is left exactly as it was.
    """
    with _save_lock:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))  # tolerate Notepad's BOM
        raw[key] = value = check(raw)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)  # all-or-nothing: readers see the old file or the new one
    return value


def save_daily_limit(value, path: Path | None = None) -> int:
    """Validate and store a new daily limit in config.json."""
    return _update_config(path or data_root() / "config.json", "daily_limit",
                          lambda raw: validate_limit(value, raw.get("max_daily_limit", DEFAULT_MAX_LIMIT)))


def save_theme(value, path: Path | None = None) -> str:
    """Validate and store the dashboard theme in config.json."""
    if value not in THEMES:
        raise ConfigError(f"Unknown theme {value!r}; choose one of: {', '.join(THEMES)}.")
    return _update_config(path or data_root() / "config.json", "theme", lambda raw: value)


def load_config(path: Path | None = None, root: Path | None = None) -> Config:
    root = root or data_root()
    path = path or root / "config.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))  # tolerate Notepad's BOM
    except (OSError, ValueError) as exc:
        raise ConfigError(f"Cannot read {path}: {exc}") from exc

    max_limit = raw.get("max_daily_limit", DEFAULT_MAX_LIMIT)
    if not isinstance(max_limit, int) or isinstance(max_limit, bool) or not 1 <= max_limit <= 100:
        raise ConfigError("max_daily_limit must be a whole number from 1 to 100")
    limit = validate_limit(raw.get("daily_limit", DEFAULT_LIMIT), max_limit)

    from .platforms import ADAPTERS
    repos = {}
    for platform, adapter in ADAPTERS.items():
        r = raw.get("repos", {}).get(platform)
        if not r:
            if adapter.required:
                raise ConfigError(f"repos.{platform} is missing")
            continue
        repo_path = Path(r["path"])
        if not repo_path.is_absolute():
            repo_path = root / repo_path
        if repo_path.resolve() == root.resolve() or root.resolve() in repo_path.resolve().parents:
            raise ConfigError("Solution repos must live outside the automation project")
        repos[platform] = RepoConfig(
            platform=platform,
            path=repo_path,
            remote_url=r["remote_url"],
            branch=r.get("branch", "main"),
            language_dirs=dict(r.get("language_dirs", {})),
        )

    ex = raw.get("exercism", {})
    hr = raw.get("hackerrank", {})
    cf = raw.get("codeforces") or {}
    if "codeforces" in repos and not str(cf.get("handle") or "").strip():
        raise ConfigError("codeforces.handle is missing (your Codeforces user name)")
    sh = raw.get("shared") or {}
    if sh.get("url") and not str(sh["url"]).startswith("https://"):
        raise ConfigError("shared.url must be the https:// address of your Supabase project")
    if sh.get("url") and not sh.get("key"):
        raise ConfigError("shared.key is missing (the project's publishable or anon key)")
    inbox = Path(hr.get("inbox", "inbox/hackerrank"))
    solutions_inbox = Path(str((raw.get("inbox") or {}).get("folder") or "inbox/solutions"))
    return Config(
        root=root,
        daily_limit=limit,
        max_daily_limit=max_limit,
        uploads_enabled=bool(raw.get("uploads_enabled", False)),
        repos=repos,
        exercism_api_base=ex.get("api_base", "https://api.exercism.org").rstrip("/"),
        exercism_credential_target=ex.get("credential_target", "SolutionSync-Exercism"),
        hackerrank_inbox=inbox if inbox.is_absolute() else root / inbox,
        max_downloads_per_run=int(raw.get("max_downloads_per_run", 10)),
        inbox_folder=solutions_inbox if solutions_inbox.is_absolute() else root / solutions_inbox,
        codewars_username=str((raw.get("codewars") or {}).get("username") or "").strip(),
        codeforces_handle=str(cf.get("handle") or "").strip(),
        codeforces_credential_target=str(cf.get("credential_target") or "SolutionSync-Codeforces"),
        # cosmetic only: a missing or unknown value falls back instead of stopping the engine
        readme_enabled=(raw.get("readme") or {}).get("enabled") is True,
        theme=raw.get("theme") if raw.get("theme") in THEMES else DEFAULT_THEME,
        shared_url=str(sh.get("url") or "").rstrip("/"),
        shared_key=str(sh.get("key") or ""),
        shared_credential=str(sh.get("credential") or "SolutionSync-Device"),
    )
