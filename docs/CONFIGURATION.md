# Configuration

All settings live in `config.json` in the SolutionSync folder (create it from
`config.example.json`; see [Getting started](GETTING_STARTED.md#5-create-configjson)). Every
run and every dashboard refresh reads the file again, so **no restart is needed** after a
change. It never contains passwords or tokens.

## Settings

| Setting | What it controls | Default | Allowed values | Change it in |
|---|---|---|---|---|
| `daily_limit` | Most new files uploaded per Manila day, all platforms combined | `4` | Whole number, 0 to `max_daily_limit` | Dashboard → Settings, or `config.json` |
| `max_daily_limit` | Safety maximum for `daily_limit` (not in the template; add it to change it) | `20` | Whole number, 1 to 100 | `config.json` |
| `uploads_enabled` | `false`: every run is a dry run. `true`: runs may commit and push | `false` in the template | `true` / `false` | `config.json` |
| `max_downloads_per_run` | Exercism solutions downloaded per run | `10` | Whole number | `config.json` |
| `repos.<platform>.path` | Your local solution repository; must be outside the SolutionSync folder | required | A folder path with `/` | `config.json` |
| `repos.<platform>.remote_url` | The only GitHub URL SolutionSync will push to | required | Your repository's URL | `config.json` |
| `repos.<platform>.branch` | Branch to upload to | `main` | An existing branch | `config.json` |
| `repos.exercism.language_dirs` | Exercism track → top folder in your repository ([details](platforms/EXERCISM.md#repository-configuration)) | `{"python": "Python", "dart": "Dart"}` in the template | Track names as in Exercism URLs | `config.json` |
| `repos.codeforces.language_dirs` | Codeforces language family → top folder ([details](platforms/CODEFORCES.md#repository-configuration)) | none | Families such as `cpp`, `python`, `java` | `config.json` |
| `codeforces.handle` | Your Codeforces handle; required when `repos.codeforces` is set | not set | Your handle | `config.json` |
| `codeforces.credential_target` | Credential Manager entry holding your Codeforces API key (user name) and secret (password) | `SolutionSync-Codeforces` | Any name you stored with `cmdkey` | `config.json` |
| `codewars.username` | Your Codewars user name; when set, the inbox's `Codewars` folder is checked against your completed katas and uses their real names ([guide](platforms/CODEWARS.md)) | not set (no check) | Your Codewars profile name | `config.json` |
| `inbox.folder` | Folder for solutions you save yourself; used when `repos.inbox` is set ([guide](platforms/INBOX.md)) | `inbox/solutions` | A folder path | `config.json` |
| `exercism.credential_target` | Credential Manager entry holding your Exercism token | `SolutionSync-Exercism` | Any name you stored with `cmdkey` | `config.json` |
| `exercism.api_base` | Exercism API address; leave as is | `https://api.exercism.org` | | `config.json` |
| `hackerrank.inbox` | Folder for your HackerRank export (relative to the SolutionSync folder, or a full path) | `inbox/hackerrank` | A folder path | `config.json` |
| `readme.enabled` | Keep a generated totals section in each solution repository's `README.md` ([details](USAGE.md#the-generated-readme)) | `false` | `true` / `false`; anything but `true` means off | `config.json` |
| `theme` | Dashboard colors | `harbor` | `harbor`, `midnight`, `paper`, `forest`; anything else means `harbor` | Dashboard → Settings → Theme |
| `shared.url`, `shared.key` | Optional multi-device mode: your Supabase project address and its publishable key. While set, the daily limit is the shared one | not set | An `https://` address and the publishable/anon key, never the secret key | `config.json` ([guide](MULTI_DEVICE_SETUP.md)) |

`<platform>` is `hackerrank`, `exercism`, `codeforces` or `inbox`. The HackerRank and Exercism
repositories must be filled in, even if you use only one of them. Codeforces and the local inbox
are optional: leave `repos.codeforces` or `repos.inbox` out and they are never used
([Codeforces](platforms/CODEFORCES.md), [local inbox](platforms/INBOX.md)).

**Advanced:** the environment variable `SOLSYNC_HOME` makes SolutionSync use another folder for
`config.json`, `state`, `logs` and `inbox`
([details](DESKTOP.md#first-launch-where-your-data-lives)). Most people never need it.

## Your data, privacy and security

**Where data is stored** (the SolutionSync folder, or the folder set by `SOLSYNC_HOME`):

| File or folder | Contains |
|---|---|
| `config.json` | Your settings. No secrets. |
| `state\solsync.db` | Upload history, daily counts and each solution's status. |
| `state\last_run.json`, `state\last_dry_run.json` | Summary of the last real run and the last dry run. |
| `logs\solsync.log` | Activity log, kept to about 6 files of 1 MB each. |
| `inbox\hackerrank\` | Your HackerRank export (personal data). |

All of these are excluded from Git by `.gitignore`, so they can't be committed by accident.

**Credentials.** Your Exercism token is stored in Windows Credential Manager, tied to your
Windows account, and your GitHub login by Git Credential Manager. Neither is written to any
SolutionSync file or log, and the scheduled task stores no password.

**What is sent where.**

- **Exercism:** your token, plus requests for your solution list and solution files.
- **GitHub:** the new solution files, pushed by Git under your Git name and email. Dry runs may
  also read your repository's public file list through GitHub's API.
- **HackerRank:** nothing. Only the export file on your PC is read.
- Nothing else: no analytics, no other services (multi-device mode adds your own Supabase
  project).

**Secrets in solutions.** Uploaded files are checked for anything that looks like a password or
key; matches are held back as `needs_review`.

**Backup.** With the dashboard closed and no run active, copy `config.json` and the `state`
folder somewhere safe. Restore by copying them back.
