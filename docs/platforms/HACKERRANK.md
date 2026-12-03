# HackerRank

SolutionSync uploads the HackerRank challenges you solved with **full marks**, using the code
you submitted, into one GitHub repository (for example `HackerRank-Problems`).

## How it gets your solutions

HackerRank has no API for your submitted code. Instead, SolutionSync reads the **account data
export** that HackerRank lets you download from your settings. It never logs in to HackerRank,
opens its website or sends it anything: it only reads the export file on your PC.

A submission counts as solved when the export shows a full score (`1.0`). Attempts in
`python3`/`pypy3` (or different Java versions) of the same challenge are treated as one
solution.

**Supported:** the **Python**, **Java**, **Problem Solving** (Algorithms, Data Structures) and
**30 Days of Code** sections, in Python or Java. Anything else is listed for review
(`needs_review`) and never uploaded.

## Prerequisites

- A HackerRank account with solved challenges.
- A GitHub repository for them, cloned on your PC, with at least one commit.
- SolutionSync installed and `config.json` created ([Getting started](../GETTING_STARTED.md)).

## Repository configuration

In `config.json`, under `repos.hackerrank`:

```json
"hackerrank": {
  "path": "C:/Code/HackerRank-Problems",
  "remote_url": "https://github.com/YOUR-USERNAME/HackerRank-Problems.git",
  "branch": "main"
}
```

The export folder is set by `hackerrank.inbox` (default `inbox/hackerrank`, relative to the
SolutionSync folder). See [Configuration](../CONFIGURATION.md) for every setting.

## Connect your account

1. On hackerrank.com, click your profile picture → **Settings** → **Export Data** →
   **Create new archive**.
2. When it is ready, click **Download**. HackerRank allows one new archive every 24 hours.
3. Create the inbox folder and open it:

   ```powershell
   New-Item -ItemType Directory -Force C:\Code\SolutionSync\inbox\hackerrank
   explorer C:\Code\SolutionSync\inbox\hackerrank
   ```

4. Move the downloaded file (`.json`, `.zip` or `.gz`) into that folder. If there are several,
   the newest one is used.
5. Check that it was understood:

   ```powershell
   py -m solsync inspect-export
   ```

   This shows only the *structure* of the file (key names and types), never your code. The
   last line should look like `Reader result: 231 submission records, 137 accepted solutions`.

**Repeat steps 1–4 whenever you solve new HackerRank problems.** The export does not update
itself.

## Scan and publish

- **Scan:** `py -m solsync run --dry-run`, or **Scan solutions** in the dashboard. Nothing is
  uploaded.
- **Publish:** `py -m solsync run`, **Run sync** in the dashboard, or the scheduled daily run.
  Uploads need `"uploads_enabled": true` and a free slot in the daily limit, which HackerRank
  and Exercism share and take turns using.

## Where files go

`<Section (Language)>/<Challenge name>/<file>`. The language is left out when it matches the
section. Python solutions are saved as `1.py`, Java as `Solution.java`.

| HackerRank section | Python | Java |
|---|---|---|
| Python | `Python/<name>/1.py` | n/a |
| Java | n/a | `Java/<name>/Solution.java` |
| Problem Solving (Algorithms, Data Structures) | `Problem Solving (Python)/<name>/1.py` | `Problem Solving (Java)/<name>/Solution.java` |
| 30 Days of Code | `30 Days of Code (Python)/<name>/1.py` | `30 Days of Code (Java)/<name>/Solution.java` |

The export doesn't say which section a challenge belongs to, so SolutionSync looks it up in
`solsync\hackerrank_sections.json`. If HackerRank adds challenges, refresh that file with
`py scripts\build_hackerrank_sections.py`.

## Duplicate detection

Nothing is uploaded twice and nothing is overwritten. A solution counts as already on GitHub
when:

1. the **same code** is anywhere in the repository, under any name (compared by Git's content
   hash, with both Windows and Unix line endings); or
2. a **folder with the same challenge name** exists in its section, ignoring case, spaces and
   punctuation. A different file there is treated as your own revision and left alone.

If the destination path is taken by different content the item becomes `conflict`; if several
folders match it becomes `ambiguous_match`. Both are reported and never touched.

## Limitations

- Only full-score submissions in the supported sections and in Python or Java.
- The export must be downloaded by hand, at most once a day.
- If only the challenge's URL slug is known (not its title), the item waits as `needs_review`,
  because a folder under a different name can't be ruled out.
- HackerRank doesn't document its export format. If it changes, the reader refuses to guess;
  see [Troubleshooting → HackerRank export problems](../TROUBLESHOOTING.md#hackerrank-export-problems).

## Common errors

| Message | Fix |
|---|---|
| `no export file in ...inbox\hackerrank` | Download an export and put it in the inbox folder (above). |
| `export unreadable`, `0 accepted solutions` | Run `py -m solsync inspect-export`; see [Troubleshooting](../TROUBLESHOOTING.md#hackerrank-export-problems). |
| `needs_review: no folder rule: section unknown...` | The challenge isn't in a supported section, or the sections file is out of date. |

## Check that it works

```powershell
py -m solsync check
```

shows `[hackerrank] platform: ok (export <file name>) (N completed found)`. After a real run,
the dashboard's **Solutions** page lists HackerRank items as **Published**, each with a link
to the file on GitHub.
