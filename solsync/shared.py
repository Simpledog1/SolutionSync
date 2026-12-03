"""Shared state for several devices (optional; see docs/MULTI_DEVICE_SETUP.md).

When config.json has a "shared" section, the daily quota, upload history, solution claims
and the shared settings live in one Supabase (PostgreSQL) database that every device uses.
The database decides every quota and claim atomically (shared/schema.sql); this module is
only a thin HTTPS client for its functions, using the standard library.

Safety rule: if the shared service cannot confirm something, raise SharedError. A live run
then stops before uploading anything. It never falls back to this device's own counters.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request

from .credentials import read_generic_credential

RUN_LEASE_MINUTES = 90                       # longer than the scheduled task's 1-hour limit


class SharedError(Exception):
    """The shared service did not confirm the request. Never upload on this."""


class Unauthorized(SharedError):
    """The device token is missing, wrong or revoked."""


class Shared:
    def __init__(self, url: str, key: str, token: str, timeout: float = 20):
        self.url, self.key, self.timeout = url.rstrip("/"), key, timeout
        self._token = token   # never logged, printed or put in an error message

    def __repr__(self) -> str:
        return f"Shared({self.url!r})"

    def call(self, fn: str, **params):
        body = json.dumps({"p_token": self._token, **{f"p_{k}": v for k, v in params.items()}}).encode()
        headers = {"Content-Type": "application/json", "apikey": self.key}
        if self.key.startswith("eyJ"):   # a legacy anon key is also sent as the bearer token
            headers["Authorization"] = f"Bearer {self.key}"
        req = urllib.request.Request(f"{self.url}/rest/v1/rpc/solsync_{fn}", data=body,
                                     headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read() or b"null")
        except urllib.error.HTTPError as exc:
            try:
                detail = json.loads(exc.read() or b"{}").get("message", "")
            except ValueError:
                detail = ""
            if "device not authorized" in detail:
                raise Unauthorized("this device is not authorized (token missing, wrong or revoked)") from None
            if exc.code in (401, 403):
                raise Unauthorized(f"the shared service refused the request (HTTP {exc.code}); "
                                   "check the project URL and key in config.json") from None
            raise SharedError(f"shared service error (HTTP {exc.code}): {detail or exc.reason}") from None
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise SharedError(f"shared service unreachable: {getattr(exc, 'reason', exc)}") from None

    # ---- the device API (see shared/schema.sql for what each one guarantees) -----------
    def hello(self, version: str) -> dict:
        return self.call("hello", version=version)

    def state(self) -> dict:
        return self.call("state")

    def acquire_run(self, run_id: str, minutes: int = RUN_LEASE_MINUTES) -> dict:
        return self.call("acquire_run", run_id=run_id, minutes=minutes)

    def release_run(self, run_id: str, status: str) -> dict:
        return self.call("release_run", run_id=run_id, status=status)

    def reserve(self, run_id: str, batch_id: str, platform: str, item_key: str,
                files: list[tuple[str, str]]) -> dict:
        args = dict(run_id=run_id, batch_id=batch_id, platform=platform, item_key=item_key,
                    files=[list(f) for f in files])
        try:
            return self.call("reserve", **args)
        except Unauthorized:
            raise
        except SharedError:
            return self.call("reserve", **args)   # same batch id: a lost reply is safe to repeat

    def update_batch(self, batch_id: str, status: str, commit_sha: str | None = None,
                     error: str | None = None) -> dict:
        return self.call("update_batch", batch_id=batch_id, status=status, commit_sha=commit_sha, error=error)

    def move_batch(self, batch_id: str) -> dict:
        return self.call("move_batch", batch_id=batch_id)

    def open_batches(self) -> list[dict]:
        return self.call("open_batches")

    def set_limit(self, limit: int, version: int) -> dict:
        return self.call("set_limit", limit=limit, version=version)

    def rename(self, name: str) -> dict:
        return self.call("rename", name=name)

    def import_rows(self, rows: list[dict], daily_limit: int | None, max_daily_limit: int | None,
                    repos: dict | None) -> dict:
        return self.call("import", rows=rows, daily_limit=daily_limit,
                         max_daily_limit=max_daily_limit, repos=repos)


def make_shared(cfg) -> Shared | None:
    """The shared-service client for this device, or None when shared mode is off."""
    if not cfg.shared_url:
        return None
    token = read_generic_credential(cfg.shared_credential)
    if not token:
        raise Unauthorized(f"no device token in Windows Credential Manager ('{cfg.shared_credential}'); "
                           "see docs/MULTI_DEVICE_SETUP.md, step 4")
    return Shared(cfg.shared_url, cfg.shared_key, token)


def shared_repos(cfg) -> dict:
    """The repository settings every device must agree on (local folders stay local)."""
    return {p: {"remote_url": r.remote_url, "branch": r.branch, "language_dirs": r.language_dirs}
            for p, r in cfg.repos.items()}


def apply_settings(cfg, settings: dict) -> None:
    """Use the shared settings for this run. Refuses to work against different repositories."""
    cfg.max_daily_limit = settings["max_daily_limit"]
    cfg.daily_limit = settings["daily_limit"]
    for p, theirs in (settings.get("repos") or {}).items():
        mine = cfg.repos.get(p)
        if not mine:
            continue
        if _norm(mine.remote_url) != _norm(theirs.get("remote_url", "")) or mine.branch != theirs.get("branch"):
            raise SharedError(f"{p}: this device uses {mine.remote_url} ({mine.branch}) but the shared setup "
                              f"uses {theirs.get('remote_url')} ({theirs.get('branch')}); fix config.json")
        if theirs.get("language_dirs"):
            mine.language_dirs = dict(theirs["language_dirs"])


def _norm(url: str) -> str:
    return url.strip().lower().removesuffix("/").removesuffix(".git")
