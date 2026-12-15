"""PROTOTYPE for issue #404. Throwaway: no tests, never merged into main.

The question: a deck builder asks "what is played, and what wins?". What should
answer it, in place of a scatter whose height is mostly not a finding (in 2026 three
of its archetypes clear the middle of the field, in each year before it one), whose
names are printed only where they fit, and whose other axis repeats the list above?
Three variants of the Metagame tab, on the real app and the real record, switched by
``?variant=`` and by the pill at the foot of the page.

    GRADIO_SERVER_PORT=7404 uv run python -m graph7ph.prototype_404 --db data/graph

The pill's two buttons draw 2026 and 2023.

What all three do with the finish: they say what the error bar says, in three
states. An archetype finished **above the middle** of the field when its whole 90%
range is above 0.50, **below the middle** when its whole range is below, and
otherwise it **cannot be told from the middle**. In 2026 that is 3, 1 and 24. The
scale stays the app's own (0.56, "1 = first"), on a track from last to first that is
the same in every year, so 2023's eight events draw as the wide ranges they are.

- ``today``: the page as it is on main. The Meta share list, the year control, and
  the scatter.
- ``a`` Table: leads with the ranking, and is the whole tab in one card. The Meta
  share list gains three columns: the mean finish, its 90% range drawn on the track,
  and the events behind it. The year control moves over it and the table is that
  year's. A heading sorts, so "what wins" is one click on "Mean finish". No chart.
- ``b`` Ranges: leads with the verdict. The list stays as it is, and under it one
  card sets the archetypes in three groups (above, cannot be told, below), each a
  line with its range drawn against the middle, its mean and its events. Every name
  is printed at every width. No share axis, so nothing of the list is repeated.
- ``c`` Blocks: leads with the picture. The list stays as it is, and under it the
  year is one block: an archetype's area is its share of the decks, and its colour
  is which of the three states it is in. No scale of finishes to read at all. The
  mean and its range are a hover on a block, and one tap away on the archetype's
  own page.

One cut in all three, the list's own: the archetypes with at least 1% of the picked
year's decks (28 in 2026, 31 in 2023), in place of the scatter's top 25. A pick
would have to rule on that: it leaves the tab one rule instead of two, and the
counts in the caption move with it (2026: 16 above and 3 clear, of 28, where the
scatter says 15 and 3, of 25).

Held in all three: both counts in the caption (above the middle, and clear of their
range); the interval beside every mean that is printed; the finish read only from
events that published full standings; the cut and how many archetypes the year held;
"so far" on the year still filling; the events behind a mean, as a number in ``a``
and ``b`` where the scatter drew a dot's size (the range's width already draws it:
it is the events and nothing else). ``c`` prints no mean, so it prints no range.

How it is bolted on: ``app.py`` imports this module, gives the Metagame tab one more
block for the variants' markup, and marks today's two cards so the page can fold
them. Each of those lines is marked ``PROTOTYPE #404``.
"""

import argparse
import html
import json
from pathlib import Path

from graph7ph import numfmt, palette, parts, theme
from graph7ph.trends import (MIN_LISTED_SHARE, ArchetypeLandscape, NotEnoughHistory,
                             run_series)

VARIANTS = [("today", "Today"), ("a", "Table"), ("b", "Ranges"), ("c", "Blocks")]

# The three states' colours: above the middle, below it, and neither.
UP = palette.CATEGORICAL[2]
DOWN = palette.CATEGORICAL[7]
LEVEL = theme.TOKENS["text-mute"]

STATES = [("up", "Above the middle of the field"),
          ("level", "Cannot be told from the middle"),
          ("down", "Below the middle of the field")]

# The block's shape, width over height, at desktop width and on a phone.
WIDE, NARROW = 2.5, 0.45


def _app():
    # Imported late: `app` imports this module at load.
    from graph7ph import app
    return app


# --- the figures ----------------------------------------------------------------------


def _score(cell) -> float:
    return 1 - cell.mean_norm


