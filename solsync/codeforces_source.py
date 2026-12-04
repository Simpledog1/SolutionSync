"""Codeforces: list your accepted submissions, with their source, through the official API.

Uses one method of https://codeforces.com/apiHelp:
  - user.status?handle=H&from=N&count=M&includeSources=true
    "only available when requested for your own account", so every call is signed with your
    own API key (https://codeforces.com/settings/api).
Signing (apiHelp, "Authorization"): apiKey and time (unix seconds) are added to the
parameters, and apiSig = rand + sha512hex("<rand>/<method>?<sorted params>#<secret>").
The API allows at most one call every two seconds; this client waits longer than that.
The key and secret come from Windows Credential Manager (never from config or logs).
"""
from __future__ import annotations

import hashlib
import json
import logging
import secrets
import string
import time
import urllib.error
import urllib.parse
import urllib.request

from .credentials import read_generic_login
from .models import Candidate

log = logging.getLogger(__name__)
API_BASE = "https://codeforces.com/api"
USER_AGENT = "SolutionSync/1.0 (personal solution backup)"
PAGE_SIZE = 500
MIN_INTERVAL = 2.5   # seconds between calls; the documented limit is one call per 2 s


class AuthError(Exception):
    pass


class TransientError(Exception):
    pass


# Codeforces names compilers ("GNU G++20 13.2 (64 bit, winlibs)", "PyPy 3-64", "Java 21 64bit").
# Map each to a language family and a file extension. Order matters: C++/C# before C,
# JavaScript before Java.
LANGUAGES = [
    (("c++", "g++", "clang++"), "cpp", "cpp"),
    (("c#", ".net"), "csharp", "cs"),
    (("javascript", "node.js", "v8"), "javascript", "js"),
    (("typescript",), "typescript", "ts"),
    (("kotlin",), "kotlin", "kt"),
    (("java",), "java", "java"),
    (("pypy", "python"), "python", "py"),
    (("rust",), "rust", "rs"),
    (("ruby",), "ruby", "rb"),
    (("haskell",), "haskell", "hs"),
    (("scala",), "scala", "scala"),
    (("ocaml",), "ocaml", "ml"),
    (("pascal", "delphi"), "pascal", "pas"),
    (("php",), "php", "php"),
    (("perl",), "perl", "pl"),
    (("gnu c", "c11", "c17", "c23"), "c", "c"),
]


def language_family(name: str) -> tuple[str, str] | None:
    """('cpp', 'cpp') for 'GNU G++20 13.2 (64 bit, winlibs)'; None if not recognized."""
    low = f"{name.lower()} "
    if low.startswith("go"):
        return "go", "go"
    for needles, family, ext in LANGUAGES:
        if any(n in low for n in needles):
            return family, ext
    return None


def signed_query(method: str, params: dict, key: str, secret: str, now: int | None = None,
                 rand: str | None = None) -> str:
    """The query string for a signed call, apiSig last (apiHelp, "Authorization")."""
    params = {**params, "apiKey": key, "time": str(int(time.time()) if now is None else now)}
    rand = rand or "".join(secrets.choice(string.digits) for _ in range(6))
    pairs = sorted((str(k), str(v)) for k, v in params.items())
    plain = f"{rand}/{method}?" + "&".join(f"{k}={v}" for k, v in pairs) + f"#{secret}"
    sig = rand + hashlib.sha512(plain.encode("utf-8")).hexdigest()
    return urllib.parse.urlencode(pairs + [("apiSig", sig)])


