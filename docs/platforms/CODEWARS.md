# Codewars

Codewars works through the [local inbox](INBOX.md): you save your kata solutions in an inbox
folder named `Codewars`, and SolutionSync uploads them to the inbox repository. With your
Codewars user name in `config.json`, it also **checks that each kata is on your completed list**
and uses **Codewars' real kata name** for its folder. It is **optional**: without a user name the
Codewars folder behaves like any other inbox folder, with no check.

## How it works

Codewars has no way to fetch your code, so **your code always comes from the files you save**.
The check uses one public endpoint of the [Codewars API](https://dev.codewars.com/), your
completed katas list (`/users/<name>/code-challenges/completed`), which needs no login or key.

- It runs once per run, and only when the inbox has a `Codewars` folder.
- It asks for one page at a time, about a second apart, and says who is asking (`SolutionSync`)
  in its User-Agent. It reads your own public completed list and nothing else: no other users, no
  kata descriptions, no website pages.
- Your user name is the only thing sent.

Codewars' [terms of service](https://www.codewars.com/about/terms-of-service) forbid crawling or
copying the service by automated means. Reading your own completed list once a run through the
documented public API is a light use of it, but it is still automated. To turn it off, remove
`codewars.username` from `config.json`.

## Configuration

Add your Codewars user name, and the inbox as in the [inbox guide](INBOX.md):

```json
"codewars": {
  "username": "your-codewars-username"
}
```

## Save a solution

Put each kata in the `Codewars` folder of your inbox, named after the kata. Either the kata's
name or its address name works, and capitals, spaces and punctuation don't matter:

```text
inbox/solutions/
  Codewars/
    Multiples of 3 or 5.py                  one file
    sum-of-digits-digital-root/             or a folder for several files
      solution.js
```

## What the check does

| Situation | Result |
|---|---|
| The kata is on your completed list, in that language | Uploaded as `Codewars/<real kata name>/<file>`, with a link to the kata in the commit message |
| The kata is not on your completed list | Held as `needs_review`: "not in your completed Codewars katas". Nothing is uploaded |
| It is completed, but only in other languages | Held as `needs_review`, naming the languages Codewars lists |
| The file's extension is not one Codewars knows | The kata is checked, the language is not |
| Codewars can't be reached, or has no such user | Every Codewars solution is held for this run and checked again on the next; other inbox folders carry on |
| It is already on GitHub (same code, or a folder with the same name) | Left alone, whatever the check says |

A one-file solution is also renamed after the real kata name on GitHub:
`Multiples of 3 or 5.py` becomes `Codewars/Multiples of 3 or 5/multiples_of_3_or_5.py`. Your own
files are never changed.

## Common errors

| Message | Fix |
|---|---|
| `codewars.username is not set in config.json` | Add the `codewars` entry above, or ignore the note if you don't want the check. |
| `no Codewars user named '...'` | Fix the spelling of `codewars.username`; it is your Codewars profile name. |
| `'...' is not in your completed Codewars katas` | The name doesn't match a kata you completed. Rename the file to the kata's name, or complete the kata. |
| `Codewars lists '...' as completed in ..., not in ...` | You completed it in another language; save the file you actually submitted. |
| `could not reach Codewars` | Nothing to fix: it is retried on the next run. |

## Check that it works

```powershell
py -m solsync run --dry-run
```

Held katas show as `needs_review` with the reason, and notes about Codewars appear as warnings
in the dashboard's activity log.
