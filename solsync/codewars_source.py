"""Codewars: confirm that the katas in your inbox's Codewars folder are ones you completed.

Codewars has no way to fetch your code, so the code still comes from the files you saved in the
local inbox (docs/platforms/CODEWARS.md). What this module adds is a check, using one public
endpoint of Codewars' API (https://dev.codewars.com/):

  GET /api/v1/users/<username>/code-challenges/completed?page=N
      -> {"totalPages", "totalItems", "data": [{"name", "slug", "completedAt", "completedLanguages"}]}

It needs no login or key. It is called once per run, only when the inbox has a Codewars folder
and codewars.username is set, one page every second or so, with a plain User-Agent. A kata that
is not on your completed list (or not in that language) is held as `needs_review`, never uploaded.
A kata that is on it gets Codewars' real name as its folder name and a link to the kata.
"""
from __future__ import annotations

import json
import logging
import re
import time
import urllib.error
import urllib.parse
import urllib.request

from .inbox_source import file_slug
from .models import Candidate

log = logging.getLogger(__name__)
API_BASE = "https://www.codewars.com/api/v1"
KATA_URL = "https://www.codewars.com/kata/"
USER_AGENT = "SolutionSync/1.0 (personal solution backup; reads your own completed list)"
PAGE_DELAY = 1.0     # seconds between pages (Codewars documents no rate limit; this stays gentle)
MAX_PAGES = 50       # 200 katas per page
FOLDER = "codewars"  # the inbox platform folder this applies to, case ignored

# file extension -> Codewars language id (the ids in "completedLanguages")
EXTENSIONS = {
    "py": "python", "js": "javascript", "ts": "typescript", "java": "java", "c": "c",
    "cpp": "cpp", "cc": "cpp", "cxx": "cpp", "cs": "csharp", "rb": "ruby", "go": "go",
    "rs": "rust", "kt": "kotlin", "swift": "swift", "php": "php", "hs": "haskell",
    "scala": "scala", "sql": "sql", "sh": "shell", "lua": "lua", "dart": "dart",
    "clj": "clojure", "ex": "elixir", "exs": "elixir", "ml": "ocaml", "r": "r", "pl": "perl",
    "coffee": "coffeescript", "fs": "fsharp", "groovy": "groovy", "jl": "julia", "nim": "nim",
    "ps1": "powershell", "m": "objc", "erl": "erlang", "d": "d", "pas": "pascal",
}


class CodewarsError(Exception):
    pass


class UserNotFound(CodewarsError):
    pass


class TransientError(CodewarsError):
    pass


class CodewarsClient:
    def __init__(self, username: str, delay: float = PAGE_DELAY):
        self.username = username
        self.delay = delay

    def _page(self, page: int) -> dict:
        user = urllib.parse.quote(self.username, safe="")
        url = f"{API_BASE}/users/{user}/code-challenges/completed?page={page}"
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise UserNotFound(self.username) from None
            if exc.code == 429 or exc.code >= 500:
                raise TransientError(f"Codewars HTTP {exc.code}") from None
            raise CodewarsError(f"Codewars HTTP {exc.code}") from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise TransientError(f"network error: {exc}") from None
        try:
            data = json.loads(body)
        except ValueError:
            raise TransientError("Codewars sent something that is not API data (maybe maintenance)") from None
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise TransientError("unexpected Codewars response")
        return data

    def completed(self) -> list[dict]:
        """Every kata this user has completed, all pages."""
        out: list[dict] = []
        pages = 1
        page = 0
        while page < min(pages, MAX_PAGES):
            if page:
                time.sleep(self.delay)
            data = self._page(page)
            out.extend(k for k in data["data"] if isinstance(k, dict))
            total = data.get("totalPages")
            pages = total if isinstance(total, int) and total > 0 else 1
            page += 1
        return out


def make_client(username: str) -> CodewarsClient:
    return CodewarsClient(username)


def kata_key(text: str) -> str:
    """'Multiples of 3 or 5' and 'multiples-of-3-or-5' give the same key."""
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def is_codewars(c: Candidate) -> bool:
    return c.platform == "inbox" and c.top_dir.lower() == FOLDER


def apply(cands: list[Candidate], completed: list[dict]) -> list[str]:
    """Check each Codewars candidate against the completed list, in place.

    A completed kata gets its real title, its kata URL and the evidence. Anything else gets a
    `hold` that makes the runner keep it out of GitHub. Returns notices (none today).
    """
    index: dict[str, dict] = {}
    for k in completed:
        if k.get("name") and k.get("slug"):
            for key in (kata_key(k["slug"]), kata_key(k["name"])):
                index.setdefault(key, k)
    for c in cands:
        if not is_codewars(c):
            continue
        saved = c.item_id.split("/", 1)[1]
        kata = next((index[k] for k in (kata_key(saved), kata_key(c.title)) if k and k in index), None)
        if kata is None:
            c.hold = f"'{saved}' is not in your completed Codewars katas"
            continue
        langs = [str(x) for x in kata.get("completedLanguages") or []]
        mine = {EXTENSIONS[e] for e in c.language.lower().split("+") if e in EXTENSIONS}
        if mine and langs and not mine & set(langs):
            c.hold = (f"Codewars lists '{kata['name']}' as completed in {', '.join(langs)}, "
                      f"not in {', '.join(sorted(mine))}")
            continue
        _rename_file(c, saved, kata["name"])
        c.title, c.url = kata["name"], KATA_URL + str(kata["slug"])
        c.method = "local inbox + Codewars completed list"
        c.evidence = (f"Codewars lists '{kata['name']}' as completed"
                      + (f" ({', '.join(langs)})" if langs else "")
                      + f"; code from your local inbox: {c.item_id}")
    return []


def _rename_file(c: Candidate, saved: str, real: str) -> None:
    """A one-file solution is named after the problem; use the real name for the file too."""
    if not c.files or len(c.files) != 1:
        return
    (name, data), = c.files.items()
    stem, dot, ext = name.rpartition(".")
    if dot and stem == file_slug(saved):
        c.files = {f"{file_slug(real)}.{ext}": data}


def hold_all(cands: list[Candidate], reason: str) -> None:
    for c in cands:
        if is_codewars(c):
            c.hold = reason


def verify_inbox(username: str, cands: list[Candidate]) -> list[str]:
    """Run the check for the inbox. Never raises; returns notices to show as warnings."""
    mine = [c for c in cands if is_codewars(c)]
    if not mine:
        return []
    if not username:
        return ["Codewars folder found but codewars.username is not set in config.json, so its "
                "katas are not checked against your completed list"]
    try:
        completed = make_client(username).completed()
    except UserNotFound:
        hold_all(mine, f"no Codewars user named '{username}' (check codewars.username in config.json)")
        return [f"Codewars: no user named '{username}'; Codewars solutions are held"]
    except CodewarsError as exc:
        hold_all(mine, "could not reach Codewars to check it; it will be checked again next run")
        return [f"Codewars: could not check your completed katas ({exc}); Codewars solutions are held"]
    return apply(cands, completed)