class CodeforcesClient:
    def __init__(self, handle: str, key: str, secret: str, delay: float = MIN_INTERVAL):
        self.handle = handle
        self._key, self._secret = key, secret
        self.delay = delay
        self._last = 0.0

    def __repr__(self) -> str:   # never show the key or secret
        return f"CodeforcesClient(handle={self.handle!r})"

    def call(self, method: str, **params) -> object:
        wait = self._last + self.delay - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        url = f"{API_BASE}/{method}?" + signed_query(method, params, self._key, self._secret)
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    body = resp.read()
            finally:
                self._last = time.monotonic()
        except urllib.error.HTTPError as exc:
            body = exc.read(20000)
            if body.lstrip().startswith(b"{"):
                _raise_for(json.loads(body))           # the API's own error (HTTP 400)
            if exc.code == 403 and b"<html" in body.lower():
                raise RuntimeError("Codeforces' website blocked an automated request (HTTP 403)") from None
            if exc.code == 429 or exc.code >= 500:
                raise TransientError(f"Codeforces HTTP {exc.code}") from None
            raise RuntimeError(f"Codeforces HTTP {exc.code} for {method}") from None
        except (urllib.error.URLError, TimeoutError) as exc:
            raise TransientError(f"network error: {exc}") from None
        try:
            data = json.loads(body)
        except ValueError:
            raise TransientError("Codeforces sent a page that is not API data (maybe maintenance)") from None
        _raise_for(data)
        return data["result"]

    def submissions(self, max_pages: int = 40) -> list[dict]:
        """Every submission of this handle, newest first, with source code."""
        out: list[dict] = []
        for page in range(max_pages):
            batch = self.call("user.status", handle=self.handle, includeSources="true",
                              **{"from": page * PAGE_SIZE + 1, "count": PAGE_SIZE})
            if not isinstance(batch, list):
                raise RuntimeError("unexpected user.status response (not a list)")
            out.extend(batch)
            if len(batch) < PAGE_SIZE:
                break
        return out


def _raise_for(data: dict) -> None:
    if data.get("status") == "OK":
        return
    comment = str(data.get("comment") or "no reason given")
    field = comment.split(":", 1)[0].strip().lower()   # comments look like "handle: User ... not found"
    if "call limit" in comment.lower():
        raise TransientError(f"Codeforces: {comment}")
    if field == "time":
        raise AuthError(f"Codeforces refused the request time; check this PC's clock: {comment}")
    if field in ("apikey", "apisig"):
        raise AuthError(f"Codeforces rejected the API key: {comment}")
    raise RuntimeError(f"Codeforces: {comment}")


def make_client(handle: str, credential_target: str) -> CodeforcesClient:
    if not handle:
        raise AuthError("codeforces.handle is not set in config.json")
    login = read_generic_login(credential_target)
    if not login or not login[0] or not login[1]:
        raise AuthError(f"No Codeforces API key in Windows Credential Manager entry '{credential_target}'")
    return CodeforcesClient(handle, login[0].strip(), login[1].strip())


def problem_url(contest_id: int, index: str) -> str:
    kind = "gym" if contest_id >= 100000 else "contest"   # gym contests have ids from 100000
    return f"https://codeforces.com/{kind}/{contest_id}/problem/{index}"


def to_candidates(subs: list[dict], handle: str) -> list[Candidate]:
    """Accepted submissions only, the newest one per problem and language family.

    Languages Codeforces names in a way not recognized here keep their own name, and end up as
    'needs_review' unless language_dirs has an entry for it.
    """
    out: dict[str, Candidate] = {}
    me = handle.lower()
    for s in subs:   # user.status is newest first
        prob = s.get("problem") or {}
        cid, index = prob.get("contestId") or s.get("contestId"), prob.get("index")
        if s.get("verdict") != "OK" or not isinstance(cid, int) or not index:
            continue
        members = [(m.get("handle") or "").lower() for m in (s.get("author") or {}).get("members") or []]
        if me not in members:
            continue   # not your submission
        lang = s.get("programmingLanguage") or ""
        family, ext = language_family(lang) or (lang.lower(), "txt")
        item_id = f"{cid}{index}:{family}"
        if item_id in out:
            continue
        src = s.get("source")
        when = s.get("creationTimeSeconds")
        out[item_id] = Candidate(
            platform="codeforces",
            item_id=item_id,
            title=f"{cid}{index} - {prob.get('name') or index}",
            language=family,
            url=problem_url(cid, index),
            method="codeforces api user.status (signed, includeSources)",
            evidence=f"verdict OK, submission {s.get('id')} in {lang}",
            completed_at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(when)) if when else "",
            files={f"solution.{ext}": src.encode("utf-8")} if isinstance(src, str) and src else None,
            source_ref=str(s.get("id") or ""),
        )
    return sorted(out.values(), key=lambda c: (c.completed_at, c.item_id))
