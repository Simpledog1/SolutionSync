"""Multi-device mode against a real, throwaway PostgreSQL database.

These tests load shared/schema.sql into a fresh database per test and talk to it the way
the app does: HTTPS-style RPC calls as Supabase's restricted "anon" role. Two device
tokens stand in for the home PC and the laptop. Nothing here touches your real Supabase
project or your real GitHub repositories.

They run only when a test PostgreSQL is available (otherwise they are skipped):
    SOLSYNC_TEST_PG=postgres@127.0.0.1:5432       (user[:password]@host:port, a superuser)
    SOLSYNC_TEST_PG_BIN=<folder with psql.exe>     (or PGBIN, or psql on PATH)
plus the test-only driver:  py -m pip install pg8000
"""
import json
import os
import shutil
import subprocess
import tempfile
import threading
import urllib.error
import urllib.request
import unittest
import uuid
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from solsync import runner, shared
from solsync.config import MANILA, Config, RepoConfig, manila_day
from solsync.ledger import Ledger
from solsync.shared import Shared, SharedError, Unauthorized

try:
    import pg8000.native as pg
except ImportError:  # pragma: no cover
    pg = None

SPEC = os.environ.get("SOLSYNC_TEST_PG", "")
SCHEMA = Path(__file__).resolve().parent.parent / "shared" / "schema.sql"
KEY = "test-publishable-key"


def days_ago(n: int) -> str:
    """A recent Manila day. The shared history covers the last 30 days, so a fixed date in a
    test would drop out of it as time passes."""
    return (datetime.now(MANILA) - timedelta(days=n)).strftime("%Y-%m-%d")


def _pg_args(database="postgres"):
    cred, _, hostport = SPEC.rpartition("@")
    user, _, password = cred.partition(":")
    host, _, port = hostport.partition(":")
    return dict(user=user or "postgres", password=password or None, host=host, port=int(port or 5432),
                database=database)


def _psql():
    for d in (os.environ.get("SOLSYNC_TEST_PG_BIN"), os.environ.get("PGBIN")):
        if d and (Path(d) / "psql.exe").exists():
            return str(Path(d) / "psql.exe")
    return shutil.which("psql")


AVAILABLE = bool(SPEC and pg and _psql())


class FakePostgrest(BaseHTTPRequestHandler):
    """The part of Supabase the app uses: POST /rest/v1/rpc/<fn>, run as the anon role."""
    database = "postgres"

    def log_message(self, *a):
        pass

    def do_POST(self):
        if self.headers.get("apikey") != KEY:
            return self._send(401, {"message": "Invalid API key"})
        fn = self.path.rsplit("/", 1)[-1]
        args = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        con = pg.Connection(**_pg_args(self.database))
        try:
            con.run("SET ROLE anon")
            # untyped text parameters let PostgreSQL pick the argument types, as PostgREST does
            params = {k: (None if v is None else json.dumps(v) if isinstance(v, (dict, list))
                          else str(v)) for k, v in args.items()}
            named = ", ".join(f"{k} => :{k}" for k in params)
            rows = con.run(f"SELECT public.{fn}({named})", **params)
            return self._send(200, rows[0][0])
        except pg.DatabaseError as exc:
            err = exc.args[0]
            code = {"42501": 401, "42883": 404}.get(err.get("C"), 400)
            return self._send(code, {"code": err.get("C"), "message": err.get("M")})
        finally:
            con.close()

    def _send(self, code, body):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)


