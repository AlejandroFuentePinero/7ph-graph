# v1 acceptance evidence (#118)

The evidence for #85's two measurable gates: a screenshot of every tab and state at
phone and desktop width in each of the app's palettes, and a WCAG AA contrast pass on
what those screenshots actually rendered. The third gate, human sign-off, is
recorded on #85 itself.

Both are produced by one command, so this folder is rebuilt rather than maintained
by hand:

```sh
uv run --with playwright python scripts/acceptance_shots.py
open docs/design/acceptance/v1/gallery.html   # every state, every width, one page
```

**The shots themselves are not in the repo**, only this index and the generated
contrast report: 63 screenshots and the raw per-node measurements are megabytes of
regenerable output, and the command above rebuilds them in about fifteen
minutes (two commands until #436, the second for the forced state below). `gallery.html` is the review page, each state's shot at every width side by
side, in matrix order, which is how the sign-off pass is meant to be read.

The script drives the real app on a real browser (Chromium), photographs each state
full-page, and while it is there walks every rendered text node (the page and the
Plotly SVG chrome; the pyvis graph document inside its iframe too, until #436 took
the last graph off the page), measuring each one against the background it is actually painted on. Phone width is device
emulation at 390 CSS pixels, so the page reflows as it does in a hand; the
maintainer's own screenshot tool cannot do that (#118), which is why this is
automated rather than captured by hand.

## The matrix

Every state below is captured at three widths: `phone/<name>.png` (390px),
`desktop/<name>.png` (1440px) and, since #324, `wide/<name>.png` (1920px). Since #451
each is captured in both palettes as well, the page as a first visit gets it under a
dark and a light system setting, so the paths are `dark/phone/<name>.png`,
`light/phone/<name>.png` and so on, and the contrast report counts each palette's
nodes on its own line. The contrast pass and the findings further down are from the
two-width run of #118.

| State | What it shows |
|---|---|
| `meta-default` | Metagame on open: the year control over one card, "The field in" the latest year, a table of share and finish with a row for each archetype on at least 1% of the year's decks (until #441 a list of the most played over the metagame landscape, a scatter; the landscape was `archetypes-landscape` until #332; the list was a share chart until #334, and `meta-focus`, two archetypes focused in a second card, went with it) |
| `meta-first-year` | Metagame with the first year on record picked: the same table with no change column, the first bar of each trend lit (added by #441) |
| `archetypes-nothing-picked` | Archetypes before a pick: the picker (added by #332) |
| `archetypes-timeline` | One archetype's page: four tiles, its share over time and its finishes over time |
| `archetypes-head-to-head` | Two archetypes compared on both charts |
| `archetypes-refused` | A pair placed together at fewer than two events, chosen from the build (#408): the refusal, in the finishes card alone |
| `cards-nothing-picked` | Cards before a pick: the controls over three cards to try (empty ground, until #328) |
| `cards-overview` | A card's Usage card, a table of the archetypes running it beside a box of its broad classes, and its adoption trend (a usage graph, its list and a table of archetypes under the plots, until #432) |
| `cards-cooccurrence` | A pair's head, its Played with table, both adoption lines and its co-occurrence by year (a co-occurrence graph with a list beside it, until #436) |
| `pilots-nothing-picked` | Pilots before a pick |
| `pilots-running` | Mid-query: the progress feedback while a pick draws (a Draw, until #328) |
| `pilots-overview` | A pilot's player card, finishes and specialisation (a neighbourhood, affinity and performance until #411; no player card until #412; the affinity graph until #419) |
| `pilots-thin-history` | A pilot with too little history to chart: the leaderboard box alone and the facts of each event (the refusal, until #411) |
| `pilots-head-to-head` | Two pilots' boxes, the shared events box and the finishes at the events both entered (a graph and a timeline until #422) |
| `pilots-same-pilot` | The same pilot picked twice |
| `pilots-never-met` | A pair who never met: the refusal |
| `leaderboard` | The player leaderboard: the standings (added by #324, reordered by #336; the chart under them was removed by #396) |
| `faq` | The FAQ tab |

The provenance and credit surface is a page footer, so it sits at the foot of every
shot rather than having one of its own.

### The forced state

Nothing in the shipped corpus reaches the too-large refusal: the biggest subgraph
any query draws is 172 nodes against a 250-node limit (_since #432 it is 28 nodes,
a pair's co-occurrence with 25 cards beside it: a card's usage graph and the
pilots' graphs are no longer drawn_). It is a real code path with
a real message, so `--forced` lowers that floor and captures it; the shot is named
`forced-` to say that the threshold, not the corpus, produced it. _Since #436 no
view draws a graph, so there is no draw limit to lower: the refusal, `--forced` and
the `forced-too-large` shot went with the co-occurrence graph._

## The contrast pass

[`contrast.md`](contrast.md) is the generated summary: every ink-on-ground pair the
app actually painted, its worst measured ratio, and the AA floor that applies to it.
`contrast.json` holds the raw per-node measurements behind it.

One text was below AA and is fixed on this branch: Gradio's floating "Plot" chip,
`--text-mute` on the `--surface-2` well at 4.23:1. It is retired the way the Gradio
footer is (§2 and the chrome cleanup in `../v1-visual-direction.md`), since the card
it floats over is already titled in the app's own type.

A second pair reads at that same 4.23:1, and it is **not** fixed: the hidden-gems
leaderboard paints its `td.score.spread` cells in `--text-mute` on the banded row's
`--surface-2` (4 nodes, `gems-drawn`, both widths). This is the exact pairing §2 rules
out by name. It arrived with the banded rows in #184 (`d86f741`), after the audit run
these shots replace, and it reproduces at `main`, so it is not a #172 regression and
was not fixed here. It has no ticket yet; see `docs/research-log.md`. _Since #437 the
pairing is not drawn: the hidden gems tab was removed whole (ADR 0032), and its two
states, `gems-drawn` and `gems-node-details`, left this index with it._

What remains below the 4.5:1 line is the meta chart's **faded legend entries**, at
2.10:1. Those are the `legendonly` lines the emphasis model opens with, and Plotly
draws a switched-off legend entry at half opacity; a raised one measures 4.57:1.
WCAG 1.4.3 exempts text that is part of an inactive control, which these are, so the
pass records them rather than counting them as failures. Worth knowing rather than
filing away: under emphasis most of the legend starts switched off, so the exemption
covers the entries a reader is most likely to be reading.

## Findings for sign-off

What the matrix shows that the code did not say. None of these were changed on the
branch that captured them: they are chart and graph decisions for the maintainer, not
evidence work. Where a later ticket has since fixed one, it says so.

1. **No progress feedback on a Draw, at either width.** `pilots-running` is the
   mid-query shot, taken with a second of emulated latency: the control panel, then
   empty ground, for the whole round trip. #114 ticked this AC on the basis that
   progress "rides Gradio's default `show_progress`", but Gradio draws that
   indicator over the *output* components, and since #132/#138 every results stack
   is hidden until its callback returns (and a changed subject hides it again), so
   the indicator has nothing to sit on. On a fast local query it is invisible either
   way; on a phone it is a click that appears to do nothing.
2. **The chart legend eats the plot at phone width.** On `meta-default` — the
   landing view — the legend is drawn inside the plot area and takes about half the
   width, crushing 14 archetype lines into a strip, with Plotly's modebar drawn over
   the legend title. Same shape on `cards-overview` and `cards-cooccurrence`.
3. **The graph frame is a fixed 760px at every width** (`GRAPH_HEIGHT`, `app.py`).
   At 390px that is a tall box with a small cluster in the middle whose labels are
   unreadable, and on `cards-cooccurrence` the labels are not drawn at all. #85's own
   criterion is "no fixed 700/760px letterbox". _Since #436 no graph is drawn._
4. **Four of the seven tabs sat behind Gradio's "..." overflow at phone width**
   (Hidden gems, Pilots, Player leaderboard, FAQ). Gradio's own behaviour, visible in
   every phone shot taken before #172. Fixed there: the bar scrolls horizontally, so
   all seven tabs render on the strip at 390px and the overflow menu hides itself.
5. **Two controls wore Gradio's default palette**, against §2's one-accent
   commitment. The selected tab's label and underline were Gradio's primary blue
   `#3b82f6` (measured on all 46 visits), and the radio chips sat on its grey
   `#52525b`; neither hex is a token. Both cleared AA, so this was a visual-system
   finding, not a contrast one. Fixed in #172: both vars are bound to tokens in
   `dark_theme()`, and neither hex is painted anywhere at either width.
6. **`SliceTooSmall` names the archetype's tag, not its display name** — "academy
   has 62 ranked decks", where the dropdown says "Academy" (`query.py`). Only
   reachable behind `--forced` today, since the dropdown offers no slice that small,
   so it is latent rather than live. _#184 retired `SliceTooSmall`, and #436 the
   `--forced` run._
