# Using SolutionSync

Once [set up](GETTING_STARTED.md), SolutionSync needs nothing from you on a normal day: the
scheduled task uploads up to the daily limit. This page covers the three ways to look at it
or drive it, and how the daily limit works.

- [The dashboard](#the-dashboard)
- [Commands](#commands)
- [Scheduled automation](#scheduled-automation)
- [The daily limit](#the-daily-limit)
- [Status names](#status-names)
- [Updating and uninstalling](#updating-and-uninstalling)

## The dashboard

```powershell
cd C:\Code\SolutionSync
py -m solsync dashboard
```

Your browser opens **http://127.0.0.1:8765**. Stop it with **Ctrl + C** or by closing the
PowerShell window. `--port 8766` uses another port and `--no-browser` doesn't open the browser.
Only your own PC can reach the dashboard, and other websites cannot press its buttons. The
[desktop app](DESKTOP.md) shows the same dashboard in its own window.

| Page | What you can do |
|---|---|
| **Overview** | A banner answers "is everything OK?" first: **Fair** (all good), **Caution** (needs a look) or **Storm** (something failed). A fresh install shows a **setup checklist** instead, each step checked against the real state. Below: today's uploads against your limit, each repository's progress, totals, the last 14 days and recent activity. Buttons: **Scan solutions** and **Refresh GitHub status** (dry runs), **Run sync** (uploads within today's limit; asks first) and **Pause / Resume automation** (when the scheduled task exists). |
| **Solutions** | Every solution with its GitHub status: **Published**, **Ready to publish** (uploads by itself within the daily limit), **Needs you** (held for review, a conflict or an unclear match), **Pending**, **Failed** or **Unable to Verify**. Filter, search, and open a row for its file paths, GitHub link and last error. Long lists show 200 rows at a time, with **Show more** at the end. |
| **Activity logs** | Scans, uploads, limit changes, pauses and errors, grouped by day. |
| **Settings** | The **daily upload limit**, the **theme**, and the device list in multi-device mode. |

**Run sync** respects `uploads_enabled`: while it is `false`, it does a dry run.

Keys **1** to **4** open Overview, Solutions, Activity logs and Settings. They do nothing while
you are typing in a field or a dialog is open.

### Themes

Choose under **Settings → Theme** (click, or use the arrow keys). The change applies at once,
is saved as `"theme"` in `config.json` and is shared by the web dashboard and the desktop app.
It only changes colors.

| Theme | Looks like |
|---|---|
| **Harbor Tide** (default) | Deep teal side bar, sea-glass panels, orange for attention. Light or dark, following Windows. |
| **Midnight** | Dark navy with cyan accents. Always dark. |
| **Paper** | Warm white with ink-blue accents. Always light. |
| **Forest** | Evergreen side bar and sage panels, amber for attention. Always light. |

## Commands

Run these from the SolutionSync folder. `py -m solsync --help` lists them.

| Command | What it does | Changes anything? |
|---|---|---|
| `py -m solsync check` | Checks both repositories and both platform connections. | No |
| `py -m solsync run --dry-run` | Full scan; shows what would be uploaded. | Only SolutionSync's own records |
| `py -m solsync run` | Scan and upload up to today's remaining limit (a dry run while `uploads_enabled` is `false`). | **Yes**: commits and pushes |
| `py -m solsync status` | Today's count, unfinished uploads and every item not done yet. | No |
| `py -m solsync inspect-export` | The structure of your HackerRank export (no code). | No |
| `py -m solsync reset-item KEY` | Lets an item that stopped retrying try again, e.g. `exercism:python/bob`. | Only SolutionSync's records |
| `py -m solsync dashboard` | Starts the web dashboard. | Only through its buttons |
| `py -m solsync shared status` / `migrate` / `rename NAME` | Multi-device mode; see [Multi-device setup](MULTI_DEVICE_SETUP.md). | `migrate` and `rename` change the shared database |

**Exit codes** (Task Scheduler shows them as "Last Run Result"): `0` success, `1` partly done or
something needs attention, `2` failed (for example a broken `config.json`), `3` skipped because
another run was in progress.

## Scheduled automation

The task **SolutionSync Daily** ([how to create it](GETTING_STARTED.md#9-schedule-the-daily-run))
runs `py -m solsync run` without a window:

- every day at the time you chose, **by your PC's clock**; and
- 5 minutes after you sign in or unlock the PC, to catch up on a missed run. Once the day's
  limit is used, these extra runs finish immediately.

It runs **as you, only while you are signed in**, which is how it reaches your saved GitHub
login and Exercism token. It doesn't wake the PC, needs no admin rights and stores no password.
It works whether or not the dashboard is open.

| To... | Do this |
|---|---|
| See its state and last result | Dashboard side bar, or `Get-ScheduledTaskInfo -TaskName "SolutionSync Daily"` |
| Pause / resume it | Dashboard → **Pause automation** / **Resume automation**, or `Disable-ScheduledTask` / `Enable-ScheduledTask -TaskName "SolutionSync Daily"` |
| Change the time | Run `install_task.ps1` again with a new `-Time` |
| Remove it | `powershell -ExecutionPolicy Bypass -File scripts\uninstall_task.ps1` |

`py -m solsync status` ends with a line such as
`last_run.json: 2026-10-28T06:01:12+08:00 status=success exit=0`; the **Activity logs** page and
`logs\solsync.log` have the details.

## The daily limit

- **Default: 4 new files per day**, all platforms combined. Platforms take turns when more than
  one has work, and an exercise with several files is never split across days.
- **"Day" is the Philippine calendar day** (Asia/Manila, UTC+8). The count resets at midnight
  Manila time, whatever your PC's time zone.
- **A file counts once it is committed for upload.** If it never reaches GitHub, the slot is
  freed. Dry runs, scans and solutions already on GitHub never count.
- **When the limit is reached**, the rest show as `deferred_quota` and wait for the next day.
- **Failed uploads** stay committed locally and are retried on the next run, after checking
  GitHub first, so they are never uploaded twice.

**Change it** under **Dashboard → Settings → Daily upload limit** (values above 8 ask first) or
with `"daily_limit"` in `config.json`. Allowed: 0 (no new uploads) to the safety maximum, 20 by
default. Changing it never resets today's count or re-uploads anything.

## The generated README

Off by default. Set `"readme": {"enabled": true}` in `config.json` and, after a live run
(`uploads_enabled` is `true`, not a dry run), each solution repository gets a short section in
its `README.md` with the number of solutions and files per top folder (a language or a
section), a total, and a "Last updated" date in Manila time.

- **Only your own text is safe, and it is never touched.** SolutionSync writes only between
  `<!-- solsync:start -->` and `<!-- solsync:end -->`. Everything outside the markers stays
  byte for byte as you wrote it. With no `README.md`, one is created holding just the markers.
  With a README that has no markers, the section is appended at the end. Move the markers
  wherever you like afterwards.
- **If the markers look wrong** (more than one pair, a missing end marker, or in the wrong
  order), or the file is not UTF-8 text, or you have uncommitted changes to `README.md`, the
  file is left alone and one warning is written to the activity log.
- **Counts come from GitHub.** They are read from the branch on GitHub after the run's uploads
  are verified, and only when your local branch and GitHub agree. A solution is a folder
  two levels down (`Python/Bob/`); files in the repository root and in hidden folders are not
  counted.
- **It is a separate commit, `docs: update solution counts in readme`, and it does not use the
  daily limit.** Putting it in the same commit as an upload would count files before GitHub
  has confirmed them, and a README is not a solution, so it should not take a slot away from
  one. It is committed with `git commit --only -- README.md`, pushed, and checked on GitHub like
  an upload. If the push fails, the commit is kept and pushed on the next live run.
- **No change, no commit.** If the numbers are the same, nothing is written, even on a new day;
  the date shows when the numbers last changed.
- **Dry runs and `uploads_enabled: false` never change the repository.**

## Status names

The engine's statuses, shown by `run`, `status` and the dashboard's solution details:

| Status | Meaning |
|---|---|
| `eligible` | Missing from GitHub and ready to upload. |
| `deferred_quota` | Ready, but today's limit is used up. |
| `uploaded_verified` | Uploaded, and GitHub confirmed it. |
| `already_present` | Already in your repository. Nothing to do. |
| `needs_source` | Exercism solution not downloaded yet (a few are fetched each run). |
| `needs_review` | Not uploaded: unsupported section or track, or a failed check such as a Python syntax error or something that looks like a password. |
| `conflict` / `ambiguous_match` | Something else sits at that path, or several folders could match. Not touched; you decide. |
| `upload_failed` | Commit or push failed. Kept and retried safely on the next run. |
| `retrieval_failed` / `missing_source` | Couldn't fetch the code. Retried later with growing waits. |

## Updating and uninstalling

**Update:** close the dashboard, make sure no run is active (`py -m solsync status`), then:

```powershell
cd C:\Code\SolutionSync
git pull
```

`config.json`, `state`, `logs` and `inbox` are never touched by Git, and there are no
dependencies to update. If you moved the folder or reinstalled Python, run `install_task.ps1`
again.

> **Downloaded SolutionSync before 28 October 2026?** Back then `config.json` was part of the
> download. Save it first: `Copy-Item config.json config.mine.json`, `git restore config.json`,
> `git pull`, then `Copy-Item config.mine.json config.json -Force`. You only need this once.

**Uninstall.** Your solution repositories, on GitHub and on your PC, are not touched.

```powershell
cd C:\Code\SolutionSync
powershell -ExecutionPolicy Bypass -File scripts\uninstall_task.ps1
cmdkey /delete:SolutionSync-Exercism
```

Then back up `state\` if you want your history, and delete the SolutionSync folder (this
deletes your settings, history, logs and HackerRank export; make sure it isn't one of your
solution repositories). The desktop app is removed from **Settings → Apps**.