@unittest.skipUnless(AVAILABLE, "needs SOLSYNC_TEST_PG, psql and pg8000 (see module docstring)")
class SharedDbCase(unittest.TestCase):
    def setUp(self):
        self.db = "solsync_t_" + uuid.uuid4().hex[:10]
        admin = pg.Connection(**_pg_args())
        admin.run("DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='anon') THEN "
                  "CREATE ROLE anon NOLOGIN; CREATE ROLE authenticated NOLOGIN; END IF; END $$")
        admin.run(f"CREATE DATABASE {self.db}")
        admin.close()
        a = _pg_args(self.db)
        env = {**os.environ, "PGPASSWORD": a["password"] or ""}
        subprocess.run([_psql(), "-h", a["host"], "-p", str(a["port"]), "-U", a["user"], "-d", self.db,
                        "-v", "ON_ERROR_STOP=1", "-q", "-f", str(SCHEMA)],
                       check=True, capture_output=True, env=env)
        handler = type("H", (FakePostgrest,), {"database": self.db})
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}"
        self.home = Shared(self.url, KEY, self.sql("SELECT public.solsync_admin_create_device('Home PC')")[0][0])
        self.laptop = Shared(self.url, KEY, self.sql("SELECT public.solsync_admin_create_device('Laptop')")[0][0])

    def tearDown(self):
        self.http.shutdown()
        self.http.server_close()
        admin = pg.Connection(**_pg_args())
        admin.run(f"DROP DATABASE {self.db} WITH (FORCE)")
        admin.close()

    def sql(self, query, **params):   # as the database owner, like the Supabase SQL editor
        con = pg.Connection(**_pg_args(self.db))
        try:
            return con.run(query, **params)
        finally:
            con.close()

    def lease(self, dev, run_id="run1"):
        self.assertTrue(dev.acquire_run(run_id)["ok"])
        return run_id

    def reserve(self, dev, item, n_files=1, run_id="run1"):
        files = [(f"Python/{item}/f{i}.py", "h") for i in range(n_files)]
        return dev.reserve(run_id, uuid.uuid4().hex, "exercism", item, files)


