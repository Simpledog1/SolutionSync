# Troubleshooting

**Start here.** These show what went wrong without changing anything:

```powershell
cd C:\Code\SolutionSync   # wherever you put the SolutionSync folder
py -m solsync status
Get-Content logs\solsync.log -Tail 50
```

Then find the message below. The desktop app has its own
[troubleshooting section](DESKTOP.md#troubleshooting), and so does
[multi-device mode](MULTI_DEVICE_SETUP.md#11-troubleshooting).

- [Setup and configuration](#setup-and-configuration)
- [GitHub and Git](#github-and-git)
- [Exercism token problems](#exercism-token-problems)
- [HackerRank export problems](#hackerrank-export-problems)
- [Solutions and uploads](#solutions-and-uploads)
- [Dashboard and scheduled task](#dashboard-and-scheduled-task)

## Setup and configuration

**`py` is not recognized.** Python isn't installed, or was installed without the `py` launcher.
Install it from [python.org](https://www.python.org/downloads/windows/), then open a new
PowerShell window. Don't switch to `python`
([why](GETTING_STARTED.md#1-check-what-you-need)).

**`git` is not recognized, or statuses say "Git was not found".** Install
[Git for Windows](https://git-scm.com/download/win), open a new PowerShell window, then run
`py -m solsync check`.

**`No module named solsync`.** You aren't in the SolutionSync folder. `cd` into it and run the
command again.

**`Config error: Cannot read ...config.json` or a JSON error.** `config.json` is missing or has a
typo (a missing comma or quote, or a single `\` in a path). The message names the line and
column. Fix it in Notepad, using `/` in paths, or start again from the template with
`Copy-Item config.example.json config.json -Force` (this replaces your settings).

**`Solution repos must live outside the automation project`.** A `path` points inside the
SolutionSync folder. Clone the repository next to it (for example `C:\Code\HackerRank-Problems`)
and update `path`.

**`repo:` shows `is not a Git repository`, `origin is ..., expected ...` or `current branch is ...`.**
`path` points to the wrong folder, `remote_url` differs from the repository's real URL, or the
repository is on another branch. Check with `git -C <repo folder> remote -v` and
`git -C <repo folder> status`, then correct `config.json` or switch back with
`git -C <repo folder> switch main`. `py -m solsync check` should then show `repo: OK`.

## GitHub and Git

**Sign-in fails, `cannot reach GitHub`, `Permission denied` or `403`.** Git isn't signed in, the
saved login expired, you have no write access, or there is no internet. Run
`git -C <repo folder> push --dry-run` and sign in when the window appears. If an old login is
stuck, open **Credential Manager** (Start menu) → **Windows Credentials**, remove the
`git:https://github.com` entry, and run the command again. Success prints `Everything up-to-date`.

**"local branch has unpushed commits not made by this tool".** You have commits in that
repository that you haven't pushed. SolutionSync never pushes commits it didn't make. Push them
yourself (`git push` in that repository) or decide what to do with them; the next run continues
normally.

**"local and GitHub histories have diverged".** GitHub has commits you don't have, *and* you
have local commits GitHub doesn't have. SolutionSync never merges, rebases or forces anything.
In that repository, look with `git status` and `git log --oneline --graph --all -15`, then pull
and resolve as you normally would. If an automation commit is involved, `py -m solsync status`
shows it as an unfinished upload, and the next run continues once the histories line up.

**"repository check failed: ... merge --ff-only failed".** GitHub has new commits, but
fast-forwarding would overwrite a file you're editing. Commit or save your edit, then run
`git pull` yourself.

## Exercism token problems

**`No Exercism token in Windows Credential Manager entry ...`.** The token was never stored.
See [Exercism → Connect your account](platforms/EXERCISM.md#connect-your-account).

**`Exercism rejected the token (HTTP 401/403)`.** The token was regenerated or revoked. Copy the
current one from [exercism.org/settings/api_cli](https://exercism.org/settings/api_cli) and
store it again (this replaces the old one):

```powershell
cmdkey /generic:SolutionSync-Exercism /user:exercism /pass
py -m solsync check
```

After an authentication error SolutionSync stops calling Exercism for the rest of that run, so
a bad token never floods the site.

**`Exercism's website blocked an automated request (HTTP 403)`.** A website bot-check answered
instead of the API. Let the next run retry; never try to get around it.

## HackerRank export problems

**`no export file in ...inbox\hackerrank`.** Download a new export; see
[HackerRank → Connect your account](platforms/HACKERRANK.md#connect-your-account).

**`export unreadable`, `0 accepted solutions` or `format may differ`.** HackerRank doesn't
document its export, so the reader looks for records with code, a challenge name or slug, a
language and proof of a full score, and refuses to guess otherwise. Run:

```powershell
py -m solsync inspect-export
```

It lists only key names, such as `doc0.submissions[].code: str`, never your code. If HackerRank
renamed the keys, add the new names to the lists at the top of `solsync\hackerrank_source.py`
(`CODE_KEYS`, `SLUG_KEYS`, `NAME_KEYS`, `LANG_KEYS`, `STATUS_KEYS`), then run the tests and a
dry run.

## Solutions and uploads

**A solution shows as Ready to publish or Needs you, but it is on GitHub (or the reverse).** Your copy is in a different
folder with different code, or GitHub couldn't be reached (then it reads **Unable to Verify**,
never as not on GitHub). Open the solution on the dashboard's **Solutions** page to see the exact paths
compared, and run `git -C <repo folder> pull` so your local copy is current. SolutionSync never
moves or renames files; move them yourself if needed, then click **Refresh GitHub status**.

**`upload_failed` / "A push failed".** Usually no internet or a sign-in problem during the
push. Nothing to do: the commit stays in your local repository, and the next run checks GitHub
first (in case the push did go through), then pushes again. `py -m solsync status` lists it
under "Unfinished upload".

**`conflict` or `ambiguous_match`.** Something else is at the destination, or several folders
could match, and SolutionSync refuses to guess. Look at the paths in the note; move or rename
things yourself if you want it uploaded.

**`needs_review`.** Read the note:

- **"syntax error":** the code may be truncated or written for an old Python version.
- **"may contain a secret":** check the file before uploading it yourself.
- **"no folder convention for language":** add that Exercism track to `language_dirs`
  ([how](platforms/EXERCISM.md#repository-configuration)).
- **"no folder rule: section unknown...":** a HackerRank challenge outside the supported
  sections ([details](platforms/HACKERRANK.md#how-it-gets-your-solutions)).

**A failed item keeps waiting.** Failed downloads are retried with growing waits, at most 5
times. To retry now: `py -m solsync reset-item exercism:python/bob` (use the item's key).

**Nothing uploads: `daily quota reached`.** Today's limit is used up (normal), or `daily_limit`
is `0`. Wait for midnight Manila time, or raise the limit under Dashboard → Settings.

**Nothing uploads, and the run says `dry-run (uploads_enabled is false)`.** Set
`"uploads_enabled": true` in `config.json`.

## Dashboard and scheduled task

**The dashboard doesn't open, or the port is in use.** Open **http://127.0.0.1:8765** yourself.
`WinError 10013` or `WinError 10048` means another program, perhaps an open SolutionSync window,
uses the port: use that one, or run `py -m solsync dashboard --port 8766`. Closing the
PowerShell window stops the dashboard.

**A scan is slow.** Scans and GitHub refreshes can take a minute or two and run in the
background; the page stays usable. A second one can't start until the first finishes.

**The scheduled task didn't run.** Check with `Get-ScheduledTaskInfo -TaskName "SolutionSync Daily"`
and `Get-ScheduledTask -TaskName "SolutionSync Daily"` (State `Disabled` means paused). The task
runs only while you're signed in to Windows, catches up 5 minutes after you sign in or unlock,
and doesn't wake a sleeping PC. Resume it from the dashboard or with
`Enable-ScheduledTask -TaskName "SolutionSync Daily"`, or create it again with `install_task.ps1`
(also needed after moving the folder or reinstalling Python). `LastTaskResult` uses the
[exit codes](USAGE.md#commands).

**Exit code `3` / "Another sync run is already in progress".** Two runs started at the same
moment, for example the task and a dashboard button. Only one runs, by design.
