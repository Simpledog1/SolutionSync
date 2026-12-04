"""Codeforces adapter and the N-platform rotation. No network: every API call is mocked."""
import hashlib
import io
import json
import tempfile
import unittest
import urllib.error
import urllib.parse
from datetime import datetime
from pathlib import Path
from unittest import mock

from solsync import codeforces_source as cf
from solsync import platforms, runner
from solsync.config import MANILA, Config, ConfigError, RepoConfig, load_config
from solsync.ledger import Ledger
from solsync.matching import classify
from solsync.models import ELIGIBLE, MISSING_SOURCE, NEEDS_REVIEW, PRESENT, UPLOADED, Candidate
from tests.test_git import cand, make_repo, sh


def sub(sid, cid, index, name="Problem", lang="GNU G++20 13.2 (64 bit, winlibs)", verdict="OK",
        source="int main() { return 0; }\n", handle="me", when=1_700_000_000):
    s = {"id": sid, "contestId": cid, "creationTimeSeconds": when + sid,
         "problem": {"contestId": cid, "index": index, "name": name, "type": "PROGRAMMING"},
         "author": {"members": [{"handle": handle}], "participantType": "PRACTICE"},
         "programmingLanguage": lang, "verdict": verdict}
    if source is not None:
        s["source"] = source
    return s


class SigningTests(unittest.TestCase):
    def test_matches_the_worked_example_in_the_api_docs(self):
        # codeforces.com/apiHelp: key xxx, secret yyy, rand 123456, contest.hacks for contest 566:
        # apiSig = 123456 + sha512Hex("123456/contest.hacks?apiKey=xxx&contestId=566&time=<t>#yyy")
        q = cf.signed_query("contest.hacks", {"contestId": 566}, "xxx", "yyy", now=1796302342, rand="123456")
        params = dict(urllib.parse.parse_qsl(q))
        expected = "123456" + hashlib.sha512(
            b"123456/contest.hacks?apiKey=xxx&contestId=566&time=1796302342#yyy").hexdigest()
        self.assertEqual(params, {"apiKey": "xxx", "contestId": "566", "time": "1796302342", "apiSig": expected})
        self.assertNotIn("yyy", q)   # the secret is never sent

    def test_parameters_are_sorted_by_name_then_value(self):
        q = cf.signed_query("user.status", {"handle": "me", "from": 1, "count": 500, "includeSources": "true"},
                            "k", "s", now=10, rand="000000")
        names = [k for k, _ in urllib.parse.parse_qsl(q)]
        self.assertEqual(names, ["apiKey", "count", "from", "handle", "includeSources", "time", "apiSig"])
        plain = "000000/user.status?apiKey=k&count=500&from=1&handle=me&includeSources=true&time=10#s"
        self.assertTrue(q.endswith("000000" + hashlib.sha512(plain.encode()).hexdigest()))

    def test_random_prefix_is_six_characters(self):
        sig = dict(urllib.parse.parse_qsl(cf.signed_query("m", {}, "k", "s", now=1)))["apiSig"]
        self.assertEqual(len(sig), 6 + 128)


class LanguageTests(unittest.TestCase):
    def test_families(self):
        cases = {"GNU G++20 13.2 (64 bit, winlibs)": ("cpp", "cpp"), "C++17 (GCC 7-32)": ("cpp", "cpp"),
                 "Clang++20 Diagnostics": ("cpp", "cpp"), "GNU C11": ("c", "c"), "C# 10": ("csharp", "cs"),
                 "Python 3": ("python", "py"), "PyPy 3-64": ("python", "py"), "Java 21 64bit": ("java", "java"),
                 "JavaScript V8 4.8.0": ("javascript", "js"), "Node.js 15.8.0 (64bit)": ("javascript", "js"),
                 "Kotlin 1.9": ("kotlin", "kt"), "Rust 2021": ("rust", "rs"), "Go 1.22.2": ("go", "go")}
        for name, want in cases.items():
            self.assertEqual(cf.language_family(name), want, name)
        self.assertIsNone(cf.language_family("Befunge"))