class SharedDatabaseTests(SharedDbCase):
    def test_two_devices_share_one_quota(self):
        self.assertEqual(self.home.hello("t")["settings"]["daily_limit"], 4)   # the established default
        r = self.lease(self.home)
        self.assertTrue(self.reserve(self.home, "a", run_id=r)["ok"])
        self.assertTrue(self.reserve(self.home, "b", run_id=r)["ok"])
        self.home.release_run(r, "success")
        r = self.lease(self.laptop, "run2")
        self.assertTrue(self.reserve(self.laptop, "c", run_id=r)["ok"])
        self.assertEqual(self.home.hello("t")["used_today"], 3)               # 2 + 1, seen by both
        self.assertEqual(self.reserve(self.laptop, "d", 2, run_id=r)["reason"], "quota")   # 2 don't fit
        self.assertTrue(self.reserve(self.laptop, "d", 1, run_id=r)["ok"])
        self.assertEqual(self.reserve(self.laptop, "e", run_id=r)["reason"], "quota")
        self.assertEqual(self.laptop.hello("t")["used_today"], 4)

    def test_only_one_device_runs_and_concurrent_reservations_cannot_exceed_the_limit(self):
        results = []
        threads = [threading.Thread(target=lambda d=d, i=i: results.append(d.acquire_run(f"r{i}")["ok"]))
                   for i, d in enumerate([self.home, self.laptop] * 5)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        holder = self.home if self.sql("SELECT d.name FROM solsync.run_lease l JOIN solsync.devices d "
                                       "ON d.id = l.device_id")[0][0] == "Home PC" else self.laptop
        other = self.laptop if holder is self.home else self.home
        run_id = self.sql("SELECT run_id FROM solsync.run_lease")[0][0]
        self.assertEqual(self.reserve(other, "x", run_id=run_id)["reason"], "no_lease")   # no lease, no upload
        outcomes = []
        threads = [threading.Thread(target=lambda i=i: outcomes.append(self.reserve(holder, f"s{i}", run_id=run_id)))
                   for i in range(12)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(sum(o["ok"] for o in outcomes), 4)
        self.assertEqual(self.sql("SELECT solsync.used_on(solsync.today())")[0][0], 4)

    def test_success_counts_once_retries_are_harmless_failures_free_the_slot(self):
        r = self.lease(self.home)
        batch = uuid.uuid4().hex
        files = [("Python/Bob/bob.py", "h")]
        self.assertTrue(self.home.reserve(r, batch, "exercism", "exercism:python/bob", files)["ok"])
        again = self.home.reserve(r, batch, "exercism", "exercism:python/bob", files)   # lost reply, resent
        self.assertTrue(again["ok"] and again.get("repeat"))
        self.home.update_batch(batch, "committed", "abc123")
        self.assertTrue(self.home.update_batch(batch, "verified")["ok"])
        self.assertTrue(self.home.update_batch(batch, "verified")["ok"])            # repeating is fine
        self.assertFalse(self.home.update_batch(batch, "failed")["ok"])             # verified is final
        self.assertEqual(self.home.hello("t")["used_today"], 1)
        failed = self.reserve(self.home, "will-fail", run_id=r)
        self.home.update_batch(failed["batch_id"], "failed", error="push rejected")
        self.assertEqual(self.home.hello("t")["used_today"], 1)                     # failure frees its slot
        st = self.laptop.state()
        self.assertEqual(st["verified_today"], 1)
        self.assertEqual(st["today_uploads"][0]["device"], "Home PC")               # history is shared

    def test_days_follow_manila_midnight_on_the_server(self):
        self.assertEqual(self.home.hello("t")["day"], manila_day())
        dev = self.sql("SELECT id FROM solsync.devices WHERE name='Home PC'")[0][0]
        self.sql("INSERT INTO solsync.uploads(batch_id, day, platform, item_key, file_path, sha256, status, device_id) "
                 "SELECT 'old' || g, solsync.today() - 1, 'exercism', 'old' || g, 'p' || g, 'h', 'verified', "
                 "CAST(:dev AS uuid) FROM generate_series(1, 4) g", dev=str(dev))
        self.assertEqual(self.home.hello("t")["used_today"], 0)                     # yesterday's 4 don't count
        self.assertEqual(self.home.state()["history"][str(self.sql("SELECT solsync.today() - 1")[0][0])], 4)

    def test_limit_changes_reach_every_device_and_conflicts_are_caught(self):
        v = self.home.hello("t")["settings"]["version"]
        self.assertEqual(self.home.set_limit(2, v)["settings"]["daily_limit"], 2)
        self.assertEqual(self.laptop.hello("t")["settings"]["daily_limit"], 2)      # propagated
        stale = self.laptop.set_limit(6, v)                                         # saw the old version
        self.assertEqual((stale["ok"], stale["reason"]), (False, "conflict"))
        self.assertEqual(self.home.hello("t")["settings"]["daily_limit"], 2)
        with self.assertRaises(SharedError):
            self.home.set_limit(21, v + 1)                                          # above the safety max
        r = self.lease(self.home)
        self.assertTrue(self.reserve(self.home, "a", 2, run_id=r)["ok"])
        v = self.home.hello("t")["settings"]["version"]
        self.home.set_limit(1, v)                                                   # below today's 2
        self.assertEqual(self.home.hello("t")["used_today"], 2)                     # nothing undone
        self.home.set_limit(0, v + 1)
        self.assertEqual(self.reserve(self.home, "b", run_id=r)["reason"], "quota")  # 0 = no uploads

    def test_a_claimed_solution_is_left_alone_and_expired_claims_recover(self):
        r = self.lease(self.home)
        mine = self.reserve(self.home, "exercism:python/bob", run_id=r)
        self.home.release_run(r, "crashed")
        r2 = self.lease(self.laptop, "run2")
        refused = self.reserve(self.laptop, "exercism:python/bob", run_id=r2)
        self.assertEqual((refused["reason"], refused["device"]), ("claimed", "Home PC"))
        self.assertEqual(self.laptop.state()["claims"][0]["device"], "Home PC")
        # the home PC died mid-run: its claim's lease runs out
        self.sql("UPDATE solsync.uploads SET lease_until = now() - interval '1 minute'")
        self.assertTrue(self.reserve(self.laptop, "exercism:python/bob", run_id=r2)["ok"])
        late = self.home.update_batch(mine["batch_id"], "committed", "abc")         # it must not go on
        self.assertEqual((late["ok"], late["reason"]), (False, "claim expired"))
        self.assertEqual(self.laptop.hello("t")["used_today"], 1)                   # counted once
        self.assertEqual([b["status"] for b in self.home.open_batches()], ["failed"])  # home cleans up later

    def test_unknown_revoked_and_unprivileged_access_is_refused(self):
        with self.assertRaises(Unauthorized):
            Shared(self.url, KEY, "not-a-real-token").state()
        with self.assertRaises(Unauthorized):
            Shared(self.url, "wrong-key", "x").state()
        self.sql("SELECT public.solsync_admin_revoke_device('Laptop')")
        with self.assertRaises(Unauthorized):
            self.laptop.hello("t")
        self.assertEqual([d["name"] for d in self.home.state()["devices"]], ["Home PC"])
        self.assertEqual(self.sql("SELECT count(*) FROM solsync.devices")[0][0], 2)   # kept, only revoked
        con = pg.Connection(**_pg_args(self.db))
        try:
            con.run("SET ROLE anon")   # what the API key alone can do: nothing but the device functions
            for q in ("SELECT * FROM solsync.uploads", "SELECT * FROM solsync.devices",
                      "UPDATE solsync.settings SET daily_limit = 20",
                      "SELECT public.solsync_admin_create_device('Sneaky')",
                      "SELECT public.solsync_admin_revoke_device('Home PC')",
                      "SELECT public.solsync_admin_release_claim('x', 'failed')"):
                with self.subTest(q=q), self.assertRaises(pg.DatabaseError):
                    con.run(q)
        finally:
            con.close()

    def test_migration_is_repeatable_and_seeds_settings_once(self):
        day = days_ago(3)
        rows = [{"batch_id": "b1", "day": day, "platform": "exercism", "item_key": "exercism:python/bob",
                 "file_path": "Python/Bob/bob.py", "sha256": "h", "commit_sha": "c1", "status": "verified"},
                {"batch_id": "b2", "day": day, "platform": "hackerrank", "item_key": "hackerrank:x",
                 "file_path": "Python/X/1.py", "sha256": "h", "status": "failed", "error": "e"}]
        repos = {"exercism": {"remote_url": "https://github.com/me/EX.git", "branch": "main", "language_dirs": {}}}
        first = self.home.import_rows(rows, 3, 20, repos)
        self.assertEqual((first["inserted"], first["settings"]["daily_limit"]), (2, 3))
        again = self.home.import_rows(rows, 9, 20, None)                           # repeat: nothing twice
        self.assertEqual((again["inserted"], again["settings"]["daily_limit"]), (0, 3))
        self.assertEqual(again["totals"], {"verified": 1, "failed": 1})
        self.assertEqual(self.laptop.state()["history"][day], 1)                   # the laptop sees it


# ---------------------------------------------------------------------- two real runs
def sh(cwd, *args):
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


class TwoDeviceRunTests(SharedDbCase):
    """The home PC and the laptop each have their own clones of the same 'GitHub' repos."""

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        base = Path(self.tmp.name)
        self.bare = {}
        for p, seed in (("hackerrank", "Python/Old/1.py"), ("exercism", "Python/Bob/bob.py")):
            bare = base / f"{p}.git"
            sh(base, "init", "--quiet", "--bare", "-b", "main", str(bare))
            seedw = base / f"{p}-seed"
            sh(base, "clone", "--quiet", str(bare), str(seedw))
            sh(seedw, "checkout", "--quiet", "-b", "main")
            (seedw / seed).parent.mkdir(parents=True)
            (seedw / seed).write_text("x = 1\n")
            sh(seedw, "add", ".")
            sh(seedw, "-c", "user.name=T", "-c", "user.email=t@e", "commit", "--quiet", "-m", "seed")
            sh(seedw, "push", "--quiet", "-u", "origin", "main")
            self.bare[p] = bare
        self.cfgs = {name: self.device_cfg(base, name) for name in ("home", "laptop")}
        self.clients = {"home": self.home, "laptop": self.laptop}
        repos = shared.shared_repos(self.cfgs["home"])
        self.home.import_rows([], 3, 20, repos)                  # first device seeds the shared settings

    def tearDown(self):
        self.tmp.cleanup()
        super().tearDown()

    def device_cfg(self, base, name):
        repos = {}
        for p in ("hackerrank", "exercism"):
            work = base / f"{name}-{p}"
            sh(base, "clone", "--quiet", str(self.bare[p]), str(work))
            sh(work, "config", "user.name", name)
            sh(work, "config", "user.email", f"{name}@example.com")
            repos[p] = RepoConfig(p, work, str(self.bare[p]), "main",
                                  {"python3": "Python"} if p == "hackerrank" else {"python": "Python"})
        proj = base / f"{name}-proj"
        proj.mkdir()
        return Config(root=proj, daily_limit=99, uploads_enabled=True, repos=repos,
                      exercism_api_base="https://unused", exercism_credential_target="unused",
                      hackerrank_inbox=proj / "inbox", shared_url="https://shared.test", shared_key=KEY)

    def run_on(self, device, items, dry_run=False):
        from tests.test_git import cand   # the existing end-to-end helpers

        def fake_discover(cfg, st):
            for p in st:
                st[p].access = "ok (test)"
                st[p].candidates = [cand(*i) for i in items if i[0] == p]
        with mock.patch.object(runner, "discover", fake_discover), \
                mock.patch.object(shared, "make_shared", return_value=self.clients[device]):
            return runner.run(self.cfgs[device], dry_run=dry_run)

    def remote(self, p):
        return set(sh(self.bare[p], "ls-tree", "-r", "--name-only", "main").splitlines())

    def commits(self, p):
        return int(sh(self.bare[p], "rev-list", "--count", "main"))

    def test_laptop_continues_where_the_home_pc_stopped(self):
        code, s = self.run_on("home", [("hackerrank", 1), ("hackerrank", 2)])
        self.assertEqual((code, s["counts"]["uploaded_verified"]), (runner.EXIT_OK, 2), s)
        self.assertEqual(s["quota"]["limit"], 3)                                  # the shared limit, not 99
        code, s = self.run_on("laptop", [("hackerrank", 1), ("hackerrank", 2), ("exercism", 3), ("exercism", 4)])
        self.assertEqual(s["counts"]["already_present"], 2)                       # home's uploads not repeated
        self.assertEqual(s["counts"]["uploaded_verified"], 1)                     # 1 slot was left
        self.assertEqual(s["counts"]["deferred"], 1)
        self.assertEqual(self.commits("hackerrank"), 3)                           # seed + 2, no duplicates
        self.assertEqual(self.commits("exercism"), 2)
        st = self.home.state()                                                    # back home: it already knows
        self.assertEqual(st["used_today"], 3)
        self.assertEqual(sorted(u["device"] for u in st["today_uploads"]), ["Home PC", "Home PC", "Laptop"])
        self.assertEqual({d["name"]: d["last_run_status"] for d in st["devices"]},
                         {"Home PC": "success", "Laptop": "success"})

    def test_reply_lost_after_github_accepted_the_push_does_not_duplicate(self):
        real = Shared.update_batch

        def lose_verified(self_, batch_id, status, *a, **k):
            if status == "verified":
                raise SharedError("shared service unreachable: connection reset")
            return real(self_, batch_id, status, *a, **k)
        with mock.patch.object(Shared, "update_batch", lose_verified):
            code, s = self.run_on("home", [("exercism", 1)])
        self.assertEqual(code, runner.EXIT_FAILED, s)
        self.assertIn("Python/Ex 1/ex1.py", self.remote("exercism"))              # GitHub has it
        self.assertEqual(self.home.state()["claims"][0]["status"], "committed")   # server is unsure
        code, s = self.run_on("laptop", [("exercism", 1)])                        # laptop: present, no upload
        self.assertEqual(s["counts"]["uploaded_verified"], 0)
        code, s = self.run_on("home", [("exercism", 1)])                          # home reconciles with GitHub
        self.assertEqual(self.home.state()["verified_today"], 1)
        self.assertEqual(self.home.hello("t")["used_today"], 1)                   # counted exactly once
        self.assertEqual(self.commits("exercism"), 2)                             # seed + 1, never re-pushed

    def test_a_device_cannot_sync_while_the_other_holds_the_lease(self):
        self.lease(self.home, "home-run")
        code, s = self.run_on("laptop", [("exercism", 1)])
        self.assertEqual(code, runner.EXIT_LOCKED)
        self.assertIn("Home PC is running a sync", s["status"])
        self.assertEqual(self.commits("exercism"), 1)

    def test_shared_service_offline_blocks_uploads_but_not_scans(self):
        self.clients["laptop"] = Shared("http://127.0.0.1:9", KEY, "t", timeout=2)   # nothing listens there
        code, s = self.run_on("laptop", [("exercism", 1)])
        self.assertEqual(code, runner.EXIT_FAILED)
        self.assertIn("no uploads were attempted", s["status"])
        self.assertEqual(self.commits("exercism"), 1)
        code, s = self.run_on("laptop", [("exercism", 1)], dry_run=True)
        self.assertIn("shared service unavailable", s["note"])
        self.assertEqual(s["plan"][0]["result"], "would upload")

    def test_a_device_pointed_at_other_repositories_is_refused(self):
        self.cfgs["laptop"].repos["exercism"].remote_url = "https://github.com/someone/else.git"
        code, s = self.run_on("laptop", [("exercism", 1)])
        self.assertEqual(code, runner.EXIT_FAILED)
        self.assertIn("fix config.json", s["status"])

    def dashboard(self, device):
        from solsync import dashboard
        cfg = self.cfgs[device]
        cfg.root.joinpath("config.json").write_text(json.dumps({
            "daily_limit": 7, "uploads_enabled": True,
            "repos": {p: {"path": str(r.path), "remote_url": r.remote_url, "branch": r.branch,
                          "language_dirs": r.language_dirs} for p, r in cfg.repos.items()},
            "shared": {"url": "https://shared.test", "key": KEY}}))
        dashboard._shared_cache.clear()
        srv = ThreadingHTTPServer(("127.0.0.1", 0), None)
        port = srv.server_address[1]
        srv.RequestHandlerClass = dashboard.make_handler(cfg.root, dashboard.JobRunner(cfg.root), port)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        patches = [mock.patch.object(shared, "make_shared", side_effect=lambda c: self.clients[device]),
                   mock.patch.object(dashboard, "task_info", return_value={"configured": True, "state": "Ready"})]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

        def call(path, body=None):
            req = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=None if body is None else json.dumps(body).encode(),
                                         headers={"X-SolSync": "1", "Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=20) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read() or b"{}")
        return call, dashboard

    def test_dashboard_shows_shared_quota_devices_and_saves_shared_settings(self):
        self.run_on("home", [("exercism", 1)])
        call, dashboard = self.dashboard("laptop")
        code, o = call("/api/overview")
        self.assertEqual(code, 200, o)
        self.assertEqual((o["quota"]["limit"], o["quota"]["used_today"]), (3, 1))     # shared, not the local 7
        self.assertEqual(o["today_uploads"][0]["device"], "Home PC")
        sh = o["shared"]
        self.assertEqual((sh["state"], sh["me"]), ("synced", "Laptop"))
        self.assertEqual({d["name"] for d in sh["devices"]}, {"Home PC", "Laptop"})
        self.assertEqual(call("/api/solutions")[0], 200)
        code, r = call("/api/settings", {"daily_limit": 2, "version": sh["settings_version"]})
        self.assertEqual((code, r["daily_limit"]), (200, 2))
        self.assertEqual(self.home.hello("t")["settings"]["daily_limit"], 2)            # home sees it
        code, r = call("/api/settings", {"daily_limit": 5, "version": sh["settings_version"]})   # stale page
        self.assertEqual(code, 409)
        self.assertIn("just changed", r["message"])
        code, r = call("/api/device", {"name": "Travel laptop"})
        self.assertEqual((code, r["name"]), (200, "Travel laptop"))
        self.assertIn("Travel laptop", [d["name"] for d in self.home.state()["devices"]])
        # the shared service goes away: the page says so and shows the last confirmed numbers
        self.clients["laptop"] = Shared("http://127.0.0.1:9", KEY, "t", timeout=2)
        dashboard._shared_cache.clear()
        code, o = call("/api/overview")
        self.assertEqual((code, o["shared"]["stale"]), (200, True))
        self.assertIn(o["shared"]["state"], ("delayed", "offline"))
        self.assertEqual(o["quota"]["used_today"], 1)                                    # last snapshot
        code, r = call("/api/settings", {"daily_limit": 1})
        self.assertEqual(code, 503)                                                      # never saved blindly

    def test_migrating_local_history_is_safe_and_repeatable(self):
        from solsync import __main__ as cli
        cfg = self.cfgs["home"]
        led = Ledger(cfg.state_dir / "solsync.db")                     # a single-device history
        day = days_ago(3)
        b = led.reserve(day, 4, "exercism", "exercism:python/bob", [("Python/Bob/bob.py", "h1")])
        led.set_batch(b, "verified", commit_sha="c1")
        b = led.reserve(days_ago(2), 4, "hackerrank", "hackerrank:x:python3", [("Python/X/1.py", "h2")])
        led.set_batch(b, "failed", error="push rejected")
        led.close()
        before = (cfg.state_dir / "solsync.db").read_bytes()
        with mock.patch.object(shared, "make_shared", return_value=self.home):
            self.assertEqual(cli.shared_command(cfg, "migrate", None), runner.EXIT_OK)
            self.assertEqual(cli.shared_command(cfg, "migrate", None), runner.EXIT_OK)   # repeat: no doubles
        self.assertTrue(list(cfg.state_dir.glob("solsync-before-migration-*.db")))   # backup made
        self.assertEqual(self.sql("SELECT count(*) FROM solsync.uploads")[0][0], 2)
        self.assertEqual(self.laptop.state()["history"].get(day), 1)              # the laptop sees it
        self.assertEqual(self.laptop.hello("t")["settings"]["daily_limit"], 3)    # seeded settings kept
        local = Ledger(cfg.state_dir / "solsync.db")
        try:
            self.assertEqual(local.db.execute("SELECT count(*) FROM uploads").fetchone()[0], 2)  # not deleted
        finally:
            local.close()
        self.assertTrue(before)

    def test_dashboard_reads_shared_state_through_the_ledger(self):
        self.run_on("home", [("exercism", 1)])
        led = Ledger(self.cfgs["laptop"].state_dir / "solsync.db", shared=self.laptop)
        try:
            self.assertEqual(led.used_on(manila_day()), 1)
            self.assertEqual(led.verified_on(manila_day()), 1)
            self.assertEqual(led.open_batches("exercism"), [])
        finally:
            led.close()


if __name__ == "__main__":
    unittest.main()
