# Two palettes, the reader's system first

Ruled with the owner on 2026-12-16 (the pick on issue #410, built by #451). Written after
the owner's look at the running app, as the issue asked.

## Context

From v1 the app was dark only. Committing to one known ground retired the compromises an
unknown ground forced (text colours re-derived for either background, a mid-luminance hue
band), and a light theme was left for "a proper light+dark pair", not a split-the-difference
default. From #327 the served page was told to draw dark before any script ran.

The owner asked for a light theme on 2026-12-13 (#410). Three were prototyped and the owner
picked **Paper**: a warm paper ground, near-white cards, the house clay as the accent, the
light the owner's portfolio and anzrcdata.com already wear.

## The decision

1. **Two palettes, each solved for its own grounds.** Dark, as it was, and Paper. Each is a
   value for the same nine roles and the same eight hue families; type, cards, spacing and
   copy are shared. Every ink pair clears AA in both (the design doc, §2 and §5).
2. **A first visit follows the reader's operating system** (`prefers-color-scheme`).
3. **A switch at the end of the header row picks the other**, at once, and the reader's
   browser keeps the press (`localStorage`). A kept choice wins over the system from then
   on. Nothing about it goes in the address or the usage record (ADR 0030).
4. **The first paint is still decided before any script.** The served head paints both
   grounds from the media query, so a reader never sees the other palette flash, and the
   page is one download (#327, ADR 0029). A few lines of script in the same head put back a
   kept choice before the page draws, and hold Gradio's own `dark` class to it.
5. **The server writes no colour of one palette.** It draws a card before it can know which
   palette the reader's page is in, so every colour it writes is a stylesheet variable
   (`var(--hue-3)`, `var(--ink-on-hue-3)`, an accent tint mixed by `color-mix()`). The
   hexes live in two places only: the tokens (`theme.py`) and the hue sets (`palette.py`).
   A test scans the stylesheet for any other.

The favicon is the one exception: an icon file reads no stylesheet, so it keeps the dark
mark.

## Measured when it was built

- 0 text nodes below AA in each palette: 8,778 per palette over 19 states at 390, 1440 and
  1920px, by the acceptance script, which now visits every state in both.
- The dark page is pixel-identical to main's on Community, a pilot's page, a card's page and
  the leaderboard at 1440 and 390px, outside the header box the switch takes (on a phone
  the header row is 12px taller).
- The served document grew 2.2 KB as transferred (251.3 to 253.5 KB): the stylesheet writes
  Paper's values beside the dark ones.

## Consequences

- A new colour is added to both palettes or to neither, and a new chart reads its hues
  through `palette`, never as hexes.
- A browser test states its `color_scheme`: Playwright opens light by default, which is now
  Paper. The explorer's `chromium` fixture opens dark unless a test asks otherwise.
- The first-played ramp is defined for up to 8 years (`palette.FIRST_PLAYED_MOST_YEARS`),
  since the stylesheet is written before the record is read. A ninth year stops the app
  with an error naming the constant.
- A chart library that cannot read a stylesheet variable cannot follow the switch. The last
  Plotly charts were removed by #445 and #447 before this landed.
