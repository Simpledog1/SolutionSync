# Exercism

SolutionSync uploads the Exercism exercises you **marked complete** (status `completed` or
`published`), using only the files Exercism lists as *your solution*, into one GitHub
repository (for example `Exercism-Problems`).

## How it gets your solutions

SolutionSync uses Exercism's official API (`api.exercism.org`), the same one the official
Exercism CLI uses, with your personal API token:

1. It lists your solutions and keeps only the completed ones.
2. For each one that isn't already on GitHub, it downloads the exercise's
   `.exercism/config.json` and then only the files that file lists under `files.solution`.
   Tests, READMEs and helper files are never copied.

Requests are made one at a time with a pause between them, and at most **10 solutions are
downloaded per run** (`max_downloads_per_run`). The token is only ever sent to `exercism.org`
hosts, and after an authentication error SolutionSync stops calling Exercism for the rest of
that run.

## Prerequisites

- An Exercism account with completed exercises.
- A GitHub repository for them, cloned on your PC, with at least one commit.
- SolutionSync installed and `config.json` created ([Getting started](../GETTING_STARTED.md)).

## Repository configuration

In `config.json`, under `repos.exercism`:

```json
"exercism": {
  "path": "C:/Code/Exercism-Problems",
  "remote_url": "https://github.com/YOUR-USERNAME/Exercism-Problems.git",
  "branch": "main",
  "language_dirs": {"python": "Python", "dart": "Dart"}
}
```

**`language_dirs`** maps each Exercism track (as it appears in Exercism URLs, for example
`javascript`) to its top folder in your repository (for example `"javascript": "JavaScript"`).
Add one entry per track you use. **Tracks not listed are never uploaded**; they show as
`needs_review` with the note `no folder convention for language '<track>'`.

The token's Credential Manager entry name is `exercism.credential_target` (default
`SolutionSync-Exercism`). See [Configuration](../CONFIGURATION.md) for every setting.

## Connect your account

Your token is kept in **Windows Credential Manager**, never in a file.

1. Sign in at [exercism.org/settings/api_cli](https://exercism.org/settings/api_cli) and copy
   your **API token**.
2. Run this command. At the `Password:` prompt, paste the token (nothing appears while you
   paste) and press **Enter**:

   ```powershell
   cmdkey /generic:SolutionSync-Exercism /user:exercism /pass
   ```

   Success: `CMDKEY: Credential added successfully.`

> Never paste your token into a chat, an issue, a file or a commit. If you ever do, generate a
> new token on Exercism (the old one stops working) and store it again with the same command.

## Scan and publish

- **Scan:** `py -m solsync run --dry-run`, or **Scan solutions** in the dashboard. Nothing is
  uploaded. Solutions not downloaded yet show `needs_source` and are fetched on later runs.
- **Publish:** `py -m solsync run`, **Run sync** in the dashboard, or the scheduled daily run.
  Uploads need `"uploads_enabled": true` and a free slot in the daily limit, which Exercism and
  HackerRank share and take turns using. An exercise with several files is never split across
  days.

New Exercism solutions are found automatically on every run; there is nothing to download.

## Where files go

`<Track folder>/<Exercise title>/<your solution file>`:

```text
Exercism-Problems/
  Python/
    Bob/bob.py
  Dart/
    Hello World/hello_world.dart
```

The track folder comes from `language_dirs`. Solution files kept in a subfolder by the track
(Dart keeps `lib/hello_world.dart`) are saved flat under their file name.

## Duplicate detection

Nothing is uploaded twice and nothing is overwritten. A solution counts as already on GitHub
when:

1. the **same code** is anywhere in the repository, under any name (compared by Git's content
   hash, with both Windows and Unix line endings); or
2. a **folder with the same exercise name** exists in its track folder, ignoring case, spaces
   and punctuation. A different file there is treated as your own revision and left alone.

If the destination path is taken by different content the item becomes `conflict`; if several
folders match it becomes `ambiguous_match`. Both are reported and never touched.

## Limitations

- Only exercises marked complete. Iterations you haven't completed are ignored.
- Only tracks listed in `language_dirs`.
- At most 10 downloads per run, so a large first backlog is fetched over several runs.
- Failed downloads are retried with growing waits, at most 5 times; then
  `py -m solsync reset-item exercism:<track>/<exercise>` allows a fresh try.

## Common errors

| Message | Fix |
|---|---|
| `No Exercism token in Windows Credential Manager entry ...` | Store the token (above). |
| `Exercism rejected the token (HTTP 401/403)` | The token was regenerated or revoked. Store the current one again with the same `cmdkey` command. |
| `Exercism's website blocked an automated request (HTTP 403)` | A website bot-check answered instead of the API. Wait and let the next run retry; don't try to get around it. |
| `needs_review: no folder convention for language ...` | Add that track to `language_dirs`. |

More in [Troubleshooting](../TROUBLESHOOTING.md#exercism-token-problems).

## Check that it works

```powershell
py -m solsync check
```

shows `[exercism] platform: ok (token accepted) (N completed found)`. After a real run, the
dashboard's **Solutions** page lists Exercism items as **Published**, each with a link to the
file on GitHub.
