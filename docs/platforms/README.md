# Platforms

| Platform | Status | Source of solutions | Guide |
|---|---|---|---|
| **Exercism** | Supported | Official API with your API token | [EXERCISM.md](EXERCISM.md) |
| **HackerRank** | Supported | Your account data export | [HACKERRANK.md](HACKERRANK.md) |
| **Codeforces** | Supported, optional | Official API with your own API key | [CODEFORCES.md](CODEFORCES.md) |
| Others | Evaluated | | [Research](PLATFORM_EXPANSION_RESEARCH.md) |

All platforms share one daily upload limit and take turns when more than one has work
(HackerRank, Exercism, Codeforces, then HackerRank again). Each uploads to its own GitHub
repository, set under `repos` in `config.json` ([Configuration](../CONFIGURATION.md)).
HackerRank and Exercism must be configured; Codeforces takes part only when `repos.codeforces`
is set.

Every platform guide covers the same things: how solutions are found, prerequisites,
repository configuration, connecting your account, scanning and publishing, where files go,
duplicate detection, limitations, common errors and how to check it works.

Developers adding a platform: see [Adding a platform](../development/ADDING_A_PLATFORM.md).
