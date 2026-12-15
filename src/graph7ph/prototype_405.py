"""PROTOTYPE for issue #405. Throwaway: no tests, never merged into main.

The question: a deck builder asks "is this archetype good? Is it better than that
one?". What should answer it, in place of a zigzag of one point per event whose own
headline says the count could be a coin's? Three variants of an archetype's page, on
the real app and the real record, switched by ``?variant=`` and by the pill at the
foot of the page.

    GRADIO_SERVER_PORT=7405 uv run python -m graph7ph.prototype_405 --db <graph>

The pill's four buttons draw the issue's four cases: Grixis alone (120 events),
Wheels (20), Grixis and Walks (87 shared events), Grixis and Aluren (2).

- ``today``: the page as it is on main.
- ``a`` Years: leads with the estimate. The card is a table, a row a year (two for a
  pair, one an archetype), with the year's mean finish and its 90% range drawn on
  the track from last to first, in #404's three states: above the middle of the
  field (the whole range above 0.50), below it, or neither. The count over every
  event is the card's headline, hedged as today. The head loses "Mean finish in
  2026", which is the table's first row, and a pair's "Finished better", which is
  the headline. A pair that never met still gets both archetypes' years.
- ``b`` Tally: leads with the count. Each event is a square, a row of them a year,
  filled where the archetype beat the middle of the field (a pair: in the hue of
  the one that finished better). Over the rows one bar draws the count against the
  range a fair coin lands in nine times in ten, so "a coin could produce it" is
  seen, not only read. A bounded meeting (ADR 0024) carries its triangle. The head
  keeps "Mean finish in 2026" and loses a pair's "Finished better".
- ``c`` Running count: the pilot head-to-head's running count (#433), with the
  coin's range drawn as a band round level. After each event the count moves up
  one where the archetype beat the middle (a pair: where the first finished
  better) and down one where it did not. A line outside the band is a lead a coin
  would not hand out; inside it, it is one a coin could. The head as in ``b``.

Held in all three: the count, always printed, and the hedge whenever a coin could
produce it (#175); "Counted over every year in the data"; both archetypes' values;
events that published only a top cut get no point (ADR 0022: every figure here is
read from the app's own timeline and landscape queries, which leave them out); the
plain sentence for a pair placed together at fewer than two events. The triangle
for a bounded finish is drawn by ``b`` and ``c``; ``a`` draws no event, so it has
none to draw (its headline still counts that meeting, as today's does).

How it is bolted on: ``app.py`` imports this module, gives the Archetypes tab two
more blocks (the variants' heads, and their cards), a load that draws the case in
the address, and marks today's head and finishes card so the page can fold them. Each
of those lines is marked ``PROTOTYPE #405``.
"""

import argparse
import html
import json
import math
from pathlib import Path

from graph7ph import numfmt, palette, parts, theme
from graph7ph.trends import (INTERVAL_Z, ArchetypeLandscape, NotEnoughHistory,
                             beats_a_coin, comparable_points, run_series)

VARIANTS = [("today", "Today"), ("a", "Years"), ("b", "Tally"), ("c", "Running count")]
CASES = [("Grixis", "grixis|"), ("Wheels", "wheels|"),
         ("Grixis v Walks", "grixis|walks"), ("Grixis v Aluren", "grixis|aluren")]

UP = palette.CATEGORICAL[2]
DOWN = palette.CATEGORICAL[7]
LEVEL = theme.TOKENS["text-mute"]
HUES = palette.CATEGORICAL[:2]
LEVEL_FINISH = 1e-9


def _app():
    # Imported late: `app` imports this module at load.
    from graph7ph import app
    return app


# --- the record -------------------------------------------------------------------------

_LANDSCAPES: dict[int, dict[str, object]] = {}


def _years_of(conn, years: list[int]) -> dict[int, dict[str, object]]:
    """Every year's landscape cells by tag, read once for the session."""
    for year in years:
        if year not in _LANDSCAPES:
            try:
                cells = run_series(conn, ArchetypeLandscape(year)).cells
            except NotEnoughHistory:
                cells = []
            _LANDSCAPES[year] = {c.tag: c for c in cells}
    return {year: _LANDSCAPES[year] for year in years}


def _score(cell) -> float:
    return 1 - cell.mean_norm