def _range(cell) -> tuple[float, float] | None:
    """A mean's 90% range, flipped as the mean is: the worse end, the better end."""
    if cell.mean_low is None:
        return None
    return 1 - cell.mean_high, 1 - cell.mean_low


def _state(cell) -> str:
    """Which side of the middle the whole range is on: ``up``, ``down``, or
    ``level`` where it crosses or there is no range. ``none`` with no finish."""
    if cell.mean_norm is None:
        return "none"
    bounds = _range(cell)
    if bounds and bounds[0] > 0.5:
        return "up"
    if bounds and bounds[1] < 0.5:
        return "down"
    return "level"


def _listed(cells: list) -> list:
    """The year's archetypes with a row on the list: 1% of its decks, most played
    first."""
    return sorted((c for c in cells if c.share >= MIN_LISTED_SHARE),
                  key=lambda c: (-c.n, c.tag))


# --- shared markup --------------------------------------------------------------------


def _shown(variants: str, body: str) -> str:
    """``body`` on show under the named variants (space separated) and no other."""
    classes = " ".join(f"p404-{key}" for key in variants.split())
    return f"<div class='p404 {classes}'>{body}</div>"


def _card(body: str) -> str:
    return f"<div class='insight-card'>{body}</div>"


def _title(title: str, *captions: str) -> str:
    return (f"<div class='titled'><div class='t-result-title'>{html.escape(title)}</div>"
            "<a class='measured' href='#faq-landscape'>How this is measured</a></div>"
            + "".join(captions))


def _captions(cells: list, listed: list, latest: bool) -> tuple[str, str]:
    """The reading, with both of its counts (issue #175), then the sample: the cut
    and the season."""
    scored = [c for c in listed if c.mean_norm is not None]
    above = sum(c.mean_norm < 0.5 for c in scored)
    clear = sum(_state(c) == "up" for c in scored)
    year = cells[0]
    reading = parts.caption(
        f"{above} of the {len(scored)} most played archetypes finished above the "
        "middle of the field, {} by more than their 90% range.",
        str(clear) if clear else "none")
    season = (f"{year.year} so far" if latest else str(year.year))
    sample = parts.caption(
        f"The archetypes with at least {numfmt.share(MIN_LISTED_SHARE)} of the "
        f"year's decks, of {len(cells)} played. {season}: {year.year_events:,} "
        f"events, {year.year_total:,} decks.")
    return reading, sample


def _strip(cell) -> str:
    """A mean and its 90% range on the track from last (0) to first (1), the middle
    marked. The dot alone where there is no range."""
    bounds = _range(cell)
    bar = (f"<i style='--lo:{bounds[0]:.4f};--hi:{bounds[1]:.4f}'></i>" if bounds else "")
    said = (f"Mean finish {numfmt.score(_score(cell), sense=False)}"
            + (f", 90% range {bounds[0]:.2f} to {bounds[1]:.2f}" if bounds else ""))
    return (f"<span class='p404-strip {_state(cell)}' role='img' aria-label='{said}' "
            f"title='{said}'>{bar}<b style='--at:{_score(cell):.4f}'></b></span>")


def _ends(middle: str = "middle") -> str:
    """The track's two ends and its middle, named over it."""
    words = middle.split(" ", 1)
    more = f"<span class='long'> {words[1]}</span>" if len(words) > 1 else ""
    return ("<span class='p404-ends' aria-hidden='true'><span>last</span>"
            f"<span>{words[0]}{more}</span><span>first</span></span>")


def _finish(cell) -> str:
    """A mean finish as the app writes one, marked where it is clear of the middle."""
    mark = {"up": "▲ ", "down": "▼ "}.get(_state(cell), "")
    return f"<span class='p404-fin {_state(cell)}'>{mark}{numfmt.score(_score(cell), sense=False)}</span>"


def _range_words(cell) -> str:
    bounds = _range(cell)
    return f"{bounds[0]:.2f} to {bounds[1]:.2f}" if bounds else ""


# --- a: the table ---------------------------------------------------------------------


