"""Dashboard backend: settings, statuses, quota display, job control and HTTP safety."""
import json
import os
import re
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from solsync import dashboard
from solsync.config import THEMES, ConfigError, load_config, manila_day, save_daily_limit, save_theme
from solsync.ledger import Ledger
from solsync.models import Candidate

BASE_CONFIG = {
    "uploads_enabled": False,
    "repos": {
        "hackerrank": {"path": "../hr", "remote_url": "https://github.com/me/HR.git"},
        "exercism": {"path": "../ex", "remote_url": "https://github.com/me/EX.git",
                     "language_dirs": {"python": "Python"}},
    },
}


class ProjectTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.tmp.name) / "proj"
        self.root.mkdir()
        self.config = self.root / "config.json"
        self.config.write_text(json.dumps(BASE_CONFIG))

    def tearDown(self):
        self.tmp.cleanup()

    def cfg(self):
        return load_config(root=self.root)


class SettingsTests(ProjectTestCase):
    def test_1_fresh_install_defaults_to_4(self):
        self.assertEqual(self.cfg().daily_limit, 4)

    def test_2_saved_limit_survives_restart_and_is_what_the_engine_reads(self):
        save_daily_limit(6, self.config)
        self.assertEqual(self.cfg().daily_limit, 6)       # a new process reads the file again
        self.assertEqual(json.loads(self.config.read_text())["daily_limit"], 6)
        save_daily_limit(1, self.config)
        self.assertEqual(self.cfg().daily_limit, 1)
        save_daily_limit(0, self.config)
        self.assertEqual(self.cfg().daily_limit, 0)

    def test_4_invalid_values_rejected_and_file_unchanged(self):
        save_daily_limit(4, self.config)
        before = self.config.read_text()
        for bad in (-1, 1.5, "3", True, None, 21, 10**9):
            with self.subTest(bad=bad), self.assertRaises(ConfigError):
                save_daily_limit(bad, self.config)
        self.assertEqual(self.config.read_text(), before)

    def test_config_saved_with_bom_still_loads_and_saves(self):
        # Notepad and Windows PowerShell may write UTF-8 with a byte order mark
        self.config.write_bytes(b"\xef\xbb\xbf" + json.dumps(BASE_CONFIG).encode())
        self.assertEqual(self.cfg().daily_limit, 4)
        save_daily_limit(5, self.config)
        self.assertEqual(self.cfg().daily_limit, 5)

    def test_data_root_order(self):
        from solsync import config
        with tempfile.TemporaryDirectory() as d, mock.patch.dict("os.environ", {"APPDATA": d}):
            with mock.patch.dict("os.environ", {"SOLSYNC_HOME": str(self.root)}):
                self.assertEqual(config.data_root(), self.root)          # 1. explicit override
            os.environ.pop("SOLSYNC_HOME", None)
            self.assertEqual(config.data_root(), config.PROJECT_ROOT)    # 3. source default
            config.location_file().parent.mkdir(parents=True)
            config.location_file().write_text(str(self.root))
            self.assertEqual(config.data_root(), self.root)              # 2. remembered folder
            config.location_file().unlink()
            with mock.patch.object(config, "FROZEN", True):
                self.assertEqual(config.data_root(), Path(d) / "SolutionSync")  # packaged default

    def test_max_is_configurable(self):
        self.config.write_text(json.dumps({**BASE_CONFIG, "max_daily_limit": 50}))
        self.assertEqual(save_daily_limit(30, self.config), 30)
        self.assertEqual(self.cfg().daily_limit, 30)

    def test_failed_save_keeps_previous_value(self):
        save_daily_limit(5, self.config)
        with mock.patch("solsync.config.os.replace", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                save_daily_limit(7, self.config)
        self.assertEqual(self.cfg().daily_limit, 5)


class ThemeTests(ProjectTestCase):
    def test_exactly_four_themes_harbor_is_the_default(self):
        self.assertEqual(THEMES, ("harbor", "midnight", "paper", "forest"))
        self.assertEqual(self.cfg().theme, "harbor")                  # nothing saved yet
        page = dashboard.PAGE.read_text(encoding="utf-8")
        self.assertEqual(sorted(re.findall(r'name="theme" value="(\w+)"', page)), sorted(THEMES))
        for t in THEMES:                                               # every choice has its colors
            self.assertIn(f'[data-theme="{t}"]', page)

    def test_saved_theme_survives_restart_and_keeps_other_settings(self):
        save_daily_limit(6, self.config)
        for t in THEMES:
            save_theme(t, self.config)
            self.assertEqual(self.cfg().theme, t)                      # a new process reads it again
        raw = json.loads(self.config.read_text())
        self.assertEqual((raw["daily_limit"], raw["repos"]), (6, BASE_CONFIG["repos"]))

    def test_invalid_saved_theme_falls_back_and_bad_saves_change_nothing(self):
        for bad in ("neon", "", 5, None, ["paper"], "Harbor"):
            self.config.write_text(json.dumps({**BASE_CONFIG, "theme": bad}))
            self.assertEqual(self.cfg().theme, "harbor", bad)
        before = self.config.read_text()
        for bad in ("neon", "", None, 3):
            with self.subTest(bad=bad), self.assertRaises(ConfigError):
                save_theme(bad, self.config)
        self.assertEqual(self.config.read_text(), before)

    def test_limit_and_theme_saved_at_the_same_time_do_not_clash(self):
        errors = []

        def work(i):
            try:
                save_daily_limit(i % 5, self.config) if i % 2 else save_theme(THEMES[i % 4], self.config)
            except Exception as exc:
                errors.append(exc)
        threads = [threading.Thread(target=work, args=(i,)) for i in range(40)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(errors, [])
        cfg = self.cfg()
        self.assertIn(cfg.theme, THEMES)
        self.assertIn(cfg.daily_limit, range(5))


class StatusTests(unittest.TestCase):
    def test_11_unreachable_github_is_never_reported_missing(self):
        failed_check = {"repo_ok": False, "problems": ["cannot reach GitHub"]}
        for engine_status in ("eligible", "deferred_quota", "already_present", "needs_source"):
            self.assertEqual(dashboard.github_status(engine_status, False, failed_check), dashboard.UNVERIFIED)
            self.assertEqual(dashboard.github_status(engine_status, False, None), dashboard.UNVERIFIED)

    def test_status_mapping_with_successful_check(self):
        ok = {"repo_ok": True}
        self.assertEqual(dashboard.github_status("already_present", False, ok), dashboard.PUBLISHED)
        self.assertEqual(dashboard.github_status("uploaded_verified", False, ok), dashboard.PUBLISHED)
        self.assertEqual(dashboard.github_status("eligible", False, ok), dashboard.READY)
        self.assertEqual(dashboard.github_status("upload_failed", False, ok), dashboard.FAILED)
        self.assertEqual(dashboard.github_status("eligible", True, ok), dashboard.PENDING)

    def test_not_on_github_splits_into_ready_and_needs_you(self):
        ok = {"repo_ok": True}
        for s in ("eligible", "deferred_quota", "needs_source"):          # uploads by itself
            self.assertEqual(dashboard.github_status(s, False, ok), dashboard.READY, s)
        for s in ("needs_review", "conflict", "ambiguous_match"):         # never without you
            self.assertEqual(dashboard.github_status(s, False, ok), dashboard.NEEDS_YOU, s)
        self.assertEqual(dashboard.github_status("needs_review", False, None), dashboard.UNVERIFIED)

    def test_next_reset_is_manila_midnight(self):
        from datetime import datetime, timezone
        now = datetime(2026, 10, 25, 15, 59, tzinfo=timezone.utc)   # 23:59 Manila
        self.assertEqual(dashboard.next_reset(now), "2026-10-26T00:00:00+08:00")


class LargeListTests(ProjectTestCase):
    """Worst-case data: many solutions, long titles, folders with spaces (design proposal 3.6)."""

    def test_local_copy_and_links_at_1500_solutions(self):
        hr = self.root.parent / "hr"
        (hr / ".git").mkdir(parents=True)
        (hr / ".git" / "Python").mkdir()                       # never counted: inside .git
        long_title = "A Very Long Challenge Name " * 8
        # titles can be any length; folder names are capped at 100 characters (matching.safe_name)
        on_disk = {0: f"Python/{long_title[:100].strip()}/1.py", 1: "Problem Solving (Python)/Plus Minus/1.py"}
        for rel in on_disk.values():
            (hr / rel).parent.mkdir(parents=True, exist_ok=True)
            (hr / rel).write_text("x = 1")
        led = Ledger(self.root / "state" / "solsync.db")
        self.addCleanup(led.close)
        for i in range(1500):
            dest = on_disk.get(i, f"Python/Challenge {i}/1.py")
            led.save_item(Candidate(platform="hackerrank", item_id=f"c{i}", title=long_title if i == 0 else f"C {i}",
                                    language="python3", url="", method="t", evidence="t",
                                    status="already_present", dest_paths=[dest]))
        led.save_item(Candidate(platform="hackerrank", item_id="folder", title="Folder", language="python3", url="",
                                method="t", evidence="t", status="already_present", dest_paths=["problem solving (python)"]))
        led.set_meta("check:hackerrank", json.dumps({"repo_ok": True}))
        start = time.perf_counter()
        rows = {r["key"]: r for r in dashboard.solutions(self.cfg(), led)}
        self.assertLess(time.perf_counter() - start, 1.5)        # was one stat per solution
        self.assertEqual(len(rows), 1501)
        self.assertEqual(rows["hackerrank:c0"]["local_status"], "Present")
        self.assertEqual(rows["hackerrank:c1"]["local_status"], "Present")
        self.assertEqual(rows["hackerrank:c2"]["local_status"], "Not in local copy")
        self.assertIn("/blob/main/Python/A%20Very%20Long", rows["hackerrank:c0"]["github_url"])
        if os.name == "nt":                                       # Windows ignores case, as Explorer does
            self.assertIn("/tree/main/", rows["hackerrank:folder"]["github_url"])
        self.assertTrue(rows["hackerrank:c1"]["local_paths"][0].endswith(os.path.join("Plus Minus", "1.py")))

    def test_missing_repository_folder_is_not_an_error(self):
        led = Ledger(self.root / "state" / "solsync.db")
        self.addCleanup(led.close)
        led.save_item(Candidate(platform="hackerrank", item_id="c", title="C", language="python3", url="",
                                method="t", evidence="t", status="eligible", dest_paths=["Python/C/1.py"]))
        self.assertEqual(dashboard.solutions(self.cfg(), led)[0]["local_status"], "Not in local copy")


class SetupChecklistTests(ProjectTestCase):
    """The first-run checklist reads every step from real state."""

    def steps(self, cfg, led, task=None, credential=False):
        with mock.patch("solsync.credentials.credential_exists", return_value=credential):
            return {s["id"]: s["done"] for s in dashboard.setup_steps(cfg, led, task or {"configured": False})}

    def test_fresh_template_has_nothing_done(self):
        cfg = json.loads(json.dumps(BASE_CONFIG))
        cfg["repos"]["hackerrank"]["remote_url"] = "https://github.com/YOUR-USERNAME/HackerRank-Problems.git"
        self.config.write_text(json.dumps(cfg))
        led = Ledger(self.root / "state" / "solsync.db")
        self.addCleanup(led.close)
        self.assertEqual(set(self.steps(self.cfg(), led).values()), {False})

    def test_each_step_follows_the_real_state(self):
        for name in ("hr", "ex"):
            (self.root.parent / name / ".git").mkdir(parents=True)
        inbox = self.root / "inbox" / "hackerrank"
        inbox.mkdir(parents=True)
        (inbox / "export.json").write_text("{}")
        cfg = json.loads(json.dumps(BASE_CONFIG))
        cfg["uploads_enabled"] = True
        self.config.write_text(json.dumps(cfg))
        led = Ledger(self.root / "state" / "solsync.db")
        self.addCleanup(led.close)
        led.set_meta("check:hackerrank", json.dumps({"repo_ok": True}))
        led.set_meta("check:exercism", json.dumps({"repo_ok": False}))
        done = self.steps(self.cfg(), led, {"configured": True}, credential=True)
        self.assertEqual(done, {"config": True, "clone": True, "token": True, "export": True,
                                "scan": False, "uploads": True, "schedule": True})
        led.set_meta("check:exercism", json.dumps({"repo_ok": True}))
        self.assertTrue(self.steps(self.cfg(), led, credential=True)["scan"])

    def test_codeforces_step_only_when_configured(self):
        led = Ledger(self.root / "state" / "solsync.db")
        self.addCleanup(led.close)
        self.assertNotIn("codeforces", self.steps(self.cfg(), led))
        cfg = json.loads(json.dumps(BASE_CONFIG))
        cfg["repos"]["codeforces"] = {"path": str(self.root.parent / "cf"),
                                      "remote_url": "https://github.com/me/cf.git"}
        cfg["codeforces"] = {"handle": "me"}
        self.config.write_text(json.dumps(cfg))
        with mock.patch("solsync.credentials._read", return_value=("the-key", "s3cret".encode("utf-16-le"))):
            steps = dashboard.setup_steps(self.cfg(), led, {})
        step = next(s for s in steps if s["id"] == "codeforces")
        self.assertTrue(step["done"])
        self.assertIn("/generic:SolutionSync-Codeforces", step["how"])
        self.assertNotIn("s3cret", json.dumps(steps))
        self.assertNotIn("the-key", json.dumps(steps))

    def test_inbox_step_only_when_configured(self):
        led = Ledger(self.root / "state" / "solsync.db")
        self.addCleanup(led.close)
        self.assertNotIn("inbox", self.steps(self.cfg(), led))
        cfg = json.loads(json.dumps(BASE_CONFIG))
        cfg["repos"]["inbox"] = {"path": str(self.root.parent / "more"),
                                 "remote_url": "https://github.com/me/more.git"}
        self.config.write_text(json.dumps(cfg))
        self.assertFalse(self.steps(self.cfg(), led)["inbox"])
        (self.root / "inbox" / "solutions").mkdir(parents=True)
        self.assertTrue(self.steps(self.cfg(), led)["inbox"])

    def test_checklist_never_carries_the_token(self):
        led = Ledger(self.root / "state" / "solsync.db")
        self.addCleanup(led.close)
        with mock.patch("solsync.credentials._read", return_value=("exercism", "s3cret-token".encode("utf-16-le"))):
            steps = dashboard.setup_steps(self.cfg(), led, {})
        self.assertTrue(next(s for s in steps if s["id"] == "token")["done"])
        self.assertNotIn("s3cret", json.dumps(steps))


class TaskInfoCacheTests(unittest.TestCase):
    """Task Scheduler is slow to ask, so requests after the first never wait for it."""

    def setUp(self):
        dashboard._task_cache.update(at=0.0, info=None, refreshing=False)
        self.addCleanup(dashboard._task_cache.update, at=0.0, info=None, refreshing=False)

    def test_first_call_reads_then_later_calls_use_the_cache(self):
        with mock.patch.object(dashboard, "_read_task_info", return_value={"configured": True}) as read:
            self.assertEqual(dashboard.task_info(), {"configured": True})
            self.assertEqual(dashboard.task_info(), {"configured": True})
        self.assertEqual(read.call_count, 1)

    def test_stale_answer_is_returned_at_once_and_refreshed_in_the_background(self):
        dashboard._task_cache.update(at=0.0, info={"configured": True, "state": "Ready"})
        gate, done = threading.Event(), threading.Event()

        def slow_read():
            gate.wait(5)
            done.set()
            return {"configured": True, "state": "Disabled"}
        with mock.patch.object(dashboard, "_read_task_info", side_effect=slow_read) as read:
            self.assertEqual(dashboard.task_info()["state"], "Ready")    # did not wait
            self.assertEqual(dashboard.task_info()["state"], "Ready")    # one refresh at a time
            gate.set()
            self.assertTrue(done.wait(5))
            for _ in range(50):
                if not dashboard._task_cache["refreshing"]:
                    break
                threading.Event().wait(0.02)
            self.assertEqual(dashboard.task_info()["state"], "Disabled")
        self.assertEqual(read.call_count, 1)

    def test_pause_and_resume_show_the_new_state_immediately(self):
        dashboard._task_cache.update(at=10**10, info={"configured": True, "state": "Ready"})
        ok = mock.Mock(returncode=0, stderr="")
        with mock.patch.object(dashboard.subprocess, "run", return_value=ok),              mock.patch.object(dashboard, "_read_task_info", return_value={"configured": True, "state": "Disabled"}):
            self.assertTrue(dashboard.set_automation(True)[0])
            self.assertEqual(dashboard.task_info()["state"], "Disabled")


class QuotaTests(ProjectTestCase):
    def test_9_concurrent_reservations_cannot_exceed_limit(self):
        db = self.root / "state" / "solsync.db"
        Ledger(db).close()
        results = []

        def worker(i):
            led = Ledger(db)
            results.append(led.reserve("2026-10-25", 4, "x", f"k{i}", [(f"p{i}", "h")]))
            led.close()

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(12)]
        for t in threads: t.start()
        for t in threads: t.join()
        self.assertEqual(sum(r is not None for r in results), 4)
        led = Ledger(db)
        self.assertEqual(led.used_on("2026-10-25"), 4)
        led.close()

    def test_5_lowering_limit_keeps_uploads_and_blocks_more(self):
        led = Ledger(self.root / "state" / "solsync.db")
        day = manila_day()
        for i in range(3):
            b = led.reserve(day, 4, "hackerrank", f"k{i}", [(f"p{i}", "h")])
            led.set_batch(b, "verified", commit_sha="abc")
        self.assertIsNone(led.reserve(day, 1, "exercism", "k9", [("p9", "h")]))  # limit lowered to 1
        self.assertEqual(led.verified_on(day), 3)   # nothing undone
        led.close()


class JobTests(unittest.TestCase):
    def test_12_repeated_clicks_start_only_one_job(self):
        gate = threading.Event()
        calls = []

        def slow_run(*a, **k):
            calls.append(a)
            gate.wait(5)
            return mock.Mock(stdout="done", stderr="", returncode=0)

        jobs = dashboard.JobRunner(Path("."), python="python")
        with mock.patch.object(dashboard.subprocess, "run", side_effect=slow_run):
            self.assertTrue(jobs.start("sync")[0])
            self.assertFalse(jobs.start("sync")[0])
            self.assertFalse(jobs.start("scan")[0])
            gate.set()
            for _ in range(50):
                if jobs.job["state"] == "finished":
                    break
                threading.Event().wait(0.05)
        self.assertEqual(len(calls), 1)
        self.assertEqual(jobs.job["exit_code"], 0)

    def test_sync_job_runs_the_engine_command(self):
        self.assertEqual(dashboard.JobRunner.COMMANDS["sync"], ["run"])
        self.assertEqual(dashboard.JobRunner.COMMANDS["scan"], ["run", "--dry-run"])


class HttpTests(ProjectTestCase):
    def setUp(self):
        super().setUp()
        led = Ledger(self.root / "state" / "solsync.db")
        for i, status in enumerate(["already_present", "eligible", "upload_failed", "conflict"]):
            led.save_item(Candidate(platform="hackerrank", item_id=f"c{i}:python", title=f"Challenge {i}",
                                    language="python3", url="", method="t", evidence="t",
                                    status=status, dest_paths=[f"Python/Challenge {i}/1.py"]))
        led.set_meta("check:hackerrank", json.dumps({"repo_ok": True, "time": "2026-10-25T10:00:00+08:00"}))
        b = led.reserve(manila_day(), 4, "hackerrank", "hackerrank:c0:python", [("Python/Challenge 0/1.py", "h")])
        led.set_batch(b, "verified", commit_sha="abc")
        led.close()
        self.jobs = dashboard.JobRunner(self.root)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), None)
        self.port = self.server.server_address[1]
        self.server.RequestHandlerClass = dashboard.make_handler(self.root, self.jobs, self.port)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.task = mock.patch.object(dashboard, "task_info", return_value={"configured": True, "state": "Ready"})
        self.task.start()

    def tearDown(self):
        self.task.stop()
        self.server.shutdown()
        self.server.server_close()
        super().tearDown()

    def call(self, path, body=None, headers=None):
        h = {"X-SolSync": "1", **({"Content-Type": "application/json"} if body is not None else {})}
        h.update(headers or {})
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}", headers=h,
                                     data=None if body is None else json.dumps(body).encode())
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_13_overview_shows_real_data(self):
        code, o = self.call("/api/overview")
        self.assertEqual(code, 200)
        self.assertEqual(o["total"], 4)
        self.assertEqual(o["counts"], {"Published": 1, "Ready to publish": 1, "Needs you": 1, "Pending": 0,
                                       "Failed": 1, "Unable to Verify": 0})
        self.assertEqual(o["statuses"], list(o["counts"]))
        self.assertEqual(o["quota"], {**o["quota"], "limit": 4, "uploaded_today": 1, "remaining": 3})
        self.assertEqual(len(o["today_uploads"]), 1)          # the one verified upload today
        self.assertEqual(o["history"][-1], {"day": manila_day(), "verified": 1})
        self.assertEqual(len(o["history"]), 14)
        self.assertEqual(o["platforms"], {"hackerrank": "HackerRank", "exercism": "Exercism"})
        self.assertEqual(o["examples"]["hackerrank"], "Problem Solving (Python)/Plus Minus/1.py")
        self.assertTrue(o["examples"]["exercism"].endswith("/Bob/bob.py"))
        self.assertNotIn("https://", "".join(o["repositories"].values()))
        code, rows = self.call("/api/solutions")
        published = next(r for r in rows if r["github_status"] == "Published")
        self.assertEqual(published["github_url"], "https://github.com/me/HR/blob/main/Python/Challenge%200/1.py")
        self.assertIsNone(next(r for r in rows if r["github_status"] == "Ready to publish")["github_url"])

    def test_6_settings_saved_through_ui_are_what_the_engine_reads(self):
        code, r = self.call("/api/settings", {"daily_limit": 6})
        self.assertEqual((code, r["ok"]), (200, True))
        self.assertEqual(load_config(root=self.root).daily_limit, 6)
        code, o = self.call("/api/overview")
        self.assertEqual(o["quota"]["limit"], 6)
        events = self.call("/api/events")[1]
        self.assertIn("changed from 4 to 6", events[0]["message"])

    def test_invalid_and_high_values_through_ui(self):
        for bad in (-1, 2.5, "x"):
            code, r = self.call("/api/settings", {"daily_limit": bad})
            self.assertEqual(code, 400, bad)
            self.assertFalse(r["ok"])
        code, r = self.call("/api/settings", {"daily_limit": 12})
        self.assertEqual(code, 409)
        self.assertTrue(r["needs_confirm"])
        self.assertEqual(load_config(root=self.root).daily_limit, 4)   # not saved yet
        code, r = self.call("/api/settings", {"daily_limit": 12, "confirm": True})
        self.assertEqual(code, 200)
        self.assertEqual(load_config(root=self.root).daily_limit, 12)

    def test_requests_without_header_or_from_other_hosts_are_refused(self):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/overview")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(ctx.exception.code, 403)
        code, _ = self.call("/api/overview", headers={"Host": f"evil.example:{self.port}"})
        self.assertEqual(code, 403)
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/api/settings", method="POST",
                                     data=b'{"daily_limit": 9}', headers={"X-SolSync": "1",
                                                                          "Content-Type": "text/plain"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req, timeout=10)
        self.assertEqual(ctx.exception.code, 403)
        self.assertEqual(load_config(root=self.root).daily_limit, 4)

    def page(self):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/")
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.read().decode()

    def test_theme_switch_through_ui_persists_and_touches_nothing_else(self):
        self.assertIn('<html lang="en" data-theme="harbor">', self.page())
        before = self.call("/api/overview")[1]
        events_before = len(self.call("/api/events")[1])
        for t in ("midnight", "paper", "forest", "harbor", "forest"):
            code, r = self.call("/api/settings", {"theme": t})
            self.assertEqual((code, r), (200, {"ok": True, "theme": t}))
        self.assertIn('<html lang="en" data-theme="forest">', self.page())   # applied before first paint
        after = self.call("/api/overview")[1]
        self.assertEqual(after["theme"], "forest")
        self.assertEqual(after["quota"], before["quota"])              # limit and today's count untouched
        self.assertEqual(after["history"], before["history"])
        self.assertEqual(len(self.call("/api/events")[1]), events_before)
        self.assertIsNone(self.jobs.job)                               # no scan or sync was started
        self.assertEqual(load_config(root=self.root).daily_limit, 4)

    def test_invalid_theme_through_ui_is_refused(self):
        for bad in ("neon", "", None, 7):
            code, r = self.call("/api/settings", {"theme": bad})
            self.assertEqual((code, r["ok"]), (400, False), bad)
        self.assertEqual(load_config(root=self.root).theme, "harbor")
        self.config.write_text("{ broken")                             # page still loads, in the default
        self.assertIn('data-theme="harbor"', self.page())

    def test_duplicate_job_request_is_refused(self):
        with mock.patch.object(self.jobs, "_run", side_effect=lambda job: None):
            self.assertEqual(self.call("/api/jobs", {"kind": "scan"})[0], 202)
            code, r = self.call("/api/jobs", {"kind": "sync"})
        self.assertEqual(code, 409)
        self.assertIn("already running", r["message"])


if __name__ == "__main__":
    unittest.main()