def _range(cell):
    if cell.mean_low is None:
        return None
    return 1 - cell.mean_high, 1 - cell.mean_low


def _state(cell) -> str:
    if cell is None or cell.mean_norm is None:
        return "none"
    bounds = _range(cell)
    if bounds and bounds[0] > 0.5:
        return "up"
    if bounds and bounds[1] < 0.5:
        return "down"
    return "level"


def _outcomes(series, paired: bool) -> list[tuple[object, str, bool]]:
    """Each comparable event, oldest first, as ``(cell, outcome, bounded)``.

    Solo: ``up`` where the mean beat the middle, ``down`` where it did not, ``level``
    at exactly the middle. A pair: ``a`` where the first finished better, ``b`` where
    the second did, ``level`` where they drew. The same rules as today's headline."""
    cells = sorted(comparable_points(series.cells, paired), key=lambda c: c.date)
    out = []
    for c in cells:
        if not paired:
            out.append((c, "up" if c.mean_norm_a < 0.5 else
                        "down" if c.mean_norm_a > 0.5 else "level", False))
            continue
        (na, bound_a), (nb, bound_b) = c.drawn()
        if abs(na - nb) <= LEVEL_FINISH:
            outcome = "level"
        else:
            outcome = "a" if na < nb else "b"
        out.append((c, outcome, bool(bound_a or bound_b)))
    return out


def _coin(of: int) -> tuple[int, int]:
    """The counts a fair coin lands between nine times in ten, out of ``of``: the
    ones :func:`beats_a_coin` does not pass."""
    inside = [k for k in range(of + 1) if not beats_a_coin(k, of)]
    return inside[0], inside[-1]


# --- shared markup ---------------------------------------------------------------------


def _shown(variants: str, body: str) -> str:
    classes = " ".join(f"p405-{key}" for key in variants.split())
    return f"<div class='p405 {classes}'>{body}</div>"


def _card(body: str) -> str:
    return f"<div class='insight-card'>{body}</div>"


def _title(title: str, *captions: str) -> str:
    return (f"<div class='titled'><div class='t-result-title'>{html.escape(title)}</div>"
            "<a class='measured' href='#faq-archetype-timeline'>How this is measured</a>"
            "</div>" + "".join(captions))


def _headline(name_a, name_b, finishes, met) -> str:
    """Today's headline, word for word, or today's plain sentence for a pair that
    was placed together at fewer than two events."""
    if finishes is None:
        said = ("were never both placed at the same event" if not met
                else f"were both placed at only {met} event" + ("s" if met > 1 else ""))
        return parts.caption(f"{name_a} and {name_b} {said}, so there is no run "
                             "to compare.")
    return _app()._archetype_timeline_caption(name_a, name_b, finishes)


def _strip(cell, ink: str | None = None) -> str:
    bounds = _range(cell)
    bar = (f"<i style='--lo:{bounds[0]:.4f};--hi:{bounds[1]:.4f}'></i>" if bounds else "")
    said = (f"Mean finish {numfmt.score(_score(cell), sense=False)}"
            + (f", 90% range {bounds[0]:.2f} to {bounds[1]:.2f}" if bounds else ""))
    return (f"<span class='p405-strip {_state(cell)}' role='img' aria-label='{said}' "
            f"title='{said}'>{bar}<b style='--at:{_score(cell):.4f}'></b></span>")


def _finish(cell) -> str:
    mark = {"up": "▲ ", "down": "▼ "}.get(_state(cell), "")
    return (f"<span class='p405-fin {_state(cell)}'>{mark}"
            f"{numfmt.score(_score(cell), sense=False)}</span>")


# --- the heads -------------------------------------------------------------------------


def heads(name_head, descriptor, tiles) -> str:
    """The page head as each variant has it: ``a`` drops the latest year's mean
    finish (its table's first row) and the meeting tile (its headline), ``b`` and
    ``c`` the meeting tile alone."""
    def head(keep) -> str:
        return parts.page_head(name_head, descriptor, [t for t in tiles if keep(t.label)])
    return (_shown("a", head(lambda label: not label.startswith(("Mean finish",
                                                                 "Finished better"))))
            + _shown("b c", head(lambda label: label != "Finished better")))


# --- a: the years ----------------------------------------------------------------------


