"""Local inbox: solutions you saved yourself, for platforms SolutionSync can't read directly.

Layout (docs/platforms/INBOX.md):

    inbox/solutions/
      LeetCode/                    a folder per platform; it becomes the top folder on GitHub
        Two Sum.py                 one file = one solution, named after the problem
        Merge Intervals/           or a folder holding a solution's files
          merge.py
          solution.json            optional: {"title", "url", "completed_at"}; never uploaded

Nothing here is downloaded or logged in to: SolutionSync only reads the folder, and never moves,
changes or deletes your files.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .models import Candidate

METADATA = "solution.json"
IGNORED = {"desktop.ini", "thumbs.db", ".ds_store"}
MAX_FILES = 10          # files in one solution folder
MAX_METADATA = 10_000   # bytes


def file_slug(stem: str) -> str:
    """'Two Sum' -> 'two_sum': a plain file name for a one-file solution."""
    return re.sub(r"[^a-z0-9]+", "_", stem.lower()).strip("_") or "solution"


def _visible(p: Path) -> bool:
    return not p.name.startswith(".") and p.name.lower() not in IGNORED


def _when(p: Path) -> str:
    return datetime.fromtimestamp(p.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def read_inbox(folder: Path) -> tuple[list[Candidate], list[str]]:
    """All solutions in the inbox, plus problems worth telling you about (never fatal)."""
    from .matching import safe_name   # here, not at the top: matching imports the adapters
    cands: list[Candidate] = []
    problems: list[str] = []
    for platform_dir in sorted(p for p in folder.iterdir() if _visible(p)):
        if not platform_dir.is_dir():
            problems.append(f"'{platform_dir.name}' is not inside a platform folder; ignored")
            continue
        top = safe_name(platform_dir.name) or ""
        for entry in sorted(p for p in platform_dir.iterdir() if _visible(p)):
            c, problem = (_from_folder if entry.is_dir() else _from_file)(entry, platform_dir.name, top)
            if c:
                cands.append(c)
            if problem:
                problems.append(f"{platform_dir.name}/{entry.name}: {problem}")
    return cands, problems


def _candidate(platform_dir: str, name: str, top: str, files, evidence: str, meta: dict,
               when: str, language: str) -> Candidate:
    return Candidate(
        platform="inbox",
        item_id=f"{platform_dir}/{name}",
        title=str(meta.get("title") or name).strip(),
        language=language,
        url=str(meta.get("url") or ""),
        method="local inbox (files you saved)",
        evidence=evidence,
        completed_at=str(meta.get("completed_at") or when),
        files=files,
        top_dir=top,
    )


def _from_file(path: Path, platform_dir: str, top: str):
    if path.suffix.lower() == ".json" and path.stem.lower() == "solution":
        return None, f"{METADATA} belongs inside a solution folder"
    ext = path.suffix.lower().lstrip(".")
    if not ext:
        return None, "no file extension, so the language is unknown; ignored"
    data = path.read_bytes()
    name = path.stem
    return _candidate(platform_dir, name, top, {f"{file_slug(name)}.{ext}": data},
                      f"saved in your local inbox: {platform_dir}/{path.name}", {}, _when(path), ext), None


def _from_folder(path: Path, platform_dir: str, top: str):
    entries = [p for p in path.iterdir() if _visible(p)]
    if any(p.is_dir() for p in entries):
        return None, "subfolders inside a solution are not supported; ignored"
    meta: dict = {}
    meta_file = next((p for p in entries if p.name.lower() == METADATA), None)
    if meta_file:
        try:
            if meta_file.stat().st_size > MAX_METADATA:
                raise ValueError("too large")
            meta = json.loads(meta_file.read_text(encoding="utf-8-sig"))
            if not isinstance(meta, dict):
                raise ValueError("not a JSON object")
        except (OSError, ValueError) as exc:
            return None, f"{METADATA} unreadable ({exc}); ignored"
    code = sorted(p for p in entries if p is not meta_file)
    if not code:
        return None, "no solution files; ignored"
    if len(code) > MAX_FILES:
        return None, f"more than {MAX_FILES} files; ignored"
    exts = sorted({p.suffix.lower().lstrip(".") for p in code if p.suffix})
    files = {p.name: p.read_bytes() for p in code}
    newest = max(code, key=lambda p: p.stat().st_mtime)
    return _candidate(platform_dir, path.name, top, files,
                      f"saved in your local inbox: {platform_dir}/{path.name}/", meta,
                      _when(newest), "+".join(exts) or "text"), None
