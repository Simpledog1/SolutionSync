# Competitor analysis

Products that move coding-practice solutions into GitHub, compared with SolutionSync.
Researched 3 December 2026 from each product's own pages, repositories and store listings.
"Not stated" means the material read didn't say; it doesn't mean the feature is missing.

## The products

| Product | What it is | Read |
|---|---|---|
| **SolveBase** | Free Chrome extension (Manifest V3) that saves newly accepted solutions to a public GitHub repository and keeps a README of solve counts | [solvebase.dev](https://solvebase.dev/) (site, including its live demo) |
| **RiSYNC** | Chrome extension (MV3; React, TypeScript, Octokit) with a popup dashboard, sync queue and generated per-problem READMEs | [github.com/rishikmora/RiSYNC](https://github.com/rishikmora/RiSYNC), `manifest.config.ts`, `src/services/github` |
| **LeetHub** | The best-known LeetCode-to-GitHub extension; the store listing linked here is a separately published continuation | [Chrome Web Store listing](https://chromewebstore.google.com/detail/leethub-leetcode-to-githu/igcdoidkkmchcpanpfbpcghbfldjfjfo), source [QasimWani/LeetHub](https://github.com/QasimWani/LeetHub) (MIT, about 4.4k stars) |
| **CodeSync** | Plain-JavaScript MV3 extension with one-click history backfill | [github.com/f220b/codesync-extension](https://github.com/f220b/codesync-extension), `background.js` |
| **CodeVault** (CodeSyncVault) | MV3 extension (TypeScript, React, WXT) with a Spring Boot OAuth backend, generated READMEs, a repository index and an activity heatmap | [github.com/vivekkushwahaofficial/CodeVault](https://github.com/vivekkushwahaofficial/CodeVault) (serves the CodeSyncVault repository; Apache-2.0) |

## Feature matrix

| | SolutionSync | SolveBase | RiSYNC | LeetHub | CodeSync | CodeVault |
|---|---|---|---|---|---|---|
| **Form** | Windows app + local dashboard + scheduled task | Browser extension | Browser extension | Browser extension | Browser extension | Extension + web backend |
| **Platforms** | HackerRank, Exercism | Codeforces, LeetCode, CSES, CodeChef, GeeksforGeeks | LeetCode, Codeforces (4 more off by default) | LeetCode (GfG in the original source) | LeetCode, Codeforces, GeeksforGeeks | LeetCode, GeeksforGeeks, HackerRank |
| **How code is obtained** | Official API (Exercism) and official data export (HackerRank) | The accepted submission on the page you're viewing | Page detectors (MutationObserver) | Page content script | Page scripts plus your logged-in session for history | Page detection |
| **When it uploads** | Daily schedule, catch-up after sign-in, or on demand | Immediately after "Accepted" | Immediately (auto) or manual; queued by alarms | Immediately after "Accepted" | Immediately, plus every 15 minutes | Immediately |
| **Past solutions** | **Yes**, whole history, spread over days | No ("not scraped in bulk") | Not stated | One at a time by ID or URL | Yes, LeetCode and Codeforces | Not stated |
| **Daily upload limit** | **Yes**, one quota for all platforms, atomic | No | No | No | No | No |
| **Duplicate prevention** | Git content hash anywhere in the repo + folder-name match; never overwrites | Indexes existing compatible files | Hash of platform + problem + language + code; edits update in place | Identical files skipped | Git blob hash against the repository tree | "Unique fingerprint" (not described) |
| **Overwrites existing files?** | Never; reports `conflict` | Not stated | Yes, edited solutions update in place | Not stated | Newest accepted submission wins | Not stated |
| **Upload verified against GitHub** | **Yes** (`git ls-remote`) before counting | Not stated | Not stated | Not stated | Not stated | Not stated |
| **Retry and recovery** | Crash-safe ledger; reconciles with GitHub before any retry | Not stated | 3 attempts, rate-limit requeue, 409 retry | Not stated | Backoff on 5xx/429; serial commit queue | Not stated |
| **GitHub authentication** | Git Credential Manager (your normal Git login) | OAuth through the vendor's service | Your own GitHub App (OAuth + PKCE) or a fine-grained token | Fine-grained token (store listing) | Fine-grained token | OAuth through the vendor's backend |
| **Writes with** | Git commits in your local clone | GitHub API | GitHub API (Octokit) | GitHub API | Contents API; Git Data API for batches | Octokit (method not verified) |
| **Several PCs** | **Yes**, shared history and quota (optional) | n/a (per browser) | n/a | n/a | n/a | n/a |
| **Dashboard** | Full local dashboard: status, per-solution list, activity log, settings, 4 themes | Website + popup | Popup with stats, streaks, history, queue | Popup with counts | Settings popup with status line | Popup + website |
| **Generated README / stats in the repo** | No | Yes | Yes (README, metadata, topic index) | Yes | Problem README | Yes (README, index, heatmap SVG) |
| **Third-party service in the loop** | None (GitHub and the platforms only) | Vendor OAuth service | None (your own GitHub App) | None | None | Vendor backend |

## What the extensions do well

- **Instant gratification.** The commit appears seconds after "Accepted"; nothing to schedule.
- **Reach.** Reading the page you're on gives them LeetCode, GeeksforGeeks and CodeChef, which
  have no official API for your code.
- **A visible portfolio.** SolveBase, RiSYNC and CodeVault write a README with totals by
  platform and difficulty, which is what a recruiter sees first.
- **Organisation by difficulty or topic** (Codeforces rating, LeetCode topic).
- **A clear preview of the result.** SolveBase's site shows the exact path and README each
  platform produces before you install.

## Where they stop

- **Only from now on.** Most capture only what you solve while the extension is installed;
  only CodeSync backfills history, using your logged-in session.
- **No pacing.** Everything is pushed at once, so a backfill or a busy day becomes one burst.
- **One browser, one device.** No coordination between two computers.
- **No proof of delivery.** None says it checks that GitHub actually received the file before
  marking it done.
- **Session-based access.** Reading pages with your logged-in session is how they reach
  LeetCode, whose terms forbid scraping. That is a risk SolutionSync deliberately doesn't take.
- **Vendor services.** SolveBase and CodeVault route GitHub authorization through their own
  backend.

## Where SolutionSync adds value

1. **Repository-wide reconciliation.** Every run compares *all* your completed solutions with
   *all* of GitHub, so history, gaps and files you added by hand are handled, not just new
   solves.
2. **Pacing.** A central daily quota spreads a backlog over days and is shared by every
   platform and every PC.
3. **Truth over reassurance.** A file counts only after GitHub confirms it, and an unreachable
   GitHub reads "Unable to Verify", never "Missing".
4. **Works when the browser is closed.** The scheduled task runs without anyone at the keyboard.
5. **Multi-device** with one shared history and quota.
6. **Official paths only.** An API and an export the platforms provide; no session scraping, no
   vendor service.

## Opportunities

| Idea | Seen in | Fit for SolutionSync |
|---|---|---|
| A generated README with counts per platform and section | SolveBase, RiSYNC, CodeVault | **Built** (off by default). Counts per folder in a marker section of each repository's README, in its own verified commit that does not use the daily limit; see [the generated README](../USAGE.md#the-generated-readme). |
| Destination path preview per platform | SolveBase site | **Built.** The setup checklist shows one example path per platform before the first upload. |
| Codeforces support | SolveBase, RiSYNC, CodeSync | **Built.** The only one with an official API for your own code; see the [Codeforces guide](../platforms/CODEFORCES.md). |
| A companion "save to SolutionSync" browser button | All extensions | **Medium, separate decision.** Would reach LeetCode-style sites by saving the page you choose into the local inbox; SolutionSync itself still never logs in. |
| Folders by difficulty | SolveBase, RiSYNC, CodeVault | **Low.** HackerRank's export has no difficulty; the existing layout is established in your repositories. |

## Design notes from competitors (inspiration, not copying)

- RiSYNC's popup leads with today/week totals and a streak; SolutionSync's Overview already
  leads with today's uploads against the limit, which fits its slow-drip purpose better.
- SolveBase explains its folder layout with a live, per-platform file preview. The idea (show
  the result before asking for trust) is worth adapting; its branding and layout are not.

SolutionSync's design stays its own. No product's name, branding, layout or assets are reused.
