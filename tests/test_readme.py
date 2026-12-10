"""Generated README section. Throwaway repositories only, no network."""
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from solsync import gitsync, readme, runner
from solsync.config import MANILA, Config, RepoConfig, load_config
from solsync.ledger import Ledger
from tests.test_git import make_repo, sh
from tests.test_inbox import write as _write


def write(root, rel):
    """A solution file whose content is unique, so it never matches the seeded file."""
    return _write(root, rel, f"# {rel}\n")


class ContentTests(unittest.TestCase):
    def block(self, day="2026-10-21", files=("Python/Bob/bob.py", "Python/Bob/t.py", "C++/A/a.cpp")):
        return readme.render("exercism", readme.count_solutions(files), day)

    def test_counts_per_folder_ignore_root_and_hidden_files(self):
        counts = readme.count_solutions(["README.md", ".github/x/y.yml", "Python/Bob/bob.py",
                                         "Python/Bob/t.py", "Python/Lasagna/l.py", "C++/A/a.cpp"])
        self.assertEqual(counts, {"C++": (1, 1), "Python": (2, 3)})

    def test_render_has_markers_totals_and_date(self):
        text = self.block()
        self.assertTrue(text.startswith(readme.START) and text.endswith(readme.END))
        self.assertIn("| Python | 1 | 2 |", text)
        self.assertIn("| **Total** | **2** | **3** |", text)
        self.assertIn("Last updated: 2026-10-21 (Manila time)", text)

    def test_missing_readme_is_created_with_only_the_block(self):
        text, note = readme.merge(None, self.block())
        self.assertEqual((text, note), (self.block() + "\n", "created"))

    def test_readme_without_markers_gets_the_block_appended(self):
        text, note = readme.merge("# My solutions\nmine\n", self.block())
        self.assertEqual(note, "added")
        self.assertTrue(text.startswith("# My solutions\nmine\n\n" + readme.START))

    def test_only_text_between_markers_changes(self):
        old = readme.merge("top\r\n", self.block("2026-01-01", ("Python/A/a.py",)))[0]
        old = old.replace("\r\n", "\n").replace("top\n", "top\r\n", 1) + "\nmy footer\n"
        text, note = readme.merge(old, self.block())
        self.assertEqual(note, "updated")
        self.assertTrue(text.startswith("top\r\n"))
        self.assertTrue(text.endswith(readme.END + "\n\nmy footer\n"))
        self.assertIn("2026-10-21", text)

    def test_new_day_alone_is_not_a_change(self):
        existing = readme.merge(None, self.block("2026-01-01"))[0]
        self.assertEqual(readme.merge(existing, self.block("2026-10-21")), (None, "unchanged"))

    def test_malformed_markers_leave_the_file_alone(self):
        b = self.block()
        for bad in (f"{b}\n{b}\n", f"{readme.START}\nno end\n", f"{readme.END}\n{readme.START}\n",
                    f"x\n{readme.END}\n"):
            text, note = readme.merge(bad, b)
            self.assertIsNone(text)
            self.assertTrue(note.startswith("warning:"), note)


class ConfigTests(unittest.TestCase):
    def load(self, extra):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            root = Path(d) / "proj"
            root.mkdir()
            repos = {p: {"path": f"{d}/{p}", "remote_url": f"https://github.com/u/{p}.git"}
                     for p in ("hackerrank", "exercism")}
            (root / "config.json").write_text(json.dumps({"repos": repos, **extra}))
            return load_config(root=root)

    def test_off_by_default_and_only_true_turns_it_on(self):
        self.assertFalse(self.load({}).readme_enabled)
        self.assertFalse(self.load({"readme": {"enabled": "yes"}}).readme_enabled)
        self.assertFalse(self.load({"readme": {"enabled": False}}).readme_enabled)
        self.assertTrue(self.load({"readme": {"enabled": True}}).readme_enabled)


class EndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.bare, self.work = make_repo(base, "inbox", {"LeetCode/Old/old.py": "x = 1\n"})
        proj = base / "proj"
        proj.mkdir()
        self.inbox = proj / "inbox" / "solutions"
        self.inbox.mkdir(parents=True)
        self.cfg = self.config(readme_enabled=True)
        self.day = datetime(2026, 10, 21, 6, 0, tzinfo=MANILA)

    def config(self, **kw):
        base = dict(root=self.work.parent / "proj", daily_limit=4, uploads_enabled=True,
                    repos={"inbox": RepoConfig("inbox", self.work, str(self.bare), "main", {})},
                    exercism_api_base="https://unused", exercism_credential_target="unused",
                    hackerrank_inbox=self.work.parent / "proj" / "hr", inbox_folder=self.inbox)
        base.update(kw)
        return Config(**base)

    def run_sync(self, dry_run=False, day=None):
        with mock.patch.object(runner, "manila_now", return_value=day or self.day):
            return runner.run(self.cfg, dry_run=dry_run)

    def head(self):
        return sh(self.bare, "rev-parse", "main")

    def remote_readme(self):
        return sh(self.bare, "show", "main:README.md")

    def count(self):
        return int(sh(self.bare, "rev-list", "--count", "main"))

    def events(self):
        led = Ledger(self.cfg.state_dir / "solsync.db")
        self.addCleanup(led.close)
        return led.events(), led

    def test_creates_readme_after_a_verified_upload_without_using_quota(self):
        write(self.inbox, "LeetCode/Two Sum.py")
        code, s = self.run_sync()
        self.assertEqual(s["counts"]["uploaded_verified"], 1, s)
        self.assertEqual(self.count(), 3)    # seed + upload + readme
        text = self.remote_readme()
        self.assertTrue(text.startswith(readme.START) and text.rstrip().endswith(readme.END))
        self.assertIn("| LeetCode | 2 | 2 |", text)           # counts what is on GitHub: old + new
        self.assertIn("Last updated: 2026-10-21", text)
        self.assertEqual(sh(self.bare, "log", "-1", "--format=%s", "main"),
                         "docs: update solution counts in readme")
        _, led = self.events()
        self.assertEqual(led.used_on("2026-10-21"), 1)         # the README did not use a slot
        self.assertEqual(sh(self.work, "status", "--porcelain"), "")

    def test_updates_between_markers_and_keeps_user_text(self):
        write(self.inbox, "LeetCode/Two Sum.py")
        self.run_sync()
        mine = f"# My notes\n\n{self.remote_readme()}\nMy own footer\n"
        (self.work / "README.md").write_text(mine.replace("# My notes\n\n", "# My notes\n\nintro\n\n"))
        sh(self.work, "commit", "-qam", "docs: my edit")
        sh(self.work, "push", "-q", "origin", "main")
        write(self.inbox, "LeetCode/Three Sum.py")
        self.run_sync(day=datetime(2026, 10, 22, 6, 0, tzinfo=MANILA))
        text = self.remote_readme()
        self.assertTrue(text.startswith("# My notes\n\nintro\n\n" + readme.START))
        self.assertTrue(text.endswith("\nMy own footer"))
        self.assertIn("| LeetCode | 3 | 3 |", text)
        self.assertIn("Last updated: 2026-10-22", text)
        self.assertEqual(text.count(readme.START), 1)

    def test_no_commit_when_nothing_changed(self):
        write(self.inbox, "LeetCode/Two Sum.py")
        self.run_sync()
        before = self.head()
        self.run_sync(day=datetime(2026, 11, 2, 6, 0, tzinfo=MANILA))   # a new day, same counts
        self.assertEqual(self.head(), before)
        self.assertIn("Last updated: 2026-10-21", self.remote_readme())

    def test_malformed_markers_are_left_alone_and_logged_once(self):
        bad = f"mine\n{readme.START}\nnever closed\n"
        (self.work / "README.md").write_text(bad)
        sh(self.work, "add", "-A")
        sh(self.work, "commit", "-qm", "docs: readme")
        sh(self.work, "push", "-q", "origin", "main")
        before = self.head()
        self.run_sync()
        self.run_sync()
        self.assertEqual(self.head(), before)
        self.assertEqual(self.remote_readme() + "\n", bad)
        events, _ = self.events()
        warnings = [e for e in events if e["status"] == "warning" and "README" in e["message"]]
        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("marker", warnings[0]["message"])

    def test_uncommitted_user_edit_to_readme_is_never_touched(self):
        (self.work / "README.md").write_text("draft in progress\n")
        before = self.head()
        self.run_sync()
        self.assertEqual((self.work / "README.md").read_text(), "draft in progress\n")
        self.assertEqual(self.head(), before)

    def test_off_by_default(self):
        self.cfg = self.config(readme_enabled=False)
        write(self.inbox, "LeetCode/Two Sum.py")
        self.run_sync()
        self.assertEqual(self.count(), 2)
        self.assertFalse((self.work / "README.md").exists())

    def test_dry_run_and_uploads_disabled_change_nothing(self):
        write(self.inbox, "LeetCode/Two Sum.py")
        before = self.head()
        self.run_sync(dry_run=True)
        self.cfg = self.config(readme_enabled=True, uploads_enabled=False)
        self.run_sync()
        self.assertEqual(self.head(), before)
        self.assertEqual(sh(self.work, "rev-parse", "HEAD"), before)
        self.assertFalse((self.work / "README.md").exists())

    def test_readme_still_updates_when_the_daily_limit_is_used_up(self):
        self.cfg = self.config(readme_enabled=True, daily_limit=1)
        write(self.inbox, "LeetCode/Two Sum.py")
        write(self.inbox, "LeetCode/Three Sum.py")
        code, s = self.run_sync()
        self.assertEqual((s["counts"]["uploaded_verified"], s["counts"]["deferred"]), (1, 1))
        self.assertIn("| LeetCode | 2 | 2 |", self.remote_readme())
        _, led = self.events()
        self.assertEqual(led.used_on("2026-10-21"), 1)
        # a later run on the same full day does nothing at all
        before = self.head()
        self.run_sync()
        self.assertEqual(self.head(), before)

    def test_failed_push_is_kept_and_retried_next_run(self):
        write(self.inbox, "LeetCode/Two Sum.py")
        real_push = gitsync.push
        calls = []

        def flaky(repo, branch):
            calls.append(1)
            if len(calls) == 2:          # the 1st push is the upload, the 2nd is the README
                raise gitsync.GitError("offline")
            return real_push(repo, branch)

        with mock.patch.object(gitsync, "push", flaky):
            self.run_sync()
        self.assertEqual(self.count(), 2)                      # the README did not reach GitHub
        self.run_sync()
        self.assertEqual(self.count(), 3)
        self.assertIn("Last updated: 2026-10-21", self.remote_readme())
        self.assertEqual(sh(self.work, "rev-parse", "HEAD"), self.head())


if __name__ == "__main__":
    unittest.main()
