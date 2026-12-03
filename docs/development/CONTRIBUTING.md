# Contributing

SolutionSync is a small, careful tool. Changes are welcome when they keep its promises: never
overwrite, never duplicate, never report a status it hasn't verified, and never get around a
platform's access rules.

## Ground rules

- **Standard library only** in the engine (`solsync/`). The desktop build alone adds PyInstaller
  and pywebview (`requirements-desktop.txt`).
- **No build step** for the dashboard: one HTML file with its own CSS and JavaScript, Windows
  system fonts, no external assets.
- **Colors come from the theme tokens** at the top of `solsync/dashboard.html`. A new color
  needs a value in all four themes. See [DESIGN.md](../../DESIGN.md).
- **The engine is the authority.** The dashboard never counts, uploads or bypasses the quota;
  its buttons run the engine.
- **Nothing destructive in Git.** No resets, force pushes or history rewrites, in code or in
  the project's own history.
- **Never commit** `config.json`, `state/`, `logs/`, `inbox/`, tokens or browser data (they are
  in `.gitignore`).

## Workflow

1. Run the tests first ([Testing](TESTING.md)) so you know the starting point.
2. Make the change, with tests for new behavior.
3. Run the full test suite again, and check the change by hand where it shows (a dry run, the
   dashboard in all four themes).
4. Update the documentation that describes the behavior. Commands and settings in the docs must
   match the code; use `py`, not `python`, in PowerShell examples.

## Commit messages

Conventional, lowercase subject, optional plain body:

```text
feat: add four switchable dashboard themes
fix: show py -m solsync in cli help and command examples
docs: link the desktop app download from the latest release
```

Commits are authored by the repository owner. Don't add `Co-Authored-By` trailers, AI
attribution or session links (see `CLAUDE.md`). A local `commit-msg` hook can strip them as a
backstop; Git doesn't copy hooks with the repository, so a fresh clone has none. Never bypass
hooks with `--no-verify`.

## Where things are

- [Architecture](../ARCHITECTURE.md): modules and key decisions.
- [Adding a platform](ADDING_A_PLATFORM.md): how platforms are wired and the proposed adapter.
- [Design system](../../DESIGN.md) and [product brief](../../PRODUCT.md): the dashboard's design
  rules, used by the design tooling in `.impeccable/`.
- [Desktop app](../DESKTOP.md#build-it-yourself): building and releasing.
