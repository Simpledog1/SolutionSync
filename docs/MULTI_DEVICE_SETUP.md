# Using SolutionSync on two PCs (multi-device mode)

Run SolutionSync on your **home PC and your laptop**, each on its own, with **one shared
upload history and one shared daily limit**. Leave the home PC switched off, take the
laptop anywhere, and it publishes safely. Back home, the home PC already knows what the
laptop uploaded. Neither PC ever uploads a solution the other one already published.

Multi-device mode is **optional**. Without it, SolutionSync works exactly as before on one PC.

---

## Contents

1. [How it works](#1-how-it-works)
2. [What is shared and what stays on each PC](#2-what-is-shared-and-what-stays-on-each-pc)
3. [Set up the shared database (once)](#3-set-up-the-shared-database-once)
4. [Connect your first PC (the one with your history)](#4-connect-your-first-pc-the-one-with-your-history)
5. [Install SolutionSync on the laptop](#5-install-solutionsync-on-the-laptop)
6. [Everyday use on two PCs](#6-everyday-use-on-two-pcs)
7. [When a PC is offline](#7-when-a-pc-is-offline)
8. [Security](#8-security)
9. [Lost, sold or retired device: revoke it](#9-lost-sold-or-retired-device-revoke-it)
10. [Backups](#10-backups)
11. [Troubleshooting](#11-troubleshooting)
12. [Turning multi-device mode off](#12-turning-multi-device-mode-off)

---

## 1. How it works

```
 Home PC ──┐                                   ┌──> GitHub (your two solution repositories)
           ├──> Shared database (Supabase) <───┤        the truth about which files exist
 Laptop ───┘    quota, history, claims, devices └── each PC pushes with its own Git login
```

- **GitHub stays the truth** about which solution files exist. Before uploading, each PC
  reads your repositories on GitHub, exactly as before.
- **A small shared database** (a free [Supabase](https://supabase.com) project, which is
  PostgreSQL) coordinates the two PCs:
  - **The daily limit is counted there**, for both PCs together, in Philippine time. The
    database checks the count and reserves the slots in one locked step, so two PCs can never
    both take the last slot.
  - **Before uploading a solution, a PC claims it there.** The other PC sees the claim and
    leaves that solution alone.
  - **Only one PC runs a live sync at a time.** The PC holds a 90-minute lease. If that PC
    crashes, the lease simply runs out, so the other PC is never blocked for good.
  - **Every upload is recorded with the PC that made it**, so both dashboards show the same
    history.
- **No solution code is stored in the database.** It holds only file paths, content
  fingerprints (SHA-256), commit IDs, statuses and device names.
- **If the shared database can't be reached, a PC does not upload.** It never falls back to
  counting on its own. Scans (dry runs) still work.

Why Supabase: it is real PostgreSQL with transactions and row locks, the free tier is far
more than this needs (a few hundred small rows), and SolutionSync talks to it over HTTPS
with Python's standard library, so there is still nothing to `pip install`.

## 2. What is shared and what stays on each PC

| Shared by all PCs (in the database) | Stays on each PC |
|---|---|
| Daily upload limit and its safety maximum | Folder paths of your repositories (`path`) |
| Which GitHub repositories and branch are used (each PC must match) | `uploads_enabled` (for example, a PC can be scan-only) |
| Exercism track → folder mapping (`language_dirs`) | Dashboard theme |
| Upload history, quota counts, claims in progress | Scheduled task and its time |
| Device names, last check-in, last run | Logs (`logs\`), scan results, HackerRank export (`inbox\`) |
| | **All logins:** Git/GitHub, Exercism token, the device token |

No password, token, cookie or browser session is ever sent to the shared database. Each PC
keeps its own GitHub login (Git Credential Manager) and its own Exercism token (Windows
Credential Manager).

---

## 3. Set up the shared database (once)

You do this once, in your web browser. It is free. You need about 10 minutes.

### 3.1 Create a free Supabase project

1. Go to [supabase.com](https://supabase.com) and click **Start your project**. Sign up (for
   example with your GitHub account).
2. Click **New project** and fill in:
   - **Name:** `solutionsync`
   - **Database password:** click **Generate a password** and save it in your password
     manager. SolutionSync does not need it; you only need it for advanced backups.
   - **Region:** the closest one to you, for example **Southeast Asia (Singapore)**.
   - **Plan:** **Free**.
3. Click **Create new project** and wait until it says the project is ready (1–2 minutes).

> **Free projects pause after about a week without any use.** The daily scheduled runs
> count as use, so this normally never happens. If it does, the dashboard shows
> **Offline**, nothing is uploaded, and you can wake the project with **Restore project**
> on supabase.com.

### 3.2 Create the SolutionSync tables

1. In your project, open **SQL Editor** (in the left menu) and click **New query**.
2. Open [`shared/schema.sql`](../shared/schema.sql) from your SolutionSync folder in Notepad,
   select everything (**Ctrl + A**), copy it, and paste it into the query box.
   (Desktop app users: the file is at `%LOCALAPPDATA%\Programs\SolutionSync\_internal\shared\schema.sql`.)
3. Click **Run**. Success: `Success. No rows returned`.

Running it again later (for example after an update) is safe. It never deletes data. **Run it
again before adding Codeforces**: older versions of the file accepted only HackerRank and
Exercism uploads.

### 3.3 Create one device token per PC

Still in the SQL Editor, run this line (one PC at a time):

```sql
select public.solsync_admin_create_device('Home PC');
```

The result is a long code of letters and numbers: **the device token for that PC.** It is
shown **only once**. Copy it into a temporary Notepad window; you will store it safely in
step 4.3. Then do the same for the laptop:

```sql
select public.solsync_admin_create_device('Laptop');
```

Treat each token like a password: never paste it into a chat, an issue, a file in your
repository or a screenshot.

### 3.4 Copy the project address and public key

1. Open **Project Settings** (the gear in the left menu) → **API Keys**.
2. Copy the **publishable key** (it starts with `sb_publishable_`). If your project only shows
   legacy keys, copy the **anon / public** key instead.
3. Open **Project Settings → Data API** (or **API**) and copy the **Project URL**, which
   looks like `https://abcdefghijklmnop.supabase.co`.

> **Never use the `secret` or `service_role` key in SolutionSync.** That key bypasses all
> protections. SolutionSync only needs the publishable/anon key, which can do nothing on its
> own without a device token (see [Security](#8-security)).

---

## 4. Connect your first PC (the one with your history)

Do this on the PC that already runs SolutionSync (normally the home PC).

### 4.1 Update SolutionSync

```powershell
cd C:\Code\SolutionSync
git pull
```

(Use your own SolutionSync folder.)

### 4.2 Add the shared database to config.json

```powershell
notepad config.json
```

Add a `"shared"` section with the two values from step 3.4. Everything else stays as it is.
Mind the comma after the line before it:

```json
  "hackerrank": {
    "inbox": "inbox/hackerrank"
  },
  "shared": {
    "url": "https://YOUR-PROJECT-REF.supabase.co",
    "key": "sb_publishable_YOUR-PUBLISHABLE-KEY"
  }
}
```

### 4.3 Store this PC's device token

Run this command, paste the **Home PC** token from step 3.3 at the `Password:` prompt
(nothing appears while you paste), and press **Enter**:

```powershell
cmdkey /generic:SolutionSync-Device /user:device /pass
```

Success: `CMDKEY: Credential added successfully.` Then close the Notepad window holding
the token without saving it.

### 4.4 Copy your existing history to the shared database

```powershell
py -m solsync shared migrate
```

This:

1. saves a backup copy of your local database (`state\solsync-before-migration-<time>.db`);
2. copies every upload record from this PC into the shared database, labelled with this PC;
3. sets the shared daily limit and repositories from this PC's `config.json` (only the first
   time, while the shared settings are still new);
4. compares local and shared records and prints `Verified: every local record is in the
   shared database.`

Your local database is **not** changed or deleted. Running `migrate` again is safe: records
already copied are skipped (`0 new file record(s)`). Already-uploaded solutions never become
"missing" because of the migration: whether a file exists is always decided by GitHub.

### 4.5 Check it

```powershell
py -m solsync shared status
py -m solsync check
```

`shared status` shows `Connected to https://… as 'Home PC'`, today's shared count and both
registered devices (the laptop shows `last seen never` until it connects).
`check` now ends with `[shared] ok: connected as 'Home PC', …`.

The scheduled task needs no change: it reads the same `config.json`.

---

## 5. Install SolutionSync on the laptop

The laptop needs nothing from the home PC: no copied database, no network share. It only
needs internet access.

### 5.1 Install Python and Git

1. Install **Python 3.10 or newer** from [python.org/downloads/windows](https://www.python.org/downloads/windows/).
2. Install **Git for Windows** from [git-scm.com/download/win](https://git-scm.com/download/win)
   (the default options are fine).
3. Open a **new** PowerShell window and check both:

   ```powershell
   py --version
   git --version
   ```

   (Use `py`, not `python`; see [Getting started](GETTING_STARTED.md#1-check-what-you-need).)

### 5.2 Download SolutionSync and your two solution repositories

```powershell
New-Item -ItemType Directory -Force C:\Code
cd C:\Code
git clone https://github.com/Simpledog1/SolutionSync.git
git clone https://github.com/Simpledog1/HackerRank-Problems.git
git clone https://github.com/Simpledog1/Exercism-Problems.git
```

### 5.3 Virtual environment and dependencies: none needed

SolutionSync uses only Python's standard library, so there is **no virtual environment to
create and nothing to install**. Check that it starts:

```powershell
cd C:\Code\SolutionSync
py -m solsync --help
```

(The desktop app works too: install it as described in [DESKTOP.md](DESKTOP.md). Its data
folder is `%APPDATA%\SolutionSync`, and its commands are run as
`& "$env:LOCALAPPDATA\Programs\SolutionSync\SolutionSync.exe" shared status | Out-Host`.)

### 5.4 Git identity and GitHub sign-in (this laptop's own login)

```powershell
git config --global user.name "Your Name"
git config --global user.email "you@example.com"
git -C C:\Code\HackerRank-Problems push --dry-run
git -C C:\Code\Exercism-Problems push --dry-run
```

Sign in when the GitHub window appears. Success: `Everything up-to-date`.

### 5.5 config.json for the laptop

```powershell
cd C:\Code\SolutionSync
Copy-Item config.example.json config.json
notepad config.json
```

Set it up like the home PC's:

- `repos.*.path`: the laptop's folders, for example `C:/Code/HackerRank-Problems` and
  `C:/Code/Exercism-Problems`;
- `repos.*.remote_url` and `branch`: **exactly the same as on the home PC**. A PC pointed at
  different repositories is refused;
- the same `"shared"` section as in step 4.2;
- `"uploads_enabled": false` for now.

The daily limit and the Exercism `language_dirs` come from the shared database automatically.

### 5.6 Store the laptop's own logins

1. **Device token:** paste the **Laptop** token from step 3.3:

   ```powershell
   cmdkey /generic:SolutionSync-Device /user:device /pass
   ```

   Lost the token? Create a new device in the SQL Editor (for example
   `select public.solsync_admin_create_device('Laptop 2');`) and revoke the old one
   ([section 9](#9-lost-sold-or-retired-device-revoke-it)).
2. **Exercism token**, from [exercism.org/settings/api_cli](https://exercism.org/settings/api_cli):

   ```powershell
   cmdkey /generic:SolutionSync-Exercism /user:exercism /pass
   ```

3. **HackerRank export:** each PC reads its own `inbox\hackerrank` folder. Download a
   HackerRank export on the laptop ([HackerRank guide](platforms/HACKERRANK.md#connect-your-account)) or copy the newest export file from the
   home PC, and put it in `C:\Code\SolutionSync\inbox\hackerrank`.

### 5.7 Health check

```powershell
py -m solsync check
py -m solsync shared status
```

Success: every repository `OK`, every platform `ok`, `[shared] ok: connected as 'Laptop'`,
and `shared status` lists **Home PC** and **Laptop**.

### 5.8 Safe first scan

```powershell
py -m solsync run --dry-run
```

This changes nothing. Solutions the home PC already published show as `already_present`
(counted in `Counts:`). The `Quota:` line shows the **shared** count for today.

### 5.9 Allow uploads and schedule it (optional)

Set `"uploads_enabled": true` in `config.json`, then, if you want the laptop to run daily
by itself too:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install_task.ps1 -Time 06:00
```

Both PCs may have a scheduled task, even at the same time of day: only one runs a live sync
at a time, and the other reports `skipped: Home PC is running a sync right now` (exit code 3)
and catches up on its next start. Each PC's scheduled task is its own; pausing it on one PC
does not touch the other.

---

## 6. Everyday use on two PCs

- **Dashboard:** `py -m solsync dashboard` on either PC. The sidebar shows the sync state
  under the automation flag:

  | Shows | Meaning |
  |---|---|
  | **Synced** | Connected and up to date. |
  | **Syncing** | A PC (named there) is running a live sync right now. |
  | **Delayed** | The last request failed, but the last success was under 10 minutes ago. |
  | **Offline** | The shared database can't be reached. This PC won't upload; the page shows the last confirmed numbers. |

- **Settings → Devices** lists every registered PC with **Active now** (checked in within 2
  minutes), **Seen today 6:01 AM** (its last real check-in) or **Not seen since …** (more than
  a day ago). It also shows each PC's last run, uploads in progress (and which PC is doing
  them) and the recent uploads with the PC that made them. Rename this PC there too, or with
  `py -m solsync shared rename "Travel laptop"`.
- **Daily limit:** change it on either PC (Dashboard → Settings). It applies to both at once.
  If both PCs change it at the same moment, the second save is refused with "The limit was
  just changed on …" instead of silently overwriting the first.
- **A solution being uploaded by the other PC** shows as waiting, with the note
  `Home PC is already uploading this solution`. Nothing for you to do.

**How the shared quota behaves** (same rules as on one PC, now for both together):

| Situation | Effect on today's shared count |
|---|---|
| Home PC uploads 2, laptop uploads 1 | 3 used, 1 left for either PC |
| A scan or dry run | none |
| A solution already on GitHub | none |
| An upload that fails before reaching GitHub | its slot is freed again |
| A retry of the same upload, or a lost reply repeated | counted once |
| The limit is lowered below today's count | nothing undone; no more uploads today |
| The limit is set to 0 | no new uploads on any PC |
| Midnight in Manila (UTC+8) | the count starts again; the database decides the date, not the PCs' clocks |

## 7. When a PC is offline

- **No internet or Supabase unreachable:** live runs stop before uploading anything
  (`… no uploads were attempted`, exit code 2). Scans still run and say
  `shared service unavailable … this scan shows this device's data only`. Logs keep being
  written locally.
- **Back online:** the next run fetches the latest shared state and GitHub, finishes or
  checks any of its own unfinished uploads against GitHub, and never repeats a completed one.
- **GitHub accepted a push but the reply to the database was lost:** the upload stays
  "committed" in the database until that PC runs again. It then sees the commit on GitHub and
  records it as published, without pushing again. The other PC sees the file on GitHub
  meanwhile and does not upload it.
- **A PC crashed in the middle of a run:** its lease and any unconfirmed claims expire after
  90 minutes, and the other PC can continue. When the crashed PC comes back, it cleans up
  anything it had only half-written locally.

---

## 8. Security

- **Tables are private.** They live in the database schema `solsync`, which the public API
  can't reach, and Row Level Security is on with no access rules, so direct table access is
  refused for the public key.
- **Devices can only call a fixed set of functions** (`public.solsync_*`). Each call must
  carry that device's token. The database stores only the token's SHA-256 fingerprint, never
  the token itself.
- **Admin functions** (create or revoke a device, release a stuck claim) are not callable
  through the API at all. They run only in the SQL Editor, which requires your Supabase login.
- **What each key can do:**
  - the **publishable / anon key** in `config.json` alone can do nothing;
  - the **device token** (Windows Credential Manager) lets one PC use the functions above;
  - the **secret / service_role key** is never needed. Don't put it anywhere.
- **Tokens stay out of files and logs.** The device token is read from Windows Credential
  Manager and never printed or logged. `config.json` holds only the URL and the public key.
- **Each PC keeps its own GitHub and Exercism logins.** They are never shared.
- **HTTPS only:** `config.json` accepts only an `https://` address.

## 9. Lost, sold or retired device: revoke it

1. In Supabase → **SQL Editor**, run (with that device's name):

   ```sql
   select public.solsync_admin_revoke_device('Laptop');
   ```

   That PC's token stops working immediately. Its upload history stays (it really happened);
   only its access ends. Revoking never deletes another device's data.
2. If the PC was lost or stolen, also revoke its **GitHub** access at
   [github.com/settings/applications](https://github.com/settings/applications) (Git
   Credential Manager) and generate a new **Exercism** token, then store the new Exercism
   token on your remaining PC.
3. To add a replacement PC, create a new device with a new name (step 3.3).

## 10. Backups

- **Before migration,** `shared migrate` saves a backup copy of the local database
  automatically.
- **Shared data:** in the SQL Editor, run each of these and use **Export → CSV** on the
  result. Keep the files somewhere safe.

  ```sql
  select * from solsync.uploads order by id;
  select id, name, created_at, revoked_at, last_seen, last_run_at, last_run_status from solsync.devices;
  select * from solsync.settings;
  ```

- **If the shared data were ever lost:** run `shared/schema.sql` again in a new project,
  create devices, and run `py -m solsync shared migrate` on the home PC. This brings back its
  history from before multi-device mode. Nothing can be uploaded twice even with missing
  history, because GitHub is checked before every upload. Only the dashboard history and that
  day's count would be incomplete.

## 11. Troubleshooting

| Message | Cause and fix |
|---|---|
| `this device is not authorized (token missing, wrong or revoked)` | Store the right token again (step 4.3 or 5.6). If it was revoked, create a new device (step 3.3). |
| `no device token in Windows Credential Manager` | Run the `cmdkey /generic:SolutionSync-Device …` command (step 4.3). |
| `the shared service refused the request (HTTP 401)` | Wrong `key` in `config.json`. Copy the publishable/anon key again (step 3.4). |
| `shared service unreachable` | No internet, a wrong `url`, or the Supabase project is paused. Open supabase.com and check the project. Nothing is uploaded meanwhile. |
| `shared service error (HTTP 404)` | The tables or functions are missing or outdated. Run `shared/schema.sql` again (step 3.2). |
| `skipped: Home PC is running a sync right now` | Normal. The other PC is syncing; this one tries again at its next start. |
| `… this device uses <url> but the shared setup uses <url>; fix config.json` | This PC points to different repositories. Make `remote_url` and `branch` match the home PC. |
| `Home PC is already uploading this solution (committed)` and it stays like that for days | The home PC committed it but couldn't push and hasn't run since. Start SolutionSync on the home PC once. If that PC is gone for good, check whether the file is on GitHub, then in the SQL Editor run `select public.solsync_admin_release_claim('<item key>', 'verified');` if it is there, or `…, 'failed');` if it is not. |
| `a local commit was made for an upload whose claim expired` | Rare: a run was interrupted for over 90 minutes after committing. In that repository, check `git log origin/main..main`; if the solution is already on GitHub (uploaded by the other PC), remove your extra local commit yourself (for example `git reset --keep origin/main`, which keeps uncommitted work). |
| `config.json problem: shared.url must be the https:// address …` | Copy the Project URL exactly (step 3.4). |

Logs: `logs\solsync.log` on each PC (never contains tokens).

## 12. Turning multi-device mode off

Remove the `"shared"` section from `config.json`. That PC then works alone again, with its
local database and the limit in its own `config.json`. Uploads made in shared mode are
not in its local history, but they are on GitHub, so nothing is uploaded twice. To also
remove the device token: `cmdkey /delete:SolutionSync-Device`.
