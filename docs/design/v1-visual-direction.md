# 7PH Explorer — v1 visual direction

Status: **agreed (dark-first)**. Parent ticket: #85. This is the implementation
source of truth for the v1 presentation overhaul — the exact tokens, scales, and
rules every surface follows. The `.html` beside this file is the visual companion
(type specimens, palette swatches, the chart before/after); open it in a browser.

The rule of precedence: this document, then the code. Where a value here and a
value in the code disagree, this document is the intent and the code is the bug.

---

## 1. Theme: two palettes, the reader's system first

Decided 2026-12-16 (#451, the pick on #410; ADR 0034). The app has two palettes, the dark one
and **Paper**, a light one: a warm paper ground with near-white cards raised on it and
the house clay as the accent, the light the portfolio and anzrcdata.com already wear.
Each is a value for the same nine roles (§2) and the same eight hue families (§5);
type, cards, spacing and copy are the same in both.

- **A first visit follows the reader's operating system.** A phone in light mode gets
  Paper; one in dark mode gets the dark page, as it was before Paper existed.
- **A switch at the end of the header row picks the other**, and the reader's browser
  remembers the press: it wins over the system from then on. Nothing about it goes in
  the address or the usage record. See "The shell (#327)".
- **Every colour the server writes is a stylesheet variable**, never a hex of one
  palette: the server draws a card before it can know which palette the reader's page
  is in. A hue is `var(--hue-3)`, a name on a fill is set in `var(--ink-on-hue-3)`, a
  tint of the accent is mixed in the browser (`color-mix()`), and each palette gives
  every variable its own value. The hexes are written in two places only, the tokens
  (`theme.py`) and the hue sets (`palette.py`).
- **The one exception is the favicon**, an icon file that reads no stylesheet: it
  keeps the dark palette.

_History. Until #451 the app was dark only, committed at the `gr.Blocks` level so
that it no longer inherited the browser's light/dark preference. Committing to a known
background retired the compromises that existed only because the background was
unknown (the Plotly `#9ca3af` text re-derived against the dark surface, the `_PALETTE`
mid-luminance band removed by #117, the pyvis panel's `color:#333` on white), and a
light theme was out of scope for v1, "a proper light+dark pair is a later issue, not a
split-the-difference default". Paper is that pair: each palette is solved for its own
known grounds, not a compromise between them. From #327 the page was told to draw dark
as it was served, with no reload; from #451 the served page paints the ground the
reader's system asks for instead (see "The shell")._

## 2. Design tokens

Defined once as CSS custom properties; every surface reads them by role.

| Role | Token | Hex | Notes |
|---|---|---|---|
| Ground | `--bg` | `#131110` | warm near-black, biased toward the accent |
| Surface | `--surface` | `#1c1917` | cards, chart surface, graph ground |
| Surface raised | `--surface-2` | `#24201d` | wells, insets |
| Border | `--border` | `#37312b` | hairline dividers |
| Text | `--text` | `#f2ede6` | primary ink |
| Text dim | `--text-dim` | `#b4aca2` | ledes, secondary |
| Text muted | `--text-mute` | `#8a8178` | captions, axis/tick labels |
| Accent | `--accent` | `#e26a2c` | the app's existing orange — primary action, active state |
| Accent bright | `--accent-bright` | `#f4823f` | on-surface emphasis, links, the raised chart line |

Paper's values for the same roles (#451):

| Role | Token | Dark | Paper |
|---|---|---|---|
| Ground | `--bg` | `#131110` | `#f5f2ea` |
| Surface | `--surface` | `#1c1917` | `#fdfcf9` |
| Surface raised | `--surface-2` | `#24201d` | `#f0ece2` |
| Border | `--border` | `#37312b` | `#dcd6c9` |
| Text | `--text` | `#f2ede6` | `#1e1a14` |
| Text dim | `--text-dim` | `#b4aca2` | `#534d45` |
| Text muted | `--text-mute` | `#8a8178` | `#6f6860` |
| Accent | `--accent` | `#e26a2c` | `#ac4d25` |
| Accent bright | `--accent-bright` | `#f4823f` | `#95390a` |

Paper's inks were solved, not picked: the muted ink is the lightest step of its
neutral that holds 4.6 on all three grounds, and the bright accent the lightest step of
its hue that holds 4.6 on every accent tint the stylesheet lays over a card or a well.
A menu's shadow is `rgba(40, 30, 20, 0.16)` on Paper, where the dark one's 45% black
would be a smudge.

All text roles clear WCAG AA on `--bg`, in each palette. No hardcoded colour may assume
a background the app does not control.

_Decided 2026-07-29 (#172): the same applies to the colours the app never wrote
but ships anyway. Gradio's own `--color-accent` (`#3b82f6`) and
`--checkbox-label-background-fill` (`#52525b`) painted 50 surfaces the app never
chose, among them the 2px bar under the selected tab, the largest blue object on
the page and one the #118 pass could not see, since it walks text nodes and a
pseudo-element bar is not one. Both are bound to the app's tokens in
`dark_theme()`, on two points that are decided rather than open:_

- _**Gradio's control accent is `--accent-bright`, not `--accent`**, decided on
  the measurement and not on the role wording. `--accent` was built and measured:
  it leaves the picked chip's label at **4.40** on the chip's own composited
  ground, below AA and the only new failure either candidate produced, where
  `--accent-bright` gives **7.27** on `--bg` and **5.64** on the chip. It also
  matches the split this codebase already runs (`--accent` is a fill or an edge,
  `--accent-bright` is ink on a surface), the call #163 made for the range slider._
- _**A picked radio or checkbox chip takes the quiet accent square `.clear-btn`
  already uses**, not a hue of its own. Why the chip needed redesigning at all,
  since it reads as scope creep otherwise: Gradio's picked chip and unpicked chip
  were byte-identical (the same `#52525b` fill, the same ink, a 0px border) and
  the blue dot was the only cue that one was picked, so retiring the blue without
  the chip treatment would have left the control with no selected state._
- _**The dot and the tick keep `--accent`**, the one place the control accent above
  must not reach. Gradio draws both as a hardcoded `#fff` glyph on the selected fill,
  and white on `--accent-bright` is **2.59**, under the **3:1** WCAG 1.4.11 asks of a
  non-text control and under the Gradio blue being retired (**3.68**), which is the
  one way this change could have gone backwards; `--accent` gives **3.32** and passes.
  Caught in review, same day. Two things generalise. The `--accent` / `--accent-bright`
  split decides it on its own (a fill, not ink), so the split is load-bearing rather
  than descriptive. And the #118 pass measures text nodes, so a glyph, a bar, or a
  border is invisible to it: **when a decision moves a colour that is not text, it is
  measured by hand or it is not measured.**_

**Measured by the #118 acceptance pass**, which walks every rendered text node
rather than reading the table above. The ink roles against the three grounds:

| Ink | on `--bg` | on `--surface` | on `--surface-2` |
|---|---|---|---|
| `--text` | 16.17 | 15.02 | 13.88 |
| `--text-dim` | 8.40 | 7.80 | 7.21 |
| `--text-mute` | 4.92 | 4.57 | **4.23** |
| `--accent` | 5.68 | 5.27 | 4.87 |
| `--accent-bright` | 7.27 | 6.76 | 6.24 |

Paper's, computed from the tokens (#451) and confirmed by the acceptance pass, which
found no text node below AA in either palette:

| Ink | on `--bg` | on `--surface` | on `--surface-2` |
|---|---|---|---|
| `--text` | 15.47 | 16.87 | 14.67 |
| `--text-dim` | 7.46 | 8.14 | 7.08 |
| `--text-mute` | 4.91 | 5.35 | 4.65 |
| `--accent` | 4.89 | 5.33 | 4.63 |
| `--accent-bright` | 6.55 | 7.14 | 6.21 |

White on Paper's accent (the checkbox tick) is 5.47, and the ground on it (the
primary button's label) 4.89.

In the dark palette the muted role is the tight one, and on the raised well it misses
AA: **no caption, label, or tick may be set in `--text-mute` on `--surface-2`**.
Paper's muted ink clears it there (4.65), but a rule that holds in one palette only is
not a rule the stylesheet can use, so the ban stands for both. That is
the whole reason Gradio's floating "Plot" chip is retired in the chrome cleanup
below rather than recoloured, and it is the constraint to check before putting
new text on a well.

The picked chip decided above composites a fourth ground the app never declares
as a token: `--accent` at 14% over `--surface`, `#38241a`. Measured on it,
`--accent-bright` is **5.64**, `--accent` **4.40**, `--text-mute` **3.83**. Only
the first clears AA, which is what settled the chip's ink.

## 3. Type system

**Revised by #132** (superseding the original zero-webfont decision). The type is
now two self-hosted faces, a display serif + a grotesque sans, the same two-face
shape Claude's own presentation system uses (a serif statement over a grotesque
support), so copy reads as designed rather than as a neutral system-sans delivery
vehicle.

**Revised again by #456** (the pick on #425): the type is **one** self-hosted face,
Inter, for every role, each role at the size, weight, tracking and line-height it
had in the two faces it replaced (Fraunces for titles, Hanken Grotesk for the rest).
Titles are told from the text under them by size and weight alone.

| Slot | Face | Used for | Licence |
|---|---|---|---|
| Every role | **Inter** (variable, 100 to 900) | titles, ledes, body, captions, control labels, tabular figures | OFL |

Why one face: on #425 the owner was shown the app in Inter alone, in two other
pairings and in today's, and picked Inter ("go with inter, lock it"), the face
anzrcdata.com sets its sheets in. It is a sans drawn for screens at small sizes,
which is most of this app's text, and it carries tabular figures, so numerics ride
its `tabular-nums` rather than a second face. The fallback is the system sans, so
no role falls back to a serif. Gradio's own `--font` and `--font-mono` name the same
stack, so the page loads one face and nothing else: Gradio's IBM Plex Sans and Mono,
which a visit used to fetch though no text was set in them, are no longer named.

**Loading.** Self-hosted woff2, latin-subset (Fontsource's
`@fontsource-variable/inter@5.3.2`, 48,368 bytes, where the two faces it replaced
were 69,824), base64-embedded as an `@font-face` data URI inside the injected stylesheet: no external request, no Space static-file
config, no CSP surprise, deploys as clean as the system-sans it replaces. The
face is named once (a `FONTS` mapping beside `TOKENS`), so a face swap is one
edit, not a sweep. `font-display: swap` and a system-sans fallback stack keep the
first paint legible before the woff2 lands.

Eight roles (sizes lifted slightly for the display serif's presence while titles
were in one, and kept at #456):

| Role | Face | Size | Weight | Tracking | Line-height | Colour |
|---|---|---|---|---|---|---|
| Page title | Inter | 34 | 600 | -0.01em | 1.1 | text |
| Section heading | Inter | 22 | 600 | -0.005em | 1.2 | text |
| Insight title | Inter | 20 | 600 | none | 1.25 | text |
| Lede | Inter | 17 | 400 | none | 1.5 | text-dim |
| Control label | Inter | 12 | 600 | 0.06em, uppercase | none | text-mute |
| Body | Inter | 15 | 400 | none | 1.6 | text |
| Caption | Inter | 13 | 400 | none | 1.5 | text-mute |
| Numeric readout | Inter | 14 | 550 | tabular-nums | none | text |
| Subject line | Inter | 18 | 600 | none | 1.3 | text-dim |

_Amended 2026-11-15 (#327): the **page title** role is no longer on the page. The
full-width title row is gone, and the page's top-level heading is the short name in
the header, set in Inter 600 at 20 so it sits on the tab strip's row. No tab opens
with a **section heading** either, which reverses #113 (see §14). Nothing on the
page uses either role now, so the stylesheet no longer carries a rule for them._

_Added 2026-11-16 (#329): three roles for the pilot and card pages, defined under
"The pages (#329)". The **page name** is Inter 600 at 30 (24 at 640px and under),
-0.01em, in text: the subject's name over its page. The **tile figure** is Inter
600 at 26 (22), in text, proportional figures as a standalone number takes. The
**caption** on those two tabs is Inter 400 at 14, line-height 1.5, in text,
where the caption role above is 13 in text-mute and was drawn in the accent inside a
card; the other tabs keep that role until their own tickets._ _Amended 2026-11-16
(#333): inside a card that role is in the text colour on every tab, as the field-standing
line is. The accent is a link's._

The **subject line** (§14) is the one role added by #132: it states the subject once
above the cards, at 600 at 18 (between the insight title and the lede),
so it reads as the heading of the answer, not another control label.

- **Reading measure** bounded to ~62ch; no paragraph runs the full width of a
  wide monitor. _Exception, decided 2026-07-26: the **FAQ** answers. Its boxes are
  full-width, one question per row, and the answer fills its box, so on a wide monitor
  those lines do run past the measure. Two attempts to bring them onto it were reverted
  at the maintainer's call: capping the card left one narrow column with the rest of the
  screen empty, and flowing the cards into as many measure-wide columns as fit broke the
  one-question-per-row reading order. The layout is the decision and #85's criterion 4 is
  answered against it, so treat the FAQ measure as settled rather than outstanding._
  _Amended 2026-11-15 (#327): the page itself is now one column capped at 1,280px and
  centred, so a box is never wider than a 1440 window made it. At 1920 the content was
  1,856px wide and the longest FAQ paragraph averaged 273 characters a line; it is
  1,216px and 176 at every width from 1440 up. The FAQ's own layout is unchanged: one
  box per row, the answer filling its box._
  _Amended 2026-11-18 (#338): a third layout was prototyped and turned down at the
  maintainer's call, and the exception stands. The questions were listed down the
  left as links, fixed in view, with the answers down the right in boxes as wide as
  the measure. That is the third attempt to bring the answers onto the measure and
  the third reverted: the narrow boxes made the page half as long again (7,648px to
  11,901px at 1440) and the scrolling itself awkward, where the full-width boxes are
  easy to read. What was kept from it is the way to a question. The tab opens on its
  questions as a list of links grouped by tag, over the boxes, at every width: three
  columns on a desktop (278px) and one on a phone (840px). Once the list has scrolled
  out of view a button, "All questions", stays in the bottom right corner of the
  column and brings the tab back to its top. This reverses the removal of the
  contents list, which had gone as a page of links to what the reader could already
  see: at 21 boxes over several screens the reader cannot see them. A box brought
  into view by any link to it stops 16px short of the window's edge._
  _Amended 2026-12-16 (#455): the page is open, the window less a 32px gutter each
  side, and the FAQ alone keeps the column: 1,216px of content, centred, at every
  width from 1,280 up._
- **Figures**: `font-variant-numeric: tabular-nums` (Inter carries tabular
  figures) only where digits align in a column (axis ticks, table rows). Standalone
  large numbers (coverage stats, hero) use proportional figures, since tabular makes
  a `121` look loose at display size.
- The old "Result title" role is renamed **Insight title** (§12): a plot's title
  inside its bounded card, no longer echoing the subject (§14).

## 4. One numeric convention

The same idea is written one way everywhere — every chart title, hover, legend,
axis, and readout.

| Quantity | Convention | Example |
|---|---|---|
| Share | whole percent; two decimals, trimmed, under 1% and over 99% | `19%`, `0.12%`, `99.78%` |
| Count + sample size | `count / total unit`, thousands-comma'd | `134 / 2,000 decks` |
| Score (inverted finish) | two decimals, with the sense once | `0.62 (1 = 1st)` |
| Imputed value | a trailing `*` on the decided number | `3 / 24*`, `0.62* (1 = 1st)` |
| Change in a share | signed, the exact gap between the two shares as written | `+2%`, `+1.41%` |

Retires the current split (`n=12` in one chart, `12/2000 decks` in another).

_Changed 2026-12-14 (#399): a share was a trimmed two-decimal percent everywhere, which
claims a precision a count of a few hundred cannot carry ("33 (19.41%)" of 170 events).
It is now a whole percent, rounded half up. Within a point of either end it keeps two
decimals, so a sub-1% share reads its real value and 1,814 of 1,818 reads 99.78%, not a
100% that claims every one. A change is the exact gap between the two shares as written,
so it adds up whichever form they take (0.59% and +1.41% make 2%). The graph's own edge
and card labels follow the same rule, retiring their "<1%". Share axes keep the
two-decimal tick form: a tick is an exact round value._

_Added 2026-11-16 (#329): the **change in a share** is the difference of two shares
as they are written, so the three numbers a reader sees add up (31.82% and +2.3% make
34.12%). It is always shown beside the share it started from ("from 31.82%"), which
is what makes it read as the gap between two shares and not as a rate of growth. Not
"pts": in this format a point is what a card costs._

_Amended 2026-12-15 (#441): in a table the change is a column of its own with no
"from" beside it, one number a column (the owner's ruling of 2026-12-14, #395). The
column's heading names the year it is against ("Change from 2025"), and on
Metagame's table the share it started from is that year's bar of the trend in the
same row. See "Metagame as one table (#441)"._

**The imputed mark** (#166, added 2026-07-28). Every value the project decided
rather than the source supplying it carries the rule that decided it in the graph
(`Event.fieldImputed`, `Deck.normImputed`, `Deck.placementImputed`), and until #166
no surface read one. The mark closes that: one glyph, one meaning, on the number
whose provenance is in question and not on the unit or the sense beside it, with a
single legend line per plot rather than one per point (§14). Each number is marked
on its own rule, because they are decided one at a time: a placement read off a deck
title can sit against a field the source counted. The rule name stays off the
screen; a reader needs to know the number is ours, and "Rule B" answers a question
only the record can hold.

_Exception, 2026-11-17 (#346): the Community page marks nothing. A field the build
settled is shown there as the number it is, on a dot's hover and as the largest
field, with no `*`. The maintainer ruled the reader does not need it on that page.
The rule above stands on every other surface. See "The Community page" below._

## 5. Categorical palette (charts and graph share it)

One eight-hue set serves **both** chart series and the graph's node kinds — a
Deck is the same blue as a dot or a line. Validated colour-blind-safe on the dark
surface (`#1c1917`) with `scripts/validate_palette.js` from the `dataviz` skill:
worst adjacent CVD ΔE **8.4**, all eight clear **3:1** contrast.

| Slot | Hue | Hex (dark) |
|---|---|---|
| 1 | blue | `#3987e5` |
| 2 | orange | `#d95926` |
| 3 | aqua | `#199e70` |
| 4 | yellow | `#c98500` |
| 5 | magenta | `#d55181` |
| 6 | green | `#008300` |
| 7 | violet | `#9085e9` |
| 8 | red | `#e66767` |

Paper's eight (#451), the same families in the same slots, stepped for its light
card: each at least **3.1** on the ground and the card, and the three set as text (the
blue figure, the aqua and red finishes) at least 4.5. The violet is deeper than that
asks, so that its palest class step still clears 3:1 (3.06). Validated on Paper's card
(`#fdfcf9`) on #410: worst adjacent CVD ΔE **9.1**.

| Slot | Hue | Hex (Paper) |
|---|---|---|
| 1 | blue | `#0568ca` |
| 2 | orange | `#e65f0d` |
| 3 | aqua | `#00785d` |
| 4 | yellow | `#ad8308` |
| 5 | magenta | `#e8538a` |
| 6 | green | `#299e1f` |
| 7 | violet | `#5e4eb3` |
| 8 | red | `#be3a40` |

Paper's class steps are its violet mixed toward its card as the dark ones are toward
theirs (`#5e4eb3, #796cbf, #9489cb`, and `#5e4eb3, #7062bb, #8275c3, #9489cb` for a
card's four), and its first-played ramp is `#9f3200`, the orange, `#e28555`, `#ddaa8a`,
whose palest stop is 2.0 to 1 on the card where the dark ramp's would be 1.5. A name or
a number on a fill is set in the ink or white, whichever reads better: on Paper the
ground is no longer the dark one of that pair.

Re-validate after any change:

```sh
node scripts/validate_palette.js "#3987e5,#d95926,#199e70,#c98500,#d55181,#008300,#9085e9,#e66767" --mode dark --surface "#1c1917"
node scripts/validate_palette.js "#0568ca,#e65f0d,#00785d,#ad8308,#e8538a,#299e1f,#5e4eb3,#be3a40" --mode light --surface "#fdfcf9"
```

**Assignment rules (non-negotiable):**

- Assigned in **fixed order, by entity, never cycled**. A filter that changes the
  series count must **not repaint the survivors** — colour follows the entity,
  never its rank. (This reverses today's ADR-0013 colour-by-position; see §9.)
- Colour tops out at eight distinguishable series. Past eight, do **not** generate
  more hues — switch to emphasis (§6). _Narrowed by ADR-0013's #117 amendment: past
  eight, hue may continue on `palette.EXTENDED` as a **tracing** cue on faded lines,
  never as direct colour and never as identity. `assign` still refuses a ninth direct
  hue._ _Withdrawn 2026-11-17 (#334): the one chart that drew faded lines is a list,
  so nothing draws past the eighth hue and `palette.EXTENDED` is removed. The rule
  stands as first written. See "Meta share as a list (#334)"._
- **The mechanism**, which is the part that was missing and is why the rule above kept
  being broken. _Decided 2026-07-29 (#172): hue is assigned once over a **stable entity
  universe** and that map is **filtered** for the series actually drawn. Assigning over
  the drawn subset re-ranks it, and a re-rank is a repaint. That is exactly what the
  Meta tab's manual pick panel did: measured, dropping the middle of three picks moved
  a survivor from `#199e70` to `#d95926`, and re-adding the removed pick did not undo
  it, leaving the two archetypes permanently swapped._
- **The universe each chart assigns over** is named at the caller. _Decided 2026-07-29:
  the Meta trend's is every archetype in **latest-year rank order**, not
  alphabetical order, because the tracing scale the #117 amendment above allows stays
  distinct only for its first **32** slots and the widest cut draws 31 lines: rank order
  is what keeps those 31 inside that prefix. The consequence, accepted: a hand-picked
  pair no longer draws slots 1 and 2, it draws the hues those two archetypes carry
  everywhere else, which is the point of the change. It also ends the state where the
  cut chart and the manual chart painted one archetype two colours on a single scroll
  (measured, Oracle `#d55181` against `#3987e5`)._ _Retired 2026-11-17 (#334): both
  of those charts are gone, and the universe with them. An archetype's own page
  draws its one or two lines in the palette's first two hues (#332)._
- **Stability never costs distinctness**, which is the rule that ranks the two when a
  universe is longer than the scale. _Decided 2026-07-29 (#172), after the first
  hand-picked trio tried on the running app drew two of its three lines in one hue: the
  tracing scale is 32 hues and the universe is 126 archetypes, so four of them share
  every hue, and a filtered universe map is not safe to draw as it stands (Artifact at
  universe 82 and Breakfast at 114 both took `#25d0d0`). The universe hue is the
  default and a line moves to the first free hue only where another line on the same
  chart already holds it. Two lines the same colour is the one thing hue must never do,
  since the legend can name them and the chart still cannot tell them apart, so it
  outranks stability where the two conflict. Placed in two passes, and the order is the
  rule rather than an implementation detail: every line that can hold its own universe
  hue is given it **first**, and only the collided lines are then placed into what is
  genuinely left over. Resolving in one walk instead reads "first free hue" against a
  set that is still being built, so a hue counts as free only until the walk reaches the
  archetype that owns it, and adding a chip repaints a line already on the chart — the
  §5 failure this rule exists to close, reintroduced by the fix for it (caught in review,
  same day). The residue is narrow and is the smaller failure: a **displaced** line has
  no hue of its own to hold, so it moves as the leftovers change. The cut charts never
  reach it at all, their 31 lines rank into the distinct first 32 slots and nothing is
  displaced at any of the three cuts._ _Retired 2026-11-17 (#334) with the universe
  it ranked: no chart draws more lines than it has direct hues._
- **The exception**, decided rather than fixed. _Decided 2026-07-29 (#172): the two-line
  **head-to-head** and **archetype-timeline** charts colour by **position** (slots 1 and
  2), not by entity, and that is correct. The reason lived only in the code (the comment
  in `_head_to_head_figure`) and nowhere in this document: two distinct pilot ids can
  share a display label, so assigning by entity would dedup them onto one slot and
  collapse the two lines into one. The failure mode this section exists to prevent does
  not arise there either, since removing one of the two hides the chart rather than
  repainting a survivor. A later pass must not "fix" this into a bug._
  _Amended 2026-11-16 (#332): the share chart on an archetype's page joins them. It
  draws the page's one or two archetypes in slots 1 and 2, keyed by tag, so each is
  the hue the finishes chart under it draws it in._ _Amended 2026-12-15 (#445): that
  chart is the page's own drawing now, a column a quarter, and keeps the two slots.
  See "An archetype's Share over time (#406, #445)"._
- Two charts #172 checked and **closed with a reason rather than a change**: the card
  **adoption** chart's repaint is already dead (#126 capped it at the subject plus one
  card, so there is no non-tail pick to remove), and the **player leaderboard** chart has
  no control that varies its entity set at all.
  _Amended 2026-12-14 (#396): the player leaderboard chart is gone. See "The
  leaderboard (#336)"._
- _Added 2026-12-14 (#419):_ **one hue in three steps, for a second level on one
  card.** The Specialisation card draws a pilot's archetypes in the palette's first
  five hues and their broad classes in three steps of its violet
  (`palette.CLASS_STEPS`). See "A pilot's Specialisation card (#419)".
  _Amended 2026-12-14 (#432): a card's Usage card draws its broad classes in four
  steps of the same violet (`palette.CARD_CLASS_STEPS`), since it names the four
  largest. See "A card's Usage card (#432)"._

## 6. Charts

- **Title** leaves the Plotly figure and becomes a page heading (result/section
  role, §3), not Plotly's font inside an image.
- **Gridlines**: solid hairline `#2c2c2a`, recessive, never dashed.
- **Axis / ticks**: muted `#898781`; ticks tabular and thousands-comma'd.
- **Marks**: keep the ADR-0013 read — thin dashed join (asserts no trend between
  years) + hollow observation markers — with a **2px surface ring** on markers so
  overlaps do not muddy. _Amended 2026-07-29 (#172): the surface ring stands in for
  "hollow" only where the points sit on bare surface. Over a translucent fill it stops
  being one: measured, the disc interior read (28,25,23) against a band of (32,44,59),
  a 36/255 channel delta, on 6 of 6 band-facing markers on the pilot rivalry chart, 66
  of 67 on the archetype pair, and 58 of 74 on the **solo** archetype timeline (whose
  fill-to-axis has the same defect and which the parked item never mentioned). On those
  charts the marker fill is now fully transparent and the ring reads against whatever it
  covers. The scope rule, which is what a later pass needs rather than the change
  itself: **occlusion is preferred over transparency only where nothing is painted
  beneath.** That is why the player leaderboard chart keeps the opaque fill (32 of its 36
  markers overlap, and nothing is drawn under them) and the rivalry charts do not (0 of
  8 markers overlap on the pilot chart, so the fill was buying nothing there).
  _Amended 2026-12-14 (#396): the player leaderboard chart is gone, so it is no
  longer a case of the rule. The rule stands._
  _Amended 2026-11-17 (#335): the solo archetype timeline paints nothing under its
  points any more, so by the scope rule it is back on the opaque fill. And a ring
  under 8px across is drawn with a 1.5px outline, since 2px all but fills it: the solo
  timeline's (7px) and a pair chart's once it holds enough events ("The finish
  timelines" below)._
  _Amended 2026-12-15 (#442): the archetype page draws no timeline, solo or pair, so
  neither is a case of the rule any more. The rule stands._
  _Amended 2026-12-16 (#447): card adoption, the last line of years, is a column a
  quarter. No chart draws a dashed join or an observation marker, so this rule and
  the scope rule under it govern nothing now. A chart drawn as columns is
  "A card's Adoption over time (#447)" below._
  _Amended 2026-11-16 (#336): a band is painted under that chart now, beneath 12 of
  its 37 markers. It keeps the opaque fill: 35 of the 37 overlap another, and the
  band is faint enough (the accent at 0.10) that the fill is within 22 of 255 of it
  on every channel, against the 36 measured on the rivalry band._ The cost
  accepted: on the archetype timeline at phone width 75 of 116 discs overlap, and
  crossing rings read muddier than occluding ones. Taken because that chart's density is
  a separately acknowledged problem, and because the two rivalry charts must not drift
  apart in how the band reads._
- **Legend / emphasis**:
  - ≤ 4 series: direct end-labels.
  - 5–8 series: legend present, one colour per entity.
  - **> 8 series (the meta/adoption default cut): emphasis.** All lines recede to
    grey; one is raised in `--accent-bright` on **legend click-to-isolate**. This
    is Plotly-native and does **not** depend on point-level hover, which `gr.Plot`
    cannot provide (#78). _Superseded by ADR-0013's #117 amendment: lines recede in
    their own hue faded, the raise is that hue at full strength, emphasis applies at
    every width, and the click raises rather than isolates (Plotly's `toggleothers`
    turns the whole legend on from a hidden start)._ _Retired 2026-11-17 (#334): the
    meta share chart was the only one past eight series, and it is a list now. No
    chart draws on emphasis. See "Meta share as a list (#334)"._
- **Legend placement**: never in a column beside the plot. Plotly's default puts it
  to the right *inside the figure's width*, so it takes its space from the plot: at a
  phone's 390px the meta chart's fourteen names claimed about half of it. A figure has
  one layout and no media query reaches inside it, so the legend goes where it costs no
  width at any size: horizontal, **below** the plot for the wrapping many-series charts
  (meta share, card adoption), **above** for the two-entry rivalry charts, whose range
  slider already owns the space underneath. A chart legend carries **no fill and no
  outline**: a hairline accent box round the strip was tried and dropped at the
  maintainer's call (2026-07-26), so do not add one back. _Amended 2026-12-15
  (#445): no meta share chart is left. An archetype's share is drawn by the page
  itself, its key over the plot, so card adoption is the one chart under this rule._
  _Amended 2026-12-16 (#447): card adoption is drawn by the page too, its key over the
  plot as the archetype's is, so no chart is under this rule._
- **Chart chrome is set in the app's body face**, never left to Plotly's default
  `"Open Sans", verdana, arial`. `gr.Plot` draws into the page's own DOM, so the
  injected `@font-face` covers the SVG and naming the stack on the figure is enough.
  _Amended 2026-12-16 (#447): no chart is a Plotly figure, and the app has no
  `gr.Plot`. Every chart is the page's own markup in the page's own face._
- **Range slider** (head-to-head): moves out of the figure into a control row
  above the chart; the in-figure "◀ drag ▶" annotation is dropped. _Amended
  2026-12-14 (#422): the head-to-head has no range control. Its chart has the Older
  and Newer step in its place, and the archetype comparison keeps the strip._ _Amended
  2026-11-17 (#335): it never left the figure. Under a timeline it is a plain neutral
  strip with no words ("The finish timelines" below); the landscape keeps the tinted,
  labelled one. Since 2026-11-17 (#366) the landscape's is that strip too._
  _Since 2026-12-15 (#441) the landscape is a table and has no range control: the
  strip is the finish timelines' alone. See "Metagame as one table (#441)"._
- Single-series charts (pilot performance) carry no legend box — the title names
  the one line.

_Added 2026-11-17 (#346): the Community page draws its three charts on a time axis
(the dots, the running count, the months) as SVG by its own script
(`community.SCRIPT`), not with the chart library, and its yearly bars as markup. This is a second way
of drawing a chart in the app, accepted for that page and no other: it is the first
page a visitor loads, a dot per event packed so none overlap is not a figure the
library draws, and a page without a library chart does not ask for the library. The
rules above that are about the chart library's figures do not reach it. The ones
about what a chart looks like do: hairline gridlines, muted tabular ticks, the
shared palette, the app's body face. See "The Community page" below._

_Added 2026-12-16 (#448): **every drawn mark says its value in the app's one box**
(`.cm-tip`, `theme.tip_js`), at once under the pointer, under a finger, where a tap
leaves it up until the next tap off it or a scroll, and on the keyboard's focus where
the mark is a button (a Finishes dot). The figure is the box's strong line and what it
is of is under it: a Finishes dot "49 / 143" over its event, a class's bar its count
and share as its row prints them, a step of a running count the count after it over
its event, its day and who finished ahead. A mark too thin to point at answers over
its lane or its cell: a step's column of the plot, a year of the share trend, the
cell of a standings track or a share bar. No mark carries a `title`, the browser's own
box, which comes a second late, takes no style and never shows under a finger; a
mark's `aria-label` stays. A box names no pilot the page or the row does not already
name. The Community page's charts (#340) and the share charts (#445, #447) are under
the same rule and the same box; every other chart takes it through `theme.MARKS_JS`._

## 7. Graph

- **Ground**: `--surface` `#1c1917` — retires the white vis.js slab.
- **Nodes**: uniform dots, name beside the node, quantities on edges (the signed
  viz rule, unchanged). Weighted views size the dot within a bounded range.
- **Node colour**: drawn from the eight-slot set. Because any two kinds can be
  adjacent, kind-colour is a **secondary** cue — the node label plus an on-screen
  colour key carry identity, never hue alone. (Exact kind→slot assignment is
  finalised in the graph child issue.)
- **Grouped views** (head-to-head, co-occurrence): tint by group using slots
  1–3, the trio that stays distinct under adjacency. _Amended 2026-12-14 (#422):
  co-occurrence is the one grouped view drawn. The head-to-head's two pilots keep
  slots 1 and 2 as their hues on its chart and its head._ _Amended 2026-12-15
  (#436): no view draws a graph, so none is grouped._
- **Edges**: hairline on `--text-dim`; tinted to the group in grouped views,
  neutral otherwise. Labelled quantities stay on the edge. _Amended 2026-12-14
  (#432): no graph labels an edge any more. A card's usage was the one that did,
  and the renderer's drawing of an edge's quantity went with it; an edge states
  its rate on a hover._ The neutral hairline
  was `--border` until it was measured against the ground it is drawn on rather
  than the page ground: 1.36:1 on `--surface`, a line inferred from the gap
  between two nodes rather than seen. `--text-dim` is 7.80:1, well past the 3:1
  WCAG asks of a graphical object that carries meaning, which an edge does here.
- **Height**: responsive, replacing the fixed 760/700px; details panel visible
  without scrolling.
- **Details panel**: field labels and hierarchy, the Moxfield link as an
  affordance, on the dark palette.

_Amended 2026-11-16 (#330): the colour key and the details are no longer inside the
graph's frame. They are a panel beside it, with the page's list. See "The graph
beside its panel (#330)"._

_Amended 2026-11-16 (#331): the dots are no longer uniform. The node a graph was
asked about is drawn larger, and a hovered or selected node dims what is outside its
neighbourhood. See "The subject, and a node in focus (#331)"._

## 8. States, first contact, provenance

- **One treatment for all five states**: nothing picked, running, empty result,
  a refused trend, too-large-to-draw (`_refine_alert`). Progress feedback on every
  query-running action. Add the missing Trends empty states.
- **Cold start** lands on a drawn default or 2–3 one-click examples (which one is
  a child-level decision), never an empty canvas. _Amended 2026-11-15 (#328): Cards
  takes the examples, three chips under its controls. Pilots takes neither: see
  "The controls (#328)"._ _Amended 2026-11-18 (#340): Archetypes takes five._
- **Provenance / credit** on screen: a coverage row (108 events, 1,083 pilots,
  4,591 decks, 4,995 cards, 2023–2026) and which snapshot the artifact was built
  from; a real favicon and social preview. _Amended 2026-07-26: the links to the
  repo, to 7phstats upstream, and to the licence were dropped from the footer at the
  maintainer's request during the v1 walkthrough, in favour of a contact line (who to
  tell when a hand-curated archetype is wrong). That credit survives in `README.md`,
  which a Space visitor never sees; #85's criterion 13 is closed on this decision
  rather than on the links being present._ _Amended 2026-11-15 (#327): how fresh the
  data is no longer sits only in the footer. The header states it on every tab
  ("162 events, updated 6 Nov 2026"), and the footer writes the date the same way._
- **Value provenance** is disclosed where a reader sees the value itself, by §4's
  mark. Shipped on the **head-to-head hover** (_gone since 2026-12-14, #422: the
  mark is on the finish in the head-to-head's panel_), which is where #166's two cases meet:
  Pats Birthday Brawl's `3 / 24*` against SSWam's counted `5 / 88`, and a minted
  norm's `0.62*` against a source-scored `0.62`. _Decided 2026-07-28: the aggregate
  charts are deliberately left unmarked, and the reason is what the mark means rather
  than how rare the case is. On a surface drawing a raw value the mark says "this
  number is ours". On a mean it can only say "some of the decks behind this number
  are", a different claim in the same glyph. Measured on the artifact, of 3,268 drawn
  archetype-event points 90 rest wholly on decided norms and 22 on a mix, so both
  claims are live and no reader can tell which one an asterisk is making. Aggregate
  disclosure needs its own form (a count of the decided decks beside the deck count
  the hover already carries), not this one. The 83 decided norms of 4,567 ranked
  decks, 1.8%, stay queryable meanwhile._

## 9. ADR impact

The emphasis model (§5–6) reverses **ADR-0013**'s rule that trend charts colour by
position-in-selection and lean on the legend for identity. Emphasis is more honest
at ~15 lines, but it is a deliberate change to a signed decision — it needs domain
sign-off and an ADR amendment before the meta/adoption charts are rebuilt. Until
then, treat §5–6's emphasis as proposed, not final.

## 10. Terminology

On-screen terms match `CONTEXT.md`'s vocabulary (Pilot, Deck, Board, Archetype,
Macro, Year, Placement, Points); nothing from its `_Avoid_` list appears; labels
and buttons are written in reader language, not internal parameter names.

## 11. Information architecture (subject-first)

The app is organised by **subject**, not by output modality. It once split
Explore (graph views) from Trends (chart views) — a split by rendering pipeline,
not by what a visitor wants to know, which scattered each subject across both tabs
(Pilot head-to-head appeared in both). The subject-first regrouping (#119) put
every view under three subject tabs behind a view-picker, and #126 takes the next
step: where a subject's graph and its temporal trend share **exactly the same
filters**, one Draw renders both, stacked, so the structural answer (graph) and the
temporal answer (trend) sit together under one control set. Pilots and Cards each
collapse to **two views**, one Draw per view rendering all of that view's plots.
_Amended 2026-11-15 (#328): "one Draw" below now reads "one pick". Picking the
subject draws the view, and the pilot head-to-head alone keeps a Draw. See "The
controls (#328)"._

| Tab | Views (one Draw per view; a view renders all its plots) |
|---|---|
| **Pilots** | **Pilot overview**: neighbourhood (solo) + archetype affinity + performance over time (one pilot); **Head-to-head**: neighbourhood pair + head-to-head timeline (two pilots, second required) |
| **Cards** | **Card overview**: usage + adoption over time, a column a quarter since #447 (one card + board); **Co-occurrence**: a "Played with" table + adoption over time, and for a pair its co-occurrence by year (card + second card + top-N + drop-lands, board-agnostic; a co-occurrence graph until #436) |
| **Meta** | meta share over time |
| **Archetypes** | the metagame landscape: meta share against finish for one year (entered by year) |
| **Hidden gems** | rare cards crowding their own archetype's best decks (no controls) |
| **Player leaderboard** | who the leading pilots are and how long the record took to say so (#135; no controls) |

_Amended 2026-11-16 (#332): the Meta row is the **Metagame** tab and holds the
landscape under the share chart, and Archetypes is one archetype's page. See "The
field and the archetype (#332)"._

_Amended 2026-12-15 (#441): the **Metagame** row is one table, share and finish for
the year picked, a row an archetype. See "Metagame as one table (#441)"._

_Amended 2026-12-15 (#437): the **Hidden gems** row is gone. The feature was removed
whole (ADR 0032). See "Hidden gems removed (#437)"._

_Amended 2026-12-14 (#396): the Player leaderboard row is the standings alone, and
its lede reads "Who the leading pilots are, and how settled each rank is." See the
note of the same date under "The leaderboard (#336)"._

_Amended 2026-12-14 (#417): the Player leaderboard tab has one control, a finder,
and its lede reads "The leading players of the biggest events, and what each has
done at them." See the #417 note under "The leaderboard (#336)"._

_Amended 2026-12-14 (#411): Pilot overview is the Finishes card and archetype
affinity. The neighbourhood graph and the performance chart are no longer drawn
there; the head-to-head row is unchanged. See "A pilot's Finishes card (#411)"._

_Amended 2026-12-14 (#412): Pilot overview opens with a player card in the page
head, over the Finishes card and archetype affinity. See "A pilot's player card
(#412)"._

_Amended 2026-12-14 (#419): archetype affinity is no longer drawn. Pilot overview is
the player card, the Finishes card and, for a pilot with an archetype at three or
more events, a Specialisation card under it. See "A pilot's Specialisation card
(#419)"._

_Amended 2026-12-14 (#422): Head-to-head is a head of three boxes over one card,
"Finishes at shared events". The neighbourhood pair and the head-to-head timeline
are no longer drawn. See "Two pilots' head-to-head (#422)"._

_Amended 2026-12-15 (#433): a pair with three shared events or more also gets a
second card under the Finishes card, "Running count at shared events". See "Two
pilots' running count (#433)"._

- **Two archetype tabs, two reader questions.** Meta and Archetypes (#145) are both
  about archetypes, so each states the question that is its own: Meta answers "who is
  played, over time", Archetypes answers "who wins". Each tab's lede carries its
  question, since the titles alone do not separate them. Archetypes is single-view and
  has no Draw button, following the Meta precedent: it draws Plotly aggregates, which
  are cheap enough to render on open and re-render on its year selector, where the
  Pilots tab's Draw exists for the pyvis graphs. _Amended 2026-11-15 (#328): the
  pyvis graphs draw on a pick too. The one Draw left on Pilots is the head-to-head's,
  and it is there for the second pilot, not for the graph._
  _Reversed 2026-11-16 (#332): the two tabs are no longer split by question ("who is
  played" against "who wins"). They are cut by level: Metagame is the whole field,
  share and finish both, and Archetypes is one archetype, share and finish both. See
  "The field and the archetype (#332)"._
- **Subject selected once.** The subject (a pilot, a card) is chosen at the tab
  level and reused across that tab's views, so a visitor picks a pilot once and
  moves between its views without re-selecting. Head-to-head, which needs two
  pilots, takes the second in its own control.
- **One Draw, both modalities.** Within a view, one Draw fans out to a subgraph
  query and a series query; the graph and chart pipelines stay separate under the
  hood (ADR-0013), only the presentation is combined. Plots stack vertically,
  graph(s) first then trend, each with its own heading and short explanation, the
  methodology caveats (#101) demoted into a details panel per §8, not deleted.
- **States compose.** Within one view a graph can hit "too large → refine" while a
  trend hits "not enough history → refused" (or vice versa); the plot that can draw
  draws, the other shows its own note in place, and no combination breaks a sibling.
- **One deliberate reduction.** The old Adoption-over-time view's free "compare with
  other cards" multi-select (arbitrarily many overlaid cards) is dropped; the
  co-occurrence pair (subject + one second card) becomes the only multi-card
  compare. This is a conscious reduction against #119's "preserve every view"
  principle, accepted for the cleaner two-view shape, not an oversight to re-add.

The **Adoption over time** trend is the same in both card views: Card overview scopes
it to the chosen board, Co-occurrence draws it board-agnostic (across both boards),
with no board qualifier text since there is no board control there. It plots both
cards when a second is chosen in Co-occurrence, the subject alone otherwise.
_Amended 2026-11-16 (#329): with a second card it also plots the decks running both,
as a third line. See "The pages (#329)"._
_Amended 2026-12-16 (#447): it is a column a quarter, the chart an archetype's share
is, and with a second card three columns a quarter, the third the decks running
both. See "A card's Adoption over time (#447)"._

Placement note: *hidden gems* is entered by archetype and outputs cards. It once
sat under **Meta** (beside meta share) only to keep Meta from being a single-view
tab, but #125 reversed that trade-off: gems is now its own top-level tab, and Meta
holds meta share over time alone. The structure is seven tabs, **Pilots (2), Cards
(2), Meta (1: meta share), Archetypes (1: the landscape, #145), Hidden gems (1),
Player leaderboard (1: the field-wide board, #135)**, plus the FAQ tab (#133), which
carries no plot. The gems view itself is unchanged by the move (its query, archetype
entry, and the `SliceTooSmall` refusal per ADR 0012 are intact); only its placement
changed. _Amended 2026-11-16 (#332): still seven tabs, now **Metagame (1: meta share
and the landscape), Archetypes (1: one archetype's page)** in place of Meta and the
landscape's Archetypes._ _Amended 2026-12-15 (#441): **Metagame (1: the table of
a year's field)**, one card where it held two. See "Metagame as one table (#441)"._ _Amended 2026-12-15 (#437): hidden gems has no placement, the
feature is removed. See "Hidden gems removed (#437)"._

_Decided 2026-07-29 (#172): the tab strip **scrolls sideways** on a narrow screen,
and every one of the seven tabs renders on it. Measured at 390px the seven tabs need
607px against 326px of container, so Gradio sliced four of them behind a "..."
overflow menu, and a tab selected from that menu left **no** button on the strip
carrying `.selected` or `aria-selected` at all: four of seven tabs could not show
"you are here" on the device the PRD names primary. The strip is the app's top-level
control, so that is the same defect §12 already fixed one level down when it stopped
clipping the fourteenth legend entry ("on that chart the legend is the control, so a
clipped entry is an archetype the reader cannot raise"). Wrapping the strip so all
seven sit at rest was built, measured and **rejected**: it costs 39px off the top of
every phone page, permanently, in a ragged three-row block of chrome, and needs a
media query to keep desktop unchanged. Scrolling costs nothing (measured: the first
lede sits at the same pixel at every width from 320 to 1440) and needs no breakpoint,
so an eighth tab adds scroll width rather than a row. This is §6's own legend argument
on the other axis: put the element where it costs no space at any size. The cost
accepted: the tabs past the edge need a swipe, with 80% of the next tab cut at that
edge as the affordance that they are there._

_Amended 2026-11-15 (#327): the strip is part of the header. From 1100px up it sits
on one row between the name and the freshness line, with all seven tabs on it and
nothing to scroll. Below that it takes the row under them at the full width of the
column, and scrolls sideways as decided above. Three numbers in that decision moved.
A tab is 44px tall at every width (it was 31px), which is the least a finger can be
asked to hit. The first lede is no longer at one pixel at every width, since the
header is one row or two. And the phone's page margin went from 32px to 16px, which
at 390px put the strip's edge in the gap after the fourth tab with nothing of the
fifth showing, so a tab's side padding is 12px there (16px elsewhere) and the edge
cuts the fifth tab's label again. The cut is still what says there is more._

_Amended 2026-11-16 (#332): the first tab is "Metagame", 33px wider than "Meta". The
header is one row from 1140px up, and a phone's tabs keep the 16px a side they have
elsewhere, the edge at 390px cutting the fourth tab's label. See "The field and the
archetype (#332)"._

_Amended 2026-11-17 (#346): eight tabs, with "Community" first: the tab the site
opens on. It is 104px of strip, so the eight need 763px and the header is one row
from 1240px up. On a phone a tab takes 9px a side, not its own 16: with eight tabs
at 16px the strip's edge at 390px fell exactly where "Cards" ends, with nothing of
the fifth tab on screen and so nothing to say the strip scrolls (#172). At 9px the
edge cuts "Hidden gems" with 31px of it showing at 390, 16px at 375, 53px at 412
and 71px at 430; at 360 it falls in the gap before that label. The narrowest tab,
"FAQ", is 44px wide. See "The Community page (#346)"._

_Amended 2026-12-13 (#394): **Pilots and Player leaderboard are the second and third
tabs**, straight after Community, and the first two doorways on the Community page.
They were sixth and seventh, both off a 390px screen until the strip was swiped,
and pilots are the priority reader: 167 of the 262 draws in the app's own record
between 2026-11-17 and 2026-12-13 were pilot views (the issue's count; a draw is a
picked view, so tabs drawn at build time, the leaderboard among them, record
none). The other tabs keep their
order, Community is still the tab the site opens on and FAQ is still last. At
390px the first three tabs are whole on the strip as a visit finds it. A phone's
tabs take their own 16px a side again: in this order the 9px of #346 put the
strip's edge at 390px in the gap after "Metagame", with nothing cut. Measured at
every spacing from 5px to 18px a side, two cut a label at all four of 375, 390, 412
and 430px: 16px, and 5px, which leaves "FAQ" 36px wide. At 16px the label is
"Metagame", 65.4px wide against the 55px those four edges span, so the cut is thin
at both ends: 4.7px of it shows at 375, 19.7px at 390, 41.7px at 412 and 59.7px at
430 (5.7px hidden). Under the old order the same edges showed 16, 31, 53 and 71px
of "Hidden gems", so the hint that the strip scrolls is weaker at 375 and at 390
than it was. Those figures are Chromium's on macOS. On the Linux the checks run
on, the same labels are set about 7px wider over the first three tabs, and 13px
of "Metagame" shows at 390, so the test that holds the cut there asks for 10px
where it asked for 20. At 360 and at 440 the edge falls in a gap, as it did at 360
before. The narrowest tab, "FAQ", is 58px wide._

_Amended 2026-12-16 (#456): in Inter the first three labels are set wider, and at
16px a side the edge fell 8.9px into "Metagame" at 390 and in the gap before it at
375. A phone's tabs take 14px a side: 7.9px of "Metagame" shows at 375, 22.9px at
390, 44.9px at 412 and 62.9px at 430, each a little more than the faces before gave
at 16px. Linux in Inter is not measured here; the check that holds 10px at 390 runs
there._

_Amended 2026-12-29 (#470): "Players" for "Pilots" (#464) set the labels wider
again, and at 14px a side the edge fell in the gap before "Metagame" at 360 and at
375, with 10.5px showing at 390. No one padding cuts a tab at every width, so a
phone tab's padding now follows the screen's width: 7px a side at 358px and under,
14px at 407px and over, and between them a seventh of each pixel of screen, since
seven paddings stand before the "Metagame" label. Measured in Chromium on macOS,
27.5px of "Metagame" shows at every width from 360 to 405, 32.5px at 412 and
50.5px at 430. Under 350px and from 435px the edge still falls in a gap or leaves
too little cut to read, as it did before. A tab is at least 44px wide, which only
"FAQ" needs. The check runs at 360, 375, 390, 412 and 430 and holds 15px showing
and 15px cut off; Linux in Inter is not measured here._

---

## 12. Insight-card system (#132)

A view is N answers, not one continuous sheet. Each plot (a graph or a trend) is
bounded in its own card, so the eye reads discrete insights rather than one long
dark scroll. This retires the hairline-only result framing from #110 (§ result),
which set a plot off with a top rule alone.

- **Card.** Fill `--surface` on the `--bg` ground (the fill is what makes the card
  read as a raised object, not the rule), 1px `--border`, `border-radius: 12px`,
  padding ~`1rem 1.25rem`. Adjacent cards are held apart by a real gap (a
  `1.25rem` bottom margin), never by a shared rule, so the boundary between two
  answers is space, not a line. _Amended 2026-11-15 (#327): at 640px and under the
  padding is `0.75rem 0.75rem 1rem`, which with the page's narrower margin there
  takes a chart's plot area from 217px to 265px of a 390px screen._
- **Card head.** Inside the card, top: the **insight title** (§3), then a
  **one-line caption** (§3 caption role) naming the filters and how much came back.
  The subject is not repeated here (§14): it is stated once for the whole result set,
  above the cards. _Amended 2026-11-16 (#329): on Pilots and Cards the caption says
  what the picture holds in a sentence and no longer counts nodes or strings the
  filters on dots. See "The pages (#329)" for the caption rule._
- **Plot region, sized to content.** Retire the fixed `min(78vh,860px)` slab. Size
  each plot to how much it has to show, within a bounded band:
  - graph (pyvis iframe): every graph plot shares **one frame**, so a single uniform
    canvas reads across the tabs rather than each plot jumping to its own
    node-count-scaled height. The frame is `clamp(420px, 72vh, 760px)`: the ceiling is
    the size the pilot neighbourhood renders well at, so a desktop is unchanged in
    practice; the floor keeps a dense graph legible (the reason the earlier fixed slab
    was too small for complex graphs); and the viewport share in between is what §7
    always asked for and this section originally contradicted by pinning 760px flat,
    which on a phone was most of the screen. The pyvis document inside is a full-height
    flex column, so it takes whatever the frame gives it;
  - trend (Plotly): renders at its own natural figure height inside the card, which
    is already content-sized (a chart was never the screen-tall slab the graph was).
    _Amended 2026-07-26: a chart that carries its legend below the plot (§6) is the one
    exception, and takes a stated height instead. Plotly lays a legend out inside the
    figure's own box, so a figure left at its natural height puts that legend past its
    bottom edge and clips it: measured as the last two of fourteen archetypes missing at
    phone width, and on that chart the legend is the control, so a clipped entry is an
    archetype the reader cannot raise. The height is reserved only when a legend will
    actually be drawn, so a single-series chart keeps its natural height as before._
    _Amended 2026-12-16 (#447): no trend is a Plotly figure. A chart is the page's
    markup, as tall as it draws._
  The details panel stays visible inside the graph card without scrolling (§7).
  _Amended 2026-11-16 (#330): the frame is `clamp(525px, 78vh, 840px)` and the graph
  shares it with a panel. See "The graph beside its panel (#330)"._
- **Empty until drawn.** A view's cards live in a results stack that is **hidden
  until a Draw fills it** (§14), so the view opens as its controls over empty ground,
  not a row of identical "nothing yet" prompt cards. The guidance lives in the
  subject control's help text (§14). _Reversed 2026-11-15 (#328): a view is no
  longer empty until a Draw. The stack is still hidden until there is something to
  put in it, and there are still no prompt cards, but what fills it is the pick
  itself, and the ground under the Cards controls is not empty: it offers three
  cards to try. The search field says what it holds ("Search 5,514 cards"), which
  is the guidance. See "The controls (#328)"._
- **A card Group carries its own `visible` toggle.** When a card wraps children that
  toggle independently (a heading + plot + refusal note), hiding all the children still
  leaves the bordered, padded card Group drawn as an empty box. So each card that can
  refuse (the performance and head-to-head-timeline cards) is toggled as a whole, shown
  only when it has content: a partly shown results stack (e.g. head-to-head self-vs-self,
  where only the neighbourhood note shows) must never leave an empty card below.

## 13. Control-panel treatment (#132)

The controls for a view read as one distinct input surface, obviously the place
you drive from, set apart from the answers below. People do not read, so where to
click is carried by the surface, not by a label.

- **Panel.** The subject -> view -> filters -> Draw controls sit together in one
  `.control-panel`: fill `--surface-2` (the raised well token, one step lighter
  than the cards it sits above so it reads as more prominent, not less), 1px
  `--border`, `border-radius: 12px`, padding. It is visually separate from the
  result cards by fill and by space. _Amended 2026-11-16 (#332): Metagame has two.
  The landscape's year is in a panel of its own directly over the landscape, since
  it governs nothing above it. See "The field and the archetype (#332)"._ _Amended
  2026-12-15 (#441): Metagame has one again. The year is the tab's only control and
  sits over the one card, all of which it governs. See "Metagame as one table (#441)"._ _Amended 2026-11-15 (#327): at 640px and under
  the padding is `0.75rem`, the inset the cards take there, so the panel's contents
  and the cards' stay on one edge._ _Amended 2026-11-15 (#328): the panel is one row
  of controls, and tighter for it: padding `0.6rem 1rem 0.8rem`, and at 640px and
  under `0.5rem 0.75rem 0.75rem`, the sides still the cards' inset. A control in it
  has no surface of its own: its label sits on the panel, over a field, a row of
  chips or a button 38px tall._
- **Subject stays primary.** The shared subject keeps its accent left-edge
  (`.primary-control`), now inside the panel, so the one control everything hangs
  off still reads first. _Amended 2026-11-15 (#328): the subject reads first by
  being first, and the widest thing in its row. The accent edge had not been drawn
  since the move to Gradio 6 (the field kept the edge's inset and lost the edge), and
  the row does not bring it back._
- **Draw** is the one bold action (`button_primary`, the amber accent), the
  brightest thing in the panel. _Reversed 2026-11-15 (#328): Draw is no longer the
  one bold action, because on four of the five views that had one there is no Draw.
  A pick draws. The button is kept only on the pilot head-to-head, which needs two
  pilots and so cannot draw on the first, and there it is the width of its label
  and takes no press until both are chosen. See "The controls (#328)"._
- **No control below its plot.** Every plot-affecting control lives in the panel,
  above the plots. Meta's "focus on specific archetypes" multiselect, today
  stranded *under* the cut chart, moves up into the panel with the cut control.
  _Both controls went with the chart on 2026-11-17 (#334); the rule stands._

## 14. Copy rules (#132)

Copy is short, whole, and said once. This supersedes #113's multi-line tab ledes
and its on-surface methodology blocks.

- **Tab intro**: one short descriptive sentence, no more. (The current three-line
  Pilots lede becomes one.) _Amended 2026-11-15 (#327): the intro is the first thing
  under the header. The section heading #113 put above it on every tab repeated the
  label of the tab the strip already shows as open, so it is gone, on all seven._
- **No per-plot description paragraph** and **no on-surface methodology.** The
  `<details> How this is measured` blocks leave the plots entirely; the methodology
  they hold moves to the FAQ / Methodology tab (#133). A plot carries only its
  title and one-line caption. _Amended 2026-11-16 (#333): the words "How this is
  measured" are back on a chart, as a small link at the end of its title's line that
  opens the chart's FAQ entry. The methodology itself stays in the FAQ._
- **Subject once.** The chosen subject is stated a single time for the whole
  result (a subject line above the cards), never echoed in each card title. An
  insight is titled by its **plot type only**: `Neighbourhood`, not
  `Neighbourhood: Brennan C`. _Amended 2026-12-15 (#441): Metagame's one card is
  titled by its year, "The field in 2026". The year is the control over it and not a
  subject picked on the tab, and with the table the whole of the page its title is
  where a reader, or a screenshot, learns which year the rows are. See "Metagame as one table (#441)"._
  _Amended 2026-11-16 (#329): a pilot's or a card's page
  states its subject as the page head, the name in the title role over a descriptor
  and four tiles, where it was the one-line subject line. The pilot head-to-head
  keeps the subject line, since it names a pair. See "The pages (#329)"._
  _Amended 2026-12-14 (#411): a pilot's head is the name over its descriptor, with no
  tiles. A card's head keeps its four._ _Amended 2026-12-16 (#447): a card's head has
  two, and a pair's two._
  _Amended 2026-12-14 (#412): a pilot's head has tiles again: the leaderboard's box,
  and four more for a pilot with three or more events._
- **Empty-state guidance lives in the control, not a card.** Before a Draw there
  are no prompt cards: the results stack is hidden until drawn (§12), and the
  panel's own label and Draw button are the invitation. This supersedes #113's
  per-plot empty notes. Post-Draw failure states (a refused pilot, a too-thin pair)
  still speak in their own card as a one-line note in the interface's voice
  (composes with #114). Earlier revisions of this section put a "pick and Draw"
  sentence in the subject dropdown's `info`; #156 removed it under the next rule.
  _Amended 2026-11-15 (#328): with no Draw, the invitation is the search field's
  own placeholder ("Search 1,365 pilots") and, on Cards, three cards to try. Still
  no prompt cards, and the failure states are unchanged, after a pick where they
  were after a Draw._
- **Help text earns its place or is deleted** (#156). A control's `info` exists to
  change the reader's choice: what the control governs, when a pick is required.
  It never describes app behaviour ("it draws straight away", "then Draw to see
  its plots" where a Draw button is right there), and it never restates the label
  above it. Most controls need none.
- **One caption, one claim** (#156). The headline stays; the sample tail is at
  most one qualifier. Anything else that is genuinely load-bearing (how a point is
  averaged, what a shared-event restriction does) belongs in the FAQ, where this
  section already sent the methodology blocks. A qualifier the picture already
  carries (a legend entry, an axis title) is not load-bearing anywhere.
  _Amended 2026-12-14 (#417): the Standings card carries two captions. The first
  is the claim. The second, set back under it, says who is ranked at all and what
  a major event is, which #396 left without a home on the tab._
  _Amended 2026-12-14 (#419): the Specialisation card carries two lines too. The
  first is the answer ("37 of 61 events on Storm."). The second, set back under it,
  counts how wide the record is ("8 archetypes in 5 broad classes.")._
  _Amended 2026-12-15 (#441): Metagame's card carries two captions. The first is
  the reading, with both of its counts. The second, set back under it, is the
  sample: the cut the rows passed, how many archetypes the year held, and the
  year's events and decks, which the scatter's one caption ran together. See "Metagame as one table (#441)"._
- **A control's scope is stated once** (#156), on whichever side reads more
  naturally, never from both. The Archetypes year says "Landscape only"; the
  timeline's caption says "every year in the data". Neither repeats the other.
  _Amended 2026-11-15 (#328): the year says it in its label, "Year (landscape
  only)". As a help line under the chips it made the year the one control in the
  row a line taller than the rest._
  _Amended 2026-11-16 (#332): the year is labelled "Year" and states no scope. It
  sits directly over the landscape, under the share charts, and its place says what
  it governs. The timeline's caption still says "every year in the data", now
  against the tiles over it, which are the latest year's._
  _Amended 2026-12-15 (#441): the year is Metagame's one control and governs the
  whole tab, a table of the year picked, so there is no scope to state or to imply._
- **Plain English, short and direct** (#156). Every string reads at a glance:
  ordinary words, one idea per sentence, no jargon the surface has not already
  earned. The detail lives in the FAQ, expanded just enough to answer the question
  and no further.
- **One quantity, one description** (#156). The same measure is named and
  explained the same way everywhere it appears (control, caption, FAQ), and that
  explanation matches what the code actually computes. A deck the source gave a
  placement is a **scored** deck on every surface; an event that published a
  bracket instead of its standings is defined once, in `faq-finish`, and the
  answers that depend on it point there rather than re-explaining it.
- **Measure** stays bounded to ~62ch (§3) so prose does not fragment into short
  lines inside a wide container.

## 15. Signature (#132): tried and dropped

The signature explored was the **7-point mark**: seven pips standing for 7PH's
defining mechanic, a deck built against a 7-point budget. Prototyped in the header
and before every insight title, it read on the page as an ambiguous "dot dot dot"
rather than a recognised budget, so it was **removed** at the user's call (the
frontend-design brief's own instruction to prototype a signature and confirm before
locking, resolving to "not this one").

For v1 the app carries **no separate signature mark**: its identity rests on the warm
near-black ground, the single amber accent, and the titles (§2/§3; in a display serif
until #456), the "spend boldness in one place" restraint landing on the type and palette rather than an
applied emblem. A distinct signature remains open for a later pass if one is wanted.

## Chrome cleanup (#115, referenced here)

The default-Gradio footer ("Built with Gradio / Use via API / Settings") is retired
as part of this pass's default-furniture cleanup, so the app does not read as a
scaffold. (Owned by #115; noted here because it is one of #132's observed
default-Gradio tells.)

The floating "Plot" chip Gradio draws over a `gr.Plot` goes with it (#118): it names
the component's type over a card the app has already titled in its own type, and it
is the one text the acceptance pass found below WCAG AA, since it sits on the well
where `--text-mute` is 4.23:1 (§2). Retired rather than recoloured, because the card
title already says what the chip says.

## The shell (#327)

Decided 2026-11-15. The frame every tab sits in, measured on the running app at 390,
1440 and 1920px before and after. Where it reverses an earlier section, that section
carries a dated note pointing here.

- **One load, dark from the start.** One download of the page per visit (it was two),
  dark under either operating system setting, dark with scripts off, and the address
  left as the visitor typed it (§1). _Amended 2026-12-16 (#451): one load, in the
  palette the reader's system asks for. The served head paints both grounds from
  `prefers-color-scheme`, so no script decides the first paint, and a few lines of
  script in the same head put back a palette the reader pressed for on an earlier visit
  before the page draws. Gradio is no longer told to draw dark: it follows the system,
  and the head's script holds its own dark rules (its `dark` class on the body, which
  it sets when it mounts) to the palette on the page._
- **An open page.** _Decided 2026-12-16 (#455, the pick on #415), replacing one
  column capped at 1,280px._ Every tab takes the window less a 32px gutter each side,
  as anzrcdata.com sets its page: 1,376px of content at a 1,440 window, 1,856px at
  1,920 and 2,496px at 2,560. Up to a 1,280px window the page is the width the column
  gave. The FAQ alone keeps the column, 1,216px of content centred, since nothing
  else holds an answer's line length (§3). Running text keeps its measure, each
  result card takes the full width, one below the other, and the tables' drawn marks
  keep their capped sizes, so the extra width goes to the space between columns.
- **One slim header.** The graph mark, the short name ("7PH Graph"), the tab strip and
  the data freshness on one 44px row, where the title, the strip and a heading
  repeating the open tab took three. The first result card on Meta starts at 363px at
  1440 (it was 454px) and at 477px at 390 (it was 593px). Below 1100px the strip takes
  its own row under the name and the freshness (§11). _Amended 2026-11-16 (#332):
  below 1140px, for a first tab 33px wider._ _Amended 2026-11-17 (#346): below
  1240px, for an eighth tab._ _Amended 2026-12-29: the mark and the name are one
  link home. A click opens Community, the tab the site opens on, at its top, from
  any tab; it looks as it did, with no underline._
- **The switch ends the header row** (#451), after the freshness line: a round 36px
  button, a sun while the page is dark and a moon while it is light. A press flips the
  page at once and is kept in the reader's browser. On a phone the freshness line wraps
  to two lines beside it (without the wrap it ran 24px under the name at 390px). The
  row still fits one line from 1240px.
- **The privacy note is one line.** Pilots and the player leaderboard carried the note
  in full above what they draw, 384px tall at 390px wide, which put the pilot picker
  at 697px of an 844px screen. It is one line there now (three on a phone, 72px, the
  picker at 271px): what goes, when, and that no reason is needed, word for word as
  the note promises them, with a link that opens the FAQ tab at the note in full. The
  link changes no address. The footer's line under every tab is unchanged.
- **The phone floor.** Tabs 44px tall. A chart's plot area is 265px of a 390px screen
  (it was 217px): the page's margin is 16px a side (32px) and a card's inset 12px
  (20px). Reduced motion was checked and already held: with the setting on, no element
  on the page keeps a transition or an animation, against 21 with it off.

## The controls (#328)

Decided 2026-11-15. How a tab is driven, measured on the running app at 390, 1440 and
1920px before and after. It reverses two earlier decisions, "Draw is the one bold
action" (§13) and "empty until drawn" (§12), and each carries a dated note pointing
here. Four smaller statements moved with them and carry dated notes of their own:
the cold start (§8), the Pilots tab's Draw (§11), the subject's accent edge and the
panel's padding (§13), and where the invitation and the year's scope are stated
(§14).

- **One row.** A tab's controls sit side by side on one line: a panel 87px tall at
  1440 and 1920, where it was a stack of full-width rows 205px tall on Meta and
  334px on Cards. The subject's search takes the room that is left and is the widest
  thing in the row, so every row runs out to the panel's far edge. At 640px and
  under the row stacks, one control per line. The first
  result card on Meta starts at 236px at 1440 (it was 363px) and at 372px at 390 (it
  was 477px). The ticket asked for 320px at 390 and the page does not get there: the
  intro breaks over two lines (51px), and the cut chips and the search cannot share a
  332px line, so they stack.
- **Chips for the small options.** View, Board, Year and Cards to show are chip
  selectors, as the Meta cut always was, where each was a dropdown on a line of its
  own. Only a search is a dropdown. A chip in the panel carries no radio mark, the
  Meta cut's chips included. Measured at 1440 on the Cards co-occurrence view, the
  row with the most in it: with the marks the Card search is 222px beside View chips
  of 292px, so the subject's search is not the widest thing in its row; without them
  it is 282px beside 244px. The picked chip is told apart by its fill, its edge and
  its ink.
- **Two pilots, one size.** _Added 2026-11-15, after the maintainer's look at the
  running page._ The two pilots of a head-to-head take even shares of the room,
  357px each at 1440, where the first was 448px beside 266px for the second. The
  view needs both, so neither is the lesser search. _Tried and withdrawn at the same
  look: a set width for every search (320px, and 576px for the focus search on
  Meta). It left every row stopping short of the panel's far edge, which read as
  the row being cut off. A row fills its panel._
- **Labels on one line.** _Added 2026-11-15, after the same look._ The row lines
  its controls up on their tops, and a search is the row's 38px whether it holds
  nothing, a name or a line of picks. Gradio builds the several-pick search 39.6px
  tall empty and 47px with a pick in it, and the row lined up on bottoms, so on
  Meta the search's label sat 1.6px above the chips' label, 9px once an archetype
  was focused, and the panel grew 7px on a first pick. A pick's token in the panel
  is 31px, where Gradio's is 35px. Four archetypes sit on one line at 1440. Past
  one line of picks the search grows downwards and the labels stay put.
- **A pick draws.** Picking a card or a pilot draws its view, and so does changing
  any chip or filter of that view. On Meta and Archetypes a pick always drew; Cards
  and Pilots waited on a Draw 1,174px wide. While the query runs, a line where the
  results will land says "Drawing…", the word the button used to say.
- **One Draw left.** The pilot head-to-head needs two pilots, so picking the first
  cannot draw it. It keeps a Draw, the width of its label, that takes no press until
  both are chosen. Pressing Draw with nothing picked did nothing and said nothing;
  that state cannot be reached now.
- **A search says what it holds.** Every search field has a placeholder with what it
  searches and how many: "Search 5,514 cards", "Search 1,365 pilots", "Search 143
  archetypes". The count is the number of choices the field offers.
- **Examples on Cards.** Cards opens on three chips under its controls, each a card
  to try in one click: the three cards in the most decks, lands left out, since the
  eight cards in the most decks of all are fetch lands and three of those would be
  one example three times. They leave once a card is picked and return when it is
  cleared. _Added 2026-11-18 (#340): Archetypes opens on five chips of the same
  kind, the five most played archetypes of the record's latest year in the order
  Metagame lists them, read off the same shares, so they follow the meta from one
  build to the next._
- **No person is named.** No placeholder and no example names a pilot. Pilots has the
  count-only placeholder and no examples: an example there is a person put on show
  without having asked to be.
- **A result lands in view.** A focus archetype on Meta drew its chart 965px down a
  900px window and an archetype's timeline 1,330px down (the card is its running
  count since #442). After a pick the page brings
  the result's top up to the middle of the window, when it starts lower than that,
  and leaves the page alone otherwise. The middle and not the top: at the top, a
  phone's stacked controls left the screen while the reader was still using them.
  The move is smooth unless the reader has asked for less motion.

## The pages (#329)

Decided 2026-11-16. What a pilot's or a card's page states in numbers, and the three
parts every later page is built from, measured on the running app at 390, 1440 and
1920px before and after. The parts are written once in `graph7ph.parts`, apart from
the app's query glue. Two earlier sections carry dated notes pointing here: the card
head's caption (§12) and "subject once" (§14).

- **A page opens with its numbers.** A drawn pilot or card page starts with the
  subject's name in the title role (30px, 24px at 640px and under), a one-line
  descriptor, and four tiles. It was graphs first: a leading pilot's one headline
  sentence sat 2,641px down, and nothing on the page was a table. _Amended
  2026-12-14 (#411): a pilot's page has no tiles and opens with the Finishes card
  under the name. See "A pilot's Finishes card (#411)"._ _Amended 2026-12-14 (#412):
  a pilot's page opens with its numbers again, as a player card. See "A pilot's
  player card (#412)"._
- **Tile.** A small card: what the figure is in the control-label role, the figure in
  the title role at 26px, a quiet note under it. Four across, two across at 640px
  and under. _Added 2026-11-16, after the maintainer's look:_ the tiles stand 24px
  clear of the first card, a step more than the 20px between two cards. They sat 1px
  over it, because the space was a margin that fell outside the block Gradio sets the
  head in.
- **Pilot tiles are neutral facts.** Events played, archetypes played, the
  most-played archetype, the best finish. No tile averages a pilot's finishes; that
  reading stays in the performance chart's caption, beside the sample it rests on.
  The most-played tile says when others are level with it, and the best finish is the
  lowest place, with how often. _Amended 2026-11-18 (#340), at the maintainer's look:_
  events played carries its share of every event on record, "33 (20.37%)" over "of 162
  on record", so the count has a whole to be read against. _Amended 2026-12-14
  (#411): the four pilot tiles are gone with the graph they were read off. The event
  count is the Finishes card's first line, with the average the performance caption
  stated._ _Amended 2026-12-14 (#412): four tiles are back, after the leaderboard's
  box: events played, top 8s, best finish and the most-played archetype. Still no
  tile averages a pilot's finishes, and now nothing on the page does._
- **Card tiles.** Adoption in the record's latest year, the change from the year
  before (§4), the decks running it, the archetypes running it. _Amended 2026-11-18
  (#340), at the maintainer's look:_ the last two carry their share of the whole on
  record, "470 (7.12%)" of 6,597 decks and "48 (34.53%)" of 139 archetypes. The 139
  are the archetypes that are the primary tag of a deck, the rule the count running
  the card is taken on; a few archetype nodes never are. _Amended 2026-12-16 (#447):
  the first two are gone. Adoption over time prints every year's share and decks, so
  a card's head is the decks running it and the archetypes running it, two across at
  desktop width as on a phone._
- **Two cards get a head about the pair.** _Added 2026-11-16, after the maintainer's
  look at the running page._ With a second card chosen, Co-occurrence is about the
  decks running both, and its head described the first card alone. It names both
  ("Brainstorm and Emperor of Bones") over four tiles. Two say how much the pair is
  played: the share of the latest year's decks running both, and its change. Two are
  the co-occurrence itself, once from each side: of the decks running one card, the
  share that also run the other (28.08% of Brainstorm's, 51.79% of Emperor of
  Bones's, each over its count pair). The graph held those two only on a hover, on
  each card's line to the hub. _Amended 2026-12-15 (#436): no graph is drawn, and
  each of those two tiles says one more thing under its count pair: how much of the
  rest of the record runs the other card ("336 / 483 run both. 50% of the other
  decks run Lightning Bolt."), the share of the decks not running this card that run
  the other. A card every deck runs has no rest to read, and its tile keeps the
  count pair alone._ The first pair of tiles moves when either card is
  played more or less; the second is what the two cards have to do with each other.
  With one card the head stays that card's. _Amended 2026-12-16 (#447): the first
  pair is gone, as the chart's third series prints the share running both for every
  year. The head is the second pair, "Of A's decks" and "Of B's decks"._
- **And a line on the chart.** _Added the same day._ The adoption chart on that view
  draws the decks running both as a third line, "Together", after the two cards'
  own. Its last point is the head's first tile, so that figure has its picture and
  its trend. A deck runs both on either board, as the two-card graph's hub counted
  it and the Played with card counts it since #436. One query feeds the line and the tiles (`trends.pair_adoption_over_time`).
  _Amended 2026-12-16 (#447): "Together" is the third column of each quarter, and no
  tile states its latest year, since the chart prints every year's. Its quarters are
  `trends.pair_adoption_by_quarter`._
- **And the co-occurrence by year.** _Added 2026-11-18 (issue #351)._ The "Together"
  line falls when either card is played less, whatever the two have to do with each
  other, and the co-occurrence itself was stated for the whole record only. A table
  under the chart states it for each year on record: of the decks running one card
  that year, the share that also run the other, with both counts ("70.53% (146 /
  207)"), once from each side. Every year is stated however few decks it rests on,
  since a share of a count is a direct observation (ADR 0013); a year a card has no
  deck in reads "No decks". A table and not more lines on the chart, whose axis is
  a share of all decks. Its caption names the columns and no direction. It says
  that a share moved, not why: the app holds no points history. Computed from the
  three series the chart draws, so a card's rows sum to its tile.
- **A tile is read off the picture under it.** A pilot's events, archetypes and
  most-played archetype are counted off the neighbourhood and affinity graphs' own
  nodes, from the one query result the page also draws (_until 2026-12-14: a pilot's
  page draws no graph since #419, and its boxes are counted off the record, #412_).
  The best finish is read off
  the record, which holds a place as a number where the graph holds it as a label. A
  card's tiles are the usage graph's card and archetype nodes and the adoption
  chart's last two points, and a board filter scopes them as it scopes both pictures.
  _Amended 2026-12-16 (#447): no tile is read off the adoption chart. The two that
  were are gone._
  Co-occurrence draws no usage graph, so there the two usage tiles come from the same
  query run unfiltered: the figures Card overview shows on "Main or side".
  _Amended 2026-12-14 (#411): this holds for a card. A pilot's page has no tiles and
  draws no neighbourhood graph._ _Amended 2026-12-14 (#412): a pilot's tiles are
  back and are counted off the record the Finishes card draws, with the first box
  read off the leaderboard._ _Amended 2026-12-14 (#432): a card's overview draws no
  usage graph either. Its two usage tiles are read off the same usage query, the
  one the Usage card's table reads, so a tile and the table cannot disagree. The
  broad classes the last tile counts are the ones the Usage card's box draws._
- **The record.** A pilot's page closes with every deck they entered as a table:
  event, date, archetype, finish, decklist link. A new query feeds it
  (`query.pilot_record`), because no query on the page held a date or a deck's
  archetype. The finish is the place over the field (§4), each number
  marked where the project decided it. The date is the event's first deck
  registration, the proxy the head-to-head's axis already uses (ADR 0013), and the
  column is headed "Registered" and the caption says so: 64 of 162 events share that
  day with another event, because events are often written up together. Accepted by
  the maintainer on those terms, and recorded in ADR 0013. _Amended 2026-12-14
  (#411): the table is gone. The Finishes card states the same facts from the same
  query, an event at a time, under the same "Registered" label._
- **A card's two lists.** Card overview lists the archetypes running the card under
  their broad classes, with the share of each one's decks that do: the usage graph's
  edges as rows. Co-occurrence lists the cards drawn beside the subject, ranked, with
  the rates their edges carry, and its caption says what a rate is a share of. Each
  list sits on the view whose graph it tabulates. A share in either list is written in
  the one form (§4) off the two counts its edge carries, as the edge's own label is, and
  the archetypes are sorted by the exact share, where the graph orders on the share as
  written. _Changed 2026-11-16 (#330): Co-occurrence's list is the panel beside its
  graph and no longer a card under the plots._ _Amended 2026-12-14 (#432): Card
  overview's list is the Usage card's table, a row an archetype with its broad
  class in a column, and the table under the plots is gone ("A card's Usage card",
  below)._ _Amended 2026-12-15 (#436): Co-occurrence draws no graph. Its list is
  the "Played with" card, a table of the cards the subject's decks run, each with
  its share of them and its share of every other deck, ordered by the difference of
  the two as written ("A card's Played with card", below)._
- **One table.** Hairline rows and nothing else: no frame, no band, no fill. Numbers
  right-aligned in tabular figures. A column that qualifies the one beside it is set
  back. A group of rows is headed by a line of its own, with any figures of its own
  under the columns they belong to. _Changed 2026-11-16, after the maintainer's
  look:_ that line's name is in the title role at 16px, where it was the row's own
  face in bold and read as one more row. Text breaks wherever it must
  and a number never does, so a table is never wider than its card: at 390px the
  standings were 306px in a 284px card and the gems table ran 125 to 157px past its
  own, and both now end at the card's inside edge. On a narrow screen a column can be
  left out and its value folded in as a second line of the cell beside it, as the
  record's date is under the event's name. The standings and the gems table are this
  table too. The gems table names each archetype once, on a line over its gems, where
  it was a column with every other archetype banded.
  _Amended 2026-12-14 (#417): the standings are the one table wider than its card.
  Eight columns do not fit a phone, so each row is one line, the table is as wide as
  its columns need, and it scrolls sideways in a box of its own that ends at the
  card's inside edge. The page never scrolls sideways. It is built apart from the
  shared table, in its styles._
  _Amended 2026-12-14 (#419): a second table is built apart in those styles, the
  Specialisation card's, since its rows answer a pointer. It fits its card at every
  width: five columns at 390px, the numbers in set widths and the name taking the
  rest._
- **Not built: a sticky header and sortable columns.** Neither came cheap. Measured
  with the header set sticky, it scrolled away with its table (400px above the window
  after a 400px scroll): ten of the wrappers Gradio puts round a card clip their
  overflow. Sorting needs script, and Gradio does not run script set inside an HTML
  block.
  _Amended 2026-12-14 (#417): the standings sort. Script written into a block's
  markup still does not run, but a block's own load script does, and it listens for
  a press on a heading. The sticky header is still not built._
- **One caption rule.** A caption is ordinary text in the text colour (`--text`). It
  is never in the accent, which is kept for what can be clicked: a decklist link is
  the one accent in a table. It sets apart at most one figure, in the
  blue the charts draw with (§5). It is written as short sentences, not as fragments
  joined with middle dots, and it does not count nodes ("106 nodes"). A filter is said
  once: the board is in a card page's descriptor and the adoption chart's caption,
  and no longer in the usage graph's too. _Amended 2026-12-14 (#425): nor in the
  adoption chart's caption, which is gone; the descriptor alone says it. The same
  pass cut three more captions that told a reader how to read what the picture
  already shows: Share over time's, the second sentence of Meta share's, and the
  pointer under the Usage panel's ten rows._ The app's one imputed mark has one legend
  wherever it is drawn ("* marks a number this project worked out, not one the source
  recorded"). Applied on this ticket to every caption on Pilots and Cards. The other tabs keep the earlier caption
  roles (`.t-caption`, `.t-fieldstat`, accent inside a card) until their own tickets
  reach them. _Changed 2026-11-16 (#333): the accent is gone from those two roles on
  every tab, since a name is now a link in it; their wording and figures still wait
  for their own tickets. A decklist link is no longer the one accent in a table: a
  name that opens a page is one too. See "A name opens its page (#333)"._

## The graph beside its panel (#330)

_Since #436 no view draws a graph: this section, and the next on the subject and a
node in focus, describe what was there._

Decided 2026-11-16, after the maintainer looked at three layouts on the running app
(today's page, a side panel, a card floating over a full-width graph) and chose the
side panel. Measured on the running app at 390, 1440 and 1920px before and after.
The prototype is kept as the tag `archive/prototype-330-graph-side-panel`.

- **Two columns.** A graph sits beside a panel at one height: the graph about two
  thirds of the card (2.2 to 1), the panel the rest, never under 300px. It was alone
  in a frame 90% of the window tall, with its key over it and the answer to a click
  at its far edge: on a 900px window the frame was 810px and the answer sat at
  766px of it, in view only with the page scrolled exactly into place.
- **The panel holds three things**, parted by hairlines: the colour key, the facts
  of whichever node is clicked, and the page's list. It scrolls inside its own
  height, so a long list never moves the graph.
- **A frame fitted to the window.** `clamp(525px, 78vh, 840px)`, so the whole frame
  is on screen under the card's title. At 1440 by 900 that is 702px, down from 810,
  and the drawing is no smaller: 638px tall on every view, against 634. A graph is
  fitted by its height far more often than by its width, and the frame's own 16px
  padding is gone, which a fit's own margin made redundant. At 1920 by 1080 the
  drawing is smaller than it was, by about 5% for a pilot's graph (719 by 722 against
  756 by 761) and 11% for two cards' (719 by 671 against 805 by 761). The page's
  column is capped at 1280px at every width (#327), so a wider window gives the graph
  no more width, where the old frame grew with the window's height to 950px.
  _Amended 2026-12-16 (#455): the column is gone, and the page takes the window less
  its gutters; the graph went with #436, so nothing here was redrawn for it._
- **A click is answered where the reader is looking.** The clicked node's facts show
  at the top of the panel. If the page has the top of the panel off screen, or the
  reader has scrolled the panel down its list, the answer is brought into view by the
  least scroll that shows it, and by none when it already is.
- **Each kind says what a reader asks next.** The answer was "Kind: Deck, Name:
  Grixis", which the label had already said. A deck now states its pilot, event,
  finish, date and archetype, with its list one click away. A placement states its
  deck's. An event states its date and field. A pilot counts the events or the
  broad classes round them. A broad class or an archetype states the events played
  on it, or the decks running the card and their share. A card states its decks and
  share, or the rate its edge carries. A gem states the whole of its claim. No kind
  states only its kind and name. A node with more than one neighbour also names up
  to eight of them, each a way to that node. A deck and a placement name none, nor
  does any node of a co-occurrence graph, where the list under the facts is those
  same neighbours in full.
- **"Macro" is not printed.** The key and a node's hover said "Macro", which
  CONTEXT.md rules out of every surface. Both say "Broad class".
- **The list, and what it is on each view.** A pilot's neighbourhood: their latest
  ten decks, with the whole record still the last table on the page (_until
  2026-12-14 (#411), when a pilot's own page stopped drawing that graph_). A
  head-to-head: the events both played, with each pilot's finish (_until 2026-12-14
  (#422), when the head-to-head stopped drawing a graph: its chart's panel states
  one event at a time_). An affinity
  graph: every archetype played, by events (_until 2026-12-14 (#419), when that
  graph went: the Specialisation card's table lists them_). A card's usage: the ten archetypes
  running it most, with the full table still under the plots (_until 2026-12-14
  (#432), when that graph went: the Usage card's table lists them_). Co-occurrence: every
  card the graph draws, with its rate, which was a card of its own under the plots
  and is no longer drawn there. The gem view: the gem table.
- **A row is its node.** A click on a row of the list, or on a neighbour named under
  a node's facts, selects that node in the graph and shows its facts. The selected
  node's row is marked in a tint of the accent. _Amended 2026-11-16 (#333): a name in
  a row that has a page of its own is a link to it, and a click on the name itself
  opens the page. The rest of the row still selects the node. See "A name opens its
  page (#333)"._
- **A selection cannot be missed.** _Added 2026-11-16, after the maintainer's look._
  The selected node takes a 3px ring in the text colour and every edge it reaches is
  drawn in that colour, 2.5px thicker. The widget's own highlight was a ring in a
  shade of the node's fill and one canvas unit on each edge, under half a pixel at
  the zoom a hundred nodes are fitted at. Both are sized on screen, from the zoom,
  as the labels are.
- **The gem table's last column is "Odds it is luck".** It was "By chance", which a
  newcomer could read as how the card got into the deck.
- **The imputed mark's legend rides the facts that carry a mark.** The panel prints
  a finish or a field for every deck drawn, most of them the source's own. The
  legend is said once on a card, as near the mark as it can be: in the card's head
  where the graph's own labels carry a mark, otherwise over the list if the list
  prints one, and under a node's facts only when nothing above them has. A caption
  in the panel is the caption role a size down, 13px.
- **Phone.** Under 760px the two stack: the list first, then the key, the graph at
  525px, and the clicked node's facts under it (ADR 0018 stands: the graph is not
  the readable thing there, so the list leads).
- **Labels in the app's face.** The graph is a document of its own and loaded no
  face, so its labels were drawn in Arial. It now asks the app for Hanken Grotesk,
  one 35 KB download cached for a year, and does not fit the graph until the face is
  in: a label's box is measured at the fit, and a face arriving later leaves the
  graph fitted to another face's letters. _(#436 took the graph out, and #456 the
  face: the app is set in Inter alone.)_
- **What it costs.** The page as transferred is 236.4 KB, from 233.6 KB. The chart
  library is unchanged. Every node's facts ride with its graph, so a draw is heavier
  on the stream, which is not compressed: a 100-node pilot neighbourhood is 133 KB
  of markup, from 90 KB, and a card's usage graph 75 KB, from 58 KB.

## The subject, and a node in focus (#331)

Decided 2026-11-16, after the maintainer looked at three variants on the running app
at 1440px (today's graph; the subject marked, with a focus on hover and selection;
and that with only the best-connected nodes named at rest) and chose the second as
shown. Measured
on the running app at 390, 1440 and 1920px before and after, on Brainstorm's usage
graph (106 nodes), a 181-node pilot neighbourhood and the head-to-head of the two
top-ranked pilots (47 nodes). The prototype is kept as the tag
`archive/prototype-331-subject-and-focus`.

- **The subject stands out.** The node a graph was asked about is a larger dot with
  a larger name: 40 of vis.js's units against the 25 of every other dot, and 15px
  on screen against the 12px of every other name. A card's usage graph drew all 106
  of its nodes one size, the card among them. The subject is the pilot, or both of a
  head-to-head; the card, or the one or two cards a co-occurrence graph starts
  from. The gem view is about the whole format and marks nothing.
- **The two pilots of a head-to-head rest apart, by weight.** They came to rest
  26px apart at 1440px, one dot over the other, because every event they share is
  tied to both. Each is now given a mass of 25 against the 1 of every other node,
  and they rest 168 to 185px apart over the runs measured, the layout differing a
  little each draw (193 to 196px from 32px at 1920px, 65 to 70px from 12px at 390px).
  The weight goes to a subject that shares a neighbour with another subject, which
  is what pulls a pair to one point. Two cards that share no deck are drawn as two
  nodes with nothing between them, and get none: weight threw that pair 600px and
  more apart, fitted as two specks.
  The ticket asked for starting positions, which do nothing: started 300, 600 or
  1,200 units apart, with or without vis.js's own pre-layout, the pair settles 23px
  apart. This is the one change to the physics, and it is a parameter of two nodes:
  physics stays on, neither pilot is pinned, and each still answers a drag (ADR
  0018). It spreads the graph, so the head-to-head is fitted at a smaller zoom,
  0.47 to 0.50 from 0.56 at 1440px. The other two graphs are fitted as they were.
  _Amended 2026-12-14 (#422): the head-to-head draws no graph, and the weight is
  removed with it. Two cards' co-occurrence was the only other graph it was set on,
  and that graph is fully pinned with physics off, so it moved nothing there._
- **A node in focus brings its neighbourhood forward.** The focus is the node under
  the pointer, or else the selected one. Every node it does not reach and every edge
  that does not touch it is taken 82% of the way to the ground: a dot lands between
  1.17:1 and 1.30:1 on it, an edge at 1.40:1, and a name, taken 72% of the way, at
  2.33:1. Each edge it reaches is drawn in the text colour and 2.5px wider, as a
  selection's edges were since #330. Nothing changes at rest, and losing the focus
  puts every colour back.
- **The pointer comes first.** With one node selected, the pointer over another
  lights that other's neighbourhood, and the selection takes the focus back when the
  pointer leaves. Meanwhile the selected node keeps its ring and its shade, since
  the panel beside the graph is still showing its facts.
- **A subject's dot never dims**, wherever the focus is, and is drawn over whatever
  the layout leaves lying across it. The neighbourhood in focus is drawn over
  everything it is not, and a dimmed name loses its halo, so nothing dimmed cuts
  across what is lit. vis.js itself still draws a selected node, then a hovered one,
  over all of these.
- **The pointer gives the focus up when it leaves the graph.** vis.js is not told
  that it left, so the last node it crossed on the way to the panel kept the focus,
  and a row clicked there lit the wrong neighbourhood.
- **An edge selected on its own stays lit**, in the text colour and 2.5px wider, as
  it has been since #330, and dims nothing: the focus is a node's.
- **A node in focus states its quantities.** At rest an edge's quantity is drawn at
  vis.js's own size scaled by the zoom, between 5 and 8px on the three graphs
  measured. The edges a
  node in focus reaches state theirs in the text colour at the size of a name, and
  the other quantities are not drawn while there is a focus. On a node with twenty
  or more edges those quantities overprint one another ("tempo" on Brainstorm's
  graph); the panel's list carries the same figures. _Amended 2026-12-14 (#432):
  withdrawn with the usage graph, the one that drew a quantity on an edge._
- **A phone has no pointer**, so there the focus is the selection: a tap on a node.
  The graph is not asked what the pointer is over on a device that cannot hover.
  A browser makes up mouse events for a tap, and they land where the finger was
  after the tapped node's row has scrolled the page under it, 65px down the graph
  on the suite's pilot: on 5 loads in 25 that was another node, which took the
  focus from the tapped one.
- **Not taken: only the best-connected nodes named at rest.** It left 8 names of
  106 on the card graph and was the only variant that stopped the archetype names
  overprinting round each broad class. On the pilot graph it still left the 60 event names overprinting at the
  centre, and hid the deck and finish names of the outer ring, which read today.
  Every name stays drawn.
- **What it costs.** The page as transferred is 233.6 KB, from 231.6 KB: the gem
  graph is drawn as the page loads and carries the focus script. The chart library
  is unchanged at 1,245.5 KB. Each graph drawn is 5.8 KB heavier on the stream,
  which is not compressed: Brainstorm's usage graph is 56.9 KB of document, from
  51.1 KB.

## The field and the archetype (#332)

Decided 2026-11-16. Which tab answers what about archetypes, measured on the running
app at 390, 1440 and 1920px before and after. It reverses the split #145 recorded
(§11: Meta for "who is played", Archetypes for "who wins"), and four earlier
statements carry dated notes pointing here: the tab table, the two-tabs bullet and
the header's one-row width (§11), and the year's scope (§14).

- **Why the split went.** To see how one archetype is doing took two tabs and two
  picks: its share history on Meta under "focus on specific archetypes", and its
  finishes on Archetypes, picked again. Both answers landed off screen (965px and
  1,330px down a 900px window before #328 brought them into view), and no page
  stated the archetype's headline numbers at all.
- **Cut by level.** **Metagame** (the Meta tab, renamed) is the whole field: meta
  share over time, then the metagame landscape. **Archetypes** is one archetype's
  page, working like Cards and Pilots. Each tab now holds both questions, how much
  and how well, at its own level.
  _Since 2026-12-15 (#441) Metagame answers both in one table of the year picked,
  where it was a list of the latest year's shares over a scatter. See "Metagame as one table (#441)"._
- **The year sits beside the landscape.** It governs the landscape alone, so it is
  in a panel of its own directly over the landscape's card, under the share charts,
  labelled "Year". In the tab's top panel it would have read as governing the share
  chart too.
  _Since 2026-12-15 (#441) the year is in the tab's top panel and does govern
  everything under it: the table is the picked year's, shares included. See "Metagame as one table (#441)"._
- **An archetype's page.** Pick one and the page opens with its name, a descriptor
  (the years it has a deck in) and four tiles, then a card each for its share over
  time and its finishes over time. At 1440 the name is at 240px and the tiles at
  315px, with no scroll; the finishes chart was the first thing a pick drew and
  started 1,017px down. _Amended 2026-12-15 (#442): the second card is the running
  count ("An archetype's running count" below)._ _Amended 2026-12-15 (#445): three
  tiles, and the first card is a column a quarter ("An archetype's Share over time"
  below)._
- **The tiles are the archetype's dot on the landscape, in numbers.** For the
  record's latest year: its share of that year's decks (over the count pair), its
  rank by share among the archetypes played, its mean finish, and the events that
  finish rests on (with the scored decks). Archetypes on as many decks share a
  rank, and the tile says how many are level: 23 deck counts are held by more than
  one of 2026's 131 archetypes. An archetype with no deck in the latest year (6 of
  the 137 offered) says so in every tile. _Amended 2026-11-18 (#340), at the
  maintainer's look: the fourth tile is the events the archetype was played at that
  year with the share of the year's events they are, "75 (86.21%)" over "of 87
  events" for Grixis, so the count reads against the season. It was the events the
  finish rests on (63 for Grixis), which leave out events where none of its decks
  was placed; he asked for the events it was registered at. The scored decks behind
  the finish are still in the landscape's hover._
  _Since 2026-12-15 (#441) the tiles are the archetype's row of Metagame's table
  for the latest year, in numbers: the rank, the share and its decks, the mean and
  its range. There is no dot and no hover. The events the finish rests on are the
  row's "Events" column, and the scored decks behind it are printed nowhere._
  _Amended 2026-12-15 (#445): the share tile is gone. Share over time prints every
  year's share and decks under its quarters, so the head states the rank, the mean
  and the events, three across._
- **The mean carries its interval.** The finish tile's note is the 90% range the
  landscape draws as that dot's bar ("90% range 0.50 to 0.62, 1 = first"), since no
  mean is stated without one (ADR 0013, amended for this tile). In 2026, 110 of the
  131 means have a range that straddles the middle of the field, and a tile is the
  one place a mean would otherwise stand alone at 26px.
- **A tile is read off what the app already holds.** The share and the rank are read
  off the meta-share matrix, so the share is its chart's last point (_since #445
  there is no share tile, and the chart prints the share under its newest year,
  read off the same matrix_). The finish, its
  range and the events are the archetype's cell of the latest year's landscape, read
  once when the app starts. No query was added. The archetype's own timeline is the
  second reading: measured on the record, that year's points (the events counted,
  the mean weighted by the decks each rests on) equal the landscape's cell for all
  137 offered archetypes in all four years, and a test holds the tiles to the
  timeline, to the landscape's hover strings and to the ends of its bars.
  _Since 2026-12-15 (#441) the note is the range the table draws beside the mean,
  and the same test holds the tiles to the timeline and to the archetype's row of
  the latest year's table: its rank, share, decks, mean and both ends of its range._
- **A second archetype compares, and the page stays the first one's.** The
  descriptor says who it is compared with, the share chart draws both lines, and
  the finishes chart draws the events both attended with its tally and its coin
  check, as before. The tiles stay the first archetype's. A pair that never met
  refuses in the finishes card alone: the head and the share chart need no shared
  event.
  _Reversed 2026-11-18 (#340), at the maintainer's look at the whole app: with a
  second archetype the head is the comparison, as two cards' head is about the
  pair (#329). It is named "A vs B", in the order picked, and its tiles keep both
  sides' value in that order and never their gap. After a second look the same day
  he ruled that each tile says only what it is, with no deck counts or intervals
  under it: "Share in 2026" 7.45% vs 3.15%; "Mean finish in 2026" 0.56 vs 0.55
  over "First place = 1" (the 90% intervals are on each archetype's own page, an
  exception to ADR 0013 amended the same day); "Events played in 2026" 75 vs 48.
  The fourth, "Finished better", names the archetype that finished ahead more often
  over the events both were placed at, over every year: "Walks" over "Ahead of
  Grixis at 53.57% of shared events (45 of 84)", with ", a split a coin could
  produce" where a fair coin produces it (issue #175, the chart headline's words),
  "Level" where neither leads, and where the timeline refuses the pair, how many
  events the two share. Two means level to within float error are level, which the
  chart headline's count now holds to as well (one meeting on the real record was
  counted as a win by 5e-17). One archetype's head keeps its own tiles._
  _Amended 2026-12-15 (#442): the fourth tile is gone. It stated the running count's
  last value a second time, and the card's headline under the head states it, so a
  pair's head has three tiles._ _Amended 2026-12-15 (#445): "Share in 2026" is gone
  too, since the share card prints both shares under each year, so a pair's head has
  two tiles, the mean finish and the events played._
- **One colour down the page.** The page's two charts draw an archetype in the same
  hue, the palette's first for the subject and second for the one it is compared
  with. So the hue is the page's, not the one the archetype carries on Metagame's
  share chart (§5). _Since 2026-11-17 (#334) Metagame draws no share chart, and an
  archetype has no other hue to carry._
- **The share chart is drawn plainly.** Each line once, at full strength, under a
  legend titled "Archetype". The field chart draws every line twice, faded and
  raised, with a legend that says to click: how a reader finds one line among
  thirty, and nothing to do to the one or two they picked. _Since 2026-11-17 (#334)
  the field is a list, and this is the only share chart._ _Retired 2026-12-15 (#445):
  no line is drawn. See "An archetype's Share over time (#406, #445)"._
- **The caption rule reaches the page.** Both captions are sentences in the text
  colour with at most one figure set apart (§"The pages (#329)"). The finishes
  caption keeps its tally and its coin check word for word; the span, which was a
  clause behind a middle dot, is a sentence ("Counted over every year in the
  data."), and the caret's legend is a caption of its own. Metagame's two cards
  keep the earlier roles until their own tickets (#334, #337). _The share card took
  the caption rule on 2026-11-17 (#334)._
  _Since 2026-12-15 (#441) Metagame is one card under the caption rule, and the
  field-standing role (`.t-fieldstat`), which the landscape alone used, is removed._
- **The picker is unchanged.** It offers the archetypes that can draw a finishes
  line, with the event count in the label, as the timeline's picker did. The six
  archetypes scored at fewer than two events have no page; their share is on
  Metagame's focus chart. _Since 2026-11-17 (#334) there is no focus chart, and the
  share of those six is drawn nowhere: five decks between them over the whole
  record, none in 2026._
- **Not taken: a tally on the pilot head-to-head.** ADR 0013 keeps that view as
  individual events, because two pilots usually share one or two a year, and a
  count there would be a scoreboard between two named people. A test now holds it.
  _Amended 2026-12-14 (#422): taken, by the owner's ruling of that day. The box
  between the two pilots states the share of the events both finished where the
  first finished ahead, and the test now holds that count. See "Two pilots'
  head-to-head (#422)"._
- **Not taken: top pilots or signature cards per archetype.** Each would need a new
  query.
- **The header makes room for the longer name.** "Metagame" is 33px wider than
  "Meta", so seven tabs need 659px where they needed 626px. The header is one row
  from 1140px up (it was 1100px, §11 and "The shell (#327)"): from 1100 to 1105px
  the row clipped the last tab by up to 5px with nothing saying the strip scrolled.
  On a phone the tabs take their own 16px a side again, where #327 took four pixels
  off each: at 390px that override now put the strip's edge in the gap before
  "Pilots", and without it the edge cuts "Hidden gems", which is what says the
  strip scrolls (#172).
- **What it costs.** The landscape opened its own tab at 253px and now starts
  1,134px down Metagame at 1440 and 1920 (1,254px at 390), a screen below the share
  chart. The page as transferred is 239.3 KB, from 239.4 KB (239,299 bytes, from
  239,387), and the chart library 1,275.4 KB, unchanged. No text sits on a new ground:
  the contrast audit fails the same one pair on main and on the branch (the dimmed
  legend entries, 2.10).

## A name opens its page (#333)

Decided 2026-11-16. Names were plain text everywhere: from the leaderboard to a
pilot's page was the Pilots tab and the name typed in, and from a gem to its card
the same on Cards. Measured on the running app at 390, 1440 and 1920px before and
after.

- **The trial came first, and passed.** The ticket rested on a Gradio 6 feature
  nothing here had used: custom markup that raises a click the app can answer
  (`trigger('click', ...)` in an HTML block's `js_on_load`). Tried on the standings
  alone, on the real record at 1440px and at 390px as a touch device: the click
  reached the app with the pilot's key once per click, the page was drawn 0.58 to
  0.59 s later, no document was requested, a mark set on the window before the click
  was still there after it, and the address was unchanged. The result is on the
  issue.
- **A name is a link, and one script answers them all.** A pilot, a card or an
  archetype named in a table, a list or a node's details is a link carrying its kind
  and its key. One hidden block at the foot of the page listens on the document, so a
  table redrawn after a pick needs nothing wired to it. The click opens the subject's
  tab and raises the block's click; the app answers by setting the subject's picker,
  and the picker's own change draws the page, as a typed pick does.
- **No address, no reload.** The link holds no address and the click changes none:
  shareable addresses were ruled out, so nothing in this app is reached by one.
- **A subject's page is its tab's first view, with nothing compared.** A pilot opens
  on the overview whatever view Pilots was left on, a card on its overview, and an
  archetype alone, whatever it was last compared with.
- **Where a name is a link.** Pilots in the standings. The card and the archetype in
  the gems table. The archetype in a pilot's record, in the latest decks beside the
  neighbourhood, in the archetypes played beside the affinity graph (_the
  Specialisation card's table since 2026-12-14, #419_), and in both of
  a card's archetype lists. The card in the played-with list. In a clicked node's
  details: the node's own name, a deck's pilot and archetype, and the archetype a
  gem was found in.
- **Where it is not.** A name is a link only when its picker could draw it. Six
  archetypes of the real record have no finishes line and so no page, and stay text.
  _Amended 2026-11-18 (#340), at the maintainer's look:_ that text is set in the muted
  ink. In a card's archetype table a thin archetype (Ketramose) sat under its broad
  class (Control) in the same ink as the heading, and read as one more heading; grey
  says it has no page, wherever such a name is drawn, a gems group heading included.
  A page's own subject has a page, the one open, and stays plain.
  A page never links to itself: on a pilot's or a card's overview, that pilot or
  card is text in its own graphs' panels, where a link would open what is already
  open. A head-to-head's two pilots and the cards a co-occurrence graph starts from
  are links, to their overviews. The neighbours listed under a node's facts still select their
  node (#330), so the graph can be walked from the panel; the node walked to then
  names its page. The tiles, the head-to-head's column headings and anything a chart
  draws are not links. No query changed: a graph's nodes already carry their keys, and a
  record's names are matched to the pickers' own catalogues. _Amended 2026-12-14
  (#432): no overview draws a graph any more, a pilot's since #419 and a card's
  since #432, so no panel names the page's own subject and the rule has nothing
  left to do: the code that kept the subject as text went with the usage graph._
- **In a panel row, the name opens the page and the rest of the row selects the
  node.** Both were wanted of one row. The name is in the accent and the row is not,
  which is what tells them apart.
- **A jump to another tab starts at the top of it.** A name far down the standings
  would otherwise open a page already drawn part way down it. A jump within a tab
  leaves the window alone, and the draw brings its result into view as any pick's
  does (#328).
- **Each chart says where it is explained.** The nine charts each carry "How this is
  measured" at the far end of the title's line, a link to the chart's own FAQ entry.
  It is the privacy line's jump, and one script now answers both. The standings are
  a table and carry none; the graphs carry none, though four have an entry
  (affinity, usage, co-occurrence, gems), since the ticket asks it of charts.
  _Amended 2026-12-14 (#419): the affinity entry is rewritten for the
  Specialisation card under the id it had (`faq-affinity`), and that card carries
  the link, as the Finishes card does._ _Amended 2026-12-14 (#432): the same for
  the usage entry, rewritten for a card's Usage card under `faq-usage`._
- **The accent is a link's, everywhere now.** A card's subtitle was in the accent
  on Metagame, Hidden gems and the leaderboard: the standings' caption
  sat in orange over a table of names that are now orange links. Inside a card both
  older caption roles are in the text colour, and a browser test walks every tab and
  finds nothing in the accent inside a table or a caption but a link. A decklist
  link keeps the accent: it is a link.
- **A name is reached by keyboard.** It is a link, so Tab reaches it, it shows the
  app's focus ring (solid, in the bright accent), and Enter follows it.
- **What it costs.** The page as transferred is 240.4 KB, from 239.3 KB (240,408
  bytes, from 239,326), and the chart library 1,275.4 KB, unchanged. A draw is a
  little heavier for the links in it: a pilot's record card of 33 decks is 10.8 KB
  of markup from 8.8 KB, a staple card's archetypes card 15.0 KB from 9.3 KB, the
  gems card with its graph 57.3 KB from 54.8 KB. A click from the head-to-head view
  draws twice, once for the pilot and once for the view (1.4 to 1.8 s in the trial,
  against 0.6 s).

## The leaderboard (#336)

Decided 2026-11-16. The tab opened on its chart, the chart drew 176 dashed lines
behind its eight named ones, and the standings started a screen down with each rank's
range written as two numbers. Measured on the running app over the real record at 390,
1440 and 1920px, before and after.

- **The standings come first.** The table starts 222px down at 1440 and at 1920,
  from 985px, and 390px down at 390, from 1,169px. The chart follows it: 2,042px down
  on a desktop and 2,719px on a phone.
- **A rank's range is drawn beside the numbers that state it.** A bar on a track,
  in the last column. The track is every place in the field, first at its left end
  and last at its right (184 places today), and it is the same track in every row, so
  two rows' bars can be compared. The bar is placed by the two ranks the row states,
  and a browser test reads all fifty bars back off the page as ranks at the three
  widths.
- **The track names its ends and marks the rank.** _Added after the maintainer's
  look, the same day: the bar alone was "not intuitive"._ Nothing on the row said
  what the track was or where on it the pilot stood. The column's header now reads
  "1st" over the track's left end and "184th" over its right, and a bright tick on
  each track marks the pilot's own rank, so a row reads: the tick is where they
  stand, the bar is how far that could move. The caption says so: its one qualifier
  (§14) now reads the drawing and the numbers together, "the tick is a pilot's
  rank, and the bar and the Rank CI beside it are where that rank landed in 90% of
  a thousand redraws of their own record", and the FAQ's answer on how settled the
  order is says it at length. A tick and not a dot, since a top
  rank's bar is a few pixels long and a dot hid it. Every one of the 184 ranks sits
  inside its own range, so no tick stands off its bar. The same browser test holds
  each tick to its row's rank and the two names to the track's two ends. It caught
  the names 8px off the tracks: the header's label box was sized in the header's
  smaller face. The marks are not text, so their contrast is worked out by hand from
  the tokens (§2): the bar (`--text-mute`) on the track (`--border`) is 3.36, the
  tick (`--text`) on the bar 3.28 and on the track 11.02. The bar was `--text-dim`
  (5.72 on the track) until the tick needed to be the brighter of the two.
- **The scale is the whole field, not the rows shown.** The fifty rows' ranges end at
  127th, so a scale cut there would draw longer bars, but its right end would mean
  nothing a reader could name. On the whole field a top rank's bar is short (1 to 24
  is 33px of 256) and the overlap of the leading group still reads.
- **The bar is neutral.** Colour in this table names a drawn pilot, and the accent is
  a link's. No bar is drawn behind the score: the top scores differ in the third
  decimal, so the bars would all be one length.
- **On a phone the track sits over its numbers.** Beside them it took the room the
  names need. The track is 60px there and 256px on a desktop. One name wraps to a
  second line, as one did before. What it costs: a row is 42px tall, from 30px, so the
  tab is 3,613px long at 390, from 3,001px.
- **One band stands for the other contenders.** From the lowest of their scores to
  the highest at each date, in the accent at 0.10, with the legend saying so ("All
  other contenders, lowest to highest"). The reach and not the middle of the field,
  for the reason ADR 0017's dated note gives. 0.10 was settled by eye against 0.07
  and 0.16.
- **The axis title is a whole phrase:** "Every major event played up to this date",
  where "Every major played up to" left the tick under it to finish the sentence.
- **Ranks, scores and ranges are as they were.** No query changed and no build input
  was touched.
- **What it costs.** The page as transferred is 236.9 KB, from 240.6 KB (236,850
  bytes, from 240,593): 176 lines of five points each left the page and fifty bars
  joined it. The chart library is 1,275.4 KB, unchanged. No text sits on a new ground:
  the contrast audit of the tab finds none below AA on main (912 text nodes) or on
  the branch (918: the two end names at three widths, in the header's own ink).

_Amended 2026-12-14 (#396): **the chart is gone, and the tab is the standings
card.** "Score over time" could not answer what a reader brings to it, who is
rising and who is falling, and ADR 0017 had already said so: a climbing line was a
record filling in. The owner approved the removal on 2026-12-13; the reasons are
ADR 0017's note of this date. What left the page with it: the band and the axis
title above, the dot that marked a drawn pilot's row in their line's hue (a hue
with no line to find names nothing, so "colour in this table names a drawn pilot"
no longer holds: no colour is in the table but a link's accent), the second half
of the lede ("and how long the record took to say so"), the FAQ's paragraph on
reading a line, and the chart head's "How this is measured" link, the tab's one
link to the scoring entry. The standings, their caption and the Rank CI column are
as they were. No query changed and no build input was touched, so the tool still
returns the running scores nothing draws. One statement left the tab with the
chart's caption and has no other home on it: that a score rests on "26 events
only, the ones with a field over 64 that published their standings". The FAQ's
scoring entry still says it; whether the standings should is #393's to decide._

_Amended 2026-12-14 (#417): **the standings are a sortable table of the top 100,
with a finder over it.** Picked on #393 (variant D, kept at
`archive/prototype-393-leaderboard-standings`) and built on #417. The maintainer
looked at the running app on 2026-12-14 and it stands as built. Measured on the
running app over the 2026-12-12 record at 390, 1440 and 1920px, on main and on the
branch._

- **The tab is its lede, the privacy line, the finder and one card.** The card is
  headed "Standings" and its "How this is measured" opens the scoring entry, the
  link #396 took off the tab with the chart.
- **Eight columns.** Rank, player, score, "Could be", and under one heading across
  them, "At major events": events, top 8s, best finish, most-played archetype. The
  range's column is headed "Could be" where it was "Rank CI". A best finish reached
  more than once carries "×N", and an archetype the count of events it was played
  at, both set back beside the value they qualify.
- **The score is at two decimals,** the form every other finish in the app takes
  (§4). The standings alone wrote three. Its heading says "1 = first" once.
- **The top 100, never the field.** A list that reaches the foot names the last
  players. With fewer than 100 ranked the table holds them all and says "All N".
- **A heading sorts its column, in the page.** Score, Events and Top 8s from the
  highest; the rest from the lowest, or by name. A second press turns the order
  round, and rows level on the column keep their standing order. The heading is a
  button, so it is reached from the keyboard, and the sorted one carries an arrow
  and `aria-sort`. No press asks the server for anything. A find draws the board
  again in rank order.
- **On a phone the table scrolls in its own box, with the rank and the name held.**
  This replaces "On a phone the track sits over its numbers" above: the track is
  96px there, beside its numbers, and a row is one line, 28px tall. Left to wrap,
  78 of the 100 rows took two lines at 390px. The table overflows its card by
  401px at 390 and by 21px at 900, and fits at 1000 and over. A held cell is
  painted in its row's ground, or the columns passing under it would show through.
- **The finder holds up to six of every pilot on record.** It opens empty and its
  placeholder names nobody. _Amended 2026-12-29: it stands alone above the
  standings, with no panel and no label drawn, and says the limit itself; see "One
  search field"._ A ranked player found is a row under "Found", over the
  board, which is then headed "Top 100"; where the board lists them their row is
  lit. They are shown alone. A pilot who is not ranked reads "Not ranked yet" with
  the five pips and the wording of their own page's box (#412).
- **Lit is the accent at 15% over the card, mixed to one solid colour** (`#3a251a`),
  with a 3px bar in the accent at the row's left edge. Solid, because a held cell
  must hide what passes under it, and because the contrast audit reads only solid
  grounds. On it the text is 12.36, the set-back text 6.42 and a link 5.56. The
  muted ink would be 3.76 there, so the set-back cells go up a step on a lit row.
- **What it costs.** The tab is 3,704px long at 390, from 2,808px, and 3,585px at
  1440, from 2,118px: fifty rows became a hundred. The page as transferred is
  262,341 bytes, from 253,784 (1,391,926 uncompressed, from 1,244,444). Each ranked
  pilot's record is read once as the app starts, 1.55 s for 169, beside 1.24 s for
  the leaderboard itself. The contrast audit finds no text below AA in any of five
  states (nobody found, one in the 100, one outside it, one not ranked, three at
  once) at the three widths. No query changed and no build input was touched.

## The landscape's names (#337)

_Superseded 2026-12-15 (#441): the landscape is a table of the picked year and every
row carries its name, so no name is placed, left out or brought back by a control.
The page script described here is removed. See "Metagame as one table (#441)"._

Decided 2026-11-17. The landscape printed a name beside each of its 25 dots, and in
the crowd between 1.5 and 2.3% of share the names landed on each other. Measured on
the running app over the real record at 390, 1440 and 1920px, for all four years,
before and after. The reasoning is ADR 0013's amendment of the same date.

- **Every name drawn can be read.** Names printed over each other in 8 to 21 pairs
  a year at 390px and 2 to 11 at 1440 and 1920; now in none. At 390 the most played
  archetype's name was cut off at the right edge in three of the four years; now it
  is set to the left of its dot.
- **The most played keep their names.** Names are placed most played first. One is
  drawn where it fits inside the plot without touching a name already placed or
  another archetype's dot, to the right of its own dot, or to the left where the
  right is taken. At 390 that is 9, 7, 9 and 15 names for 2026 to 2023; at 1440 and
  1920 it is 18, 18, 21 and 24, of 25 dots (24 in 2023). _Since 2026-11-17 (#366)
  the plot is 20px taller and 2024 draws 10 at 390; the other counts stand._
- **A name never sits on another archetype's dot.** The name is in the muted ink
  and the ring in the series colour, and a name with a ring through it reads as
  neither's. At 1440 the rule costs nothing: allowing a name over a dot draws 20, 20,
  19 and 23, and leaves out the 7th most played in 2026, where the rule's first name
  left out is the 11th. At 390 it costs: allowing it draws 16, 11, 14 and 17, and
  with the rule the most played archetype left without a name is the 5th, 3rd, 2nd
  and 6th for 2026 to 2023. The range filter is the way back to those.
- **The rest are on hover, all of them.** Every dot gives its name under the
  pointer, or under a finger on a phone, as before. Where one dot answers the
  pointer in another's place (the
  chart library answers for the smaller of two that overlap), its box names both:
  "Boros Moonshine · share ... · also on this spot: Grixis". In 2024 the Grixis dot
  answered for itself on a rim half a pixel wide and nowhere else, at every width.
- **The range filter gives names back.** Dragging the crowded end open makes room,
  and the names that now fit are drawn.
- **No region of the plot is named.**
- **Share, finish and the bars are as they were.** No query changed and no build
  input was touched.
- **What it costs.** The page as transferred is 238.3 KB, from 237.0 KB (238,318
  bytes, from 236,989): the page script. The chart library is 1,275.4 KB, unchanged.
  No text sits on a new ground, so the contrast audit was not rerun: the names are
  the same ink on the same plot, fewer of them.

## The Community page (#346)

Decided 2026-11-17. A new first tab, "Community", which is the tab the site opens
on: one line on what the format and the app are, then the community's own numbers,
which no other tab shows. The maintainer picked its look from a rendered prototype
on 2026-11-15 (#339, tag `archive/prototype-community-landing-339`, variant A), and this
is that page rebuilt on the build's figures. Measured on the running app over the
real record at 390, 1440 and 1920px. The date argument is ADR 0013's amendment of
the same date, and the wording rule is `CONTEXT.md`'s "On record".

_Amended 2026-11-18 (#340), at the maintainer's look at the whole app:_ the one line
on what the format and the app are is gone, so the title stands straight over the
figures (_until 2026-12-29, #463: a line and a pilot search stand between them_); and every event's dot states its name under the pointer, where only a
major's did. Both are his rulings. The two bullets they change are marked below.

_Amended 2026-12-29 (#463), the pick on #462 (version A, the hero, from a clickable
sketch of three on 2026-12-28):_ the page leads with a pilot search. The head is
the title, one line ("Find a pilot's events, decks and finishes.") and the search,
the three centred and no wider than 720px, above the six figures. Everything under
it is as it was, in its order. Pilot views were 167 of the 262 draws in the app's
own record from 2026-11-17 to 2026-12-13, and the page a visit opens on had no way
to look a pilot up.

- **What a pick does.** Typing narrows the pilots on record, and a name taken by a
  click, a tap or Enter opens the Pilots tab at its top on that pilot's overview,
  with the Pilots picker holding the name: what a clicked name does (#333). The
  search holds a pilot's key. It is emptied by the pick, so coming back finds it
  ready. A name with no match says "No pilot on record by that name." where the
  names would be listed, and opens nothing.
- **The title is 44px** (31px on a phone), where it was 34 and 28, and centred.
  The line under it is 17px in the dimmed ink. It brings back a line of text the
  page lost on 2026-11-18 (#340); it came with the version picked.
- **The field** is the app's search drawn as the page's first control: 60px tall
  (54px on a phone), its text 18px (17px), on the card surface with a 1.5px edge
  in the accent and a 10px radius, no arrow and no clear glyph. 720px wide on a
  desktop and the page's width on a phone. The empty field says "Search 1,432
  pilots", the count read from the graph. The focus ring goes round the field.
- **No pilot is named** on the page unless the reader typed for one: no example
  names. No privacy line beside the search: the footer carries the offer on every
  tab, and the Pilots tab shows it as the page opens.
- **Measured**, on the running app at 1440px in both palettes: the least contrast among the typed text, the empty field's line, the
  line over it, a listed name and the no-match sentence is 7.46 to 1.
- **What it costs the first load.** The search carries the pilot list a second
  time (it opts out of the API schema, as every search does). The page as
  transferred went from 233,741 to 234,935 bytes, 1.2 KB, and from 1,378,955 to
  1,429,876 uncompressed.

- **Seven parts, top to bottom.** The format's name and the one line (_the line went
  on 2026-11-18, #340: six parts; since 2026-12-29, #463, the name, one line and a
  pilot search lead the page: eight parts_). Six figures
  in one panel, a card as wide as the cards under it, in six cells parted by
  hairlines: players, events, decks, cards, archetypes and the largest field, each
  cell its figure, its name, then the newest year's (_a row on a hairline, each
  label with the dot of its kind, until 2026-12-29, #465: the maintainer picked the
  panel from three prototypes, kept at the tag `archive/prototype-home-figures`_).
  The source line, once. Every event on record as a dot.
  Pilots on record over the events of each month. Each year's pilots by the year
  they first played. Six doorways, one per content tab.
- **Nothing on it is typed in.** Every number and all chart data are written by the
  build into `figures.json` (its `community` block) and the page is filled from the
  file, as the FAQ is.
- **Hand-drawn SVG, on this page only** (§6's note). The dots are packed so no two
  overlap, the largest set first so they keep the line, and a dot wide enough to
  hold its number shows it: seven do at 1440 and none at 390, where the hover has
  them. Drawn to the width given and drawn again when it changes.
- **One time axis for three charts.** The dots, the running count and the months
  share one scale, so a year starts at the same position down the page in all
  three, at 390 and at 1440. The running count and the months are two panels with
  one hover line through both, not one plot with two y axes.
- **A major is the leaderboard's.** Solid where a major, a ring where not, and only
  a major is named (_since 2026-11-18, #340, every dot names its event under the
  pointer; the largest-field figure still names its event only where that is a
  major_). 27 events have a field over 64 and 25 are majors: the two that
  published a bracket are rings. So the key gives the leaderboard's own rule, "a
  field over 64 that published its standings", where the prototype said "a field
  over 64". At a teams event the field counts teams, so its players are the pilots
  on record.
- **No `*`** on a field the build settled (§4's note), and no locations.
- **What a mark says.** A dot: its players and its year, and its name only if it is
  a major. Never a day or a month. The running count: where the line is, with the
  events of the month under it. A part of a year's bar: its pilots and their share
  of the year. Under the pointer, under a finger (the box stays up after a tap,
  until the next tap or a scroll), and on keyboard focus for the parts of a bar,
  which are the marks that can take it.
- **Nobody is counted as having left.** A pilot absent from a year is in no bar of
  it. The yearly bars show it only as a band narrowing.
- **A doorway carries its tab's own label**, so the sixth reads "Player
  leaderboard" where the prototype's read "Leaderboard": the click opens the tab of
  that name, and `CONTEXT.md` keeps "player" on that surface on purpose. _Amended
  2026-12-13 (#394): the doorways follow the strip's order, so Pilots and Player
  leaderboard are the first two._
- **Where it is the app's part and not the prototype's.** The three cards are the
  app's insight cards (§12: a 12px radius and the app's inset, where the prototype
  drew 10px and a wider one), and the line under a card's title follows the caption
  rule (#329: 14px in the text colour, where the prototype set it 13px and muted).
  The phone layout turns at 640px, the app's own step, not at 600. The two
  captions say "decks" where the prototype said "lists" (`CONTEXT.md`, Deck), and a
  part's share is written as every share is (§4: "8.5% of 2026", where the
  prototype rounded to "8%").
- **Three sizes and one ramp are this page's own.** The format's name is the
  page-name role at 34px (28px on a phone, where a subject's page name is 30 and
  24): it is the site's landing title (_44px and 31px since 2026-12-29, #463_). A figure is 38px (32px), in the body face
  and proportional figures (§3), where a tile's figure is 26px in the display
  face: six of them are the page's subject, not a head over it. The first-played
  ramp is one hue in four stops from deep to pale, `#9c3a12`, the pilot orange
  `#d95926`, `#ee8f5f`, `#f6c3a3` (`palette.FIRST_PLAYED`), a step per year on
  record and oldest first: an ordered quantity, so steps of one hue and not four
  categorical hues (§5). A part's number is set in the main ink or the ground,
  whichever reads better on its step: 4.85 to 1 at the least over the four.
- **Any other number of years is stepped from the orange** (#363, 2026-11-18). The
  oldest year keeps the deep stop, and the later years are spread evenly from the
  pilot orange to the pale end, along the line through the third stop. Four years
  are still the four stops, so the page as approved did not change, and a record of
  two years would take the deep stop and the orange. No step is read off between
  the deep stop and the orange, because a shade there is too light for the main ink
  and too dark for the ground. Stepped evenly over the whole ramp, as it was first
  built, one step fell there and its count was under 4.5 to 1 in the better of the
  two inks: `#ca5121` at 4.22 with five years on record (white would be 4.46),
  `#c14d1e` at 4.15 with six (4.83), `#ba4a1c` at 4.42 with seven (5.14) and
  `#d05523` at 4.49 with eight (4.20). So neither of the page's inks read on it,
  and a third ink was no answer: white clears the floor at six and seven and not at
  five or eight. Stepped from the orange, the least for every number of years from
  two to eight is the orange's own 4.85 to 1, and a test reads each part's hue and
  ink off the page and holds them to 4.5. What it costs: the later years share the
  orange-to-pale stretch, so neighbouring steps sit closer the more years there
  are. The closest pair is 1.52 to 1 apart with four years, 1.32 with five, 1.23
  with six, 1.18 with seven and 1.15 with eight. The parts are still set 2px apart
  and named in the key, oldest first. Rendered on the real record with a made-up
  fifth year, at 390 and 1440px: the contrast audit read 108 and 124 text nodes and
  none was below AA, where the same audit over the ramp as first built found the
  count on `#ca5121` at 4.22.
- **The header is one row from 1240px up**, and a phone's tabs sit closer. The
  eighth tab is 104px of strip (§11's note has both measurements).
- **What it costs.** The page as transferred is 248.2 KB, from 238.6 KB (248,219
  bytes, from 238,600). The chart library, 1,275.4 KB, is no longer part of a first
  visit: the opening page draws no library chart, and the library is asked for when
  a tab that has one is first opened. A first visit transferred 607 to 664 KB in
  all, against 1,930 KB (the spread is a font fetched on some visits). The contrast
  audit read 331 text nodes on the page over the three widths, none below AA. A
  number on a dot is white on the event green, 4.95 to 1, worked out by hand: the
  audit reads a drawn circle's ground as the card's. It is white because the main
  ink is 4.25 to 1 there.

## Meta share as a list (#334)

_Amended 2026-12-15 (#441): the list is one half of a table now. Its rows, its rank
and its 1% line stand, read for the year picked and not the latest alone, with the
finish beside the share. See "Metagame as one table (#441)"._

Decided 2026-11-17. Metagame's lead card answered "who is played" with 17 archetypes
drawn as dashed lines over four yearly points, under a "Top 25 / 50 / 75%" control
and beside a "focus on specific archetypes" search. To learn who was most played a
reader found the highest marker in the last column and traced its colour to a legend.
The maintainer picked its replacement from a rendered prototype on the real record
(tag `archive/prototype-334-meta-share-ranked-list`: the chart as it was, a ranked list,
and the chart restyled with its legend under it as chips), and this is the list
built fresh. Measured on the running app over the real record at 390, 1440 and
1920px, before (main at `93f2d3f`) and after. The reasoning is ADR 0013's amendment
of the same date.

- **One row per archetype, most played first.** Its rank, its name, its share of
  the latest year's decks as a bar and a number, the count pair (§4), the change from
  the year before, and its share in every year on record as a column each. Who leads
  and who gained are each read off a row.
- **Archetypes on as many decks share a rank**, as they do on the rank tile of each
  one's own page (#332): Boros and Breach, on 74 decks each, are both 10th, and the
  next row is 12th. Five pairs of the 32 are level today. A row's number and the
  page it opens then say the same thing.
- **The list holds every archetype at 1% or more of the latest year's decks.** The
  maintainer's ruling at the prototype: a list has no crowd of lines to thin, so the
  three cuts went with the chart, and one line is drawn under who the field is. 32
  of the 131 archetypes played in 2026 are listed, 72.33% of its 3,368 decks. The
  caption says the rule and how many it lists.
- **The focus search is gone.** One archetype's share over the years is on its own
  page since #332, and a name in the list opens it (#333). What is lost is laying
  three or more archetypes' share lines over one another. Metagame's one control is
  the landscape's year.
- **A change is written beside the share it started from** (§4): "−3.9% from
  11.35%". It is not coloured by its sign. A share that rose is not a good thing
  and one that fell is not a bad one, and colour in this app names an entity or
  marks a link. _Since 2026-12-15 (#441) the change is a column with no "from"
  under it, one number a column. It is still not coloured by its sign._
- **Blue is the latest year.** The bar and the last column are in the blue the
  charts draw with, and the earlier years' columns are set back, so the eye ties
  the bar to the column it repeats.
- **Two scales, each one for the whole list.** A bar's track is the leader's share,
  so the first row's bar fills it. A year's column is as tall as the largest share
  any listed archetype took in any year (Grixis in 2025, 11.35%). So any two bars
  compare, and any two columns, in different rows too. What it costs: an archetype
  near 1% draws columns a pixel or two tall, which read as "small all along" and no
  finer. A browser test reads every bar and every column back off the page as a
  share, at the three widths.
- **A column says what it rests on.** Its year, its share and its count pair, on
  hover; the history states its shares to a reader who cannot see it. The columns
  stand on a hairline, so a year with no deck is an empty place.
- **The header names the history's two ends**, the first year over the first
  column and the last over the last, as the standings' track names its ends (#336).
- **On a phone** the bar sits over its share, the decks fold in under it as a second
  line ("251 decks"), the share a change started from goes under the change, and
  the two years in the header lose their century, where at four digits each they
  ran into one another. Nothing is cut off and nothing scrolls sideways: the
  chart's legend ran out of its figure there, 20 of its 35 entries at the widest
  cut (#314).
- **The card keeps "How this is measured".** It is a table, and the standings
  carry none (#333), but it took the place of a chart that had one and the FAQ
  entry is still the answer to how a share is counted. That entry now says what the
  list holds.
- **A record of one year states no change**, and the column is left out. A record
  with no archetype deck says so where the list would be.
- **No query changed.** The rows are read off the meta-share matrix the page
  already held (`trends.most_played` picks them). `graph7ph baseline` grades clean;
  its code digest moved, since `trends.py` is a build input.
- **What went with the chart.** The cut, the focus search and its second card, the
  faded twin of every line and the legend that raised one, the hue universe and the
  extended scale past eight hues (§5, §6: both carry dated notes).
- **What it costs.** The list is longer than the chart was. Its card is 1,460px
  tall at 1440 and 1920, from 725px, and 2,065px at 390, from 735px, so the
  landscape starts 1,733px down a desktop page, from 1,117px, and 2,400px down a
  phone's, from 1,260px. The card itself starts higher, with no control panel over
  it: 118px down at 1440 and 1920, from 236px, and 183px at 390, from 372px. The
  page as transferred is 248.6 KB, from 248.4 KB (248,577 bytes, from 248,394), and
  the chart library 1,275.4 KB, unchanged. The contrast audit of the tab reads 870
  text nodes over the three widths with none below AA; on main it read 381 with 36
  below, the chart's dimmed legend entries at 2.10, which left with the chart.

## The finish timelines (#335)

_The archetype half is replaced by "An archetype's running count" below (#442), and
the pilot half left with #422, so no page draws these charts now. Kept as the record
of the rulings they carried: the refusal of a gap bar, and the range strip, which
the landscape drew until #441._

Decided 2026-11-17. The charts of finishes over time were heavy where they should be
light and unreadable where events are dense: two archetypes' 84 shared events as two
interleaved dashed lines on a date axis, one archetype's 112 as a dashed line filled
down to zero, and under each a 44px accent slab reading "Time range filter (drag to
slice)". The maintainer picked the pair chart's form from a rendered prototype on the
real record (tag `archive/prototype-335-finish-timelines`: the chart as it was, a bar per
event for the gap between the two finishes, and the two lines over evenly spaced
events), and this is that form built fresh, on the archetype comparison and the pilot
head-to-head alike. Measured on the running app over the real record at 390, 1440 and
1920px, before (main at `b919d7b`) and after. The reasoning is ADR 0013's amendment of
the same date.

- **A pair keeps its two lines and the band, over evenly spaced events.** Oldest
  first, each year named at the middle of its run, a hairline rule where one year
  gives way to the next, and the date in the hover. A year whose run is too short for
  its name at phone width keeps the rule alone. The maintainer refused the bar per
  event because a gap shows only the difference: two finishes near a win and two near
  last place draw the same short bar.
- **A plot too narrow for its events opens on the latest that fit**, at 10px an event:
  26 of Grixis and Walks' 84 at 390px, all 84 at 1440 and 1920. The strip under the
  axis reaches the rest, and from the first range a reader sets the slice is theirs.
- **The rings are sized to the events**, on both pair charts: the shared 12px ring for
  a handful of meetings, down to 6px for twenty-six or more.
- **One archetype is its events as points against the 0.5 line.** No fill, no join and
  no smoothed line; the date axis stays. 7px rings on the bare surface.
- **The range control is a plain strip**: 24px deep, in the neutral ink, with no words.
  The prototype's 12px was ruled too easy to miss and the slab more than a control
  needs. The axis title sits under the strip, 75px below the axis where the slab put
  it 95px below: the chart library draws a range slider straight under the tick labels
  and the title below that. The landscape's share filter is not this ticket's and
  keeps its tint and its label, so the two controls differ until that one is ruled.
  _Since 2026-11-17 (#366) it is ruled and they match: the landscape's control is
  this strip, drawn from the one place the timelines draw theirs, with no tint and no
  label. The 20px it gave up went to the plot. Measured on the running app over the
  real record at 390, 1440 and 1920px, before (main at `2d65bb5`) and after: the
  plot is 543px tall for 2026, from 523px, and 535px for 2023 to 2025, from 515px,
  at all three widths; the card is as tall as it was, 727px at 1440 and 1920 and
  781px at 390, and nothing in it is clipped. The names drawn are the same in
  eleven of the twelve year-and-width readings, and one more is drawn for 2024 at
  390px (10, from 9)._
- **A finish the source never scored keeps its mark** (ADR 0024): the triangle at its
  bound, the line carried through it, and "no finish published" in the hover. The
  triangle never draws under 9px, whatever the rings beside it shrink to: at 6px the
  two shapes stop reading apart, and 11 of the 232 pairs of the 25 most played
  archetypes that share 26 or more events carry one.
- **What is lost.** The real time between two events on a pair chart, and on a phone
  the older events until the strip is dragged.

## A pilot's Finishes card (#411)

Picked 2026-12-13 from the #391 prototypes and built on #411. The diamonds are the
maintainer's ask at his look of 2026-12-14. Measured on the running app over the real
record at 390, 1440 and 1920px, before (main at `71b13b9`) and after, for pilots with
1, 2, 33 and 61 events. Seven earlier passages carry a dated note of it.

- **One card where there were four.** The neighbourhood graph, the four tiles, the
  performance chart and the record table each said part of what a pilot played and
  how they finished. The Finishes card says it once, and a pilot's page is the name,
  that card and archetype affinity. The page of the longest record is 1,863px
  tall at 1440px, from 5,078px, and 2,602px at 390px, from 7,124px.
  _Amended 2026-12-14 (#419): archetype affinity is gone, and the Specialisation
  card is under this one for a pilot with an archetype at three or more events._
- **The first line is the count and the average.** "33 events. Finishes ahead of 59%
  of the field on average.", the figure worked out as the performance caption worked
  it out (ADR 0021), or "2 events." for a pilot with no year to average. It states
  no sample. #412 takes the average off the page. _Amended 2026-12-14 (#412): with
  a chart the card states nothing under its title, since the event count is a box
  in the head. With one or two events it still reads "2 events."._
- **A dot an event.** Oldest at the left, evenly spaced, as high as the share of the
  field it finished ahead of, against lines named 1st, Mid field and Last. Years are
  marked as the pair timeline marks them (#335). A deck with no finish on record has
  a row of its own under the axis and is never drawn at a height (ADR 0024). The five
  most-played archetypes take the chart hues and the rest the neutral ink, and the
  key counts each. _Amended 2026-12-14 (#419): where the Specialisation card is
  under this one the key names the five and "3 other archetypes" and counts
  nothing, since that card's table does. "Major event (19)" keeps its count._
- **The plot fills its side of the card at any number of events** (the maintainer's
  look of 2026-12-13). Capped by its dots, four events sat in a third of the box.
- **A dot is a button, and the panel beside the plot answers it.** "Selected" states
  the event, when it was registered, the archetype as the way to its page, the
  finish and the decklist, and Older and Newer step through the record. The card
  opens on the newest event. A dot is drawn at 11px (9px where the panel goes under
  the chart) and answers a pointer 7px past its edge. That wider area lies under
  every dot and not only under its own: all 61 dots of the longest record answer at
  their own middle at 1440px, and 58 of 61 at 390px, where the steps reach the other
  three.
- **A major event is a diamond.** The same mark turned on its corner, in its
  archetype's colour. Its name says "major event", and the key counts them. A major
  is the leaderboard's own (`trends.major_events`). 540 of the 588 pilots with a
  chart hold at least one, and none of the 2,681 dots at a major lacks a finish.
- **One or two events are no chart.** Each event's facts in a block, newest first, on
  the card's own surface and not a well: the muted labels measured 4.23:1 there (§2).
- **A step with nowhere to go keeps its ink.** Faded as a disabled button is by
  default, "Newer" on the newest event measured 2.05:1.
- **What is lost.** A pilot's neighbourhood graph on their own page (the head-to-head
  keeps its own, _until 2026-12-14, #422_), the tiles for archetypes played and the best finish, the yearly
  mean with its interval, and the whole record on screen at once.

## A pilot's player card (#412)

Picked 2026-12-13 from the #392 prototypes (variant C, kept at the tag
`archive/prototype-392-pilot-standing`) and built on #412. Measured on the running
app over the real record at 390, 1440 and 1920px, before (main at `399db08`) and
after, for pilots with 1, 2, 4, 33 and 61 events. Six earlier passages carry a dated
note of it.

- **The head states where a pilot stands and what they did, and no average.** The
  career figure #411 kept in the Finishes card's first line is gone, with its
  arithmetic. The FAQ entry that explained it is replaced by one on the page as it
  is now (`faq-pilot-page`), which "How this is measured" on the Finishes card opens.
- **The leaderboard's box leads, for every pilot.** Ranked: the rank as an ordinal in
  the title role, "of 169 ranked players", and the standings' own track from "1st"
  to "169th" with the range as a bar and the rank as a tick. No sentence is under it
  (the owner's word of 2026-12-13); the range in numbers and the major events it was
  read off are the track's accessible name and hover text (ADR 0017). Not ranked:
  "Not ranked yet", five pips filled for the major events held, and "3 of 5 major
  events" beside them, or "1 of 2 in the last twelve months" with all five filled.
- **Four boxes for a pilot with three or more events**, the floor the chart has.
  Events played with its share of every event on record, "33 (19.41%)" over "of 170
  on record". Top 8s with its share of the events played, "28 (46%)" over "of 61
  events played", a whole percent with a half going up, over the whole record (ADR
  0021). Best finish over "once" or "8 times", with the imputed mark. Most-played
  archetype as the way to its page, the one figure in a tile in the accent, over "at
  37 events", and ", level with 3 others" where others are, the first by name of
  those so that it never moves between runs. With one or two events the
  leaderboard's box stands alone, 34rem wide at most.
  _Amended 2026-12-14 (#419): three boxes where the Specialisation card is on the
  page, which says the most-played archetype with the counts behind it. A pilot
  with a chart and no such card (205 of the 588) keeps the four._
- **Five across, the leaderboard's box wider** (1.7 to 1). At 1100px and under it
  takes a row of its own over the four, and at 640px and under the four go two by
  two. At 1440px the boxes are 348px and four of 205px. _Amended 2026-12-14
  (#419): with three boxes it is four across, and at 640px and under two side by
  side with the third the full width under them._
- **What it costs in height.** At 1440px the page is 88 to 103px taller for the five
  sizes of record (1,863px to 1,957px for the longest). At 390px it is 99 and 100px
  taller with one or two events and 270 to 303px taller with a chart (2,602px to
  2,872px for the longest). The head is about 390px tall on a phone where it was
  77px, so after a pick the Finishes card starts at 871px of an 844px window: on a
  phone the chart is no longer on the first screen. At 1440px it still is.
- **On a phone "Most-played archetype" takes two lines**, so its figure sits a line
  under "Best finish" beside it.
- **Contrast.** The 15 states, branch against main: none below AA on either, and no
  new pair of ink on ground. The muted lines in the boxes are on the card at 4.57:1,
  where the tile labels already were (§2).
- **Three prototype choices built as they stood**, and merged so on 2026-12-14:
  the four boxes are held back from a pilot with one or two events, events played
  keeps two decimals beside a whole percent on top 8s, and the phrase beside an
  unranked pilot's pips. _Since #399 (2026-12-14) both are a whole percent, the one
  form for every share (§4)._

## A pilot's Specialisation card (#419)

Picked 2026-12-14 from the #395 prototypes (variant E, kept at the tag
`archive/prototype-395-pilot-specialisation`) and built on #419. The maintainer
looked at it on 2026-12-14 and it stands as built. Measured on the running app over
the real record at 390, 1440 and 1920px, before (main at `b2531a9`) and after, for
pilots with 1, 2, 4, 44 and 61 events, the longest record on one archetype (25
events) and the record of the most archetypes (22). Twelve earlier passages carry a
dated note of it.

- **A card where there was a graph.** Archetype affinity drew a pilot, their broad
  classes and their archetypes as nodes sized by events, with the archetypes listed
  beside it. It answered "what does this pilot play" as a picture to be read node by
  node. The card says it in a sentence and counts it in a table. The graph and its
  "Archetypes played" table are gone for every pilot.
- **Who gets the card.** A pilot with some archetype at three or more events, the
  floor the Finishes chart has: 383 of 1,431. Under that the strip was a row of
  near-equal blocks and the table a list the Finishes key already holds, so the
  other 1,048 have no card and nothing in its place.
- **The answer first, with one figure lit.** One of four sentences. "All 25 events
  on Grixis." (72 pilots). "37 of 61 events on Storm." where the most played holds
  half or more (180). "Most played: Bots, at 4 of 41 events." under half (103). "No
  archetype at more than 3 of 9 events." where two are level at the top (28). The
  figure is the caption's blue (§5), a step larger than its sentence (1.15em). A
  line set back under it counts how wide the record is, "8 archetypes in 5 broad
  classes." (§14).
- **A strip, in the Finishes chart's own hues.** One segment an archetype, as wide
  as its events, in that chart's order. The five most played take its five hues and
  the rest share one grey segment, "17 others" (101 of the 383 cards have one). A
  segment is the colour of its archetype's dots because both read one mapping. A
  name is on its segment where all of it fits and is left off where it does not: it
  is never cut short. Its ink is whichever of the ground's dark and white reads
  better on the fill, which is the dark on all six, 4.77:1 at the tightest. One
  archetype is no strip (72 cards).
- **A table, one number a column.** Archetype with a swatch in its segment's colour,
  the name the way to its page, then Events, Share, Top 8s and Wins. A share is of
  all the pilot's events, in the one form every share takes (§4). Top 8s and wins
  are counted an event, at the best place among the pilot's decks of that archetype
  there. A row under three events is set a step smaller with its numbers a step
  dimmer. A deck with no archetype counts in the events and has no row.
- **The broad classes in a box of their own**, beside the strip and the table from
  900px and under them below. "38 of 61 events in combo decks.", a bar a class with
  its count and share, and a pie of the three largest with the rest one grey slice,
  "2 others", the largest starting at twelve o'clock. One class is a bar and no pie
  (63 cards). A broad class is the deck's and not the archetype's, so one archetype
  can sit in two. The copy says "broad class" and never "Macro" (CONTEXT.md).
- **A pie, the app's first.** The bars are read for the counts and the pie for the
  one thing a part-to-whole picture is quick at: whether one class is most of the
  record. It names three slices at most and one grey, so it is never asked to tell
  seven thin slices apart. Each name sits beside its slice with a short line to it,
  and down each side the names keep a line's height clear of each other. The frame
  is wide enough for "midrange" at the pie's widest point with a twentieth of the
  name to spare, since the same text is set about 3% wider on Linux than on a Mac.
- **Three steps of the violet are this card's own.** `#9085e9`, the palette's
  seventh hue, then `#7c73c5` and `#6960a2`, each 17% further toward the card's
  surface: 5.59:1, 4.26:1 and 3.16:1 on it, over the 3:1 a graphic needs. The
  classes are a second level over the archetypes on the same card, so they take one
  hue in steps and none of the five the archetypes hold. The precedent is the
  Community page's first-played ramp (#346), one hue in stops for one page.
- **The strip, the rows and the chart answer each other.** A pointer over a segment
  or a row lights the other, dims the rest of the strip to a quarter and dims the
  dots of every other archetype in the Finishes chart. The grey segment lights every
  row it stands for and their dots; a row past the fifth lights the grey segment and
  its own dots. A click or a tap holds it and a second lets go. A name is still a
  link and a dimmed dot can still be selected. It happens in the page, with no
  request. A lit row is on the well, where the muted ink of a name with no page
  would measure 4.23:1 (§2), so that name steps up to the dim ink there.
- **No hint that it answers.** Nothing on the card says the strip and the rows
  answer a pointer. Built without one and left so at the maintainer's look.
- **The head and the Finishes key give way to it.** Where the card is on the page
  the head has three boxes and no "Most-played archetype", and the Finishes key
  names its archetypes without counting them. The card says both with the counts
  behind them.
- **What it does to the page.** The 61-event page is 1,691px tall at 1440px, from
  1,957px, and 2,646px at 390px, from 2,872px. A pilot with no card has a page 838
  to 978px shorter, the graph's height. The one page that grows is the record of 22
  archetypes at 1440px, by 49px. No page error and no sideways scroll at any of the
  three widths for the seven records.
- **Weight.** The document as transferred is 263,525 bytes, from 261,224 (2.3 KB
  more). Uncompressed it is 1,399,183 bytes, from 1,391,021.
- **Contrast.** A pilot's page with the card and one without, at three widths,
  branch against main: none below AA on either. The only new pairs of ink on ground
  are the strip's names on its six fills, 4.77:1 to 6.13:1.
- **What is lost.** The picture of a pilot's classes and archetypes as one tree, and
  with it the last graph on a pilot's own page. The head-to-head keeps its graph
  (_until 2026-12-14, #422: no pilot view draws a graph_).
  The query that fed the affinity graph stays (`query.pilot_affinity_subgraph`), for
  the no-regression baseline's two cases and the bundle comparison script.

## Two pilots' head-to-head (#422)

Picked 2026-12-14 from the #397 prototypes (variant B, kept at the tag
`archive/prototype-397-head-to-head`) and built on #422. The maintainer looked at it on
2026-12-14 and it stands as built. Measured on the running app over the real record
at 390, 1440 and 1920px, before (main at `143fae6`) and after, for pairs with 0, 1, 2,
4, 20 and 41 shared events and one with a missing finish. Nine earlier passages carry
a dated note of it.

- **A head and one card where there were three cards.** The pair graph, its
  "Shared events" table and the head-to-head timeline said the same events three
  times. The view is now the subject line, a head of three boxes and the "Finishes at
  shared events" card, and nothing else.
- **The head is the two pilots' own boxes with the pair between them.** Each pilot's
  box is the leaderboard box of their page, under a swatch in their hue and their
  name as the way to that page. The first pilot picked takes the first hue and the
  left. The box between them reads "<first> finished ahead of <second>", "29% of 41
  events" (or "of N events both finished" where one has no finish), and a bar split in the two hues with a
  count at each end. A level finish counts for neither, so the two counts can add up
  to less. The three stand in one row of one height with their tracks on one line,
  and go one under another under 1000px.
- **The middle label may wrap** (the maintainer's ruling at his look): it names both
  pilots, and holds 28 letters of names at 1440px, 20 at 1100px and 16 at 1001px. Of
  the 29,065 pairs with a chart, none wrap at 1440px, 2% at 1100px and 24% at 1001px.
  The boxes keep one height and their tracks one line when it does.
- **Two dots an event, on one vertical line, joined.** The pilot page's Finishes
  chart (#411), one dot a pilot in their hue. Two finishes level or closer than
  0.025 are two half dots, the first pilot's the left. A pilot with no finish is on a
  "No finish" row, which is there only when someone needs it (ADR 0024's bound is not
  drawn). The key holds only "Major event (N)", since the hues are the head's.
- **The panel states both pilots at the selected event**: the event, "Registered" and
  the day, and for each pilot the archetype as the way to its page, the finish and
  the decklist. Older and Newer step through the events with the count between them,
  a band stands behind the selected column, and it all happens in the page. The card
  opens on the newest event.
- **One or two shared events are no chart and no middle box**: "2 shared events." and
  each event's facts, newest first. None is "<A> and <B> have never met." The same
  pilot twice is "Pick two different pilots to compare." 163,155 of the 192,220 pairs
  that share any event share fewer than three.
- **No range control.** The step is the way through a long pair. On a 390px phone at
  41 shared events, 23 of the 82 dots sit within a dot's width of another event's
  dot. None do on a desktop.
- **What it does to the page.** A pair with 4 to 41 shared events is 662px tall at
  1440px and 1920px, from 1,424 to 1,604px, and 1,232 to 1,240px at 390px, from 1,744
  to 3,353px. The missing-finish pair is 691px at 1440px, from 1,466px. No page error
  and no sideways scroll at any of the three widths for the seven pairs.
- **Weight.** The document as transferred is 263,885 bytes, from 263,078 (807 bytes
  more). Uncompressed it is 1,400,419 bytes, from 1,399,173.
- **Contrast.** The seven pairs at three widths, branch against main: none below AA
  on the branch, where main had one (a figure inside the pair graph at 1.79:1). The
  one new pair of ink on ground is the pickers' labels on their field, 13.88:1.
- **What is lost.** The picture of two pilots' events as one graph, every shared
  event's two finishes on screen at once as a table, and the timeline's range
  control. A simple timeline of whether the comparison turned is #398, built on this
  page. _Built 2026-12-15 (#433): see "Two pilots' running count (#433)"._

## A card's Usage card (#432)

Picked 2026-12-14 from the #401 prototypes (variant D, kept at the tag
`archive/prototype-401-card-usage`) and built on #432. Measured on the running app
over the real record at 390, 1440 and 1920px, before (main at `ac1ed0b`) and after,
for a card in 1, 5, 19, 35 and 71 archetypes (Goblin Lackey, Time Walk, Kaldra
Compleat, Snapcaster Mage, Thoughtseize) and for a board with none (Snapcaster Mage
on the side board). Eight earlier passages carry a dated note of it.

- **One card where there were a graph, a list and a table.** A card's overview drew
  the card, its broad classes and its archetypes as a graph with a percentage on
  every link, listed the ten archetypes running it most beside the graph, and
  listed them all again in a table under the adoption chart. It is now the head,
  the "Usage" card and "Adoption over time", and nothing else. The Usage card is a
  table of archetypes beside a box of broad classes, the Specialisation card's own
  split (#419): from 900px the box is beside the table, under it the box goes
  below.
- **A row an archetype, one number a column.** Archetype, Broad class, Running it,
  Decks, Share: the decks of the archetype running the card, the decks it has, and
  the first over the second in the one form for a share (§4). The class of a row is
  the one the usage query sets the archetype under, the class most of its decks
  running the card are in. The table opens with the most decks running the card
  first, then the larger share, then the name. No swatch, no strip, and a row
  answers no pointer.
- **Which archetypes are listed.** One with 5 decks or more running the card, or
  with a quarter of its decks or more running it, or holding a tenth or more of the
  decks running the card, on the counts under the board picked. A fixed floor alone
  left 59% of cards with no row, so the third clause scales the floor to the card.
  Over the 5,610 cards on the 2026-12 record no card that an archetype runs has an
  empty table, on either board or on each: Time Walk lists 1 of its 5 archetypes,
  Kaldra Compleat 2 of 19, Snapcaster Mage 20 of 35 and Thoughtseize 54 of 71, and
  the median card in 20 decks or more lists 5 rows (4 on one board). The tile
  "Archetypes running it" still counts every archetype, by the owner's ruling.
- **A heading sorts its column, in the page.** A press sorts by the column, a number
  from the largest and a name from A, and a second press turns it round; rows level
  on the column keep the opening order. Share sorts on the share itself, so 17.2%
  is over 16.9% where both are written 17%. The heading sorted by carries the
  arrow. It is the standings table's own script (#417), with no request to the
  server.
- **On a phone the class is under the name.** The "Broad class" column goes and
  the class is a second line in the name's cell. Each number's column is as wide as
  its heading needs with the arrow beside it, which leaves the name 124px at 390px.
- **The box is one figure: the decks running the card, by each deck's own class.**
  A sentence for the class holding most ("257 of 483 decks running it are
  control."), a bar a class with its count and share, and a pie of the same counts
  that names the four largest and sets the rest as one grey slice. A card in one
  class has no pie. The usage query's result cannot supply these counts: it sets
  an archetype under one class and keeps only the classes an archetype is set
  under, so a class that holds some of a card's decks and is no archetype's is
  missing from it. The classes it keeps hold fewer decks than run the card for
  1,394 of the 5,610 cards (Thought Lash: 123 of 176), which would have put a
  total under the box that the Decks tile contradicts. The count is now a query
  of its own (`query.card_classes`), which the usage query reads too: every deck
  once under its own class, so the box always adds up to the Decks tile. The
  table still sets an
  archetype under one class, so the rows of a class need not add up to its bar,
  and the FAQ entry says so.
- **The tile counts the classes the box draws.** "In 3 broad classes" stood over a
  box of four bars for Time Walk, since the tile counted the classes an archetype
  is drawn under. For the same 1,394 cards the two differed. The tile now counts
  the box's classes, on Card overview and on Co-occurrence's head alike.
- **Four steps of the violet.** `#9085e9`, `#8379d1`, `#766cba` and `#6960a2`,
  spaced evenly between the fullest and the deepest of the three a pilot's classes
  take: 5.59:1, 4.68:1, 3.85:1 and 3.16:1 on the card's surface. A bar is in its
  slice's colour and a class past the fourth is in the grey. A pilot's pie keeps
  its three.
- **No caption.** The card is its title and "How this is measured", which opens
  the usage entry of the FAQ, rewritten for the table and the box.
- **A board no archetype runs it on.** The card keeps its title and says "No
  archetype runs it under these filters.", with no table and no box.
- **What it does to the page.** Every page is shorter. At 1440px the six pages
  (the five cards, then the empty board) are 1,576, 1,628, 1,681, 1,927, 3,062
  and 1,262px tall, from 2,182, 2,410, 2,972, 3,554, 4,802 and 2,100px. At 390px
  they are 2,036, 2,088, 2,188, 3,037, 4,667 and 1,608px, from 2,611, 2,947,
  3,642, 4,174, 5,314 and 2,486px. No page error and no sideways scroll at any of
  the three widths for the six.
- **Weight.** The document as transferred is 264,739 bytes, from 263,961 (778
  bytes more). Uncompressed it is 1,401,435 bytes, from 1,400,384.
- **Contrast.** The six pages at three widths, branch against main: none below AA
  on either, and no pair of ink on ground that main does not have. The audit reads
  text, so the four violets are held on the card's surface by `test_palette`.
- **What is lost.** The picture of a card's classes and archetypes as one tree,
  with a broad class's own adoption rate on its link, and the last graph on a
  card's own page. With it went the rule that a page's own subject is text in its
  graph's panel, which no page needs now, and from the renderer the quantity
  drawn on an edge and the name "Broad class" for a node, which no graph left
  uses. The query still marks its edges as labelled: the baseline records that
  mark on every edge, so it stays until a ticket moves the baseline. The graphs
  left are a card's
  co-occurrence and the hidden gems. The query that fed the graph stays
  (`query.card_usage_subgraph`): the table and the tiles read it, as do the
  no-regression baseline's cases and the bundle comparison script. The forced
  "too large" acceptance shot, taken on the usage graph, is taken on a card's
  co-occurrence with 25 cards beside it.

## Two pilots' running count (#433)

Picked from the #398 prototypes (kept at the tag `archive/prototype-398-running-count`)
and built on #433. The maintainer looked at it on 2026-12-15 and it stands as built.
Measured on the running app over the real record at 390, 1440 and 1920px, before (main
at `d75f3ba`) and after, for a pair with a turn, one with a leader throughout, 3 and
41 shared events, one with a missing finish, and a pair who never met.

- **The middle box's count, one event at a time.** The box says how often the first
  pilot finished ahead; it cannot say whether the lead changed hands. Under the
  Finishes card a line over the same shared events, oldest first, starts at level and
  steps once an event: up where the first pilot finished ahead, down where the second
  did, flat where they were level or either has no finish. It ends at the box's two
  counts less each other. From three shared events, as the Finishes card.
- **Two fills and one line.** The first pilot's hue fills above level and the
  second's below, at 35%, and the line is in the text ink. Each event is a step at the
  middle of its column, and the year marks are the Finishes card's own, so a year
  starts at the same place on both.
- **A symmetric scale.** "+N" at the top and the foot, "Level" on a solid rule, with N
  the furthest the count reaches either way and at least 1. "Events ahead" over the
  plot, "Shared events, oldest to newest" at its foot.
- **The names are in the corners, never on the line.** A band of 30px above and below
  the data holds "<first> ahead" at the top right and "<second> ahead" at the bottom
  right, each with its swatch. The card is the full width, 200px tall, 160px under
  760px. It has no interaction; the Finishes card above it is the way into an event.
- **The head is held apart.** Its three boxes are 16px apart at every width (12px on
  main), and the head is 20px above the Finishes card, where on main it was 1px: its
  margin was set on an element Gradio draws twice.
- **What it does to the page.** The view grows by 396px at 1440px and 1920px (662 to
  1,058px; 691 to 1,086px with a missing finish) and by 382px at 390px (1,240 to
  1,622px). A pair who never met is unchanged. No page error and no sideways scroll
  at any of the three widths for the six pairs.
- **Weight.** The document as transferred is 265,323 bytes, from 264,329 (994 bytes
  more). Uncompressed it is 1,404,648 bytes, from 1,400,586.
- **Contrast.** The six pairs at three widths, branch against main: none below AA on
  either. The card adds no new pair of ink on ground: its labels are the muted ink on
  the card (4.57:1) and the names the text ink (15.02:1), both already counted on main.

## Hidden gems removed (#437)

_Added 2026-12-15. The owner's ruling and the evidence behind it are ADR 0032. Every
earlier section that describes the gems tab, its table or its graph describes what
was there, and none of it is drawn now._

- **The tab is gone, and nothing takes its place.** The strip is Community, Pilots,
  Player leaderboard, Metagame, Archetypes, Cards, FAQ. No page says a card is or was
  a gem, and the FAQ lost its four entries on gems (17 are left). The entry
  on finishes names two charts that keep the events with only a top cut, where it
  named three.
- **The phone's strip opens the same.** At 390px the first three tabs are whole and
  "Metagame" is the one cut at the edge, at the same positions as on main: the tab
  that left sat seventh, off the screen. The strip is 650px wide, from 763px.
- **The Community page has five doorways.** They keep the grid they had, three
  across at 1440px and two at 390px, so the last row is one short. The page is as
  tall as it was on a phone (2,636px), where five doorways fill the three rows six
  did.
- **The co-occurrence graph is the last graph.** A node it draws is a card or a
  pair's intersection. The panel beside a graph no longer states a deck's event,
  finish, date or list, since no graph draws a deck, and no table the app draws
  heads its rows with a group.
- **What it does to the page.** No page error, no sideways scroll and no dead FAQ
  link at 1440px or 390px, and the word "gem" is nowhere in the document.
- **Weight.** The document as transferred is 252,156 bytes, from 265,144 (12,988
  bytes less). Uncompressed it is 1,322,462 bytes, from 1,404,378.
- **Contrast.** No audit was rerun: the removal restyles nothing and draws nothing
  new. It takes away a pairing the acceptance record held below AA, the gem
  table's muted odds on a banded row at 4.23:1.

## A card's Played with card (#436)

Picked 2026-12-15 from the #402 prototypes and built on #436. Measured on the running
app over the record of December 2026 at 390, 1440 and 1920px, before (main at
`299a4c0`) and after, for Thoughtseize, Kaldra Compleat, the pair Snapcaster Mage and
Lightning Bolt, and a pair that shares no deck (Abiding Grace and ________ Goblin).

- **A table where the graph was.** The Co-occurrence view's first card is "Played
  with": a row a card, with the decks of the subject running it and their share, every
  other deck on record running it and their share, and the first share less the second.
  A deck runs a card in either board (the owner's ruling, 2026-12-15), so the two
  shares read against each other. The graph drew one share per card, of the subject's
  decks only, so a staple every deck runs led the picture.
- **Opens by the difference as written.** Largest first, then more decks with the
  subject, then the name. A heading sorts the kept rows in the page, a second press
  turns them round, and a share sorts on itself unrounded. "Cards to show" keeps the
  first 5, 15 or 25 of the opening order, and "Filter out lands" takes the lands out
  before that cut. Where the cut lands in a tie is measured in ADR 0014.
- **One sentence reads the first row out.** "Stoneforge Mystic is in 94% of the 33
  decks with Kaldra Compleat, and in 5% of the 6,772 decks without it.", the first
  share lit. It names what each share is a share of, and does not follow a sort.
- **Two bars on one track.** The share with the subject in the chart blue over the
  share without in the muted ink, from 0 to 100% under a scale in the heading; each
  count's heading wears a swatch of its bar's colour.
- **On a phone** the counts and the bars go, the shares are headed "With it" and
  "Without it" ("With the pair", "Without the pair"), and the count is a line under the
  name ("31 / 33 decks"). "Without it" sets on two lines in its column.
- **A pair's head says one thing more.** Each "Of X's decks" tile adds how much of the
  rest of the record runs the other card: "336 / 483 run both. 50% of the other decks
  run Lightning Bolt." A pair that shares no deck keeps the card's title and says "No
  deck runs both."
- **What it does to the page.** Every view is shorter. At 390px Thoughtseize is 2,865px
  from 2,977, Kaldra 2,649 from 2,977, the pair 3,059 from 3,481 and the pair sharing
  no deck 2,265 from 2,960. At 1440px the one-card views are 1,781px from 1,966, the
  pair 2,273 from 2,425 and the pair sharing no deck 1,738 from 2,425; at 1920px the
  same, from 2,104 and 2,563. No page error and no sideways scroll at any of the three
  widths for the four.
- **Weight.** The document as transferred is 251,432 bytes, from 252,221 (789 bytes
  less), the same on three loads each. Uncompressed it is 1,321,342 bytes, from
  1,322,460. The page no longer loads the graph library or its label face.
- **Contrast.** The four states at three widths, branch against main: none below AA
  on either (1,737 text nodes measured, from 1,422), and no pair of ink on ground that
  main does not have.
- **What is lost.** The last graph. No view draws one, so the renderer, its hosted
  library and face, the panel beside a graph, the too-large refusal and its forced
  acceptance shot went with it. Every earlier section that describes a graph, its panel
  or its focus describes what was there.

## Metagame as one table (#441)

Decided 2026-12-15. Metagame drew a year's field twice: a list of the latest year's
shares, then under the year control a scatter of share against mean finish for the year
picked. A reader who wanted to know how the most played archetype did found its dot
among 25, and the list above did not move with the year. The maintainer picked the
replacement from a rendered prototype on the real record (tag
`archive/prototype-404-metagame-landscape`, variant A), and this is that table built
fresh. Measured on the running app over the record of December 2026 at 390, 1280, 1440
and 1920px, before (main at `0b19419`) and after, for 2026 and 2023. The reasoning is
ADR 0013's amendment of the same date.

- **One card, under the year.** The tab is its lede, the year, and "The field in 2026".
  The year governs all of it. No chart is drawn on the tab.
- **A row an archetype, one number a column.** Rank, name, share of decks as a bar and
  a number, decks, the change from the year before the picked one, the share trend (a
  bar a year on record, the picked year's lit), the mean finish, its 90% range drawn,
  the events the finish was read from, and a deck example. The rows are the archetypes
  with at least 1% of the picked year's decks: 31, 28, 24 and 28 for 2023 to 2026.
- **A finish is said in three states.** Above the middle of the field where the whole
  range is above 0.5, below where the whole range is below it, and neither otherwise.
  An end exactly on the middle has not cleared it. The two clear states take a mark
  before the figure (▲, ▼) and a hue, `palette.CATEGORICAL[2]` and `[7]`, so the state
  is not said in colour alone. In 2026, 3 rows are above and 1 is below.
- **The range is on one track in every year.** From last at its left to first at its
  right, with a line at the middle: a bar between the two ends of the range and a dot
  at the mean. A wide bar is few events. The track is the same width in every row and
  every year, so two years compare by eye.
- **Two captions.** The reading, with both counts: "16 of the 28 most played archetypes
  finished above the middle of the field, 3 by more than their 90% range." ("none" at
  zero). Then the sample, set back: the cut, how many archetypes the year held, and
  the season, with "so far" on the latest year alone.
- **A heading sorts.** As the standings do: a press sorts, a second turns it round,
  and the sorted heading carries the arrow. The mean sorts unrounded and a change as
  written. The two drawn columns do not sort. It opens most played first.
- **Every heading is one line, and the table is held to its card.** 1,174px in a card
  whose inside is 1,176px, at 1280, 1440 and 1920px, for both years. The owner on the
  ten columns: "a bit close together but i imagine when we make the page wider it will
  fix it" (#415). _Amended 2026-12-16 (#455): the page is open, and the table fills
  its card at every width: 1,174px at 1280, 1,334px at 1440, 1,814px at 1920 and
  2,454px at 2560 on the real record. Its drawn marks keep their capped sizes, so the
  extra width goes to the space between columns._
- **A name never breaks inside a word.** With the default wrapping "Cradlehoof",
  "Reanimator", "Brightglass", "Boros Moonshine" and "Stoneblade" broke mid-word at one
  width or another. Names wrap between words only, at every width, which costs the
  range's track about 4.5px (177px from 182).
- **On a phone** five columns are left (four in the first year on record): rank, name,
  share, change and mean. The decks go under the share ("262 decks") and the range, in
  words, under the mean ("0.50 to 0.62"). The deck example is on the archetype's page,
  one tap away through its name.
- **The first year on record has no change column**, and its trend lights its own bar.
  A year with fewer than three archetypes with a finish says so in one line where the
  table would be ("2025 has no archetype with a finish to list."), as the scatter did.
- **What it does to the page.** For 2026 the tab is 1,763px at 1440 and 1920, from
  2,471, and 2,421px at 390, from 3,160. For 2023 it is 1,855px and 2,583px, from the
  same. No page error and no sideways scroll at any of the three widths for either
  year.
- **Weight.** The document as transferred is 250,671 bytes, from 253,234 (2,563 bytes
  less), the same on three loads each. Uncompressed it is 1,334,431 bytes, from
  1,331,939: the table's markup is larger than the list's, and the scatter's figure and
  the script that placed its names are gone.
- **Contrast.** The two years at three widths, branch against main: none below AA on
  either (1,497 text nodes measured, from 1,732). Two pairs of ink on ground are new,
  the two state hues on the card's surface: the green at 5.13 to 1 and the red at 5.41
  to 1, each text at 13 or 14px against a floor of 4.5.
- **What went with the scatter.** Its figure, its caption, its display cut of 25, its
  height, the page script that chose which names to print, the field-standing caption
  role, and the marker and error-bar helpers only it used. `archetype_landscape` and
  its cell are unchanged, so no build input moved and the graph was not rebuilt for it.
- **What is lost.** Share against finish as a picture: a reader no longer sees at a
  glance that the popular archetypes sit near the middle. The scored decks behind a
  mean, which the hover printed, are printed nowhere. An archetype under 1% of the
  year's decks has no row, where the scatter drew the 25 most played whatever their
  share: in 2025 that is one archetype fewer, and in the other years more are listed
  than were drawn.

## An archetype's running count (#405, #442)

Decided 2026-12-15. The second card on an archetype's page drew one point per event,
the mean of one to three decks, swinging from near last to near first between
neighbouring events, under a headline that most often said the pattern could be a
coin's. The owner picked a running count from three prototypes on the real record
("I like C as it provides a better level of granularity than just year congregate";
tag `archive/prototype-405-archetype-finishes`, variant C), and this is that form built
fresh in the app's own parts. The reasoning is the note on ADR 0013's #335 amendment.

- **The frame is the head-to-head's running count (#433).** The events the headline
  counts, oldest first and evenly spaced, under the Finishes charts' year marks; a
  symmetric scale with "Level" across its middle; "Events ahead" up the side; and the
  plot at the head-to-head's height, 200px, and 160px on a phone.
- **The count moves by the headline's own rules.** Alone: up one where the
  archetype's mean finish beat the middle of the field, down one where it was worse,
  flat at exactly the middle. A pair: up one where the first finished better, down
  one where the second did, flat where level. One function steps both the line and
  the headline, so the line ends at the headline's count.
- **No range of a fair coin's is drawn.** The pick drew one under the line, a light
  fill with a dashed edge: the counts a coin lands in nine times in ten after that
  many events. The owner removed it the same day, from every running count ("it is
  just not adding much here nor anywhere using it", ruled at #406's pick). The
  headline's hedge says in words what the band drew, and the scale reaches the
  furthest the line goes from level.
- **The ground between the line and level** is in the palette's third hue above and
  eighth below for an archetype alone, the two the Metagame table reads above and
  below the middle in (#441), and in the first two for a pair, the hues Share over
  time draws the same archetypes in.
- **Each corner names a side and its count**: "Above the middle at 72" and "Below
  the middle at 46" for Grixis, "Grixis ahead at 38" and "Walks ahead at 48" for the
  pair. The line is one count less the other, and a pair is never stated as its gap
  alone (ruled 2026-11-17, "The finish timelines" above).
- **The card's head** is the title "Running count" with its link to how it is
  measured, and the headline word for word as it was.
- **A bounded meeting (ADR 0024) carries a ▽ on its step**, 12px whatever the plot's
  stretch, and a key line under the headline reads "▽ Drawn at the best it could have
  been" only where one is drawn. On the record, Grixis and Goblins carry one.
- **A pair placed together at fewer than two events** keeps its sentence in the card,
  under the title, with no plot.
- **Page height**, `#archetype-page`, measured on the running app over the real
  record, against main as the pick measured it:

| Case | 1440px, main / built | 390px, main / built |
|---|---|---|
| Grixis | 1,293 / 1,158 | 1,414 / 1,239 |
| Wheels | 1,312 / 1,176 | 1,435 / 1,260 |
| Grixis and Walks | 1,502 / 1,348 | 1,694 / 1,445 |
| Grixis and Aluren | 1,502 / 1,348 | 1,694 / 1,445 |

  Nothing scrolls sideways at 390px, and both corners sit inside the plot at both
  widths.

## An archetype's Share over time (#406, #445)

Decided 2026-12-15. The first card on an archetype's page was a line of one point a
year: Grixis was four points, 6%, 8%, 13% and 7%, and the year hid what the page is
for, since its 2026 runs 8%, 9%, 8% and 5% by quarter. The owner picked a column a
quarter from three prototypes on the real record ("I like C"; tag
`archive/prototype-406-archetype-share`, variant C), and this is that form built fresh
in the app's own parts, next to the running count. The reasoning is ADR 0013's #445
amendment.

- **A column a quarter, four slots a year**, every year on record oldest first, each
  year an equal share of the plot and a dashed rule where each later year starts. An
  event is in the quarter of its first registration and in its `IN_YEAR` year, so a
  year's quarters add up to the year. Over each column its share as the app writes
  one, at desktop width; under each slot "Q1" to "Q4".
- **A quarter of none is a stub** on the baseline with no figure. **A quarter with no
  event** (2023 Q2) draws nothing and says "No event" at desktop width.
- **A quarter of fewer than 50 decks is drawn hollow**, in outline, and a key line
  ("A quarter of fewer than 50 decks", with a hollow swatch) shows only where one is
  drawn (16 of the 96 archetypes offered).
- **The scale is three lines**: its top, half of it, and 0% on the baseline. The top
  is the smallest of a fixed ladder of round shares at or over the tallest quarter of
  50 decks or more, of either archetype for a pair, so a hollow column sets none of
  it. One past the top is cut open at the top of the plot, its two sides and no cap,
  and still prints its share. Each tick is written as its exact value ("7.5%"), since
  it is a line on the plot and not a measured share. Grixis tops at 15%, Walks at 8%
  (its hollow 2023 Q1 is cut), Cradlehoof at 6%.
- **Under each year**, centred on its four slots: the year, "so far" on the newest,
  then its share and decks ("7%", "262 / 3,576 decks"), from the meta-share matrix.
  A year of none reads "0%, 0 / 192 decks".
- **A pair** is two columns a slot in the palette's first two hues, the first for
  the page's archetype: the hues the running count under it uses. The key names the
  two, and under each year each side's share and decks beside its swatch, then "of
  3,576 decks".
- **The card's head** is the title "Share over time" with its link to how it is
  measured, the key where there is one, then the y title "Share of decks, a column a
  quarter". No caption: the title and the axis say it (#425).
- **On a phone** the columns carry no figure and the slots no label or "No event",
  and the year lines do the reading, without the unit. A cut column keeps its figure,
  since its height is not its share, and its plot keeps the desktop's 24px over it. Nothing scrolls sideways at
  390px, a pair's 32 columns included, and the four year lines stay on one line.
- **The figure over a column is measured on the card's ground.** The column's fill
  is a layer of its own (`::before`), so the figure, a child of the column for its
  place, has no coloured ancestor: the contrast audit read it against the column's
  hue (1.62) until it was moved, though it is drawn on the card.
- **The head** loses its tile "Share in 2026": three tiles alone, three across at
  desktop width, the third of them the full row on a phone; two for a pair. A tile
  row states how many tiles it holds (`--n`).
- **Page height**, `#archetype-page`, measured on the running app over the real
  record, main against the build:

| Case | 1440px, main / built | 390px, main / built |
|---|---|---|
| Grixis | 1,130 / 1,026 | 1,211 / 1,034 |
| Cradlehoof | 1,130 / 998 | 1,211 / 1,006 |
| Grixis and Walks | 1,320 / 1,043 | 1,417 / 1,032 |

  The share card alone, Grixis: 516px to 412px at 1440, 508px to 349px on a phone.
  Cradlehoof draws no hollow column, so its card has no key line and is 28px shorter.

## A card's Adoption over time (#407, #447)

Decided 2026-12-15. "Adoption over time", on both views of the Cards tab, was a Plotly
line of one point a year, and the year hid how a card moved inside it: Thoughtseize is
59% of 2026's decks and its quarters run 55%, 54%, 57% and 64%, and Super Shredder,
first seen in 2026, was a single point. The owner picked #445's chart from three
prototypes on the real record (tag `archive/prototype-407-card-adoption`, variant A),
and this is that chart carried over, its parts shared. The reasoning is ADR 0013's
#447 amendment.

- **The chart is the archetype's** ("An archetype's Share over time" above): a column
  a quarter, hollow under 50 decks and out of the scale, cut past the top, a stub for
  none, "No event" for a quarter with no event, each year's share and decks under its
  four quarters, "so far" on the newest. The y title reads "Share of decks, a column a
  quarter" here too. The board picked narrows the count and never the base.
- **A pair is three columns a slot**, the first card, the second and "Together", in
  the palette's first three hues (`palette.CATEGORICAL[:3]`), with a key over the plot
  naming the three. Three columns leave no room for a figure, so a pair's columns carry
  none at either width; each says its value under the pointer. Under each year a pair
  prints its three shares and decks, then "of N decks". On a phone the three sit
  centred one under another.
- **Every column says its value at once** (#448's rule): under the pointer and on a
  tap, in the one box the Community page draws (`.cm-tip`), "64%" over "801 / 1,246
  decks · 2026 Q4", a pair's naming its series. A slot answers anywhere in its lane,
  not on the column alone, so a stub or a short column is as easy to reach as a tall
  one, and a "No event" slot says so. No column carries a `title`. The box and its
  placing are one part (`theme.tip_js`), shared by the Community charts and both share
  charts; the archetype's share card takes it as well.
- **The head**: a card's tiles are the decks running it and the archetypes running it;
  a pair's are "Of A's decks" and "Of B's decks". "Adoption in", "Change from", and
  the pair's "Together in" and its change are gone, since the chart prints every
  year's.
- **The gap between stacked cards** is the system's, held by a browser test at both
  widths on both views (20 to 22px).
- **No Plotly is left.** `_adoption_figure` was the last figure, and with it went the
  chart styling helpers, `gr.Plot`, and the dependency: a pick on the Cards tab no
  longer loads Gradio's Plot and PlotlyPlot chunks, about 1.28 MB of script as
  transferred. The root document is unchanged in practice (251,536 B on main, 251,476
  on the branch, as transferred).
- **Measured over every card on the 2026-12 record** (5,610): a year's quarters sum to
  its adoption cell under each board for every one; 560 draw a hollow column, 362 have
  one cut, and 3 have no deck in a full quarter. Set by every quarter, a hollow column
  would be the tallest on the chart for 399 cards.
- **Card height**, the adoption card on the running app, main against the build:

| Case | 1440px, main / built | 390px, main / built |
|---|---|---|
| Thoughtseize | 516 / 412 | 508 / 349 |
| Super Shredder | 516 / 384 | 508 / 321 |
| Thoughtseize and Orcish Bowmasters | 706 / 429 | 698 / 406 |

  Super Shredder draws no hollow column, so its card has no key line and is 28px
  shorter. Nothing scrolls sideways at 390px in any case.

## Player, not pilot (#464)

_Added 2026-12-29, asked for by the owner on 2026-12-28. Every earlier section that
writes "pilot" in a label, a heading or a quoted line of the page describes what was
there then. The code's names in those sections (`_pilot_tiles`, `#pilot-overview`,
the `Pilot` node) are still the code's._

- **One word for a person.** Everything a visitor reads says "player": the tab
  ("Players", second on the strip), its doorway on Community, "Player overview",
  the "Player" and "Second player (required)" searches and their placeholders
  ("Search 1,432 players"), the line under a name ("Player, on record from 2022 to
  2026."), the messages, the FAQ's tag, questions and answers, the footer's count,
  the standings' "other players are not ranked yet", the description a shared
  link unfurls to, and the home search from #463 ("Find a player's events, decks
  and finishes.", "No player on record by that name."). "Player" is the word the community uses for itself, and the
  leaderboard already said it.
- **A field is counted in entrants.** Community said "players" for a field's count,
  which holds everyone who entered, on record or not. Under one word that count and
  the players on record would be two kinds of number, so an event is "sized by its
  entrants" and its dot says "311 entrants". At a teams event the page still counts
  the people on record in place of the field, under the field's word.
- **The label no name could be recovered for** is "Unnamed player". It is written
  at build time, so the bundle was rebuilt and the baseline captured with it; no
  count moved.
- **What stays "pilot"**: the code, the schema, the curation files, element ids, FAQ
  anchors (`#faq-pilot-page`), and the usage record's view keys (`pilot_overview`,
  `pilot_head_to_head`), so the counts before and after can be compared. A name the
  source gave keeps its own words.
- **Held by tests**: nothing the built app opens with says "pilot", and a browser walk
  reads every screen (each tab, Players with nobody, one player, two and the same
  one twice) for the word in text, accessible names, hover text and placeholders,
  on the suite's snapshot and on the real record.

## One search field

_Added 2026-12-29, the owner's pick of case A from three sketched on the Player
leaderboard (archived at the tag `archive/prototype-find-players`), with his ruling
that the Community search takes the same icon and every search the same field.
Earlier sections that describe a search as a well with a hairline, or the
leaderboard's finder as a labelled field in a panel, describe what was there then._

- **Every search is the one field.** The Community search, the Player, Second
  player, Archetype, Second archetype, Card and Second card searches, and the
  leaderboard's finder: the surface for a fill, the accent's edge at 1.5px, a 10px
  corner, an 18px magnifier in the accent leading the line, and no arrow, since a
  search is typed into. Typed into, its edge is 2px in the bright accent, and
  nothing is drawn outside the field: the ring the Community search had (#463) was
  cut off by the panel round a search, and the owner ruled the frame emphasis
  enough.
- **Only the size is a page's own.** The Community search is 60px tall (54px on a
  phone) with 18px type, since it is that page's first control. A search in a
  control panel is the panel's row height, 38px, with 14px type, so it lines up
  with the chips and the clear button beside it. The leaderboard's finder is 50px
  with 16px type (14px on a phone) and at most 640px wide.
- **The leaderboard's finder stands alone.** It is the tab's one control, so the
  panel round it is gone and its label ("Find players (up to six)") is kept for a
  screen reader and not drawn. The field carries the limit: "Search 1,432 players,
  up to six to compare".
- **What did not change.** No control, choice list, event or clear button moved:
  the change is the stylesheet and that one placeholder. A search's label is still
  its accessible name.
- **A placeholder too long for its field ends in an ellipsis.** The magnifier
  takes 28px of the line. Measured at 390px, every placeholder fits but the two
  archetype searches' ("Search 96 archetypes with 2+ events", 19px over; it was
  9px inside before, and 21px over at 360px before this change). The finder's
  line fits at 390px (17px to spare) and runs 13px over at 360px.
