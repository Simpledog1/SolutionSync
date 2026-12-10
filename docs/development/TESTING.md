# Testing

The tests use only the standard library's `unittest`. They never touch your real repositories,
GitHub, Exercism or Codeforces: Git tests run against throwaway repositories in a temporary folder, with a
local bare repository standing in for GitHub, and network calls are mocked.

## Run the tests

From the SolutionSync folder:

```powershell
py -m unittest discover -s tests -t .
```

Git must be installed and have a `user.name` and `user.email` (the tests make real commits in
temporary repositories). The run takes about a minute. A line such as
`Push failed: git push --quiet failed ...` in the output is expected: one test makes a push
fail on purpose.

| File | Covers |
|---|---|
| `tests/test_core.py` | Discovery, matching and duplicate detection, selection, quota, the ledger |
| `tests/test_git.py` | End-to-end runs on throwaway repositories: commit, push, verify, crash recovery |
| `tests/test_codeforces.py` | The Codeforces adapter (request signing against the API docs' example, errors, rate spacing, paging), turns between three platforms, optional config, and end-to-end runs with three repositories |
| `tests/test_inbox.py` | The local inbox: folder layout, metadata, ignored entries, never changing your files, and end-to-end uploads |
| `tests/test_codewars.py` | Codewars: matching saved katas to your completed list, real names, held katas, the API client (paging, errors, pacing) and end-to-end runs |
| `tests/test_dashboard.py` | Settings, themes, statuses, the setup checklist, the Task Scheduler cache, job control and HTTP safety |
| `tests/test_shared.py` | Multi-device mode against a throwaway PostgreSQL (skipped without one) |

Run one file with, for example, `py -m unittest tests.test_dashboard`.

## Multi-device tests

`tests/test_shared.py` is skipped unless a disposable PostgreSQL server is available. Point it
at one with two environment variables (see `.github/workflows/desktop.yml` for how CI creates a
temporary cluster):

```powershell
py -m pip install pg8000
$env:SOLSYNC_TEST_PG = "postgres@127.0.0.1:55432"
$env:SOLSYNC_TEST_PG_BIN = "C:\Program Files\PostgreSQL\16\bin"
py -m unittest tests.test_shared -v
```

`pg8000` is needed only for these tests; the engine itself has no dependencies. Never point
`SOLSYNC_TEST_PG` at a database you care about.

## Continuous integration

`.github/workflows/desktop.yml` runs the unit tests, the multi-device tests on a throwaway
PostgreSQL, builds the desktop app and smoke-tests the packaged engine, on pushes to `main` that
touch the app and on version tags.

## Checking a change by hand

- **Engine:** `py -m solsync run --dry-run` changes nothing and uses no quota.
- **Dashboard:** `py -m solsync dashboard --port 8766 --no-browser`, then open
  http://127.0.0.1:8766. Check all four themes (Settings → Theme) and a phone-width window.
  The dashboard's buttons run the real engine, so use a test data folder (`SOLSYNC_HOME`) with
  throwaway repositories if you need to press **Run sync**.
