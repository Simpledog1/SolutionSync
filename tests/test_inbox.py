"""Local inbox: solutions saved by hand. Throwaway folders and repositories only."""
import hashlib
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from solsync import inbox_source, platforms, runner
from solsync.config import MANILA, Config, RepoConfig, load_config
from solsync.ledger import Ledger
from solsync.matching import classify
from solsync.models import ELIGIBLE, NEEDS_REVIEW, PRESENT
from tests.test_git import make_repo, sh


def write(root: Path, rel: str, data="x = 1\n"):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data.encode() if isinstance(data, str) else data)
    return path


class ReadInboxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def read(self):
        cands, problems = inbox_source.read_inbox(self.root)
        return {c.item_id: c for c in cands}, problems

    def test_one_file_is_one_solution(self):
        write(self.root, "LeetCode/Two Sum.py", "def two_sum(): pass\n")
        c = self.read()[0]["LeetCode/Two Sum"]
        self.assertEqual((c.platform, c.title, c.language, c.top_dir), ("inbox", "Two Sum", "py", "LeetCode"))
        self.assertEqual(c.files, {"two_sum.py": b"def two_sum(): pass\n"})
        self.assertEqual(c.key, "inbox:LeetCode/Two Sum")
        self.assertIn("LeetCode/Two Sum.py", c.evidence)

    def test_folder_with_metadata(self):
        write(self.root, "AtCoder/abc300_a/main.cpp", "int main(){}\n")
        write(self.root, "AtCoder/abc300_a/util.h", "#pragma once\n")
        write(self.root, "AtCoder/abc300_a/solution.json",
              json.dumps({"title": "ABC300 A - N-choice question", "url": "https://atcoder.jp/contests/abc300/tasks/abc300_a",
                          "completed_at": "2026-11-01"}))
        c = self.read()[0]["AtCoder/abc300_a"]
        self.assertEqual(sorted(c.files), ["main.cpp", "util.h"])       # metadata is never uploaded
        self.assertEqual(c.title, "ABC300 A - N-choice question")
        self.assertEqual(c.url, "https://atcoder.jp/contests/abc300/tasks/abc300_a")
        self.assertEqual((c.completed_at, c.language), ("2026-11-01", "cpp+h"))

    def test_odd_entries_are_reported_not_fatal(self):
        write(self.root, "loose.py")                       # not in a platform folder
        write(self.root, "LeetCode/Makefile")              # no extension
        write(self.root, "LeetCode/Deep/sub/a.py")         # nested folder
        write(self.root, "LeetCode/Bad/solution.json", "{not json")
        write(self.root, "LeetCode/Bad/a.py")
        write(self.root, "LeetCode/desktop.ini", "[x]")    # Windows clutter: silently skipped
        write(self.root, "LeetCode/.hidden.py")
        write(self.root, "LeetCode/Good.py")
        found, problems = self.read()
        self.assertEqual(list(found), ["LeetCode/Good"])
        text = " | ".join(problems)
        for needle in ("'loose.py' is not inside a platform folder", "Makefile: no file extension",
                       "Deep: subfolders", "Bad: solution.json unreadable"):
            self.assertIn(needle, text)
        self.assertNotIn("desktop.ini", text)

    def test_never_changes_your_files(self):
        f = write(self.root, "LeetCode/Two Sum.py")
        before = (f.read_bytes(), f.stat().st_mtime)
        self.read()
        self.assertEqual(before, (f.read_bytes(), f.stat().st_mtime))
        self.assertEqual(sorted(p.name for p in self.root.rglob("*")), ["LeetCode", "Two Sum.py"])

    def test_file_slug(self):
        self.assertEqual(inbox_source.file_slug("Two Sum"), "two_sum")
        self.assertEqual(inbox_source.file_slug("  Problem #12: Hard!  "), "problem_12_hard")
        self.assertEqual(inbox_source.file_slug("???"), "solution")


class ClassifyTests(unittest.TestCase):
    def cand(self, rel, data="x = 1\n"):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            write(Path(d), rel, data)
            return inbox_source.read_inbox(Path(d))[0][0]

    def test_platform_folder_is_the_top_folder(self):
        c = self.cand("LeetCode/Two Sum.py")
        classify(c, {"Python/Bob/bob.py": "1"}, {})
        self.assertEqual((c.status, c.dest_paths), (ELIGIBLE, ["LeetCode/Two Sum/two_sum.py"]))

    def test_same_name_folder_already_on_github(self):
        c = self.cand("LeetCode/Two Sum.py")
        classify(c, {"LeetCode/two-sum/solution.py": "1"}, {})
        self.assertEqual(c.status, PRESENT)

    def test_unsafe_platform_folder_needs_review(self):
        c = self.cand("CON/Two Sum.py")                     # a reserved Windows name
        classify(c, {}, {})
        self.assertEqual(c.status, NEEDS_REVIEW)

    def test_python_syntax_and_secrets_are_still_checked(self):
        c = self.cand("LeetCode/Broken.py", "def (:\n")
        classify(c, {}, {})
        self.assertEqual(c.status, NEEDS_REVIEW)
        c = self.cand("LeetCode/Leaky.py", 'token = "ghp_' + "a" * 36 + '"\n')
        classify(c, {}, {})
        self.assertIn("secret", c.note)