def _heading(label: str, kind: str | None = None, classes: str = "",
             first: str = "high", sorted_now: bool = False) -> str:
    cls = f" class={classes!r}" if classes else ""
    if kind is None:
        return f"<th{cls}>{label}</th>"
    return (f"<th{cls} data-sort='{kind}' data-first='{first}'"
            f"{' aria-sort=' + repr('descending') if sorted_now else ''}>"
            f"<button type='button'>{label}</button></th>")


def _cell(key, shown: str, classes: str = "") -> str:
    return (f"<td{f' class={classes!r}' if classes else ''} "
            f"data-v='{html.escape(str(key), quote=True)}'>{shown}</td>")


def _table(cells: list, listed: list, shares, pages, examples, latest: bool) -> str:
    """The list and the landscape as one table: a row an archetype, its share as
    the list draws it, then its mean finish, the range drawn, and the events."""
    app = _app()
    year = cells[0].year
    years = sorted({c.year for c in shares.cells})
    earlier = [y for y in years if y < year]
    before = earlier[-1] if earlier else None
    history = {(c.tag, c.year): c for c in shares.cells}
    leader = listed[0].share
    tags = {c.tag for c in listed}
    tallest = max(c.share for c in shares.cells if c.tag in tags)
    decks = [c.n for c in listed]

    def columns(tag: str) -> str:
        said = ", ".join(f"{y} {numfmt.share(history[tag, y].share)}" for y in years)
        bars = "".join(
            f"<span class='share-year{' now' if y == year else ''}' "
            f"style='--share:{history[tag, y].share:.5f}' title='{y}: "
            f"{numfmt.share(history[tag, y].share)}, "
            f"{numfmt.count_of(history[tag, y].n, history[tag, y].year_total, 'decks')}'>"
            "</span>" for y in years)
        return f"<span class='share-history' role='img' aria-label='{said}'>{bars}</span>"

    def row(at: int, c) -> str:
        change = ""
        if before is not None:
            was = history[c.tag, before].share
            change = _cell(
                f"{float(numfmt.percent(c.share) - numfmt.percent(was)):.2f}",
                numfmt.share_change(c.share, was), "num")
        if c.mean_norm is None:
            finish = _cell(-1, "n/a", "num quiet") + _cell(0, "", "bar wide-only")
        else:
            finish = (
                _cell(f"{_score(c):.4f}",
                      f"{_finish(c)}<span class='sub'>{_range_words(c)}</span>", "num")
                + _cell(0, _strip(c), "bar wide-only"))
        return (
            f"<tr data-at='{at}'>"
            + _cell(1 + sum(n > c.n for n in decks),
                    str(1 + sum(n > c.n for n in decks)), "num quiet")
            + _cell(c.archetype.casefold(), pages.link("archetype", c.tag, c.archetype))
            + _cell(c.n,
                    "<span class='share-track' aria-hidden='true' "
                    f"style='--share:{c.share:.5f}'><span class='share-bar'></span></span>"
                    f"<span class='share-now'>{numfmt.share(c.share)}</span>"
                    f"<span class='sub'>{app._counted(c.n, 'deck')}</span>", "num")
            + _cell(c.n, f"{c.n:,}", "num quiet wide-only")
            + change
            + _cell(0, columns(c.tag), "years")
            + finish
            + _cell(c.events, f"{c.events:,}", "num wide-only")
            + _cell(0, app._deck_example(examples.get(c.tag)), "wide-only")
            + "</tr>")

    # Every heading on one line. The years' bars are named for what they are, and
    # the range's heading sits over the middle of its track, between its two ends
    # (the owner, 2026-12-15: "share trend or something to make explicit what are
    # we looking at", and "columns overall should be a bit cleaner").
    head = (
        "<tr>"
        + _heading("#", "num", "num quiet", first="low")
        + _heading("Archetype", "text", first="low")
        + _heading("Share of decks", "num", "num", sorted_now=True)
        + _heading("Decks", "num", "num quiet wide-only")
        + (_heading(f"Change from {before}", "num", "num") if before is not None else "")
        + _heading(f"Share trend <span class='sense'>{years[0]} to {years[-1]}</span>",
                   None, "years")
        + _heading("Mean finish <span class='sense'>1 = first</span>", "num", "num")
        + _heading("<span class='p404-ends'><span>last</span><span>90% range</span>"
                   "<span>first</span></span>", None, "bar wide-only")
        + _heading("Events", "num", "num wide-only")
        + _heading("Deck example", None, "wide-only")
        + "</tr>")
    reading, sample = _captions(cells, listed, latest)
    return _card(
        _title(f"The field in {year}", reading, sample)
        + f"<div class='share-list p404-table' style='--leader:{leader:.5f};"
        f"--tallest:{tallest:.5f}'><table class='data-table'><thead>{head}</thead>"
        f"<tbody>{''.join(row(at, c) for at, c in enumerate(listed))}</tbody></table></div>")