def _years_card(sides, landscapes, latest, name_a, name_b, finishes, met) -> str:
    rows = []
    paired = len(sides) > 1
    for year in sorted(landscapes, reverse=True):
        said = (f"{year}<span class='sofar'> so far</span>" if year == latest
                else str(year))
        for at, (tag, name) in enumerate(sides):
            cell = landscapes[year].get(tag)
            year_cell = (f"<td class='yr' rowspan='{len(sides)}'>{said}</td>"
                         if at == 0 else "")
            who = (f"<td class='who'>{_app()._swatch(HUES[at])}{html.escape(name)}</td>"
                   if paired else "")
            if cell is None or cell.mean_norm is None:
                why = "Not played" if cell is None else "No scored deck"
                rows.append(f"<tr class='{'pair' if paired else ''} {'first' if at == 0 else ''}'>"
                            f"{year_cell}{who}<td class='num quiet'>n/a</td>"
                            f"<td class='bar quiet'>{why}</td>"
                            f"<td class='num quiet'>{0 if cell is None else cell.events}</td></tr>")
                continue
            bounds = _range(cell)
            words = f"{bounds[0]:.2f} to {bounds[1]:.2f}" if bounds else ""
            rows.append(
                f"<tr class='{'pair' if paired else ''} {'first' if at == 0 else ''}'>"
                f"{year_cell}{who}"
                f"<td class='num'>{_finish(cell)}<span class='sub'>{words}</span></td>"
                f"<td class='bar'>{_strip(cell)}</td>"
                f"<td class='num'>{cell.events:,}</td></tr>")
    head = ("<tr><th>Year</th>" + ("<th>Archetype</th>" if paired else "")
            + "<th class='num'>Mean finish <span class='sense'>1 = first</span></th>"
            "<th class='bar'><span class='p405-ends'><span>last</span>"
            "<span>90% range</span><span>first</span></span></th>"
            "<th class='num'>Events</th></tr>")
    key = parts.caption(
        "▲ the whole range is above the middle of the field, ▼ below it.")
    return _card(
        _title("Finish by year", _headline(name_a, name_b, finishes, met), key)
        + f"<table class='data-table p405-years{' paired' if paired else ''}'>"
        f"<thead>{head}</thead><tbody>{''.join(rows)}</tbody></table>")


# --- b: the tally ----------------------------------------------------------------------


def _coin_bar(led: int, of: int, ink: str, what: str) -> str:
    lo, hi = _coin(of)
    beaten = beats_a_coin(led, of)
    said = (f"{led} of {of}. A fair coin lands between {lo} and {hi} nine times in ten"
            + (", so this is more than a coin." if beaten else ", and so does this."))
    return (
        "<div class='p405-coin' role='img' "
        f"aria-label='{html.escape(said, quote=True)}' style='--of:{of};--lo:{lo};"
        f"--hi:{hi};--led:{led};--ink:{ink}'>"
        "<div class='track'><span class='band'></span><span class='half'></span>"
        "<span class='led'></span></div>"
        "<div class='ends'><span>0</span>"
        f"<span class='band-name'>A coin: {lo} to {hi}</span><span>{of}</span></div>"
        f"<div class='coin-said'><b style='color:{ink}'>{what}</b> "
        + ("<span>outside a coin's range: more than a coin produces</span>" if beaten
           else "<span>inside a coin's range: a coin could produce it</span>")
        + "</div></div>")


