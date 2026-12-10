# Local inbox

The local inbox uploads solutions **you saved yourself**, from any platform SolutionSync can't
read directly (LeetCode, AtCoder, [Codewars](CODEWARS.md), a course, a book), into one GitHub repository (for
example `More-Problems`). It is **optional**: it takes part only when `repos.inbox` is in
`config.json`.

## How it gets your solutions

It reads a folder on your PC, nothing else. It never logs in to a website, downloads anything,
or moves, changes or deletes your files. Because SolutionSync can't check a verdict here,
**everything you put in the inbox counts as solved**: only save code you want on GitHub.

## Prerequisites

- A GitHub repository for these solutions, cloned on your PC, with at least one commit.
- SolutionSync installed and `config.json` created ([Getting started](../GETTING_STARTED.md)).

## Repository configuration

In `config.json`, add an `inbox` entry under `repos`:

```json
"repos": {
  "hackerrank": { "...": "as before" },
  "exercism": { "...": "as before" },
  "inbox": {
    "path": "C:/Code/More-Problems",
    "remote_url": "https://github.com/YOUR-USERNAME/More-Problems.git",
    "branch": "main"
  }
}
```

The inbox folder is set by `inbox.folder` (default `inbox/solutions`, relative to the
SolutionSync folder). See [Configuration](../CONFIGURATION.md) for every setting.

## Save a solution

1. Create the inbox folder and open it:

   ```powershell
   New-Item -ItemType Directory -Force C:\Code\SolutionSync\inbox\solutions
   explorer C:\Code\SolutionSync\inbox\solutions
   ```

2. Make **one folder per platform**, for example `LeetCode`. Its name becomes the top folder in
   your repository.
3. Inside it, save each solution in one of two ways:

   ```text
   inbox/solutions/
     LeetCode/
       Two Sum.py                one file: named after the problem
       Merge Intervals/          or a folder, for several files
         merge.py
         solution.json           optional details (below)
   ```

   - **One file** named after the problem, with the language's extension. `Two Sum.py` is
     uploaded as `LeetCode/Two Sum/two_sum.py`.
   - **A folder** named after the problem, holding the solution's files (at most 10, no
     subfolders). File names keep their own names, so use plain ones such as `merge.py` or
     `Main.java`.

4. Optionally, add a `solution.json` to a solution folder. It is never uploaded:

   ```json
   {
     "title": "ABC300 A - N-choice question",
     "url": "https://atcoder.jp/contests/abc300/tasks/abc300_a",
     "completed_at": "2026-11-01"
   }
   ```

   `title` replaces the folder name on GitHub, `url` goes into the commit message, and
   `completed_at` orders the queue (otherwise the file's modified time is used).

Leave the files in the inbox after they are uploaded: SolutionSync recognises them as already on
GitHub and does nothing. Deleting them later is fine too.

## Scan and publish

- **Scan:** `py -m solsync run --dry-run`, or **Scan solutions** in the dashboard. Nothing is
  uploaded.
- **Publish:** `py -m solsync run`, **Run sync** in the dashboard, or the scheduled daily run.
  Uploads need `"uploads_enabled": true` and a free slot in the daily limit, which all your
  platforms share and take turns using. A solution with several files is never split across
  days.

## Where files go

`<Platform folder>/<Problem name>/<files>`:

```text
More-Problems/
  LeetCode/
    Two Sum/two_sum.py
    Merge Intervals/merge.py
  AtCoder/
    ABC300 A - N-choice question/main.cpp
```

## Duplicate detection

Nothing is uploaded twice and nothing is overwritten. A solution counts as already on GitHub
when:

1. the **same code** is anywhere in the repository, under any name (compared by Git's content
   hash, with both Windows and Unix line endings); or
2. a **folder with the same problem name** exists in its platform folder, ignoring case, spaces
   and punctuation (`two-sum` matches `Two Sum`). A different file there is treated as your own
   revision and left alone.

If the destination path is taken by different content the item becomes `conflict`; if several
folders match it becomes `ambiguous_match`. Both are reported and never touched.

## Limitations

- Nothing checks that the code was accepted; that is up to you.
- Files are checked before upload like every other platform's: text only, at most 200 KB,
  Python must parse, and anything that looks like a password, token or private key is held for
  review (`needs_review`).
- File names inside a solution folder must be plain (letters, digits, `_`, `.`, `-`, no
  spaces); otherwise the solution waits as `needs_review`.

## Common errors

| Message | Fix |
|---|---|
| `no inbox folder at ...` | Create the folder (above). |
| `'x' is not inside a platform folder; ignored` | Move the file into a platform folder such as `LeetCode`. |
| `no file extension, so the language is unknown; ignored` | Rename the file with its extension, for example `.py`. |
| `subfolders inside a solution are not supported; ignored` | Put a solution's files side by side in one folder. |
| `solution.json unreadable` | Fix the JSON (an online JSON checker helps), or delete the file. |
| `needs_review: unsafe file name ...` | Rename the file without spaces or special characters. |

Notes like these appear as warnings in the dashboard's activity log; the rest of the inbox is
still processed.

## Check that it works

```powershell
py -m solsync check
```

shows `[inbox] platform: ok (inbox folder read) (N completed found)`, followed by a `note:` line
for anything ignored.