# --- b: the ranges --------------------------------------------------------------------


def _ranges(cells: list, listed: list, pages, latest: bool) -> str:
    """What wins, as three groups: every listed archetype a line, its range drawn
    against the middle, best mean first in its group."""
    year = cells[0].year
    scored = [c for c in listed if c.mean_norm is not None]
    body = ""
    for key, name in STATES:
        group = sorted((c for c in scored if _state(c) == key),
                       key=lambda c: (c.mean_norm, c.tag))
        body += (f"<tr class='group {key}'><th colspan='4' scope='rowgroup'>"
                 f"<span class='p404-sw {key}'></span>{name}"
                 f"<span class='n'>{len(group)}</span></th></tr>")
        if not group:
            body += ("<tr class='none'><td colspan='4'>None in "
                     f"{year}.</td></tr>")
        for c in group:
            body += (
                "<tr>"
                f"<td>{pages.link('archetype', c.tag, c.archetype)}</td>"
                f"<td class='bar'>{_strip(c)}</td>"
                f"<td class='num'>{_finish(c)}"
                f"<span class='sub'>{_range_words(c)}</span></td>"
                f"<td class='num quiet'>{c.events:,}</td></tr>")
    head = ("<tr><th>Archetype</th>"
            f"<th class='bar'>{_ends('middle of the field')}"
            "<span class='p404-over'>90% range</span></th>"
            "<th class='num'>Mean finish <span class='sense'>1 = first</span></th>"
            "<th class='num'>Events</th></tr>")
    reading, sample = _captions(cells, listed, latest)
    return _card(
        _title(f"Mean finish in {year}", reading, sample)
        + f"<table class='data-table p404-ranges'><thead>{head}</thead>"
        f"<tbody>{body}</tbody></table>")


# --- c: the blocks --------------------------------------------------------------------


def _squarify(values: list[float], x: float, y: float, w: float, h: float
              ) -> list[tuple[float, float, float, float]]:
    """A rectangle for each value, largest first, each as near a square as the
    rest allow, filling ``w`` by ``h`` from ``x``, ``y``."""
    scale = w * h / sum(values)
    areas = [v * scale for v in values]
    placed: list[tuple[float, float, float, float]] = []

    def worst(row: list[float], side: float) -> float:
        total = sum(row)
        return max(max(side * side * a / (total * total), total * total / (side * side * a))
                   for a in row)

    def lay(row: list[float]) -> None:
        nonlocal x, y, w, h
        total = sum(row)
        if w >= h:
            across = total / h
            at = y
            for a in row:
                placed.append((x, at, across, a / across))
                at += a / across
            x, w = x + across, w - across
        else:
            down = total / w
            at = x
            for a in row:
                placed.append((at, y, a / down, down))
                at += a / down
            y, h = y + down, h - down

    row: list[float] = []
    for a in areas:
        side = min(w, h)
        if row and worst([*row, a], side) > worst(row, side):
            lay(row)
            row = []
        row.append(a)
    lay(row)
    return placed


