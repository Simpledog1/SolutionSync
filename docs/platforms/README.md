# Platforms

| Platform | Status | Source of solutions | Guide |
|---|---|---|---|
| **Exercism** | Supported | Official API with your API token | [EXERCISM.md](EXERCISM.md) |
| **HackerRank** | Supported | Your account data export | [HACKERRANK.md](HACKERRANK.md) |
| **Codeforces** | Supported, optional | Official API with your own API key | [CODEFORCES.md](CODEFORCES.md) |
| **Local inbox** | Supported, optional | Files you save yourself, from any platform | [INBOX.md](INBOX.md) |
| **Codewars** | Supported through the inbox, optional check | Your saved files, checked against your Codewars completed list | [CODEWARS.md](CODEWARS.md) |
| Others | Evaluated | | [Research](PLATFORM_EXPANSION_RESEARCH.md) |

All platforms share one daily upload limit and take turns when more than one has work
(HackerRank, Exercism, Codeforces, the local inbox, then HackerRank again). Each uploads to its own GitHub
repository, set under `repos` in `config.json` ([Configuration](../CONFIGURATION.md)).
HackerRank and Exercism must be configured; Codeforces and the local inbox take part only when
`repos.codeforces` or `repos.inbox` is set.

Every platform guide covers the same things: how solutions are found, prerequisites,
repository configuration, connecting your account, scanning and publishing, where files go,
duplicate detection, limitations, common errors and how to check it works.

Developers adding a platform: see [Adding a platform](../development/ADDING_A_PLATFORM.md).