def _tally_card(sides, name_a, name_b, finishes, met) -> str:
    paired = len(sides) > 1
    if finishes is None:
        return _card(_title("Every event", _headline(name_a, name_b, None, met)))
    outcomes = _outcomes(finishes, paired)
    of = len(outcomes)
    if paired:
        wins_a = sum(o == "a" for _, o, _ in outcomes)
        wins_b = sum(o == "b" for _, o, _ in outcomes)
        first = wins_a >= wins_b
        led, ink, leader = ((wins_a, HUES[0], name_a) if first
                            else (wins_b, HUES[1], name_b))
        bar = _coin_bar(led, of, ink, f"{leader} finished better")
        fill = {"a": HUES[0], "b": HUES[1]}
        key = (f"{_app()._swatch(HUES[0])}{html.escape(name_a)} finished better "
               f"<span class='gap'></span>{_app()._swatch(HUES[1])}{html.escape(name_b)} "
               "finished better <span class='gap'></span><span class='sq level'></span>Level")
    else:
        led = sum(o == "up" for _, o, _ in outcomes)
        bar = _coin_bar(led, of, HUES[0], "Beat the middle of the field")
        fill = {"up": HUES[0]}
        key = (f"<span class='sq' style='background:{HUES[0]}'></span>Beat the middle "
               "<span class='gap'></span><span class='sq open'></span>Did not")
        if any(o == "level" for _, o, _ in outcomes):
            key += "<span class='gap'></span><span class='sq level'></span>At the middle"
    if any(bounded for _, _, bounded in outcomes):
        key += ("<span class='gap'></span><span class='tri'>▽</span>"
                "Drawn at the best it could have been")
    rows = ""
    by_year: dict[int, list] = {}
    for cell, outcome, bounded in outcomes:
        by_year.setdefault(cell.date.year, []).append((cell, outcome, bounded))
    for year, run in by_year.items():
        count = sum(o == ("a" if paired else "up") for _, o, _ in run)
        squares = ""
        for cell, outcome, bounded in run:
            ink = fill.get(outcome)
            if paired:
                (na, _), (nb, _) = cell.drawn()
                said = (f"{cell.event}, {cell.date:%d %b %Y}: {name_a} "
                        f"{1 - na:.2f}, {name_b} {1 - nb:.2f}")
            else:
                said = (f"{cell.event}, {cell.date:%d %b %Y}: mean finish "
                        f"{1 - cell.mean_norm_a:.2f} over {cell.decks_a} decks")
            cls = "sq" + ("" if ink else (" level" if outcome == "level" else " open"))
            style = f" style='background:{ink}'" if ink else ""
            tri = "<i>▽</i>" if bounded else ""
            squares += (f"<span class='{cls}'{style} title='{html.escape(said, quote=True)}'>"
                        f"{tri}</span>")
        what = f"{name_a} better" if paired else "beat the middle"
        rows += (f"<div class='p405-year'><div class='y'><b>{year}</b>"
                 f"<span>{count} of {len(run)}</span></div>"
                 f"<div class='squares' aria-label='{year}: {what} at {count} of "
                 f"{len(run)}'>{squares}</div></div>")
    return _card(
        _title("Every event", _headline(name_a, name_b, finishes, met))
        + bar + f"<div class='p405-key'>{key}</div>" + rows)


# --- c: the running count ---------------------------------------------------------------