class ConfigTests(unittest.TestCase):
    def test_optional_with_default_and_custom_folder(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            root = Path(d) / "proj"
            root.mkdir()
            repos = {p: {"path": f"{d}/{p}", "remote_url": f"https://github.com/u/{p}.git"}
                     for p in ("hackerrank", "exercism")}
            (root / "config.json").write_text(json.dumps({"repos": repos}))
            cfg = load_config(root=root)
            self.assertNotIn("inbox", runner.active(cfg))
            self.assertEqual(cfg.inbox_folder, root / "inbox" / "solutions")
            repos["inbox"] = {"path": f"{d}/inbox-repo", "remote_url": "https://github.com/u/more.git"}
            (root / "config.json").write_text(json.dumps({"repos": repos, "inbox": {"folder": f"{d}/saved"}}))
            cfg = load_config(root=root)
            self.assertEqual(runner.active(cfg), ["hackerrank", "exercism", "inbox"])
            self.assertEqual(cfg.inbox_folder, Path(f"{d}/saved"))


class EndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.bare, work = {}, {}
        for p in ("hackerrank", "exercism", "inbox"):
            self.bare[p], work[p] = make_repo(base, p, {"README.md": "seed\n"})
        proj = base / "proj"
        proj.mkdir()
        self.inbox = proj / "inbox" / "solutions"
        self.cfg = Config(root=proj, daily_limit=4, uploads_enabled=True,
                          repos={p: RepoConfig(p, work[p], str(self.bare[p]), "main", {}) for p in work},
                          exercism_api_base="https://unused", exercism_credential_target="unused",
                          hackerrank_inbox=proj / "inbox" / "hackerrank", inbox_folder=self.inbox)

    def run_sync(self):
        quiet = lambda _self, cfg, s: setattr(s, "access", "ok (test)")
        with mock.patch.object(type(platforms.get("hackerrank")), "discover", quiet), \
                mock.patch.object(type(platforms.get("exercism")), "discover", quiet), \
                mock.patch.object(runner, "manila_now", return_value=datetime(2026, 10, 21, 6, 0, tzinfo=MANILA)):
            return runner.run(self.cfg, dry_run=False)

    def files(self):
        return set(sh(self.bare["inbox"], "ls-tree", "-r", "--name-only", "main").splitlines())

    def test_uploads_saved_solutions_once_and_leaves_the_inbox_alone(self):
        write(self.inbox, "LeetCode/Two Sum.py", "def two_sum(nums, target):\n    return []\n")
        write(self.inbox, "AtCoder/abc300_a/main.cpp", "int main(){}\n")
        write(self.inbox, "AtCoder/abc300_a/solution.json",
              json.dumps({"title": "ABC300 A", "url": "https://atcoder.jp/contests/abc300/tasks/abc300_a"}))
        write(self.inbox, "stray.txt")
        digest = lambda: {p.relative_to(self.inbox).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in self.inbox.rglob("*") if p.is_file()}
        before = digest()
        code, s = self.run_sync()
        self.assertEqual(s["counts"]["uploaded_verified"], 2, s)
        self.assertLessEqual({"LeetCode/Two Sum/two_sum.py", "AtCoder/ABC300 A/main.cpp"}, self.files())
        self.assertNotIn("AtCoder/ABC300 A/solution.json", self.files())
        self.assertIn("'stray.txt' is not inside a platform folder", " ".join(s["platforms"]["inbox"]["notices"]))
        self.assertEqual(code, runner.EXIT_OK)            # a stray file is a note, not a failure
        self.assertEqual(digest(), before)                 # nothing in the inbox moved or changed
        log = sh(self.bare["inbox"], "log", "--format=%B", "main")
        self.assertIn("https://atcoder.jp/contests/abc300/tasks/abc300_a", log)
        # run again (2 of 4 slots still free): both are on GitHub, nothing is uploaded twice
        commits = sh(self.bare["inbox"], "rev-list", "--count", "main")
        code, s = self.run_sync()
        self.assertEqual(s["counts"]["uploaded_verified"], 0, s)
        self.assertEqual(sh(self.bare["inbox"], "rev-list", "--count", "main"), commits)
        led = Ledger(self.cfg.state_dir / "solsync.db")
        self.addCleanup(led.close)
        self.assertEqual(led.item("inbox:LeetCode/Two Sum")["status"], PRESENT)   # seen on GitHub now

    def test_missing_folder_is_a_warning(self):
        code, s = self.run_sync()
        self.assertIn("no inbox folder", s["platforms"]["inbox"]["access"])
        self.assertEqual(s["counts"]["uploaded_verified"], 0)


if __name__ == "__main__":
    unittest.main()