def _blocks(cells: list, listed: list, pages, latest: bool) -> str:
    """The year as one block: an archetype's area is its share of the decks, its
    colour is the side of the middle it finished on. The archetypes under the cut
    are one block at the foot."""
    year = cells[0]
    held = sum(c.share for c in listed)
    rest = len(cells) - len(listed)

    def tiles(shape: float, name: str) -> str:
        # A block `shape` wide and 1 tall, the listed archetypes over the rest.
        found = _squarify([c.share for c in listed], 0, 0, shape, held)
        out = ""
        for c, (x, y, w, h) in zip(listed, found):
            state = _state(c)
            said = (f"{c.archetype}: {numfmt.share(c.share)} of the decks "
                    f"({numfmt.count_of(c.n, c.year_total)}).")
            if c.mean_norm is not None:
                said += (f" Mean finish {numfmt.score(_score(c), sense=False)}"
                         + (f", 90% range {_range_words(c)}" if _range(c) else "")
                         + f", over {c.events:,} events.")
            out += (
                f"<div class='p404-tile {state}' title='{html.escape(said, quote=True)}' "
                f"style='left:{x / shape:.5%};top:{y:.5%};width:{w / shape:.5%};"
                f"height:{h:.5%}'><span class='name'>"
                f"{pages.link('archetype', c.tag, c.archetype)}</span>"
                f"<span class='share'>{numfmt.share(c.share)}</span></div>")
        if rest:
            out += (f"<div class='p404-tile rest' style='left:0;top:{held:.5%};"
                    f"width:100%;height:{1 - held:.5%}'><span class='name'>"
                    f"{rest:,} other archetypes</span>"
                    f"<span class='share'>{numfmt.share(1 - held)}</span></div>")
        return f"<div class='p404-block {name}'>{out}</div>"

    scored = [c for c in listed if c.mean_norm is not None]
    key = "".join(
        f"<span class='key-chip'><span class='p404-sw {state}'></span>{name}"
        f"<span class='n'>{sum(_state(c) == state for c in scored)}</span></span>"
        for state, name in STATES)
    reading, sample = _captions(cells, listed, latest)
    return _card(
        _title(f"The field in {year.year}", reading, sample)
        + f"<div class='key-chips p404-key'>{key}</div>"
        + tiles(WIDE, "wide") + tiles(NARROW, "narrow"))


# --- what the page is handed ------------------------------------------------------------


def cards(conn, year: int, shares, pages, examples, latest_year: int) -> str:
    """The Metagame tab's variants for one year, each under its own key."""
    try:
        cells = run_series(conn, ArchetypeLandscape(int(year))).cells
    except NotEnoughHistory:
        return _shown("a b c", _card(_app()._state_message(
            f"{year} has too few archetypes with a finish to read.")))
    listed = _listed(cells)
    latest = int(year) == latest_year
    return (
        _shown("a", _table(cells, listed, shares, pages, examples, latest))
        + _shown("b", _ranges(cells, listed, pages, latest))
        + _shown("c", _blocks(cells, listed, pages, latest)))


# --- what is bolted onto the page -----------------------------------------------------