def _count_card(sides, name_a, name_b, finishes, met) -> str:
    app = _app()
    paired = len(sides) > 1
    if finishes is None:
        return _card(_title("Running count", _headline(name_a, name_b, None, met)))
    outcomes = _outcomes(finishes, paired)
    n = len(outcomes)
    up = "a" if paired else "up"
    down = "b" if paired else "down"
    count, counts, level, band = 0, [], 0, []
    for k, (_, outcome, _) in enumerate(outcomes, 1):
        count += (outcome == up) - (outcome == down)
        level += outcome == "level"
        counts.append(count)
        # The coin's range after k events, exactly the gate beats_a_coin puts on the
        # headline's count: z * sqrt(k) + 1 either side of level, moved by the level
        # events so far. A pair's gate reads the leader's count, so a level event
        # widens both edges by one; an archetype alone counts only the events it beat
        # the middle at, so a level event moves the band up by one. Agrees with the
        # headline's hedge on all 96 archetypes and 780 pairs of the top 40.
        h = INTERVAL_Z * math.sqrt(k) + 1
        band.append((h + level, h + level) if paired else (h + level, h - level))
    top = math.ceil(max(1, *(abs(c) for c in counts), *(max(b) for b in band)))
    line = " ".join(f"{x:g},{top - c:g}" for x, c in (
        (0, 0), *((at + 0.5, c) for at, c in enumerate(counts)), (n, counts[-1])))
    ground = f"{line} {n},{top} 0,{top}"
    edge = [(at + 0.5, b) for at, b in enumerate(band)] + [(n, band[-1])]
    funnel = (" ".join(f"{x:g},{top - hi:.3f}" for x, (hi, _) in edge)
              + " " + " ".join(f"{x:g},{top + lo:.3f}" for x, (_, lo) in reversed(edge)))
    funnel = f"0,{top} {funnel} 0,{top}"
    hues = HUES if paired else (UP, DOWN)
    halves = "".join(
        f"<clipPath id='p405c-{side}'><rect x='0' y='{y}' width='{n}' height='{top}'/>"
        "</clipPath>" for side, y in (("first", 0), ("second", top)))
    fills = "".join(
        f"<polygon points='{ground}' fill='{hue}' fill-opacity='0.35' "
        f"clip-path='url(#p405c-{side})'/>"
        for side, hue in zip(("first", "second"), hues))
    tris = (plot_tris(outcomes, counts, top, n)
            if any(bounded for _, _, bounded in outcomes) else "")
    plot = (f"<svg viewBox='0 0 {n} {2 * top}' preserveAspectRatio='none' role='img' "
            f"aria-label='Running count over {n} events'><defs>{halves}</defs>"
            f"{fills}<polygon points='{funnel}' class='p405-funnel'/>"
            f"<polyline class='count-line' points='{line}'/></svg>")
    scale = (f"<i class='count-top'>+{top:,}</i><i class='count-level'>Level</i>"
             f"<i class='count-foot'>+{top:,}</i>")
    if paired:
        labels = (f"{name_a} ahead", f"{name_b} ahead")
    else:
        labels = ("Above the middle", "Below the middle")
    names = "".join(
        f"<div class='count-who {side}'>{app._swatch(hues[at])}{html.escape(labels[at])}</div>"
        for at, side in enumerate(("first", "second")))
    starts, years = app._year_marks([c.date.year for c, _, _ in outcomes])
    key = ("<div class='p405-key'><span class='sq coin'></span>A fair coin's range, "
           "nine times in ten" + ("<span class='gap'></span><span class='tri'>▽</span>"
                                  "Drawn at the best it could have been"
                                  if tris else "") + "</div>")
    x_title = "Shared events, oldest to newest" if paired else "Events, oldest to newest"
    return _card(
        _title("Running count", _headline(name_a, name_b, finishes, met))
        + key
        + f"<div class='count-chart p405-count' style='--n:{n}'>"
        "<div class='fin-ytitle'>Events ahead</div>"
        f"<div class='count-plot'>{starts}<div class='count-data'>{plot}{scale}"
        f"<div class='p405-tris'>{tris}</div></div>"
        f"{names}</div><div class='fin-years'>{years}</div>"
        f"<div class='fin-xtitle'>{x_title}</div></div>")


def plot_tris(outcomes, counts, top, n) -> str:
    """A bounded meeting's triangle, set over the line in page units so it is not
    stretched with the plot."""
    return "".join(
        f"<span style='left:{(at + 0.5) / n * 100:.3f}%;"
        f"top:{(top - counts[at]) / (2 * top) * 100:.3f}%'>▽</span>"
        for at, (_, _, bounded) in enumerate(outcomes) if bounded)


# --- the page's cards -------------------------------------------------------------------


def cards(conn, sides, finishes, met, years, latest) -> str:
    """The variants' finishes cards for one pick. ``sides`` is ``[(tag, name)]``,
    one or two; ``finishes`` the pair's or the archetype's timeline, ``None`` where a
    pair was refused, and ``met`` then the events the two share."""
    landscapes = _years_of(conn, years)
    name_a = sides[0][1]
    name_b = sides[1][1] if len(sides) > 1 else None
    return (_shown("a", _years_card(sides, landscapes, latest, name_a, name_b,
                                    finishes, met))
            + _shown("b", _tally_card(sides, name_a, name_b, finishes, met))
            + _shown("c", _count_card(sides, name_a, name_b, finishes, met)))


# --- what is bolted onto the page -------------------------------------------------------


