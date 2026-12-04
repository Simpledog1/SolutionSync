# Design references

Websites studied for the dashboard's next design pass, chosen from [Awwwards](https://www.awwwards.com/)
and visited in a browser on 3 December 2026. Awwwards was browsed through its home page and its
**SaaS**, **Dashboard**, **Web app**, **Developer tools** and **Technology** listings; most
award-winning entries there are marketing sites, so the useful lessons are about hierarchy,
data presentation and status, not about page spectacle.

Screenshots are not stored in this repository: the sites' visuals are their owners' work and
no permission to republish them was sought. Each entry links to the live site and its Awwwards
page instead.

## Serif Health

- **Site:** [serifhealth.com](https://www.serifhealth.com/) · [Awwwards](https://www.awwwards.com/sites/serif-health)
- **Why it works:** it turns a huge, dull dataset (healthcare prices) into one answer per
  view. The first screen is a plain promise; scrolling shows a real analysis panel: three
  filter selects in one row, then a horizontal bar chart with the value printed at the end of
  each bar.
- **Worth learning:** one question per panel; values printed on the chart instead of read off
  an axis; filters as a single compact row above the data they filter; generous spacing
  around dense content instead of inside it.
- **For SolutionSync:** each repository's progress could print "137 of 195" at the end of its
  bar; the Solutions filters can stay one quiet row.
- **Don't copy:** the purple-to-blue gradient headline and the decorative dot-matrix
  background. Both are brand decoration with no information.

## stripe.dev

- **Site:** [stripe.dev](https://stripe.dev/) · [Awwwards](https://www.awwwards.com/sites/stripe-dot-dev) (Site of the Day)
- **Why it works:** a developer audience gets a developer interface: the top navigation
  shows a keyboard key for every section (`[B] BLOG`, `[D] DOCS`), and the layout sits on a
  visible grid marked with small crosshairs at its intersections.
- **Worth learning:** advertising keyboard shortcuts in the navigation itself; a strict grid
  that dense content can snap to.
- **For SolutionSync:** single-key view switching (`1`–`4`) shown next to the navigation
  labels would suit a tool opened many times a day. Shortcuts must not fire while typing
  in search or settings fields.
- **Don't copy:** the giant display headline and terminal-green styling; SolutionSync's
  identity is the harbor chart, not a terminal.

## Photon

- **Site:** [photon.codes](https://photon.codes/) · [Awwwards](https://www.awwwards.com/sites/photon)
- **Why it works:** among a very loud hero, one small element carries trust: a corner pill
  with a green dot and an uptime figure, linked to a real status page.
- **Worth learning:** health as a small, constant, factual signal rather than a banner.
- **For SolutionSync:** the side bar's automation pennant already plays this role; it should
  always state a fact ("Next run 06:00", "Paused", "Not scheduled") rather than a mood.
- **Don't copy:** the full-screen 3D gradient cards; decoration that slows the first paint.

## TimBrik: Average House Size by Year

- **Site:** [timbrik.com/t/average-house-size-by-year](https://timbrik.com/t/average-house-size-by-year/) · [Awwwards](https://www.awwwards.com/sites/average-house-size-by-year)
- **Why it works:** a data story with a fixed "spec sheet": one large year figure, then a
  short key-value list with right-aligned tabular values. Missing data says **"not tracked"**
  instead of a dash or a zero. A labelled year scrubber runs along the bottom.
- **Worth learning:** honest empty values; a big number paired with its proof underneath;
  right-aligned tabular figures for comparison.
- **For SolutionSync:** this is the same principle as "Unable to Verify, never Missing". The
  solution detail panel and the figures band can use the same key-value pattern, and any
  value that was never checked should say so in words.
- **Don't copy:** the 3D house model and scroll-driven animation.

## Resend Launch Week 6

- **Site:** [resend.com/launch-weeks/6](https://resend.com/launch-weeks/6) · [Awwwards](https://www.awwwards.com/sites/resend-launch-week-vi)
- **Lesson by contrast:** a deliberately theatrical event page (comic-book title on saturated
  blue). It shows how far a one-off campaign can go, and why a tool people open daily should
  not: SolutionSync's surfaces should stay calm until something needs attention.

## Not inspected

- **The Bluejack Group Dashboard** ([Awwwards](https://www.awwwards.com/sites/the-bluejack-group-dashboard)),
  the most dashboard-like entry found, opens to a sign-in page. Its "Try the demo" link fills in
  demo credentials and still requires signing in, so it was not entered.
- Most other "dashboard" entries on Awwwards are admin templates (Bootstrap and similar) and
  were skipped as generic.

## Summary of lessons

1. **Answer first, evidence second.** Lead each view with one verdict, then the numbers that
   prove it (Serif Health, TimBrik).
2. **Say "not checked" in words.** Never let an unknown look like a zero (TimBrik).
3. **Small, constant health signals** beat large banners when everything is fine (Photon).
4. **Advertise keyboard shortcuts** for a tool used daily (stripe.dev).
5. **Print values on charts and right-align tabular numbers** (Serif Health, TimBrik).
6. **Spend spectacle nowhere.** Every site above spends it on a marketing hero; a daily tool
   has no hero.

How these turn into concrete changes is in the [design proposal](DESIGN_PROPOSAL.md).
