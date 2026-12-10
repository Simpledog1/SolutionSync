"""Platform adapters: everything the runner needs to know about one coding platform.

Adding a platform = one source module, one adapter here, one entry in ADAPTERS
(see docs/development/ADDING_A_PLATFORM.md). The runner, the rotation, matching, quota and
uploads stay the same for every platform.
"""
from __future__ import annotations

from . import codeforces_source, codewars_source, exercism_source, hackerrank_source, inbox_source
from .models import Candidate


class Adapter:
    name = ""
    display_name = ""
    required = False        # must be configured in config.json (repos.<name>)
    # True: discover() only lists solutions and their source is downloaded afterwards, for
    # the ones missing from GitHub, through fetch(). False: discover() delivers the source.
    deferred = False
    # True: the top folder comes from the candidate's own section (Candidate.top_dir).
    # False: it comes from the repository's language_dirs, and unlisted languages need review.
    sections = False
    auth_error: type[Exception] = Exception
    transient_error: type[Exception] = Exception
    no_source_note = "the platform returned no source code for this solution"

    def discover(self, cfg, s) -> object | None:
        """Fill s.candidates, s.records_seen and s.access. Returns a client for fetch(), if any."""
        raise NotImplementedError

    def fetch(self, client, c: Candidate) -> dict[str, bytes]:
        raise NotImplementedError

    def top_dir(self, c: Candidate, language_dirs: dict[str, str]) -> str | None:
        return (c.top_dir or None) if self.sections else language_dirs.get(c.language)

    def example_path(self, repo) -> str:
        """A typical destination in this repository, shown before the first upload."""
        return ""

    @staticmethod
    def _first_dir(repo, prefer: tuple[str, ...], fallback: str) -> tuple[str, str]:
        dirs = repo.language_dirs or {}
        for lang in prefer:
            if lang in dirs:
                return lang, dirs[lang]
        return next(iter(dirs.items()), (prefer[0], fallback))


class HackerRank(Adapter):
    name, display_name, required, sections = "hackerrank", "HackerRank", True, True

    def discover(self, cfg, s):
        export = hackerrank_source.newest_export(cfg.hackerrank_inbox) \
            if cfg.hackerrank_inbox.exists() else None
        if not export:
            s.access = f"no export file in {cfg.hackerrank_inbox} (manual download needed)"
            return None
        try:
            s.candidates, s.records_seen = hackerrank_source.read_export(export)
            hackerrank_source.assign_sections(s.candidates)
            s.access = f"ok (export {export.name})"
        except (hackerrank_source.ExportFormatError, OSError, ValueError) as exc:
            s.access, s.failures = f"export unreadable: {exc}", s.failures + 1
        return None

    def example_path(self, repo):
        return "Problem Solving (Python)/Plus Minus/1.py"


class Exercism(Adapter):
    name, display_name, required, deferred = "exercism", "Exercism", True, True
    auth_error, transient_error = exercism_source.AuthError, exercism_source.TransientError

    def discover(self, cfg, s):
        try:
            client = exercism_source.make_client(cfg.exercism_api_base, cfg.exercism_credential_target)
            solutions = client.list_solutions()
            s.records_seen = len(solutions)
            s.candidates = exercism_source.to_candidates(solutions)
            s.access = "ok (token accepted)"
            return client
        except exercism_source.AuthError as exc:
            s.access = f"auth problem: {exc}"
        except Exception as exc:
            s.access, s.failures = f"unavailable: {exc}", s.failures + 1
        return None

    def fetch(self, client, c):
        return client.download_solution_files(c.source_ref)

    def example_path(self, repo):
        lang, top = self._first_dir(repo, ("python",), "Python")
        return f"{top}/Bob/bob.py" if lang == "python" else f"{top}/Hello World/<your solution file>"


class Codeforces(Adapter):
    name, display_name = "codeforces", "Codeforces"
    auth_error, transient_error = codeforces_source.AuthError, codeforces_source.TransientError
    no_source_note = ("Codeforces returned no source code (it is only sent to your own handle's "
                      "API key)")

    def discover(self, cfg, s):
        try:
            client = codeforces_source.make_client(cfg.codeforces_handle, cfg.codeforces_credential_target)
            subs = client.submissions()
            s.records_seen = len(subs)
            s.candidates = codeforces_source.to_candidates(subs, cfg.codeforces_handle)
            s.access = "ok (API key accepted)"
        except codeforces_source.AuthError as exc:
            s.access = f"auth problem: {exc}"
        except Exception as exc:
            s.access, s.failures = f"unavailable: {exc}", s.failures + 1
        return None

    def example_path(self, repo):
        lang, top = self._first_dir(repo, ("cpp", "python"), "C++")
        ext = {"cpp": "cpp", "python": "py", "java": "java", "c": "c", "kotlin": "kt", "rust": "rs"}.get(lang, lang)
        return f"{top}/1899E - Queue Sort/solution.{ext}"


class Inbox(Adapter):
    """Files you saved yourself, one folder per platform (docs/platforms/INBOX.md)."""
    name, display_name, sections = "inbox", "Local inbox", True
    no_source_note = "no solution files"

    def discover(self, cfg, s):
        folder = cfg.inbox_folder
        if not folder.is_dir():
            s.access = f"no inbox folder at {folder} (create it and add solutions)"
            return None
        try:
            s.candidates, problems = inbox_source.read_inbox(folder)
            problems += codewars_source.verify_inbox(cfg.codewars_username, s.candidates)
            s.records_seen = len(s.candidates)
        except OSError as exc:
            s.access, s.failures = f"inbox unreadable: {exc}", s.failures + 1
            return None
        s.access = "ok (inbox folder read)"
        s.notices = problems   # shown as warnings; the rest of the inbox still counts
        return None

    def example_path(self, repo):
        return "LeetCode/Two Sum/two_sum.py"


# Rotation order. Only platforms with a repos.<name> entry in config.json take part.
ADAPTERS: dict[str, Adapter] = {a.name: a for a in (HackerRank(), Exercism(), Codeforces(), Inbox())}
ORDER = tuple(ADAPTERS)


def get(name: str) -> Adapter:
    return ADAPTERS[name]


def display_name(name: str) -> str:
    a = ADAPTERS.get(name)
    return a.display_name if a else name
