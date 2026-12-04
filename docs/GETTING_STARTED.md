# Getting started

This guide takes you from nothing to a daily, scheduled backup. It takes about 20 minutes.
Every command is typed into **PowerShell** (press the Windows key, type `PowerShell`, press
Enter). To paste a command, right-click in the window or press **Ctrl + V**.

Prefer an app window with Python included? Install the [desktop app](DESKTOP.md) instead of
steps 2 and 7 below; everything else is the same.

1. [Check what you need](#1-check-what-you-need)
2. [Download SolutionSync](#2-download-solutionsync)
3. [Download your solution repositories](#3-download-your-solution-repositories)
4. [Let Git push to GitHub](#4-let-git-push-to-github)
5. [Create config.json](#5-create-configjson)
6. [Connect your platforms](#6-connect-your-platforms)
7. [Check everything and do a dry run](#7-check-everything-and-do-a-dry-run)
8. [Turn on uploads and do one real run](#8-turn-on-uploads-and-do-one-real-run)
9. [Schedule the daily run](#9-schedule-the-daily-run)

## 1. Check what you need

| What | Why | Get it |
|---|---|---|
| **Windows 10 or 11** | Task Scheduler and Credential Manager are Windows features. | |
| **Python 3.10 or newer** | SolutionSync is a Python program. Not needed for the desktop app. | [python.org/downloads/windows](https://www.python.org/downloads/windows/) |
| **Git for Windows** | Uploads are Git commits. It includes Git Credential Manager, which remembers your GitHub login. Needed for the desktop app too. | [git-scm.com/download/win](https://git-scm.com/download/win) |
| **A GitHub account** with one repository per platform | For example `HackerRank-Problems` and `Exercism-Problems`. Each needs at least one commit (a README is enough). | [Creating a repository](https://docs.github.com/en/repositories/creating-and-managing-repositories/creating-a-new-repository) |
| **An Exercism and/or HackerRank account** | Where your solutions come from. | |

You do **not** need a virtual environment, `pip install`, a browser extension or admin rights.

Check Python and Git:

```powershell
py --version
git --version
```

You should see something like `Python 3.13.1` and `git version 2.47.0.windows.1`. If either
says "not recognized", install it, then close and reopen PowerShell.

> **Use `py`, not `python`.** On many PCs, typing `python` opens the Microsoft Store or says
> "Python was not found" even though Python is installed. `py`, the Python launcher for
> Windows, always finds your real Python.

## 2. Download SolutionSync

This guide uses the folder `C:\Code`:

```powershell
New-Item -ItemType Directory -Force C:\Code
cd C:\Code
git clone https://github.com/Simpledog1/SolutionSync.git
cd SolutionSync
py -m solsync --help
```

The last command prints `usage: py -m solsync [-h]` followed by the command list. **Run every
`py -m solsync ...` command from this folder.**

## 3. Download your solution repositories

Use your own GitHub username and repository names. Keep them **outside** the SolutionSync
folder:

```powershell
cd C:\Code
git clone https://github.com/YOUR-USERNAME/HackerRank-Problems.git
git clone https://github.com/YOUR-USERNAME/Exercism-Problems.git
```

## 4. Let Git push to GitHub

Uploads are commits in your name. If you have never used Git on this PC, set your name and
your GitHub account's email:

```powershell
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
```

Then ask GitHub for permission to push, without sending anything:

```powershell
git -C C:\Code\HackerRank-Problems push --dry-run
git -C C:\Code\Exercism-Problems push --dry-run
```

The first time, a GitHub sign-in window opens; Git Credential Manager remembers the login.
Success looks like `Everything up-to-date`. `Permission denied` or `403` means the repository
isn't yours or you can't write to it.

## 5. Create config.json

`config.json` holds your settings. It contains **no passwords or tokens**, and Git ignores it,
so updates never overwrite it.

```powershell
cd C:\Code\SolutionSync
Copy-Item config.example.json config.json
notepad config.json
```

For each repository, set:

- **`path`**: the folder you cloned in step 3, with forward slashes (`C:/Code/HackerRank-Problems`).
  A single `\` breaks the file.
- **`remote_url`**: the repository's GitHub URL, exactly as you cloned it. SolutionSync refuses
  to push anywhere else.
- **`branch`**: usually `main`.

Leave `"uploads_enabled": false` for now: while it is `false`, every run is a dry run. Save with
**Ctrl + S**. Every setting is described in [Configuration](CONFIGURATION.md).

**Using only one platform?** Fill in both repositories anyway (both are checked at startup).
Runs then report the unused platform as a problem and finish as "partial" (exit code 1);
uploads for the platform you use work normally.

## 6. Connect your platforms

Each platform has its own short guide:

- **Exercism:** store your API token in Windows Credential Manager.
  [Exercism guide → Connect your account](platforms/EXERCISM.md#connect-your-account)
- **HackerRank:** download your data export into the inbox folder.
  [HackerRank guide → Connect your account](platforms/HACKERRANK.md#connect-your-account)

## 7. Check everything and do a dry run

```powershell
py -m solsync check
```

Success looks like:

```text
[hackerrank] repo: OK
[exercism] repo: OK
[hackerrank] platform: ok (export my_data.json) (137 completed found)
[exercism] platform: ok (token accepted) (58 completed found)
```

Any other message names the problem; see [Troubleshooting](TROUBLESHOOTING.md). Then scan:

```powershell
py -m solsync run --dry-run
```

A dry run is a real scan that commits, pushes and counts nothing. It can take a minute or two
and lists every solution it found and what it would do:

```text
Counts: completed_found=195, already_present=98, new_candidates=86, ...
Quota: 0/4 used today, 4 remaining
  would upload: hackerrank:plus-minus:python -> Problem Solving (Python)/Plus Minus/1.py
```

Check the **would upload** lines: they show exactly which file goes where. The status names are
explained in [Using SolutionSync → Status names](USAGE.md#status-names). Each Exercism run
downloads at most 10 solutions, so on a first run some show `needs_source`; they are fetched
on later runs.

## 8. Turn on uploads and do one real run

In `config.json`, change `"uploads_enabled": false` to `"uploads_enabled": true` and save. **This
is the switch that lets SolutionSync push.** To start extra carefully, also set
`"daily_limit": 1`.

```powershell
py -m solsync run
```

Success: the first line says `mode=live  status=success`, and the output lists
`uploaded_verified` for each uploaded file. Open your repository on github.com: the newest
commit adds those files. `py -m solsync status` now shows today's count, for example
`Manila day 2026-10-28: 1/4 files used`.

## 9. Schedule the daily run

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1 -Time 06:00
```

This creates the Windows task **SolutionSync Daily**. It runs at the time you choose and
again 5 minutes after you sign in or unlock the PC, so a missed day catches up. Running the
script again just updates the task.

You're done. Open the dashboard any time with `py -m solsync dashboard`; see
[Using SolutionSync](USAGE.md) for what it shows.