def _page_css() -> str:
    keys = [key for key, _ in VARIANTS]
    hide = ",\n".join(f'html[data-p404="{key}"] .p404:not(.p404-{key})' for key in keys)
    # One of the page's own cards that is not on show keeps its width and gives up
    # its height, so the chart in it is drawn at the size it is shown at.
    fold = ",\n".join(f'html[data-p404="{key}"] .p404g:not(.p404-{key})' for key in keys)
    return f"""
{hide} {{ display: none !important; }}
{fold} {{
  height: 0 !important; min-height: 0 !important; overflow: hidden !important;
  visibility: hidden !important; padding: 0 !important; margin: 0 !important;
  border: 0 !important;
}}
.p404 a[data-opens] {{ color: var(--accent-bright); text-decoration: none; }}
.p404 a[data-opens]:hover {{ text-decoration: underline; }}
.p404 .caption + .caption {{ margin-top: 0.15rem; color: var(--text-mute); font-size: 13px; }}
.p404 > .insight-card {{ margin-bottom: 0; }}
.p404:has(> .insight-card) {{ padding-bottom: 1.25rem; }}
.p404 .sense {{
  font-weight: 400; letter-spacing: 0; text-transform: none; margin-left: 0.3rem;
  color: inherit;
}}
.p404 .n {{ color: var(--text-mute); font-weight: 400; margin-left: 0.45rem;
  font-variant-numeric: tabular-nums; }}

/* A mean and its range on the track from last to first. The middle is a line down
   the track, the range a bar, the mean a dot. */
.p404-strip {{
  position: relative; display: block; height: 20px;
  background: linear-gradient(var(--text-mute), var(--text-mute)) 50% 0 / 1px 100% no-repeat;
  --ink: {LEVEL};
}}
.p404-strip.up {{ --ink: {UP}; }}
.p404-strip.down {{ --ink: {DOWN}; }}
.p404-strip i {{
  position: absolute; top: 50%; height: 6px; margin-top: -3px; border-radius: 3px;
  left: calc(var(--lo) * 100%); width: calc((var(--hi) - var(--lo)) * 100%);
  background: var(--ink); opacity: 0.45;
}}
.p404-strip b {{
  position: absolute; top: 50%; left: calc(var(--at) * 100%);
  width: 10px; height: 10px; margin: -5px 0 0 -5px; border-radius: 50%;
  background: var(--ink); box-shadow: 0 0 0 1.5px var(--surface);
}}
.p404-strip.level b {{ background: var(--text-dim); }}
.p404-ends {{
  display: flex; justify-content: space-between; font-weight: 400; letter-spacing: 0;
  text-transform: none; color: inherit;
}}
.p404-ends > span {{ flex: 1 1 0; text-align: center; white-space: nowrap; }}
.p404-ends span {{ color: inherit; }}
.p404-ends > span:first-child {{ text-align: left; }}
.p404-ends > span:last-child {{ text-align: right; }}
.p404-over {{ display: block; text-align: center; color: inherit; }}
.p404-fin {{ font-variant-numeric: tabular-nums; }}
.p404-fin.up {{ color: {UP}; font-weight: 650; }}
.p404-fin.down {{ color: {DOWN}; font-weight: 650; }}
.p404-sw {{
  display: inline-block; width: 10px; height: 10px; border-radius: 2px;
  margin-right: 0.45rem; background: {LEVEL};
}}
.p404-sw.up {{ background: {UP}; }}
.p404-sw.down {{ background: {DOWN}; }}

/* a: the table. The list's own bar, change and years, then the finish. */
.p404-table {{ --track: clamp(3rem, 8vw, 6.5rem); }}
.p404-table th button {{
  margin: 0; padding: 0; border: 0; background: none; font: inherit; color: inherit;
  letter-spacing: inherit; text-transform: inherit; text-align: inherit;
  white-space: nowrap; cursor: pointer;
}}
.p404-table th button:hover {{ color: var(--text); }}
.p404-table th[aria-sort="ascending"] button::after {{ content: " \\2191"; }}
.p404-table th[aria-sort="descending"] button::after {{ content: " \\2193"; }}
.p404-table th {{ white-space: nowrap; }}
.p404-table :is(th, td).years {{ text-align: left; padding-left: 1.4rem; }}
.p404-table th.bar .p404-ends {{ align-items: baseline; }}
.p404-table th.bar .p404-ends > span:nth-child(2) {{
  letter-spacing: 0.06em; text-transform: uppercase; font-weight: 600;
}}
.p404-table :is(th, td).bar {{ padding-left: 0.75rem; padding-right: 0.75rem; }}
.p404-table .p404-strip, .p404-table th.bar .p404-ends {{ min-width: 10rem; }}
.p404-table th.bar {{ width: 22%; min-width: 11rem; }}
.p404-table td.bar {{ vertical-align: middle; }}
/* On a phone the years and the share a change started from are left out, and the
   range is written under its mean. */
@media (max-width: 640px) {{
  .p404-table .years {{ display: none; }}
  .p404-table th button {{ white-space: normal; text-align: right; }}
  .p404-table th:nth-child(2) button {{ text-align: left; }}
  .p404-table th {{ letter-spacing: 0.02em; white-space: normal; }}
  .p404-table .sense {{ display: block; margin-left: 0; }}
  .p404-table a[data-opens] {{ overflow-wrap: normal; }}
}}

/* b: the ranges. A group a state, a line an archetype. */
.p404-ranges {{ margin-top: 0.7rem; table-layout: fixed; }}
.p404-ranges th:first-child {{ width: 11rem; }}
.p404-ranges th.num {{ width: 11rem; }}
.p404-ranges th.num:last-child {{ width: 4.5rem; }}
.p404-ranges :is(th, td):first-child {{ padding-left: 0; }}
.p404-ranges td {{ padding-top: 0.22rem; padding-bottom: 0.22rem; }}
.p404-ranges td.bar {{ padding-top: 0; padding-bottom: 0; vertical-align: middle; }}
.p404-ranges td.bar .p404-strip {{ height: 30px; }}
.p404-ranges tr.none td {{ color: var(--text-mute); }}
.p404-ranges .sub {{ display: inline; margin-left: 0.6rem; font-size: 12px; color: var(--text-mute); }}
/* On a phone the range is drawn and not written, so a line stays one line and
   the track takes what the three other columns leave. */
@media (max-width: 640px) {{
  .p404-ranges th:first-child {{ width: 6.3rem; }}
  .p404-ranges th.num {{ width: 3.4rem; letter-spacing: 0; white-space: normal; }}
  .p404-ranges th.num:last-child {{ width: 2.7rem; }}
  .p404-ranges .sub, .p404-ranges .p404-ends .long {{ display: none; }}
  .p404-ranges .sense {{ display: block; margin-left: 0; }}
  .p404-ranges a[data-opens] {{ overflow-wrap: normal; }}
  .p404-ranges .p404-strip b {{ width: 8px; height: 8px; margin: -4px 0 0 -4px; }}
}}

/* c: the blocks. One shape for a wide page and one for a phone. */
.p404-key {{ margin: 0.7rem 0 0.8rem; }}
.p404-key .p404-sw {{ margin-right: 0; }}
.p404-key .n {{ margin-left: 0; }}
.p404-block {{ position: relative; width: 100%; aspect-ratio: {WIDE}; }}
.p404-block.narrow {{ display: none; aspect-ratio: {NARROW}; }}
@media (max-width: 640px) {{
  .p404-block.wide {{ display: none; }}
  .p404-block.narrow {{ display: block; }}
}}
.p404-tile {{
  position: absolute; box-sizing: border-box; overflow: hidden; container-type: size;
  border: 1.5px solid var(--surface); border-radius: 4px; padding: 5px 7px;
  display: flex; flex-direction: column; gap: 1px;
  background: color-mix(in srgb, {LEVEL} 30%, var(--surface));
  font-size: 13px; line-height: 1.2; color: var(--text);
}}
.p404-tile.up {{ background: color-mix(in srgb, {UP} 62%, var(--surface)); }}
.p404-tile.down {{ background: color-mix(in srgb, {DOWN} 55%, var(--surface)); }}
.p404-tile.rest {{
  background: var(--surface-2); color: var(--text-mute);
  flex-direction: row; align-items: center; gap: 0.6rem;
}}
.p404-tile .name, .p404-tile .name a {{ color: var(--text); font-weight: 600; }}
.p404-tile.rest .name {{ color: var(--text-dim); font-weight: 400; }}
.p404-tile .name {{ overflow-wrap: normal; }}
.p404-tile .share {{ color: var(--text); opacity: 0.8; font-variant-numeric: tabular-nums; }}
.p404 .p404-tile a[data-opens] {{ color: var(--text); }}
@container (max-height: 44px) {{ .p404-tile:not(.rest) .share {{ display: none; }} }}
@container (max-width: 84px) {{
  .p404-tile .name, .p404-tile .share {{ font-size: 11px; letter-spacing: -0.01em; }}
}}
@media (max-width: 640px) {{
  .p404-tile {{ padding: 3px 3px; font-size: 12px; }}
}}

/* The pill: not part of any design. */
#proto-bar {{
  position: fixed; left: 50%; bottom: 14px; transform: translateX(-50%); z-index: 99999;
  display: flex; flex-wrap: wrap; align-items: center; justify-content: center;
  gap: 0.25rem; padding: 0.3rem 0.35rem; width: max-content;
  border-radius: 20px; background: #fdf6e3; color: #111; max-width: calc(100vw - 16px);
  font: 600 13px/1 system-ui, sans-serif; box-shadow: 0 8px 28px rgba(0, 0, 0, 0.6);
}}
#proto-bar button, #proto-bar a {{
  min-width: 28px; height: 28px; border: 0; border-radius: 999px; cursor: pointer;
  background: #111; color: #fdf6e3; font: inherit; padding: 0 0.55rem;
  display: inline-flex; align-items: center; justify-content: center; text-decoration: none;
}}
#proto-bar span {{ padding: 0 0.45rem; white-space: nowrap; color: #111; }}
#proto-bar .sep {{ width: 1px; height: 18px; padding: 0; background: #11111155; margin: 0 0.3rem; }}
"""


