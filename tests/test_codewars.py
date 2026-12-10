"""Codewars verification for the local inbox. Network calls are mocked; nothing is uploaded."""
import json
import tempfile
import unittest
import urllib.error
from datetime import datetime
from pathlib import Path
from unittest import mock

from solsync import codewars_source, inbox_source, platforms, runner
from solsync.config import MANILA, Config, RepoConfig, load_config
from solsync.matching import classify
from solsync.models import ELIGIBLE, NEEDS_REVIEW, PRESENT
from tests.test_git import make_repo, sh
from tests.test_inbox import write

COMPLETED = [
    {"id": "a1", "name": "Multiples of 3 or 5", "slug": "multiples-of-3-or-5",
     "completedAt": "2026-10-01T00:00:00Z", "completedLanguages": ["python", "javascript"]},
    {"id": "a2", "name": "Sum of Digits / Digital Root", "slug": "sum-of-digits-slash-digital-root",
     "completedAt": "2026-10-02T00:00:00Z", "completedLanguages": ["python"]},
]


def cands(root: Path):
    return inbox_source.read_inbox(root)[0]


class VerifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def verify(self, completed=COMPLETED):
        cs = {c.item_id: c for c in cands(self.root)}
        notes = codewars_source.apply(list(cs.values()), completed)
        return cs, notes

    def test_name_or_slug_matches_and_the_real_name_is_used(self):
        write(self.root, "Codewars/multiples-of-3-or-5.py", "def solution(n): return 0\n")
        write(self.root, "Codewars/multiples of 3 OR 5.js", "function solution(n){return 0}\n")
        cs, _ = self.verify()
        py, js = cs["Codewars/multiples-of-3-or-5"], cs["Codewars/multiples of 3 OR 5"]
        for c in (py, js):
            self.assertEqual((c.title, c.hold), ("Multiples of 3 or 5", ""))
            self.assertEqual(c.url, "https://www.codewars.com/kata/multiples-of-3-or-5")
            self.assertIn("completed", c.evidence)
        self.assertEqual(list(py.files), ["multiples_of_3_or_5.py"])   # file named after the real name too

    def test_item_id_stays_the_saved_name_so_the_ledger_keeps_working(self):
        write(self.root, "Codewars/multiples-of-3-or-5.py")
        cs, _ = self.verify()
        self.assertEqual(cs["Codewars/multiples-of-3-or-5"].key, "inbox:Codewars/multiples-of-3-or-5")

    def test_not_completed_is_held(self):
        write(self.root, "Codewars/Some Other Kata.py")
        cs, _ = self.verify()
        c = cs["Codewars/Some Other Kata"]
        self.assertIn("not in your completed Codewars katas", c.hold)
        self.assertEqual(c.title, "Some Other Kata")

    def test_completed_in_another_language_is_held(self):
        write(self.root, "Codewars/Sum of Digits Digital Root.js")
        write(self.root, "Codewars/multiples-of-3-or-5.py")
        cs, _ = self.verify()
        self.assertIn("python", cs["Codewars/Sum of Digits Digital Root"].hold)
        self.assertIn("javascript", cs["Codewars/Sum of Digits Digital Root"].hold)
        self.assertEqual(cs["Codewars/multiples-of-3-or-5"].hold, "")

    def test_unknown_extension_checks_the_kata_only(self):
        write(self.root, "Codewars/multiples-of-3-or-5.xyz")
        cs, _ = self.verify()
        self.assertEqual(cs["Codewars/multiples-of-3-or-5"].hold, "")

    def test_folder_with_several_files_and_a_header_file(self):
        write(self.root, "Codewars/multiples-of-3-or-5/main.cpp")
        write(self.root, "Codewars/multiples-of-3-or-5/util.h")
        cs, _ = self.verify([{**COMPLETED[0], "completedLanguages": ["cpp"]}])
        self.assertEqual(cs["Codewars/multiples-of-3-or-5"].hold, "")
        self.assertEqual(sorted(cs["Codewars/multiples-of-3-or-5"].files), ["main.cpp", "util.h"])

    def test_other_platforms_are_never_touched(self):
        write(self.root, "LeetCode/Two Sum.py")
        cs, notes = self.verify()
        self.assertEqual((cs["LeetCode/Two Sum"].hold, cs["LeetCode/Two Sum"].title), ("", "Two Sum"))
        self.assertEqual(notes, [])

    def test_platform_folder_case_does_not_matter(self):
        write(self.root, "codewars/multiples-of-3-or-5.py")
        cs, _ = self.verify()
        self.assertEqual(cs["codewars/multiples-of-3-or-5"].title, "Multiples of 3 or 5")