class CandidateTests(unittest.TestCase):
    def test_accepted_only_newest_per_problem_and_language(self):
        subs = [sub(5, 1899, "E", "Queue Sort", source="new\n"),          # newest first, like the API
                sub(4, 1899, "E", "Queue Sort", source="old\n"),
                sub(3, 1899, "E", "Queue Sort", lang="Python 3", source="print(1)\n"),
                sub(2, 1900, "A", verdict="WRONG_ANSWER"),
                sub(1, 1901, "B", handle="someone-else")]
        out = cf.to_candidates(subs, "Me")
        self.assertEqual(sorted(c.item_id for c in out), ["1899E:cpp", "1899E:python"])
        cpp = next(c for c in out if c.language == "cpp")
        self.assertEqual(cpp.files, {"solution.cpp": b"new\n"})
        self.assertEqual(cpp.title, "1899E - Queue Sort")
        self.assertEqual(cpp.url, "https://codeforces.com/contest/1899/problem/E")
        self.assertEqual(cpp.key, "codeforces:1899E:cpp")

    def test_gym_link_missing_source_and_unknown_language(self):
        out = {c.item_id: c for c in cf.to_candidates(
            [sub(2, 104000, "A", source=None), sub(1, 1, "A", lang="Befunge")], "me")}
        self.assertEqual(out["104000A:cpp"].url, "https://codeforces.com/gym/104000/problem/A")
        self.assertIsNone(out["104000A:cpp"].files)
        self.assertIn("1A:befunge", out)

    def test_skips_problems_without_a_contest(self):
        s = sub(1, 1, "A")
        s["problem"].pop("contestId")
        s.pop("contestId")
        self.assertEqual(cf.to_candidates([s], "me"), [])


def http_error(code, body: bytes):
    return urllib.error.HTTPError("https://codeforces.com/api/x", code, "err", {}, io.BytesIO(body))


class ClientTests(unittest.TestCase):
    def client(self):
        return cf.CodeforcesClient("me", "key", "s3cret", delay=0)

    def call_with(self, effect):
        with mock.patch.object(cf.urllib.request, "urlopen", side_effect=effect):
            return self.client().call("user.status", handle="me")

    def test_api_errors_are_mapped(self):
        def failed(comment, code=400):
            return http_error(code, json.dumps({"status": "FAILED", "comment": comment}).encode())
        with self.assertRaises(cf.TransientError):
            self.call_with(failed("Call limit exceeded", 503))
        with self.assertRaises(cf.AuthError):
            self.call_with(failed("apiKey: Incorrect API key"))
        with self.assertRaises(cf.AuthError):
            self.call_with(failed("apiSig: Incorrect signature"))
        with self.assertRaises(cf.AuthError):
            self.call_with(failed("time: Incorrect time"))
        with self.assertRaisesRegex(RuntimeError, "not found"):
            self.call_with(failed("handle: User with handle me not found"))

    def test_website_block_is_reported_not_retried_as_auth(self):
        with self.assertRaisesRegex(RuntimeError, "blocked an automated request"):
            self.call_with(http_error(403, b"<html><body>checking your browser</body></html>"))
        with self.assertRaises(cf.TransientError):
            self.call_with(http_error(502, b"bad gateway"))
        with self.assertRaises(cf.TransientError):
            self.call_with(urllib.error.URLError("offline"))

    def test_request_goes_only_to_codeforces_and_never_carries_the_secret(self):
        seen = []

        def fake(req, timeout):
            seen.append(req.full_url)
            return io.BytesIO(json.dumps({"status": "OK", "result": []}).encode())
        with mock.patch.object(cf.urllib.request, "urlopen", side_effect=fake):
            self.client().call("user.status", handle="me")
        self.assertTrue(seen[0].startswith("https://codeforces.com/api/user.status?"))
        self.assertNotIn("s3cret", seen[0])
        self.assertNotIn("s3cret", repr(self.client()))

    def test_waits_between_calls(self):
        c = cf.CodeforcesClient("me", "k", "s")   # default delay
        ok = lambda *a, **k: io.BytesIO(b'{"status": "OK", "result": []}')
        with mock.patch.object(cf.urllib.request, "urlopen", side_effect=ok), \
                mock.patch.object(cf.time, "sleep") as sleep, \
                mock.patch.object(cf.time, "monotonic", side_effect=[100.0, 100.0, 100.5, 100.5]):
            c.call("a")
            c.call("b")
        sleep.assert_called_once()
        self.assertGreaterEqual(sleep.call_args[0][0], 2.0)   # the API allows 1 call per 2 s

    def test_pages_until_a_short_page(self):
        c = self.client()
        pages = [[sub(i, 1, "A")] * cf.PAGE_SIZE for i in (1, 2)] + [[sub(3, 1, "A")]]
        with mock.patch.object(c, "call", side_effect=pages) as call:
            self.assertEqual(len(c.submissions()), 2 * cf.PAGE_SIZE + 1)
        self.assertEqual([k.kwargs["from"] for k in call.call_args_list], [1, 501, 1001])
        self.assertTrue(all(k.kwargs["includeSources"] == "true" for k in call.call_args_list))

    def test_missing_key_or_handle(self):
        with mock.patch.object(cf, "read_generic_login", return_value=None):
            with self.assertRaisesRegex(cf.AuthError, "No Codeforces API key"):
                cf.make_client("me", "SolutionSync-Codeforces")
        with self.assertRaisesRegex(cf.AuthError, "handle"):
            cf.make_client("", "SolutionSync-Codeforces")
        with mock.patch.object(cf, "read_generic_login", return_value=(" key ", " sec ")):
            c = cf.make_client("me", "t")
        self.assertEqual((c._key, c._secret), ("key", "sec"))