_PAGE_JS = """
() => {
  const VARIANTS = __VARIANTS__;
  const YEARS = __YEARS__;
  const url = new URL(location.href);
  let at = VARIANTS.findIndex((v) => v[0] === url.searchParams.get("variant"));
  if (at < 0) at = 1;
  const bar = document.createElement("div");
  bar.id = "proto-bar";
  const prev = document.createElement("button"); prev.textContent = "\\u2190";
  const label = document.createElement("span");
  const next = document.createElement("button"); next.textContent = "\\u2192";
  bar.append(prev, label, next);
  const sep = document.createElement("span"); sep.className = "sep"; bar.append(sep);
  const tab = () => [...document.querySelectorAll("[role=tablist] [role=tab]")]
    .find((tab) => tab.textContent.trim() === "Metagame");
  for (const year of YEARS) {
    const pick = document.createElement("a");
    pick.href = "#"; pick.textContent = year;
    pick.addEventListener("click", (event) => {
      event.preventDefault();
      if (tab().getAttribute("aria-selected") !== "true") tab().click();
      const choose = () => {
        const option = [...document.querySelectorAll(".p404-year label")]
          .find((label) => label.textContent.trim() === year);
        if (option) option.click(); else requestAnimationFrame(choose);
      };
      choose();
    });
    bar.append(pick);
  }
  document.body.append(bar);

  function apply() {
    const [key, name] = VARIANTS[at];
    document.documentElement.dataset.p404 = key;
    url.searchParams.set("variant", key);
    history.replaceState(null, "", url);
    label.textContent = "#404 \\u00b7 " + (key === "today" ? "" : key.toUpperCase() + " ") + name;
    window.dispatchEvent(new Event("resize"));
  }
  function step(by) { at = (at + by + VARIANTS.length) % VARIANTS.length; apply(); }
  prev.addEventListener("click", () => step(-1));
  next.addEventListener("click", () => step(1));
  document.addEventListener("keydown", (event) => {
    if (event.target.closest("input, textarea, select, [contenteditable], [role=tab], [role=radio]")) return;
    if (event.key === "ArrowLeft") step(-1);
    if (event.key === "ArrowRight") step(1);
  });
  apply();
  // The tab the prototype is of, so the page opens on it.
  const open = () => { const t = tab(); if (t) t.click(); else requestAnimationFrame(open); };
  open();
}
"""


def main() -> None:
    from graph7ph import app

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=Path("data/graph"))
    args = parser.parse_args()

    kwargs = app.launch_kwargs()
    kwargs["css"] += _page_css()
    kwargs["js"] = (_PAGE_JS
                    .replace("__VARIANTS__", json.dumps(VARIANTS))
                    .replace("__YEARS__", json.dumps(["2026", "2023"])))
    app.build_app(args.db).launch(**kwargs)


if __name__ == "__main__":
    main()
