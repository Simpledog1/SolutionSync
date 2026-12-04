# SolutionSync

**Back up your solved HackerRank, Exercism and Codeforces problems to your own GitHub repositories,
a few verified files per day.**

SolutionSync is a small Windows program. It finds the solutions you have actually
*completed*, checks which ones are not on GitHub yet, and uploads the missing ones to
repositories you own, at most a few new files each day. It runs by itself every day through
Windows Task Scheduler, and a local dashboard shows what it found and what it did.

> **Windows 10 and 11 only.** Use it only with your own accounts and repositories, and follow
> each website's terms. SolutionSync never logs in to websites for you, scrapes pages or
> bypasses logins: it uses Exercism's and Codeforces' official APIs with your own keys and the
> data export HackerRank lets you download.

## Features

- **Completed solutions only**, using your real submitted code. It never writes or edits code.
- **Never overwrites or duplicates.** Files already on GitHub are recognised by content and by
  folder name, even if you renamed or moved them.
- **A daily upload limit** (4 files per Philippine calendar day by default) shared by all
  platforms, so your GitHub shows steady progress instead of one giant dump.
- **Verified uploads.** A file counts as uploaded only after GitHub confirms it. If GitHub can't
  be reached, a solution reads "Unable to Verify", never "Missing".
- **Safe dry runs** that change nothing, and safe retries after crashes or lost connections.
- **A local dashboard** (in your browser or as a desktop app) with progress, every solution's
  status, an activity log and settings, in four color themes.
- **Optional second PC** sharing one upload history and one daily limit.
- Plain Python standard library: nothing to `pip install`, no paid services, no AI.

## How it works

```text
 HackerRank export ─┐                        ┌─ already on GitHub ─► nothing to do
                    ├─► completed solutions ─┤
 Exercism API ──────┘   (your own code)      └─ missing ─► up to today's limit ─► commit ─► push ─► verify
                                                                │
                                              the rest waits for the next day
```

1. **Find** your completed solutions on each platform.
2. **Compare** them with what is already in your GitHub repository.
3. **Upload** what is missing, a few files per day, and verify each push against GitHub.

## Quick start

You need Windows, Python 3.10 or newer, Git for Windows, and one GitHub repository per platform.

```powershell
git clone https://github.com/Simpledog1/SolutionSync.git
cd SolutionSync
Copy-Item config.example.json config.json
notepad config.json
py -m solsync check
py -m solsync run --dry-run
```

Fill in your repository folders and GitHub URLs in `config.json`, connect each platform, and
check the dry run before turning uploads on. **[Getting started](docs/GETTING_STARTED.md)**
walks through every step. Prefer an app window? See the [desktop app](docs/DESKTOP.md).

## Supported platforms

| Platform | How solutions are found | Guide |
|---|---|---|
| **Exercism** | Official API, with your personal API token | [docs/platforms/EXERCISM.md](docs/platforms/EXERCISM.md) |
| **HackerRank** | The account data export you download from HackerRank | [docs/platforms/HACKERRANK.md](docs/platforms/HACKERRANK.md) |
| **Codeforces** (optional) | Official API, signed with your own API key | [docs/platforms/CODEFORCES.md](docs/platforms/CODEFORCES.md) |
| **Local inbox** (optional) | Solution files you save yourself, from any other platform | [docs/platforms/INBOX.md](docs/platforms/INBOX.md) |

Other platforms are being evaluated; see [platform expansion research](docs/platforms/PLATFORM_EXPANSION_RESEARCH.md).

## Documentation

| I want to... | Read |
|---|---|
| Install and set it up, step by step | [Getting started](docs/GETTING_STARTED.md) |
| Use the dashboard, commands and daily schedule | [Using SolutionSync](docs/USAGE.md) |
| Change a setting | [Configuration](docs/CONFIGURATION.md) |
| Fix a problem | [Troubleshooting](docs/TROUBLESHOOTING.md) · [FAQ](docs/FAQ.md) |
| Use the desktop app | [Desktop app](docs/DESKTOP.md) |
| Run it on two PCs | [Multi-device setup](docs/MULTI_DEVICE_SETUP.md) |
| Understand how it works inside | [Architecture](docs/ARCHITECTURE.md) |
| Contribute or run the tests | [Contributing](docs/development/CONTRIBUTING.md) |

Everything else is indexed in [docs/README.md](docs/README.md).