class ClassifyTests(unittest.TestCase):
    def test_folder_by_language_and_unlisted_language_needs_review(self):
        c = cf.to_candidates([sub(1, 1899, "E", "Queue Sort")], "me")[0]
        classify(c, {}, {"cpp": "C++"})
        self.assertEqual((c.status, c.dest_paths), (ELIGIBLE, ["C++/1899E - Queue Sort/solution.cpp"]))
        c = cf.to_candidates([sub(1, 1899, "E", "Queue Sort")], "me")[0]
        classify(c, {}, {"python": "Python"})
        self.assertEqual(c.status, NEEDS_REVIEW)

    def test_existing_folder_counts_as_uploaded(self):
        c = cf.to_candidates([sub(1, 4, "A", "Watermelon", source="other\n")], "me")[0]
        classify(c, {"C++/4A Watermelon/main.cpp": "abc"}, {"cpp": "C++"})
        self.assertEqual(c.status, PRESENT)


class RotationTests(unittest.TestCase):
    def mk(self, p, n):
        return [Candidate(platform=p, item_id=f"{p}{i}", title="t", language="x", url="", method="",
                          evidence="", dest_paths=["f"]) for i in range(n)]

    def test_three_platforms_take_turns(self):
        names = ["hackerrank", "exercism", "codeforces"]
        sel, dfr = runner.select({p: self.mk(p, 2) for p in names}, 4, "exercism", names)
        self.assertEqual([c.platform for c in sel], ["exercism", "codeforces", "hackerrank", "exercism"])
        self.assertEqual(len(dfr), 2)

    def test_empty_platform_passes_its_turn(self):
        names = ["hackerrank", "exercism", "codeforces"]
        sel, _ = runner.select({"hackerrank": self.mk("hackerrank", 3), "codeforces": []}, 3, "codeforces", names)
        self.assertEqual([c.platform for c in sel], ["hackerrank"] * 3)

    def test_two_platforms_unchanged(self):
        sel, _ = runner.select({"hackerrank": self.mk("hackerrank", 3), "exercism": self.mk("exercism", 3)},
                               4, "exercism")
        self.assertEqual([c.platform for c in sel], ["exercism", "hackerrank", "exercism", "hackerrank"])

    def test_next_after(self):
        self.assertEqual(runner.next_after("hackerrank", ["hackerrank", "exercism"]), "exercism")
        self.assertEqual(runner.next_after("exercism", ["hackerrank", "exercism"]), "hackerrank")
        three = ["hackerrank", "exercism", "codeforces"]
        self.assertEqual(runner.next_after("exercism", three), "codeforces")
        self.assertEqual(runner.next_after("codeforces", three), "hackerrank")
        self.assertEqual(runner.rotation(three, "gone"), three)   # a removed platform restarts the order


class ConfigTests(unittest.TestCase):
    def write(self, extra: dict) -> Path:
        root = Path(self.tmp.name) / "proj"
        root.mkdir(exist_ok=True)
        base = {"repos": {p: {"path": f"{self.tmp.name}/{p}", "remote_url": f"https://github.com/u/{p}.git"}
                          for p in ("hackerrank", "exercism")}}
        base["repos"].update(extra.pop("repos", {}))
        (root / "config.json").write_text(json.dumps({**base, **extra}))
        return root

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)

    def test_codeforces_is_optional(self):
        cfg = load_config(root=self.write({}))
        self.assertEqual(list(cfg.repos), ["hackerrank", "exercism"])
        self.assertEqual(runner.active(cfg), ["hackerrank", "exercism"])

    def test_codeforces_needs_a_handle(self):
        cf_repo = {"codeforces": {"path": f"{self.tmp.name}/cf", "remote_url": "https://github.com/u/cf.git"}}
        with self.assertRaisesRegex(ConfigError, "codeforces.handle"):
            load_config(root=self.write({"repos": dict(cf_repo)}))
        cfg = load_config(root=self.write({"repos": dict(cf_repo), "codeforces": {"handle": " me "}}))
        self.assertEqual(runner.active(cfg), ["hackerrank", "exercism", "codeforces"])
        self.assertEqual((cfg.codeforces_handle, cfg.codeforces_credential_target), ("me", "SolutionSync-Codeforces"))

    def test_hackerrank_and_exercism_stay_required(self):
        root = self.write({})
        raw = json.loads((root / "config.json").read_text())
        del raw["repos"]["exercism"]
        (root / "config.json").write_text(json.dumps(raw))
        with self.assertRaisesRegex(ConfigError, "repos.exercism"):
            load_config(root=root)


