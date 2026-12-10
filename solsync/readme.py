"""The generated README section (docs/USAGE.md, "The generated README").

SolutionSync writes totals into a README.md at the top of each solution repository, between
two marker comments. It never touches text outside the markers, and it builds the counts only
from files that are on GitHub (the fetched remote branch), never from local or planned files.

The update is its own commit, made after the run's uploads are verified. It does not use the
daily quota, because the quota counts solution files and this file is not a solution.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

from . import gitsync, platforms
from .config import Config, RepoConfig

log = logging.getLogger("solsync")

START = "<!-- solsync:start -->"
END = "<!-- solsync:end -->"
README = "README.md"
COMMIT_MESSAGE = "docs: update solution counts in readme\n\nUpdated by SolutionSync"
_DATE_LINE = re.compile(r"^Last updated: .*$", re.M)


# ---------------------------------------------------------------- content
def count_solutions(files) -> dict[str, tuple[int, int]]:
    """Top folder -> (solutions, files). A solution is a folder at <top>/<name>/ holding files."""
    solutions: dict[str, set[str]] = {}
    totals: dict[str, int] = {}
    for path in files:
        parts = path.split("/")
        if len(parts) < 3 or parts[0].startswith("."):
            continue                       # root files (README.md, LICENSE) and hidden folders
        solutions.setdefault(parts[0], set()).add(parts[1])
        totals[parts[0]] = totals.get(parts[0], 0) + 1
    return {top: (len(solutions[top]), totals[top]) for top in sorted(solutions, key=str.lower)}


def render(platform: str, counts: dict[str, tuple[int, int]], day: str) -> str:
    """The text between (and including) the markers, with LF line endings."""
    name = platforms.display_name(platform)
    rows = [f"| {top} | {n} | {f} |" for top, (n, f) in counts.items()]
    total_n = sum(n for n, _ in counts.values())
    total_f = sum(f for _, f in counts.values())
    return "\n".join([
        START,
        "## Solutions",
        "",
        f"{name} solutions on GitHub, counted by SolutionSync. This section is generated; "
        "write your own text outside the markers.",
        "",
        "| Folder | Solutions | Files |",
        "| --- | ---: | ---: |",
        *rows,
        f"| **Total** | **{total_n}** | **{total_f}** |",
        "",
        f"Last updated: {day} (Manila time)",
        END,
    ])


def _same_counts(a: str, b: str) -> bool:
    """Equal apart from the date line, so a new day alone never causes a commit."""
    return _DATE_LINE.sub("", a.replace("\r\n", "\n")) == _DATE_LINE.sub("", b.replace("\r\n", "\n"))


def merge(existing: str | None, block: str) -> tuple[str | None, str]:
    """Return (new README text, or None for 'leave it alone', note).

    The note is "created", "added", "updated", "unchanged", or a "warning: ..." explaining why
    the file was left alone.
    """
    if existing is None:
        return block + "\n", "created"
    nl = "\r\n" if "\r\n" in existing else "\n"
    starts, ends = existing.count(START), existing.count(END)
    if starts == 0 and ends == 0:
        base = existing
        if base and not base.endswith("\n"):
            base += nl
        if base and not base.endswith(nl + nl):
            base += nl
        return base + block.replace("\n", nl) + nl, "added"
    if starts != 1 or ends != 1 or existing.index(START) > existing.index(END):
        return None, (f"warning: {README} has {starts} start and {ends} end marker(s), or they are "
                      "out of order; the README was left alone (keep exactly one pair)")
    i, j = existing.index(START), existing.index(END) + len(END)
    if _same_counts(existing[i:j], block):
        return None, "unchanged"
    return existing[:i] + block.replace("\n", nl) + existing[j:], "updated"


# ---------------------------------------------------------------- git
def _warn_once(ledger, platform: str, op: str, message: str) -> None:
    key = f"readme_warned:{platform}"
    if ledger.get_meta(key) != message:
        ledger.set_meta(key, message)
        ledger.event(op, "warning", f"README: {message}", platform)
    log.warning("%s: README: %s", platform, message)


def _verified_files(repo: RepoConfig) -> dict[str, str] | None:
    """Files on the GitHub branch, only if local, fetched and remote heads all agree."""
    head = gitsync.remote_head(repo.path, repo.branch)
    gitsync.git(repo.path, "fetch", "--quiet", "origin",
                f"refs/heads/{repo.branch}:refs/remotes/origin/{repo.branch}")
    local = gitsync.git(repo.path, "rev-parse", f"refs/heads/{repo.branch}")
    if local != head or gitsync.git(repo.path, "rev-parse", f"refs/remotes/origin/{repo.branch}") != head:
        return None
    return gitsync.tree_files(repo.path, head)


def _origin_has(repo: RepoConfig, sha: str) -> bool:
    gitsync.git(repo.path, "fetch", "--quiet", "origin",
                f"refs/heads/{repo.branch}:refs/remotes/origin/{repo.branch}")
    return gitsync.is_ancestor(repo.path, sha, f"refs/remotes/origin/{repo.branch}")


def pending_commits(ledger, platform: str) -> set[str]:
    sha = ledger.get_meta(f"readme_pending:{platform}")
    return {sha} if sha else set()


def retry_pending(repo: RepoConfig, ledger, op: str = "sync") -> None:
    """Push a README commit whose earlier push did not reach GitHub. Live runs only."""
    key = f"readme_pending:{repo.platform}"
    sha = ledger.get_meta(key)
    if not sha:
        return
    if _origin_has(repo, sha):
        ledger.set_meta(key, "")
        return
    ahead, behind = gitsync.ahead_behind(repo.path, repo.branch)
    if ahead == [sha] and not behind:
        try:
            gitsync.push(repo.path, repo.branch)
        except gitsync.GitError as exc:
            log.warning("README push failed: %s", exc)
        if _origin_has(repo, sha):
            ledger.set_meta(key, "")
            ledger.event(op, "success", "README commit pushed and verified on GitHub", repo.platform)


def sync_readme(cfg: Config, repo: RepoConfig, ledger, day: str, live: bool, op: str = "sync") -> str:
    """Update one repository's README section. Returns what happened, for logs and tests.

    Does nothing unless the setting is on and this is a live run (uploads enabled, no dry run).
    """
    if not (cfg.readme_enabled and live and cfg.uploads_enabled):
        return "skipped: off"
    if ledger.open_batches(repo.platform) or ledger.get_meta(f"readme_pending:{repo.platform}"):
        return "skipped: unfinished uploads or an unpushed README commit"
    try:
        files = _verified_files(repo)
        if files is None:
            return "skipped: local branch and GitHub differ"
        counts = count_solutions(files)
        if not counts:
            return "skipped: no solutions on GitHub yet"
        path = repo.path / README
        if gitsync.git(repo.path, "--no-optional-locks", "status", "--porcelain", "--", README):
            _warn_once(ledger, repo.platform, op, f"{README} has changes you have not committed; left alone")
            return "skipped: uncommitted README changes"
        existing_bytes = path.read_bytes() if path.exists() else None
        try:
            existing = existing_bytes.decode("utf-8") if existing_bytes is not None else None
        except UnicodeDecodeError:
            _warn_once(ledger, repo.platform, op, f"{README} is not UTF-8 text; left alone")
            return "skipped: README not UTF-8"
        text, note = merge(existing, render(repo.platform, counts, day))
        if text is None:
            if note.startswith("warning:"):
                _warn_once(ledger, repo.platform, op, note[len("warning: "):])
                return "skipped: malformed markers"
            return "unchanged"
        sha = _commit(repo, path, text.encode("utf-8"), existing_bytes)
        ledger.set_meta(f"readme_warned:{repo.platform}", "")
    except (gitsync.GitError, OSError) as exc:
        ledger.event(op, "warning", f"README update failed: {exc}", repo.platform)
        log.warning("%s: README update failed: %s", repo.platform, exc)
        return f"failed: {exc}"
    try:
        gitsync.push(repo.path, repo.branch)
    except gitsync.GitError as exc:
        log.warning("README push failed: %s (will check GitHub)", exc)
    if _origin_has(repo, sha):
        ledger.event(op, "success", f"README {note} and verified on GitHub ({sha[:7]})", repo.platform)
        return note
    ledger.set_meta(f"readme_pending:{repo.platform}", sha)
    ledger.event(op, "warning", "README committed locally but the push did not reach GitHub; "
                 "it will be retried", repo.platform)
    return "pending: push not confirmed"


def _commit(repo: RepoConfig, path: Path, data: bytes, original: bytes | None) -> str:
    """Write the README and commit exactly that file; restore it if anything fails."""
    path.write_bytes(data)
    try:
        return gitsync.commit_file(repo.path, README, COMMIT_MESSAGE, added=original is None)
    except Exception:
        if original is None:
            gitsync.git(repo.path, "rm", "--cached", "--quiet", "--ignore-unmatch", "--", README, check=False)
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(original)
            gitsync.git(repo.path, "restore", "--staged", "--", README, check=False)
        raise