def _page_css() -> str:
    keys = [key for key, _ in VARIANTS]
    hide = ",\n".join(f'html[data-p405="{key}"] .p405:not(.p405-{key})' for key in keys)
    fold = ",\n".join(f'html[data-p405="{key}"] .p405g:not(.p405-{key})' for key in keys)
    return f"""
{hide} {{ display: none !important; }}
{fold} {{
  height: 0 !important; min-height: 0 !important; overflow: hidden !important;
  visibility: hidden !important; padding: 0 !important; margin: 0 !important;
  border: 0 !important;
}}
.p405 > .insight-card {{ margin-bottom: 0; }}
.p405:has(> .insight-card) {{ padding-bottom: 1.25rem; }}
.p405 .caption + .caption {{ margin-top: 0.15rem; color: var(--text-mute); font-size: 13px; }}
.p405 .sense {{
  font-weight: 400; letter-spacing: 0; text-transform: none; margin-left: 0.3rem;
  color: inherit;
}}
.p405 .gap {{ display: inline-block; width: 1.1rem; }}

/* The track from last to first, as #404's pick draws it. */
.p405-strip {{
  position: relative; display: block; height: 20px; min-width: 9rem;
  background: linear-gradient(var(--text-mute), var(--text-mute)) 50% 0 / 1px 100% no-repeat;
  --ink: {LEVEL};
}}
.p405-strip.up {{ --ink: {UP}; }}
.p405-strip.down {{ --ink: {DOWN}; }}
.p405-strip i {{
  position: absolute; top: 50%; height: 6px; margin-top: -3px; border-radius: 3px;
  left: calc(var(--lo) * 100%); width: calc((var(--hi) - var(--lo)) * 100%);
  background: var(--ink); opacity: 0.45;
}}
.p405-strip b {{
  position: absolute; top: 50%; left: calc(var(--at) * 100%);
  width: 10px; height: 10px; margin: -5px 0 0 -5px; border-radius: 50%;
  background: var(--ink); box-shadow: 0 0 0 1.5px var(--surface);
}}
.p405-strip.level b {{ background: var(--text-dim); }}
.p405-ends {{
  display: flex; justify-content: space-between; font-weight: 400; letter-spacing: 0;
  text-transform: none; color: inherit; min-width: 9rem;
}}
.p405-ends > span {{ flex: 1 1 0; text-align: center; white-space: nowrap; }}
.p405-ends > span:first-child {{ text-align: left; }}
.p405-ends > span:last-child {{ text-align: right; }}
.p405-ends > span:nth-child(2) {{ letter-spacing: 0.06em; text-transform: uppercase; font-weight: 600; }}
.p405-fin {{ font-variant-numeric: tabular-nums; }}
.p405-fin.up {{ color: {UP}; font-weight: 650; }}
.p405-fin.down {{ color: {DOWN}; font-weight: 650; }}

/* a: the years. */
.p405-years {{ margin-top: 0.8rem; }}
.p405-years th.bar {{ width: 45%; }}
.p405-years td.bar {{ vertical-align: middle; }}
.p405-years td.yr {{ white-space: nowrap; font-weight: 600; }}
.p405-years.paired tr.pair:not(.first) td {{ border-top: 0; padding-top: 0.1rem; }}
.p405-years.paired tr.pair.first td {{ padding-bottom: 0.1rem; }}
.p405-years td.who {{ white-space: nowrap; }}
.p405-years .sub {{ display: inline; margin-left: 0.5rem; font-size: 12px; color: var(--text-mute); }}
@media (max-width: 640px) {{
  .p405-years .sub {{ display: block; margin-left: 0; }}
  .p405-years .p405-strip, .p405-years .p405-ends {{ min-width: 5.5rem; }}
  .p405-years th {{ letter-spacing: 0.02em; white-space: normal; }}
  .p405-years .sense {{ display: block; margin-left: 0; }}
  .p405-years .p405-ends > span:nth-child(2) {{ letter-spacing: 0; }}
  .p405-years .sofar {{ display: block; font-weight: 400; font-size: 12px; color: var(--text-mute); }}
  .p405-years th .p405-ends > span:nth-child(2) {{ visibility: hidden; }}
  .p405-years :is(th, td):first-child {{ padding-right: 0.3rem; }}
}}

/* b: the tally. */
.p405-coin {{ margin: 0.9rem 0 0.4rem; max-width: 46rem; }}
.p405-coin .track {{
  position: relative; height: 14px; border-radius: 7px; background: var(--surface-2);
}}
.p405-coin .band {{
  position: absolute; top: 0; bottom: 0; border-radius: 7px;
  left: calc(var(--lo) / var(--of) * 100%);
  width: calc((var(--hi) - var(--lo)) / var(--of) * 100%);
  background: color-mix(in srgb, {LEVEL} 45%, transparent);
}}
.p405-coin .half {{
  position: absolute; top: -3px; bottom: -3px; left: 50%; width: 1px; background: var(--text-mute);
}}
.p405-coin .led {{
  position: absolute; top: 50%; left: calc(var(--led) / var(--of) * 100%);
  width: 14px; height: 14px; margin: -7px 0 0 -7px; border-radius: 50%;
  background: var(--ink); box-shadow: 0 0 0 2px var(--surface);
}}
.p405-coin .ends {{
  position: relative; display: flex; justify-content: space-between; margin-top: 0.25rem;
  font-size: 12px; color: var(--text-mute); font-variant-numeric: tabular-nums;
}}
.p405-coin .band-name {{
  position: absolute; left: calc((var(--lo) + var(--hi)) / 2 / var(--of) * 100%);
  transform: translateX(-50%); white-space: nowrap;
}}
.p405-coin .coin-said {{ margin-top: 0.35rem; font-size: 14px; }}
.p405-coin .coin-said span {{ color: var(--text-mute); margin-left: 0.35rem; }}
.p405-key {{ margin: 0.6rem 0 0.6rem; font-size: 13px; color: var(--text-dim);
  display: flex; flex-wrap: wrap; align-items: center; row-gap: 0.3rem; }}
.p405-key .key-dot {{ margin-right: 0.35rem; }}
.p405 .sq {{
  display: inline-block; position: relative; width: 12px; height: 12px; border-radius: 2px;
  margin-right: 0.35rem; vertical-align: -1px; box-sizing: border-box;
}}
.p405 .sq.open {{ border: 1.5px solid var(--text-mute); background: transparent; }}
.p405 .sq.level {{ background: var(--text-mute); opacity: 0.6; }}
.p405 .sq.coin {{ background: color-mix(in srgb, var(--text) 13%, transparent);
  border: 1px dashed var(--text-mute); width: 18px; }}
.p405 .tri {{ margin-right: 0.3rem; color: var(--text); }}
.p405-year {{ display: grid; grid-template-columns: 6.5rem 1fr; gap: 0.6rem;
  padding: 0.45rem 0; border-top: 1px solid var(--border); align-items: start; }}
.p405-year .y b {{ display: block; font-size: 14px; }}
.p405-year .y span {{ font-size: 13px; color: var(--text-mute); font-variant-numeric: tabular-nums; }}
.p405-year .squares {{ display: flex; flex-wrap: wrap; gap: 3px; padding-top: 2px; }}
.p405-year .squares .sq {{ margin: 0; width: 13px; height: 13px; }}
.p405-year .squares .sq i {{
  position: absolute; inset: -2px 0 0 0; font-style: normal; font-size: 10px;
  line-height: 13px; text-align: center; color: var(--surface); font-weight: 700;
}}
@media (max-width: 640px) {{
  .p405-year {{ grid-template-columns: 4.2rem 1fr; gap: 0.4rem; }}
  .p405-year .squares .sq {{ width: 11px; height: 11px; }}
}}

/* c: the running count. */
.p405-funnel {{ fill: color-mix(in srgb, var(--text) 13%, transparent);
  stroke: var(--text-mute); stroke-width: 1px; stroke-dasharray: 4 3;
  vector-effect: non-scaling-stroke; }}
.p405-tris span {{
  position: absolute; transform: translate(-50%, -60%); font-size: 12px; color: var(--text);
  pointer-events: none;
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
  const CASES = __CASES__;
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
    .find((tab) => tab.textContent.trim() === "Archetypes");
  function pick(value) {
    url.searchParams.set("case", value);
    location.assign(url);
  }
  for (const [name, value] of CASES) {
    const button = document.createElement("a");
    button.href = "#"; button.textContent = name;
    button.addEventListener("click", (event) => { event.preventDefault(); pick(value); });
    bar.append(button);
  }
  document.body.append(bar);

  function apply() {
    const [key, name] = VARIANTS[at];
    document.documentElement.dataset.p405 = key;
    url.searchParams.set("variant", key);
    history.replaceState(null, "", url);
    label.textContent = "#405 \\u00b7 " + (key === "today" ? "" : key.toUpperCase() + " ") + name;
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
                    .replace("__CASES__", json.dumps(CASES)))
    app.build_app(args.db).launch(**kwargs)


if __name__ == "__main__":
    main()
