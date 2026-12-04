# Codeforces

SolutionSync uploads the Codeforces problems you solved with an **Accepted** verdict, using the
code you submitted, into one GitHub repository (for example `Codeforces-Problems`). Codeforces
is **optional**: it takes part only when `repos.codeforces` is in `config.json`.

## How it gets your solutions

SolutionSync uses the official Codeforces API (`codeforces.com/api`), method `user.status`, with
`includeSources=true`. Codeforces documents that this option "is only available when requested
for your own account", so every request is signed with **your own API key**, as described on
[codeforces.com/apiHelp](https://codeforces.com/apiHelp) (a SHA-512 signature and the current
time). It never logs in to the website or reads its pages.

- Only submissions with the verdict `OK` (Accepted) count. Wrong answers, partial scores,
  compilation errors and anything still being judged are ignored.
- Only submissions where your handle is one of the authors count.
- If you solved a problem several times in one language, the **newest** accepted submission is
  used. The same problem in two languages (C++ and Python, say) is two solutions.
- Codeforces allows one API call every two seconds. SolutionSync waits 2.5 seconds between
  calls and reads your submissions in pages of 500, so a large history takes a few seconds.
- The key and secret are only ever sent to `codeforces.com`, and the secret itself is never
  sent: only the signature made with it.

The API's documentation does not list the field that carries the code. SolutionSync reads it
as `source`; if Codeforces sends no code for a submission, that solution is listed as
`missing_source` and nothing is uploaded for it.

## Prerequisites

- A Codeforces account with accepted submissions.
- A GitHub repository for them, cloned on your PC, with at least one commit.
- SolutionSync installed and `config.json` created ([Getting started](../GETTING_STARTED.md)).

## Repository configuration

In `config.json`, add a `codeforces` entry under `repos`, and your handle:

```json
"repos": {
  "hackerrank": { "...": "as before" },
  "exercism": { "...": "as before" },
  "codeforces": {
    "path": "C:/Code/Codeforces-Problems",
    "remote_url": "https://github.com/YOUR-USERNAME/Codeforces-Problems.git",
    "branch": "main",
    "language_dirs": {"cpp": "C++", "python": "Python", "java": "Java"}
  }
},
"codeforces": {
  "handle": "your-codeforces-handle"
}
```

**`language_dirs`** maps a language family to its top folder in your repository. Codeforces
names compilers in detail (`GNU G++20 13.2 (64 bit, winlibs)`, `PyPy 3-64`); SolutionSync groups
them into these families:

| Family | Codeforces languages | File |
|---|---|---|
| `cpp` | GNU G++, Clang++, MS C++ | `solution.cpp` |
| `c` | GNU C11 and similar | `solution.c` |
| `python` | Python 3, PyPy 3 | `solution.py` |
| `java` | Java | `solution.java` |
| `kotlin` | Kotlin | `solution.kt` |
| `csharp` | C#, .NET | `solution.cs` |
| `javascript` | JavaScript V8, Node.js | `solution.js` |
| `rust`, `go`, `ruby`, `haskell`, `scala`, `ocaml`, `pascal`, `php`, `perl`, `typescript` | as named | `solution.rs`, `.go`, `.rb`, `.hs`, `.scala`, `.ml`, `.pas`, `.php`, `.pl`, `.ts` |

**Families not listed in `language_dirs` are never uploaded**; they show as `needs_review` with
the note `no folder convention for language '<family>'`. A language SolutionSync doesn't
recognise keeps Codeforces' own name, lowercased.

The API key's Credential Manager entry name is `codeforces.credential_target` (default
`SolutionSync-Codeforces`). See [Configuration](../CONFIGURATION.md) for every setting.

## Connect your account

The key and secret are kept in **Windows Credential Manager**, never in a file.

1. Sign in at [codeforces.com/settings/api](https://codeforces.com/settings/api) and click
   **Add API key**. Codeforces shows a **key** and a **secret**.
2. Run this command with your key in place of `YOUR-API-KEY`. At the `Password:` prompt, paste
   the **secret** (nothing appears while you paste) and press **Enter**:

   ```powershell
   cmdkey /generic:SolutionSync-Codeforces /user:YOUR-API-KEY /pass
   ```

   Success: `CMDKEY: Credential added successfully.`

3. Codeforces rejects requests whose time is more than 5 minutes off, so keep Windows' clock
   set automatically (Settings → Time & language → Set time automatically).

> Never paste the secret into a chat, an issue, a file or a commit. If you ever do, delete the
> key on Codeforces, create a new one and store it again with the same command.

## Scan and publish

- **Scan:** `py -m solsync run --dry-run`, or **Scan solutions** in the dashboard. Nothing is
  uploaded.
- **Publish:** `py -m solsync run`, **Run sync** in the dashboard, or the scheduled daily run.
  Uploads need `"uploads_enabled": true` and a free slot in the daily limit, which all your
  platforms share and take turns using (HackerRank, then Exercism, then Codeforces, then
  HackerRank again).

New accepted submissions are found automatically on every run; there is nothing to download.

## Where files go

`<Language folder>/<Contest><Index> - <Problem name>/solution.<ext>`:

```text
Codeforces-Problems/
  C++/
    1899E - Queue Sort/solution.cpp
  Python/
    4A - Watermelon/solution.py
```

The commit message links to the problem, for example
`https://codeforces.com/contest/1899/problem/E` (gym problems link to `/gym/...`).

## Duplicate detection

Nothing is uploaded twice and nothing is overwritten. A solution counts as already on GitHub
when:

1. the **same code** is anywhere in the repository, under any name (compared by Git's content
   hash, with both Windows and Unix line endings); or
2. a **folder with the same problem name** exists in its language folder, ignoring case, spaces
   and punctuation (`1899E Queue Sort` matches `1899E - Queue Sort`). A different file there is
   treated as your own revision and left alone.

If the destination path is taken by different content the item becomes `conflict`; if several
folders match it becomes `ambiguous_match`. Both are reported and never touched.

## Limitations

- Only Accepted submissions, and only in language families listed in `language_dirs`.
- Python solutions must parse as Python 3; older Python 2 code is listed as `needs_review`.
- Problems outside a contest (no contest id) are skipped.
- If Codeforces stops sending code for your submissions, they show as `missing_source`; nothing
  is guessed or fetched from the website.

## Common errors

| Message | Fix |
|---|---|
| `codeforces.handle is missing` | Add `"codeforces": {"handle": "..."}` to `config.json`. |
| `No Codeforces API key in Windows Credential Manager entry ...` | Store the key and secret (above). |
| `Codeforces rejected the API key: apiKey: ...` or `apiSig: ...` | The key was deleted or the secret is wrong. Store the current pair again with the same `cmdkey` command. |
| `Codeforces refused the request time` | Set Windows' clock to update automatically. |
| `Codeforces: Call limit exceeded` | Another program is using the same key at the same time. The next run retries; don't lower the waits. |
| `Codeforces' website blocked an automated request (HTTP 403)` | A website check answered instead of the API. Wait and let the next run retry; don't try to get around it. |
| `missing_source: Codeforces returned no source code` | The key doesn't belong to the handle in `config.json`, or Codeforces didn't send code for that submission. |

## Check that it works

```powershell
py -m solsync check
```

shows `[codeforces] platform: ok (API key accepted) (N completed found)`. After a real run, the
dashboard's **Solutions** page lists Codeforces items as **Published**, each with a link to the
file on GitHub.