class HoldTests(unittest.TestCase):
    def cand(self, hold):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            write(Path(d), "Codewars/Some Kata.py")
            c = inbox_source.read_inbox(Path(d))[0][0]
        c.hold = hold
        return c

    def test_held_solution_is_needs_review_not_eligible(self):
        c = self.cand("not in your completed Codewars katas")
        classify(c, {}, {})
        self.assertEqual((c.status, c.note), (NEEDS_REVIEW, "not in your completed Codewars katas"))

    def test_without_a_hold_it_is_eligible_as_before(self):
        c = self.cand("")
        classify(c, {}, {})
        self.assertEqual(c.status, ELIGIBLE)

    def test_already_on_github_stays_present_even_if_held(self):
        c = self.cand("could not reach Codewars")
        classify(c, {"Codewars/Some Kata/some_kata.py": "1"}, {})
        self.assertEqual(c.status, PRESENT)


class ClientTests(unittest.TestCase):
    def page(self, items, pages, n=0):
        body = json.dumps({"totalPages": pages, "totalItems": len(items), "data": items}).encode()
        resp = mock.MagicMock()
        resp.read.return_value = body
        resp.__enter__.return_value = resp
        return resp

    def test_reads_every_page_with_a_pause_and_a_clear_user_agent(self):
        pages = [self.page(COMPLETED[:1], 2), self.page(COMPLETED[1:], 2)]
        with mock.patch("urllib.request.urlopen", side_effect=pages) as op, \
                mock.patch("time.sleep") as sleep:
            got = codewars_source.CodewarsClient("some user").completed()
        self.assertEqual([k["slug"] for k in got], [c["slug"] for c in COMPLETED])
        urls = [call.args[0].full_url for call in op.call_args_list]
        self.assertEqual(urls, [
            "https://www.codewars.com/api/v1/users/some%20user/code-challenges/completed?page=0",
            "https://www.codewars.com/api/v1/users/some%20user/code-challenges/completed?page=1"])
        self.assertIn("SolutionSync", op.call_args_list[0].args[0].get_header("User-agent"))
        self.assertTrue(sleep.called)

    def test_unknown_user(self):
        err = urllib.error.HTTPError("u", 404, "Not Found", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=err):
            with self.assertRaises(codewars_source.UserNotFound):
                codewars_source.CodewarsClient("nobody").completed()

    def test_server_trouble_is_transient(self):
        for err in (urllib.error.HTTPError("u", 503, "x", {}, None), urllib.error.URLError("down"), TimeoutError()):
            with mock.patch("urllib.request.urlopen", side_effect=err):
                with self.assertRaises(codewars_source.TransientError):
                    codewars_source.CodewarsClient("me").completed()

    def test_odd_response_is_transient_not_a_crash(self):
        resp = mock.MagicMock()
        resp.read.return_value = b"<html>maintenance</html>"
        resp.__enter__.return_value = resp
        with mock.patch("urllib.request.urlopen", return_value=resp):
            with self.assertRaises(codewars_source.TransientError):
                codewars_source.CodewarsClient("me").completed()


class VerifyInboxTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        write(self.root, "Codewars/multiples-of-3-or-5.py")
        write(self.root, "LeetCode/Two Sum.py")
        self.cands = cands(self.root)

    def run_verify(self, username="me", **client):
        fake = mock.Mock(**client)
        with mock.patch.object(codewars_source, "make_client", return_value=fake) as mk:
            notes = codewars_source.verify_inbox(username, self.cands)
        return notes, mk, {c.item_id: c for c in self.cands}

    def test_no_username_means_no_lookup_and_a_hint(self):
        notes, mk, got = self.run_verify(username="", )
        mk.assert_not_called()
        self.assertEqual(got["Codewars/multiples-of-3-or-5"].hold, "")
        self.assertIn("codewars.username", " ".join(notes))

    def test_no_codewars_folder_means_no_lookup_at_all(self):
        self.cands = [c for c in self.cands if c.top_dir != "Codewars"]
        notes, mk, _ = self.run_verify()
        mk.assert_not_called()
        self.assertEqual(notes, [])

    def test_one_lookup_per_run(self):
        write(self.root, "Codewars/Another.py")
        self.cands = cands(self.root)
        notes, mk, got = self.run_verify(**{"completed.return_value": COMPLETED})
        self.assertEqual(mk.call_count, 1)
        self.assertEqual(got["Codewars/multiples-of-3-or-5"].title, "Multiples of 3 or 5")
        self.assertIn("not in your completed", got["Codewars/Another"].hold)

    def test_unknown_user_holds_everything_and_says_why(self):
        notes, _, got = self.run_verify(**{"completed.side_effect": codewars_source.UserNotFound("x")})
        self.assertIn("no Codewars user named 'me'", got["Codewars/multiples-of-3-or-5"].hold)
        self.assertEqual(got["LeetCode/Two Sum"].hold, "")
        self.assertTrue(any("me" in n for n in notes))

    def test_unreachable_codewars_holds_until_next_run(self):
        notes, _, got = self.run_verify(**{"completed.side_effect": codewars_source.TransientError("net")})
        self.assertIn("could not reach Codewars", got["Codewars/multiples-of-3-or-5"].hold)
        self.assertTrue(notes)


class ConfigTests(unittest.TestCase):
    def test_username_is_optional(self):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            root = Path(d) / "proj"
            root.mkdir()
            repos = {p: {"path": f"{d}/{p}", "remote_url": f"https://github.com/u/{p}.git"}
                     for p in ("hackerrank", "exercism")}
            (root / "config.json").write_text(json.dumps({"repos": repos}))
            self.assertEqual(load_config(root=root).codewars_username, "")
            (root / "config.json").write_text(json.dumps({"repos": repos, "codewars": {"username": "  kata_fan "}}))
            self.assertEqual(load_config(root=root).codewars_username, "kata_fan")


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
                          hackerrank_inbox=proj / "inbox" / "hackerrank", inbox_folder=self.inbox,
                          codewars_username="me")

    def run_sync(self, **client):
        quiet = lambda _self, cfg, s: setattr(s, "access", "ok (test)")
        with mock.patch.object(type(platforms.get("hackerrank")), "discover", quiet), \
                mock.patch.object(type(platforms.get("exercism")), "discover", quiet), \
                mock.patch.object(codewars_source, "make_client", return_value=mock.Mock(**client)), \
                mock.patch.object(runner, "manila_now", return_value=datetime(2026, 10, 21, 6, 0, tzinfo=MANILA)):
            return runner.run(self.cfg, dry_run=False)

    def files(self):
        return set(sh(self.bare["inbox"], "ls-tree", "-r", "--name-only", "main").splitlines())

    def test_only_completed_katas_are_uploaded_under_their_real_names(self):
        write(self.inbox, "Codewars/multiples-of-3-or-5.py", "def solution(n):\n    return 0\n")
        write(self.inbox, "Codewars/Never Solved.py", "def f():\n    return 1\n")
        write(self.inbox, "LeetCode/Two Sum.py", "def two_sum():\n    return []\n")
        code, s = self.run_sync(**{"completed.return_value": COMPLETED})
        self.assertEqual(s["counts"]["uploaded_verified"], 2, s)
        got = self.files()
        self.assertIn("Codewars/Multiples of 3 or 5/multiples_of_3_or_5.py", got)
        self.assertIn("LeetCode/Two Sum/two_sum.py", got)
        self.assertFalse([p for p in got if "Never Solved" in p])
        self.assertEqual(s["counts"]["needs_review"], 1)
        self.assertIn("https://www.codewars.com/kata/multiples-of-3-or-5",
                      sh(self.bare["inbox"], "log", "--format=%B", "main"))

    def test_codewars_outage_uploads_nothing_from_codewars_but_other_folders_continue(self):
        write(self.inbox, "Codewars/multiples-of-3-or-5.py")
        write(self.inbox, "LeetCode/Two Sum.py", "def two_sum():\n    return []\n")
        code, s = self.run_sync(**{"completed.side_effect": codewars_source.TransientError("net")})
        self.assertEqual(s["counts"]["uploaded_verified"], 1, s)
        self.assertFalse([p for p in self.files() if p.startswith("Codewars/")])


if __name__ == "__main__":
    unittest.main()
