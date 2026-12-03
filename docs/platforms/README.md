# Platforms

| Platform | Status | Source of solutions | Guide |
|---|---|---|---|
| **Exercism** | Supported | Official API with your API token | [EXERCISM.md](EXERCISM.md) |
| **HackerRank** | Supported | Your account data export | [HACKERRANK.md](HACKERRANK.md) |
| Codeforces | Recommended next, not built | Official API, your own submissions | [Research](PLATFORM_EXPANSION_RESEARCH.md) |
| Others | Evaluated | | [Research](PLATFORM_EXPANSION_RESEARCH.md) |

Both supported platforms share one daily upload limit and take turns when both have work. Each
uploads to its own GitHub repository, set under `repos` in `config.json`
([Configuration](../CONFIGURATION.md)).

Every platform guide covers the same things: how solutions are found, prerequisites,
repository configuration, connecting your account, scanning and publishing, where files go,
duplicate detection, limitations, common errors and how to check it works.

Developers adding a platform: see [Adding a platform](../development/ADDING_A_PLATFORM.md).