class EndToEndTests(unittest.TestCase):
    """Three platforms against throwaway Git repos; Codeforces goes through its real adapter."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        self.bare, work = {}, {}
        for p, seed in (("hackerrank", {"Python/Old/1.py": "print('old')\n"}),
                        ("exercism", {"Python/Bob/bob.py": "x = 1\n"}),
                        ("codeforces", {"Python/Other/solution.py": "w = 1\n"})):
            self.bare[p], work[p] = make_repo(base, p, seed)
        proj = base / "proj"
        proj.mkdir()
        dirs = {"hackerrank": {}, "exercism": {"python": "Python"}, "codeforces": {"cpp": "C++", "python": "Python"}}
        self.cfg = Config(root=proj, daily_limit=3, uploads_enabled=True,
                          repos={p: RepoConfig(p, work[p], str(self.bare[p]), "main", dirs[p]) for p in work},
                          exercism_api_base="https://unused", exercism_credential_target="unused",
                          hackerrank_inbox=proj / "inbox", codeforces_handle="me")
        self.subs = [sub(4, 1899, "E", "Queue Sort"),
                     sub(3, 4, "A", "Watermelon", lang="Python 3", source="w = 1\n"),  # same code already on GitHub
                     sub(2, 1900, "A", "No Source", lang="Python 3", source=None),
                     sub(1, 1901, "B", verdict="WRONG_ANSWER")]

    def run_sync(self):
        def other_platform(name, items):
            def discover(_self, cfg, s):
                s.access, s.candidates = "ok (test)", items
            return mock.patch.object(type(platforms.get(name)), "discover", discover)
        client = mock.Mock()
        client.submissions.return_value = self.subs
        with other_platform("hackerrank", [cand("hackerrank", 1), cand("hackerrank", 2)]), \
                other_platform("exercism", [cand("exercism", 3)]), \
                mock.patch.object(cf, "make_client", return_value=client), \
                mock.patch.object(runner, "manila_now", return_value=datetime(2026, 10, 21, 6, 0, tzinfo=MANILA)):
            return runner.run(self.cfg, dry_run=False)

    def files(self, p):
        return set(sh(self.bare[p], "ls-tree", "-r", "--name-only", "main").splitlines())

    def test_three_platforms_share_the_quota_and_take_turns(self):
        code, s = self.run_sync()
        self.assertEqual(s["counts"]["uploaded_verified"], 3, s)
        self.assertIn("Python/Ex 1/1.py", self.files("hackerrank"))
        self.assertIn("Python/Ex 3/ex3.py", self.files("exercism"))
        self.assertIn("C++/1899E - Queue Sort/solution.cpp", self.files("codeforces"))
        self.assertNotIn("Python/Ex 2/1.py", self.files("hackerrank"))     # deferred: limit 3
        items = {i["item"]: i for i in s["platforms"]["codeforces"]["items"]}
        self.assertEqual(items["codeforces:1900A:python"]["status"], MISSING_SOURCE)
        self.assertIn("no source code", items["codeforces:1900A:python"]["note"])
        self.assertNotIn("codeforces:4A:python", items)                     # already present: not listed
        self.assertNotIn("codeforces:1901B:cpp", items)                     # wrong answer: never a candidate
        self.assertEqual(s["platforms"]["codeforces"]["access"], "ok (API key accepted)")
        self.assertEqual(code, runner.EXIT_PARTIAL)                         # the missing source is reported
        led = Ledger(self.cfg.state_dir / "solsync.db")
        self.addCleanup(led.close)
        self.assertEqual(led.get_meta("next_platform"), "hackerrank")      # after codeforces, back to the start
        self.assertEqual(led.item("codeforces:1899E:cpp")["status"], UPLOADED)
        msg = sh(self.bare["codeforces"], "log", "-1", "--format=%B", "main")
        self.assertIn("feat: add 1899e - queue sort solution", msg)
        self.assertIn("https://codeforces.com/contest/1899/problem/E", msg)

    def test_auth_problem_blocks_only_codeforces(self):
        with mock.patch.object(cf, "read_generic_login", return_value=None):
            def run():
                with mock.patch.object(type(platforms.get("hackerrank")), "discover",
                                       lambda _s, cfg, s: setattr(s, "access", "ok (test)")), \
                        mock.patch.object(type(platforms.get("exercism")), "discover",
                                          lambda _s, cfg, s: setattr(s, "access", "ok (test)")):
                    return runner.run(self.cfg, dry_run=True)
            code, s = run()
        self.assertIn("auth problem: No Codeforces API key", s["platforms"]["codeforces"]["access"])
        self.assertEqual(s["platforms"]["hackerrank"]["access"], "ok (test)")
        self.assertEqual(code, runner.EXIT_PARTIAL)


if __name__ == "__main__":
    unittest.main()
