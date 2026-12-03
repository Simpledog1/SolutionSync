# Adding a platform

**Status: proposal.** This describes how platforms are wired today and a small adapter design
that would let a new platform be added without touching the scheduler, quota engine, uploader
or dashboard. The refactor has **not** been made; it waits for approval together with the
[platform roadmap](../platforms/PLATFORM_EXPANSION_RESEARCH.md#recommended-roadmap).

## How platforms are wired today

Most of the engine is already platform-neutral. Platform-specific code sits in a few places:

| Concern | Where | Platform-neutral? |
|---|---|---|
| Reading solutions | `hackerrank_source.py` (export file), `exercism_source.py` (API client) | Separate modules, good |
| The solution record | `models.Candidate` (`platform`, `item_id`, `title`, `language`, `files`, `source_ref`, ...) | Yes |
| Duplicate detection | `matching.classify`: content hash, then folder name, then conflict and validation checks | Yes, except one `if c.platform == "hackerrank"` choosing the top folder |
| Repository checks, commit, push, verify | `gitsync.py`, `runner.upload`, `runner.reconcile` | Yes |
| Quota, history, retries | `ledger.py`, `shared.py` | Yes (keyed by `platform:item_id`) |
| Which platforms exist | `runner.PLATFORMS = ("hackerrank", "exercism")`, `runner.other()`, `config.load_config` (both repositories required) | **No**: hard-coded pair |
| Discovery and downloads | `runner.discover` (one block per platform), `runner.fetch_sources` (called only for Exercism) | **No** |
| Fair turns between platforms | `runner.select` alternates `first` and `other(first)` | Two platforms only |
| Dashboard labels | `PLATFORM` names in `dashboard.html`, "HackerRank and Exercism" in a few strings | **No** |

## Proposed adapter

One small class per platform, in its own module, registered in one list:

```python
class PlatformAdapter(Protocol):
    name: str            # "codeforces": config key, ledger key prefix, never changes
    display_name: str    # "Codeforces"
    retrieval: str       # "inline": code arrives with discovery (an export file)
                         # "deferred": code is downloaded per solution, within max_downloads_per_run

    def discover(self, cfg) -> Discovery:
        """Completed solutions plus an access line such as "ok (token accepted)".
        Raises AuthError (stop calling this platform for the run) or TransientError (retry later)."""

    def fetch(self, c: Candidate) -> dict[str, bytes]:
        """Deferred platforms only: the solution's own files, nothing else."""

    def top_dir(self, c: Candidate, repo: RepoConfig) -> str | None:
        """The repository folder for this solution, or None for needs_review."""
```

Everything below the adapter stays shared: repository checks, `matching.classify` (asking the
adapter for `top_dir` instead of branching on the name), file naming through `safe_name`,
validation, quota reservation, commit, push, verification, retries with backoff, events and the
dashboard.

This covers the real differences between platforms instead of forcing one retrieval method:

| Platform type | `retrieval` | Example |
|---|---|---|
| Downloadable export | `inline` | HackerRank today; a local inbox folder |
| API with a list and per-solution download | `deferred` | Exercism today |
| API that returns code with the list | `inline` | Codeforces (`user.status` with `includeSources`) |

Platform limits live in the adapter: Exercism's 1-second pause and trusted hosts, Codeforces'
"1 call per 2 seconds" and signed requests. Credentials stay in Windows Credential Manager under
a configurable target name, as for Exercism.

## Changes the refactor needs

1. `runner.PLATFORMS` comes from the adapters that have a repository in `config.json`; a missing
   platform is simply not run (today both are required).
2. `runner.select` takes turns round-robin over any number of platforms, starting after the
   last platform that uploaded (`next_platform`). For two platforms this is exactly today's
   alternation, which existing tests pin.
3. `runner.discover` and `runner.fetch_sources` loop over adapters instead of naming platforms.
4. `matching.classify` gets the top folder from the adapter.
5. The overview API returns each platform's display name; the dashboard stops hard-coding them.

HackerRank and Exercism are wrapped, not rewritten: their reader modules stay as they are, and
their behavior (paths, statuses, dedupe, quota) must not change. The existing end-to-end tests
on throwaway Git repositories are the acceptance test for that.

## Checklist for a new platform (after the refactor)

1. Confirm the platform documents and permits retrieving the user's own code
   ([research](../platforms/PLATFORM_EXPANSION_RESEARCH.md)). Never bypass logins, CAPTCHAs,
   rate limits or bot checks.
2. Write `solsync/<name>_source.py` with the adapter; standard library only.
3. Decide the repository layout and add it to `top_dir`.
4. Add tests with recorded responses (no network): discovery, completion evidence, auth error,
   transient error, file naming, and one end-to-end run on a throwaway repository.
5. Add `docs/platforms/<NAME>.md` following the HackerRank and Exercism guides, and a row to the
   [platform index](../platforms/README.md) and the main README.
