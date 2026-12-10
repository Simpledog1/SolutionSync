# Platform expansion research

Which coding platforms should SolutionSync support after HackerRank and Exercism? This page
compares the candidates on one question first: **can a user's own accepted code be retrieved
through a path the platform documents and allows?** Popularity comes second.

Researched 3 December 2026. **All three steps of the roadmap are implemented**:
[Codeforces](CODEFORCES.md), the [local inbox](INBOX.md) and [Codewars through the inbox](CODEWARS.md).

## Sources and confidence

Each claim below comes from the platform's own pages unless marked otherwise.

| Platform | Pages read | Confidence |
|---|---|---|
| Codeforces | [API help](https://codeforces.com/apiHelp), [API methods](https://codeforces.com/apiHelp/methods), read in a browser | High |
| Codewars | [API docs](https://dev.codewars.com/), [Terms of service](https://www.codewars.com/about/terms-of-service) | High |
| LeetCode | [Terms of service](https://leetcode.com/terms/) | High for the terms; no official API documentation exists to read |
| AtCoder | [Home](https://atcoder.jp/), [Terms of service](https://atcoder.jp/tos); community [AtCoder Problems API](https://github.com/kenkoooo/AtCoderProblems/blob/master/doc/api.md) | Medium: no official API to read |
| Project Euler | [About](https://projecteuler.net/about), [Copyright](https://projecteuler.net/copyright) | Medium: the "share only problems 1–100" rule was found only in secondary sources |
| Kaggle | [kaggle-api docs](https://github.com/Kaggle/kaggle-api) (`docs/kernels.md`, via search) | Medium: the docs page on kaggle.com didn't render |
| SPOJ | spoj.com refused the automated fetch (HTTP 403) | Low: **unverified** |
| CodeChef | Home page only; no API or developer page linked | Low: **unverified** |

## What each platform offers

| Platform | Official API | Your source code available? | Authentication | Automation rules |
|---|---|---|---|---|
| **Codeforces** | Yes, documented JSON API | **Yes**: `user.status` with `includeSources`, "only available when requested for your own account" | API key + secret from your settings; each request signed with SHA-512 (`apiSig`) and a timestamp within 5 minutes | "At most 1 time per two seconds"; faster calls fail with "Call limit exceeded" |
| **Codewars** | v1 only, which its own docs call "minimal and inconsistent"; v2 has no date | **No**. `code-challenges/completed` returns names, slugs, completion dates and languages, no code | None: v1 endpoints are public | Terms prohibit crawling or scraping and "any manual or automated process to monitor or copy" the service |
| **LeetCode** | None. The GraphQL endpoint competitors use is undocumented | Only by reading your logged-in session | Session cookies only | Terms forbid "crawling, scraping, or spidering any part of the Service" and claim Content, which includes solutions, as LeetCode's property |
| **AtCoder** | None found. A community API (AtCoder Problems) is explicitly unofficial | Not through any documented path; its documented responses don't include code | None for the community API | Terms give you the copyright of your programs. A 2026 notice concerns selling user submissions to AI companies. The community API asks for at least 1 s between calls |
| **Project Euler** | None | Not applicable: the site stores your answers, not your code, which stays on your PC | None needed for local files | Problem text is CC BY-NC-SA; bonus content and member statistics may not be shared. Secondary sources say solutions should be shared only for problems 1–100 (not confirmed on the official pages) |
| **Kaggle** | Yes: official CLI and API | **Yes, for notebooks**: `kaggle kernels pull <you>/<notebook>` downloads a notebook's code and metadata | API token file (`kaggle.json`) | Official client; terms not reviewed in detail |
| **SPOJ** | None found | Unverified | Unverified | Site refused automated reading; unverified |
| **CodeChef** | None found on the site | Unverified | Unverified | Unverified |

## Scoring

Each criterion is scored 0 (blocks it) to 3 (no concern). The first two decide whether an
integration is legitimate at all, so they count three times; API and user value count twice.
**Maximum: 42.**

| Criterion | Weight | What a 3 means |
|---|---|---|
| Solution access | ×3 | Your own accepted code, with proof it was accepted, through a documented path |
| Terms | ×3 | Automated retrieval is clearly allowed |
| API / export | ×2 | Official, documented and stable |
| User value | ×2 | Many SolutionSync users practise there, and the code belongs in a GitHub portfolio |
| Authentication | ×1 | A token or key that can live in Windows Credential Manager |
| Feasibility | ×1 | Fits the standard-library engine without new dependencies |
| Maintenance | ×1 | Unlikely to break without notice |
| Cost (inverse) | ×1 | Small to build and test |

| Rank | Platform | Access | Terms | API | Value | Auth | Feas. | Maint. | Cost | **Score** | Verdict |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | **Codeforces** | 3 | 2 | 3 | 3 | 3 | 3 | 3 | 2 | **38** | Support next |
| 2 | **Local inbox** (any platform, files you save) | 1 | 3 | 3 | 2 | 3 | 3 | 3 | 3 | **34** | Support next, as a generic source |
| 3 | **Kaggle** notebooks | 3 | 2 | 3 | 1 | 2 | 2 | 2 | 2 | **31** | Research further (fit) |
| 4 | **Codewars** (inbox + public API as proof) | 1 | 2 | 2 | 2 | 3 | 3 | 2 | 2 | **27** | Support through the local inbox |
| 5 | **Project Euler** (problems 1–100, inbox) | 1 | 1 | 0 | 1 | 3 | 3 | 3 | 3 | **20** | Inbox only; leave out by default |
| 6 | **AtCoder** | 0 | 1 | 1 | 2 | 2 | 1 | 1 | 1 | **14** | Avoid automated retrieval |
| 7 | **CodeChef** | 0 | 1 | 0 | 2 | 1 | 1 | 1 | 1 | **11** | Research further |
| 8 | **SPOJ** | 0 | 1 | 0 | 1 | 1 | 1 | 1 | 1 | **9** | Research further |
| 9 | **LeetCode** | 0 | 0 | 0 | 3 | 0 | 1 | 0 | 1 | **8** | Avoid automated retrieval |

Scores for unverified platforms (CodeChef, SPOJ) are provisional and low because nothing could
be confirmed, not because a restriction was found.

## Answers

1. **Support next:** **Codeforces**, then a generic **local inbox** source.
2. **Easiest:** the **local inbox** (it reads files you save into a folder, like the HackerRank
   export), then Codeforces (one signed API call per page of submissions, standard library
   `hashlib` for the signature).
3. **Best value:** **Codeforces**: a large competitive-programming audience, your real
   accepted code with a verdict, and an official, rate-limited API built for this.
4. **Avoid automating:** **LeetCode** (scraping forbidden, no official API, solutions claimed as
   its content) and **AtCoder** (no official path to code). Users of both can still use the
   local inbox with code they saved themselves.
5. **Needs more research:** **Kaggle** (is notebook backup what SolutionSync users want?),
   **CodeChef** and **SPOJ** (nothing could be verified), and Project Euler's sharing rule
   on the official site.

## Recommended roadmap

| Step | Platform | Why | Before building |
|---|---|---|---|
| 1 | **Codeforces** (done) | Highest score; only candidate with an official, documented way to get your own accepted source | Read the Terms and Conditions page; create a test API key; confirm `includeSources` returns code for your handle; decide repository layout (for example by problem rating) |
| 2 | **Local inbox** (done) | One safe, generic path for every platform without an API: you save the file, SolutionSync dedupes, files and uploads it under the daily limit | Agree on the inbox format: a folder per platform, one file per solution, optional small metadata file |
| 3 | **Codewars through the inbox** (done) | The public API can confirm a kata was completed in that language and supply its real name, while the code comes from your own file | Only if step 2 is approved |

Three integrations are recommended, but only one of them (Codeforces) is a direct API
integration. The evidence doesn't support more.

## Standalone app vs. browser extensions

Competitors such as LeetHub and SolveBase (see [competitor analysis](../research/COMPETITOR_ANALYSIS.md))
read code from the submission page you have open, with your logged-in session. A standalone
scheduled app can't do that without storing session cookies and scraping, which LeetCode's terms
forbid. A small companion extension that saves an accepted solution **to the local inbox when you
click it** would reach those platforms without SolutionSync ever logging in. It is a separate
product decision and is not part of this roadmap.

## Never

Whatever is decided, SolutionSync will not bypass CAPTCHAs, logins, rate limits, bot checks or
other access controls, and will not use another person's account or data.
