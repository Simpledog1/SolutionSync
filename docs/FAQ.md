# FAQ

**Does it solve coding problems for me?**
No. It only uploads solutions you already solved and submitted.

**Will it upload all my existing solutions at once?**
No. At most the daily limit per day (default 4), so a large backlog takes several days.

**Can it overwrite a solution already in my repository?**
No. If something already exists at the destination, the item is skipped and reported.

**Do I need to keep the dashboard open?**
No. The scheduled task works whether the dashboard is open or closed. Your PC must be on and
you must be signed in to Windows.

**What happens when an upload fails?**
It is kept and retried on the next run, after checking GitHub, so it is never uploaded twice.

**Can I use my own repositories and folder names?**
Any GitHub repositories you can push to. The layout inside them is fixed, except the Exercism
track folders set by `language_dirs`. See [HackerRank](platforms/HACKERRANK.md#where-files-go)
and [Exercism](platforms/EXERCISM.md#where-files-go).

**What if a login expires?**
Exercism: store a new token ([how](TROUBLESHOOTING.md#exercism-token-problems)). GitHub: Git
asks you to sign in again; do it with `git push --dry-run` in a repository. HackerRank: there is
no login, just download a fresh export.

**Can I use a time zone other than the Philippines?**
Not through a setting. The daily count always uses Asia/Manila time; the scheduled time uses
your PC's clock.

**Can I use it on two PCs?**
Yes, with the optional [multi-device mode](MULTI_DEVICE_SETUP.md): both PCs share one history
and one daily limit.

**Will it support LeetCode, Codewars or other sites?**
Codewars works through the [local inbox](platforms/CODEWARS.md), with a check against your completed
katas. Codeforces is supported directly. For the rest, candidates are compared in
[platform expansion research](platforms/PLATFORM_EXPANSION_RESEARCH.md); several of them don't
allow automated access to your solutions at all.

**Does it work on macOS or Linux?**
No. It relies on Windows Credential Manager and Task Scheduler.

**Does it use AI or send my code anywhere else?**
No. Your code goes only to your own GitHub repositories.
