# Adding a platform

Platforms plug in through small adapters in `solsync/platforms.py`. The scheduler, quota,
duplicate detection, uploads, verification, retries and dashboard are shared by every platform;
a new one adds a source module, an adapter and an entry in one list. HackerRank, Exercism,
Codeforces and the local inbox are built this way.

## What is shared and what is per platform

| Concern | Where | Per platform? |
|---|---|---|
| Reading solutions | `hackerrank_source.py` (export file), `inbox_source.py` (your folder), `exercism_source.py`, `codeforces_source.py` (API clients) | Yes, one module each |
| Adapter: discovery, download, folder rule | `platforms.py` (`HackerRank`, `Exercism`, `Codeforces`, `Inbox`) | Yes |
| Which platforms run | `platforms.ORDER`, limited to those with `repos.<name>` in `config.json` (`runner.active`) | Registry |
| The solution record | `models.Candidate` (`platform`, `item_id`, `title`, `language`, `files`, `source_ref`, ...) | No |
| Duplicate detection | `matching.classify`: content hash, then folder name, then conflict and validation checks | No (asks the adapter for the top folder) |
| Repository checks, commit, push, verify | `gitsync.py`, `runner.upload`, `runner.reconcile` | No |
| Quota, history, retries | `ledger.py`, `shared.py` (keyed by `platform:item_id`) | No |
| Fair turns | `runner.select` round-robin in `ORDER`, starting at `next_platform` | No |
| Dashboard labels and filters | `platforms` in `/api/overview`; the page builds its filters from it | No |

## The adapter

```python
class Adapter:
    name = ""               # "codeforces": config key, ledger key prefix; never changes
    display_name = ""       # "Codeforces"
    required = False        # must have repos.<name> in config.json
    deferred = False        # True: discover() lists only, fetch() downloads source later
    sections = False        # True: top folder from Candidate.top_dir; False: from language_dirs
    auth_error = Exception  # fetch() errors that stop calling the platform for this run
    transient_error = Exception   # fetch() errors retried later with backoff
    no_source_note = "..."  # shown when a non-deferred platform sends no code

    def discover(self, cfg, s) -> client | None:
        """Fill s.candidates, s.records_seen and s.access ("ok (...)" when it worked), and
        s.notices for warnings that don't stop the platform. Never raises: put the problem in
        s.access. Returns a client if fetch() needs one."""

    def fetch(self, client, c) -> dict[str, bytes]:
        """Deferred platforms only: the solution's own files, nothing else."""
```

The two retrieval styles cover the platforms researched so far:

| Platform type | `deferred` | Example |
|---|---|---|
| Files on your PC | `False` | HackerRank's export; the local inbox |
| API with a list and a per-solution download | `True` | Exercism (within `max_downloads_per_run`) |
| API that returns code with the list | `False` | Codeforces (`user.status` with `includeSources`) |

Platform limits live in the source module: Exercism's 1-second pause and trusted hosts,
Codeforces' 2.5-second spacing (the API allows one call per 2 seconds) and signed requests.
Credentials stay in Windows Credential Manager under a configurable target name.

## How a run uses the adapters

1. `runner.active(cfg)` lists the configured platforms in `ORDER`.
2. Each repository is checked and reconciled, then each adapter's `discover` runs.
3. `matching.classify` places every candidate. Deferred platforms then download source for the
   unmatched ones (`runner.fetch_sources`) and classify again. On other platforms a candidate
   still without source becomes `missing_source` with the adapter's `no_source_note`.
4. `runner.select` takes turns over the platforms with eligible work, starting at
   `next_platform`. After a verified upload, `next_platform` moves to the platform after it
   (`runner.next_after`). With two platforms this is the original alternation, which tests pin.

## Checklist for a new platform

1. Confirm the platform documents and permits retrieving the user's own code
   ([research](../platforms/PLATFORM_EXPANSION_RESEARCH.md)). Never bypass logins, CAPTCHAs,
   rate limits or bot checks.
2. Write `solsync/<name>_source.py`: a client and a `to_candidates` function; standard library
   only. Map the platform's errors to `AuthError`, `TransientError` or a plain error.
3. Add an adapter class in `platforms.py` and put it in `ADAPTERS`; its position sets its turn.
4. Read its settings in `config.load_config` (optional platforms need no entry unless they have
   settings of their own).
5. If it needs a credential, add a setup step in `dashboard.setup_steps`, shown only when the
   platform is configured.
6. Add tests with recorded responses (no network): discovery, completion evidence, auth error,
   transient error, file naming, and one end-to-end run on throwaway repositories
   (`tests/test_codeforces.py` is a template).
7. Add `docs/platforms/<NAME>.md` following the existing guides, and a row to the
   [platform index](../platforms/README.md) and the main README.

In multi-device mode the shared database accepts any lowercase platform name, but only after
`shared/schema.sql` has been run again on that database (older versions allowed only HackerRank
and Exercism).
