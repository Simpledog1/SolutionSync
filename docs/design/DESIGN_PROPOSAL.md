# Dashboard design proposal

**Status:** parts 2 and 3 are built. In part 3 the paused pennant reads "No scheduled runs
until you resume · last ran …", because the scheduled task does not record when it was paused.

Inputs: the existing design system ([DESIGN.md](../../DESIGN.md), [PRODUCT.md](../../PRODUCT.md)),
an audit of the running dashboard on a fresh install, [design references](DESIGN_REFERENCES.md),
the [competitor analysis](../research/COMPETITOR_ANALYSIS.md), and the design skills in the
owner's skills library (frontend-design, redesign-existing-projects, emil-design-eng, break-ui,
ui-ux-pro-max).

## 1. Direction: refine Harbor Tide, don't replace it

Harbor Tide Table is already a specific, non-generic identity: each Manila day is a tide that
rises with verified uploads, beside a harbor-conditions bulletin. It meets the brief's
"premium, not template" bar: no gradients, no glass, one radius family, Windows system fonts
(Bahnschrift for figures, Segoe UI Variable for prose), tabular numerals, and four complete token
sets that every component reads. The theme audit found **no hard-coded component colors**
outside the four token blocks (the only literal is a neutral dialog shadow).

So the direction is **refinement**: keep the metaphor, the rail, the tide chart, the token
architecture and the four themes; fix what misleads; make first use and daily use faster.

**Keep:** the bulletin-first Overview; today's tide chart; the station (repository) panels; the
Fair / Caution / Storm vocabulary; the four themes and their centralized tokens; the side rail
with the automation pennant; the bottom tab bar on phones.

**Change:** states that tell the wrong story (below), and a few interaction details.

## 2. Built in this pass

| Before | After | Why |
|---|---|---|
| Fresh install: red **"Storm warning · GitHub check failed"** about repositories that don't exist yet | **"Finish setting up · N of 7 steps done"** with a numbered checklist (config, clone, token, export, first scan, uploads on, schedule), each step read from real state, with the exact command where there is one | A first run isn't a failure. Each step says what to do next (frontend-design: "an empty screen is an invitation to act") |
| A literal **"null"** beside the header buttons whenever no scheduled task exists | Gone | A `null` child was appended to the DOM as text |
| **"Needs attention: Nothing"** while the banner reported failed repository checks | **"Needs attention: 2 repos · GitHub check failed"** | Two parts of one screen contradicted each other |
| **"Missing 0 · queued · about 0 days"** | **"Missing 0 · nothing waiting"** | Honest, plain wording |
| First Overview request **≈1.9 s** (PowerShell started to read Task Scheduler), and again on most 20-second refreshes (15 s cache) | Read once in the background when the server starts, then refreshed in the background every 60 s; requests answer in **≈20–30 ms** | Perceived speed of every visit, measured in the browser before and after |

The setup checklist is tested (`SetupChecklistTests`) and never carries the Exercism token
(only whether the Credential Manager entry exists). It disappears as soon as anything has been
discovered, so an established installation with a broken repository still gets the Storm banner.

## 3. Next steps (built)

Ordered by value for risk. None adds a dependency or a build step.

1. **Split "Missing" into "Ready to publish" and "Needs you".** Today `eligible`,
   `deferred_quota` and `needs_source` share the Missing label with `needs_review`, `conflict`
   and `ambiguous_match`. The first group uploads by itself; the second never will without the
   user. Separating them answers "which solutions are ready to publish?" directly. This touches
   the status model shown in the API, Solutions filters and tests.
2. **Factual pennant.** The side-bar automation pennant always states a fact with a time:
   "Next run 06:00 · in 3 h", "Paused since Tue", "Not scheduled". (Photon's status pill.)
3. **Values on the station bars.** "137 of 195 published" printed at the end of each
   repository's progress bar, and "never checked" instead of empty bars before the first scan.
   (Serif Health, TimBrik.)
4. **Keyboard view switching.** `1`–`4` for Overview, Solutions, Activity, Settings, shown next
   to each navigation label on desktop, ignored while typing in a field, no animation.
   (stripe.dev; emil-design-eng: keyboard actions never animate.)
5. **Destination preview in the setup checklist.** One example path per platform
   ("Problem Solving (Python)/Plus Minus/1.py") before the first upload. (SolveBase's file
   preview idea, in SolutionSync's own form.)
6. **Worst-case data pass** (break-ui): very long challenge titles, 1,000+ solutions, a
   repository path with spaces, zero items in every filter. Fix what breaks, keep the fixture as
   a regression test.

Not proposed: new themes, a redesign of the tide chart, motion beyond the existing state
transitions, or a generated README in the solution repositories (that would make SolutionSync
modify files, which it never does today; it is a product decision, listed in the competitor
analysis).
