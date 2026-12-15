"""PROTOTYPE for issue #406. Throwaway: no tests, never merged into main.

The question: a deck builder asks "is this archetype played more or less than it
was?". Today a full-size line chart answers with four numbers. Three variants of an
archetype's page, on the real app and the real record, switched by ``?variant=`` and
by the pill at the foot of the page.

    GRADIO_SERVER_PORT=7406 uv run python -m graph7ph.prototype_406 --db <graph>

The pill's four buttons draw the issue's cases: Grixis alone (a deck in all four
years), Cradlehoof (first played in 2026), Grixis and Walks (a pair), and Grixis and
Cradlehoof (a pair where one side has three years of none).

- ``today``: the page as it is on main.
- ``a`` Years in the head: no card at all. The four years are a strip of columns in
  the page head, where the "Share in 2026" tile was: each year's share over its
  column and its decks under it, the newest year lit, as the Metagame table's
  "Share trend" column draws the same four numbers. The page is the head and the
  running count.
- ``b`` Year table: a small card, a row a year, newest first: the share as a bar and
  a number, the decks, the year's decks, the change from the year before and the
  rank among the archetypes played that year. The tiles "Share in 2026" and "Rank in
  2026" go: they are the table's first row.
- ``c`` Quarters: the card keeps a chart and earns it with more numbers, a column a
  quarter (fifteen with an event on the 2026-12 record, in place of four years).
  Each year's exact share and decks are printed under its four quarters. A quarter
  of fewer than 50 decks is drawn hollow, and one with no event draws nothing. The
  tile "Share in 2026" goes: the chart prints it.

Held in all three: every year's share as the app writes a share (``numfmt.share``),
a year of none as a real zero, the decks behind each share, "so far" on the newest
year, and a pair in the palette's first two hues, the ones the card under it draws
the same archetypes in.

Under all three sits the running count #405 picked (built by #442, not yet on main),
drawn here by that prototype's own code (``prototype_405``, copied from tag
``archive/prototype-405-archetype-finishes``), and a pair's head is without
"Finished better", so the page reads as it will once #442 lands.

How it is bolted on: ``app.py`` imports this module, gives the Archetypes tab three
more blocks (the variants' heads, their share cards, and the running count), a load
that draws the case in the address, and marks today's head and two cards so the page
can fold them. Each of those lines is marked ``PROTOTYPE #406``.
"""

import argparse
import html
import json
from pathlib import Path

from graph7ph import numfmt, palette, parts, prototype_405
from graph7ph.query import rows

VARIANTS = [("today", "Today"), ("a", "Years in the head"), ("b", "Year table"),
            ("c", "Quarters")]
CASES = [("Grixis", "grixis|"), ("Cradlehoof", "cradlehoof|"),
         ("Grixis v Walks", "grixis|walks"), ("Grixis v Cradlehoof", "grixis|cradlehoof")]

HUES = palette.CATEGORICAL[:2]
# A quarter of fewer decks than this is drawn hollow. On the 2026-12 record two are:
# 2023 Q1 (7 decks, one event) and 2024 Q3 (14 decks, one event).
THIN = 50


def _app():
    # Imported late: `app` imports this module at load.
    from graph7ph import app
    return app


def _ordinal(n: int) -> str:
    return _app()._ordinal(n)


# --- the record -------------------------------------------------------------------------


def _by_year(shares, tag: str) -> list:
    return sorted((c for c in shares.cells if c.tag == tag), key=lambda c: c.year)


def _rank(shares, tag: str, year: int) -> tuple[int, int] | None:
    """The archetype's rank by decks that year and how many archetypes were played,
    as its tile counts them. ``None`` in a year it has no deck."""
    played = [c.n for c in shares.cells if c.year == year and c.n]
    own = next(c.n for c in shares.cells if c.tag == tag and c.year == year)
    if not own:
        return None
    return 1 + sum(n > own for n in played), len(played)


_EVENTS: dict[str, tuple[int, int, int]] = {}


def _events(conn) -> dict[str, tuple[int, int, int]]:
    """Every event as ``(year, quarter, decks)``, read once. The year is the one the
    meta share counts the event in, the quarter its registration date's."""
    if not _EVENTS:
        dates = dict(rows(conn.execute(
            "MATCH (f:Deck)-[:PLAYED_AT]->(e:Event) RETURN e.event, min(f.createdAt)")))
        years = dict(rows(conn.execute(
            "MATCH (e:Event)-[:IN_YEAR]->(y:Year) RETURN e.event, y.year")))
        sizes = dict(rows(conn.execute(
            "MATCH (d:Deck)-[:PLAYED_AT]->(e:Event) RETURN e.event, count(DISTINCT d)")))
        for event, year in years.items():
            _EVENTS[event] = (year, (dates[event].month - 1) // 3 + 1, sizes[event])
    return _EVENTS


def _quarters(conn, tag: str) -> dict[tuple[int, int], tuple[int, int]]:
    """``(year, quarter) -> (the archetype's decks, every deck)``, for each quarter
    with an event."""
    events = _events(conn)
    out: dict[tuple[int, int], list[int]] = {}
    for year, quarter, decks in events.values():
        out.setdefault((year, quarter), [0, 0])[1] += decks
    for event, n in rows(conn.execute(
        """MATCH (d:Deck)-[:HAS_ARCHETYPE {isPrimary: true}]->(:Archetype {tag: $tag}),
                 (d)-[:PLAYED_AT]->(e:Event)
           RETURN e.event, count(DISTINCT d)""", {"tag": tag})):
        year, quarter, _ = events[event]
        out[year, quarter][0] += n
    return {key: (n, total) for key, (n, total) in out.items()}


# --- shared markup ---------------------------------------------------------------------


def _shown(variants: str, body: str) -> str:
    classes = " ".join(f"p406-{key}" for key in variants.split())
    return f"<div class='p406 {classes}'>{body}</div>"


def _card(body: str) -> str:
    return f"<div class='insight-card'>{body}</div>"


def _title(title: str) -> str:
    return (f"<div class='titled'><div class='t-result-title'>{html.escape(title)}</div>"
            "<a class='measured' href='#faq-meta'>How this is measured</a></div>")


def _swatch(at: int) -> str:
    return _app()._swatch(HUES[at])


def _names_key(sides) -> str:
    return "".join(f"<span class='who'>{_swatch(at)}{html.escape(name)}</span>"
                   for at, (_, name) in enumerate(sides))


def _year_name(year: int, latest: int) -> str:
    return f"{year}<span class='sofar'> so far</span>" if year == latest else str(year)


def _head(name, descriptor, tiles, drop: tuple[str, ...], lead=None) -> str:
    kept = [t for t in tiles if not t.label.startswith(drop)]
    markup = parts.page_head(name, descriptor, kept, lead)
    return markup.replace("<div class='tiles'>", f"<div class='tiles p406-n{len(kept)}'>")


# --- a: the years in the head ----------------------------------------------------------


def _strip(sides, shares, latest: int) -> parts.Markup:
    paired = len(sides) > 1
    runs = [_by_year(shares, tag) for tag, _ in sides]
    top = max(c.share for run in runs for c in run) or 1
    years = ""
    for cells in zip(*runs):
        year = cells[0].year
        if paired:
            value = "".join(f"<span>{_swatch(at)}{numfmt.share(c.share)}</span>"
                            for at, c in enumerate(cells))
            of = (" and ".join(f"{c.n:,}" for c in cells)
                  + f"<span class='base'>of {cells[0].year_total:,}</span>")
        else:
            value = numfmt.share(cells[0].share)
            of = f"{cells[0].n:,} / {cells[0].year_total:,}"
        columns = "".join(
            f"<i style='--share:{c.share:.5f}"
            + (f";background:{HUES[at]}" if paired else "") + "'></i>"
            for at, c in enumerate(cells))
        said = "; ".join(
            f"{name} {numfmt.share(c.share)}, "
            f"{numfmt.count_of(c.n, c.year_total, 'decks')}"
            for (_, name), c in zip(sides, cells))
        years += (
            f"<div class='yr{' now' if year == latest else ''}' "
            f"title='{year}: {html.escape(said, quote=True)}'>"
            f"<div class='val'>{value}</div><div class='cols'>{columns}</div>"
            f"<div class='name'>{_year_name(year, latest)}</div>"
            f"<div class='of'>{of}</div></div>")
    key = f"<div class='p406-key'>{_names_key(sides)}</div>" if paired else ""
    return parts.Markup(
        f"{key}<div class='p406-strip{' paired' if paired else ''}' "
        f"style='--years:{len(runs[0])};--max:{top:.5f}'>{years}</div>"
        "<a class='measured' href='#faq-meta'>How this is measured</a>")


# --- b: the year table -----------------------------------------------------------------


def _years_card(sides, shares, latest: int) -> str:
    paired = len(sides) > 1
    runs = {tag: {c.year: c for c in _by_year(shares, tag)} for tag, _ in sides}
    years = sorted(next(iter(runs.values())), reverse=True)
    top = max(c.share for run in runs.values() for c in run.values()) or 1
    body = ""
    for year in years:
        for at, (tag, name) in enumerate(sides):
            cell = runs[tag][year]
            before = runs[tag].get(year - 1)
            change = (numfmt.share_change(cell.share, before.share)
                      if before is not None else "")
            rank = _rank(shares, tag, year)
            year_cell = (f"<td class='yr' rowspan='{len(sides)}'>"
                         f"{_year_name(year, latest)}</td>" if at == 0 else "")
            who = (f"<td class='who'>{_swatch(at)}{html.escape(name)}</td>"
                   if paired else "")
            classes = ("pair " if paired else "") + ("first" if at == 0 else "")
            body += (
                f"<tr class='{classes}'>{year_cell}{who}"
                f"<td class='share'><span class='p406-track' style='--share:"
                f"{cell.share:.5f};--hue:{HUES[at]}'><span></span></span>"
                f"<span class='now'>{numfmt.share(cell.share)}</span>"
                f"<span class='sub'>{cell.n:,} / {cell.year_total:,} decks</span></td>"
                f"<td class='num wide-only'>{cell.n:,}</td>"
                f"<td class='num quiet wide-only'>{cell.year_total:,}</td>"
                f"<td class='num'>{change}</td>"
                + (f"<td class='num'>{_ordinal(rank[0])}</td>"
                   f"<td class='num quiet wide-only'>{rank[1]:,}</td>" if rank else
                   "<td class='num quiet'>n/a</td><td class='num quiet wide-only'>"
                   f"{len([c for c in shares.cells if c.year == year and c.n]):,}</td>")
                + "</tr>")
    head = ("<tr><th>Year</th>" + ("<th>Archetype</th>" if paired else "")
            + "<th>Share of decks</th><th class='num wide-only'>Decks</th>"
            "<th class='num quiet wide-only'>All decks</th>"
            "<th class='num'>Change <span class='sense'>from the year before</span></th>"
            "<th class='num'>Rank <span class='sense'>by share</span></th>"
            "<th class='num quiet wide-only'>Archetypes played</th></tr>")
    return _card(
        _title("Share by year")
        + f"<table class='data-table p406-years{' paired' if paired else ''}' "
        f"style='--max:{top:.5f}'><thead>{head}</thead><tbody>{body}</tbody></table>")


# --- c: the quarters -------------------------------------------------------------------

_STEPS = [0.005, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.08, 0.1, 0.12, 0.15, 0.2, 0.25,
          0.3, 0.4, 0.5, 0.6, 0.8, 1]


def _quarters_card(conn, sides, shares, latest: int) -> str:
    paired = len(sides) > 1
    runs = [_by_year(shares, tag) for tag, _ in sides]
    quarters = [_quarters(conn, tag) for tag, _ in sides]
    # The scale is set by the quarters of THIN decks or more. Set by every quarter,
    # a hollow column was the tallest on the chart for 14 of the 96 archetypes (one
    # deck of the seven in 2023 Q1 is 14%). A hollow column past the scale is cut
    # at the top of the plot, open, and still prints its share.
    full = max((n / total for run in quarters for n, total in run.values()
                if total >= THIN), default=0)
    highest = full or max((n / total for run in quarters for n, total in run.values()),
                          default=0)
    top = next(step for step in _STEPS if step >= highest)
    years, names, thin = "", "", False
    for cells in zip(*runs):
        year = cells[0].year
        slots = ""
        for quarter in range(1, 5):
            if (year, quarter) not in quarters[0]:
                slots += (f"<div class='q none' title='{year} Q{quarter}: no event'>"
                          "<span class='gone'>No event</span>"
                          f"<span class='qn'>Q{quarter}</span></div>")
                continue
            columns = ""
            total = quarters[0][year, quarter][1]
            for at, (_, name) in enumerate(sides):
                n = quarters[at][year, quarter][0]
                share = n / total
                thin = thin or (total < THIN and n > 0)
                said = (f"{year} Q{quarter}: {name} {numfmt.share(share)}, "
                        f"{numfmt.count_of(n, total, 'decks')}")
                columns += (
                    f"<span class='col{'' if n else ' zero'}{' cut' if share > top else ''}' "
                    f"style='--share:{min(share, top):.5f};"
                    f"--hue:{HUES[at]}' title='{html.escape(said, quote=True)}'>"
                    f"<em>{numfmt.share(share) if n else ''}</em></span>")
            slots += (f"<div class='q{' thin' if total < THIN else ''}'>{columns}"
                      f"<span class='qn'>Q{quarter}</span></div>")
        years += f"<div class='year'>{slots}</div>"
        if paired:
            said = "".join(
                f"<span>{_swatch(at)}{numfmt.share(c.share)}"
                f"<span class='n'> {c.n:,}</span></span>" for at, c in enumerate(cells))
            said += (f"<span class='of'>of {cells[0].year_total:,}"
                     "<span class='unit'>&nbsp;decks</span></span>")
        else:
            said = (f"<span>{numfmt.share(cells[0].share)}</span>"
                    f"<span class='of'>{cells[0].n:,} / {cells[0].year_total:,}"
                    "<span class='unit'>&nbsp;decks</span></span>")
        names += (f"<div class='yname{' now' if year == latest else ''}'>"
                  f"<b>{_year_name(year, latest)}</b>{said}</div>")
    key = (_names_key(sides) if paired else "") + (
        "<span class='who'><span class='sq thin'></span>A quarter of fewer than "
        f"{THIN} decks</span>" if thin else "")
    half = f"{top * 50:g}%"
    return _card(
        _title("Share over time")
        + f"<div class='p406-key'>{key}</div>"
        f"<div class='p406-q{' paired' if paired else ''}' style='--top:{top:.5f}'>"
        "<div class='fin-ytitle'>Share of decks, a column a quarter</div>"
        "<div class='plot'><div class='data'>"
        f"<i class='tick' style='top:0'>{numfmt.share(top)}</i>"
        f"<i class='tick' style='top:50%'>{half}</i>"
        f"<i class='tick' style='top:100%'>0%</i>"
        f"<div class='years'>{years}</div></div></div>"
        f"<div class='ynames'>{names}</div></div>")


# --- the page --------------------------------------------------------------------------


def page(conn, sides, shares, head_parts, finishes, met) -> tuple[str, str, str]:
    """The three blocks for one pick: the variants' heads, their share cards, and
    the running count that sits under all three. ``sides`` is ``[(tag, name)]``, one
    or two; ``shares`` the meta-share matrix; ``head_parts`` today's head as name,
    descriptor and tiles; ``finishes`` the pair's or the archetype's timeline,
    ``None`` where a pair was refused, and ``met`` then the events the two share."""
    name, descriptor, tiles = head_parts
    latest = max(c.year for c in shares.cells if c.n)
    lead = parts.Lead("Share of decks by year", _strip(sides, shares, latest))
    heads = (
        _shown("a", _head(name, descriptor, tiles, ("Share in", "Finished better"), lead))
        + _shown("b", _head(name, descriptor, tiles,
                            ("Share in", "Rank in", "Finished better")))
        + _shown("c", _head(name, descriptor, tiles, ("Share in", "Finished better"))))
    cards = (_shown("b", _years_card(sides, shares, latest))
             + _shown("c", _quarters_card(conn, sides, shares, latest)))
    name_a = sides[0][1]
    name_b = sides[1][1] if len(sides) > 1 else None
    count = _shown("a b c", "<div class='p405 p405-c'>" + prototype_405._count_card(
        sides, name_a, name_b, finishes, met) + "</div>")
    return heads, cards, count


# --- what is bolted onto the page -------------------------------------------------------


def _page_css() -> str:
    keys = [key for key, _ in VARIANTS]
    hide = ",\n".join(f'html[data-p406="{key}"] .p406:not(.p406-{key})' for key in keys)
    fold = ",\n".join(f'html[data-p406="{key}"] .p406g:not(.p406-{key})' for key in keys)
    blue = HUES[0]
    return prototype_405._page_css() + f"""
{hide} {{ display: none !important; }}
{fold} {{
  height: 0 !important; min-height: 0 !important; overflow: hidden !important;
  visibility: hidden !important; padding: 0 !important; margin: 0 !important;
  border: 0 !important;
}}
.p406 > .insight-card {{ margin-bottom: 0; }}
.p406:has(> .insight-card) {{ padding-bottom: 1.25rem; }}
.p406 .sense {{
  font-weight: 400; letter-spacing: 0; text-transform: none; margin-left: 0.3rem;
  color: inherit;
}}
.p406 .sofar {{ font-weight: 400; color: var(--text-mute); }}
.p406 .measured {{ white-space: nowrap; }}
.p406-key {{
  display: flex; flex-wrap: wrap; align-items: center; gap: 0.3rem 1.1rem;
  font-size: 13px; color: var(--text-dim);
}}
.p406-key .who {{ display: inline-flex; align-items: center; gap: 0.4rem; }}
.p406 .sq.thin {{
  display: inline-block; width: 10px; height: 12px; border-radius: 2px 2px 0 0;
  box-shadow: inset 0 0 0 1.5px var(--text-dim);
}}
@media (min-width: 641px) {{
  .tiles.p406-n3 {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
  .tiles.p406-n2 {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
}}

/* a: the years in the head. */
.p406 .tile.lead {{ position: relative; }}
.p406 .tile.lead > .measured {{
  position: absolute; top: 0.7rem; right: 1rem; font-size: 12px;
}}
.p406 .tile.lead .p406-key {{ margin-top: 0.2rem; }}
.p406-strip {{
  display: grid; grid-template-columns: repeat(var(--years), minmax(0, 1fr));
  gap: 0 0.6rem; margin-top: 0.3rem;
}}
.p406-strip .yr {{ min-width: 0; }}
.p406-strip .val {{
  display: flex; align-items: flex-end; gap: 0.15rem 0.6rem; flex-wrap: wrap;
  min-height: 34px; font-family: var(--p406-display); font-size: 18px; font-weight: 600;
  line-height: 1.2; color: var(--text-dim); font-variant-numeric: tabular-nums;
}}
.p406-strip .yr.now .val {{ font-size: 26px; color: var(--text); }}
.p406-strip.paired .val, .p406-strip.paired .yr.now .val {{ font-size: 16px; }}
.p406-strip.paired .val > span {{ display: inline-flex; align-items: center; gap: 0.3rem; }}
.p406-strip .cols {{
  display: flex; align-items: flex-end; gap: 3px; height: 44px; margin-top: 4px;
  border-bottom: 1px solid var(--text-mute);
}}
.p406-strip .cols i {{
  flex: 1 1 0; border-radius: 2px 2px 0 0; background: var(--text-mute);
  height: calc(var(--share) / var(--max) * 100%);
}}
.p406-strip .yr.now .cols i {{ background: {blue}; }}
.p406-strip .name {{
  margin-top: 0.3rem; font-size: 13px; font-weight: 600; color: var(--text-dim);
  font-variant-numeric: tabular-nums;
}}
.p406-strip .of {{
  font-size: 12px; line-height: 1.4; color: var(--text-mute);
  font-variant-numeric: tabular-nums;
}}
.p406-strip .base {{ display: block; color: inherit; }}
@media (max-width: 640px) {{
  .p406-strip {{ gap: 0 0.4rem; }}
  .p406-strip .val {{ font-size: 16px; }}
  .p406-strip .yr.now .val {{ font-size: 20px; }}
  .p406-strip.paired .val, .p406-strip.paired .yr.now .val {{
    font-size: 14px; flex-direction: column; align-items: flex-start;
  }}
  .p406-strip .of {{ font-size: 11px; }}
  .p406 .tile.lead > .measured {{ position: static; display: block; margin-top: 0.5rem; }}
}}

/* b: the year table. */
.p406-years {{ margin-top: 0.6rem; }}
.p406-years td.yr {{ white-space: nowrap; font-weight: 600; font-variant-numeric: tabular-nums; }}
.p406-years td.who {{ white-space: nowrap; }}
.p406-years td.who .key-dot {{ margin-right: 0.4rem; }}
.p406-years td.share {{ white-space: nowrap; }}
.p406-track {{
  display: inline-block; vertical-align: middle; position: relative;
  width: clamp(8rem, 26vw, 26rem); height: 8px; margin-right: 0.7rem;
  border-radius: 2px; background: var(--border);
}}
.p406-track span {{
  position: absolute; left: 0; top: 0; bottom: 0; border-radius: 2px;
  width: calc(var(--share) / var(--max) * 100%); background: var(--hue);
}}
.p406-years .now {{ display: inline-block; min-width: 2.6rem; font-variant-numeric: tabular-nums; }}
.p406-years.paired tr.pair:not(.first) td {{ border-top: 0; padding-top: 0.1rem; }}
.p406-years.paired tr.pair.first td {{ padding-bottom: 0.1rem; }}
.p406-years.paired tbody tr:nth-last-child(2) td.yr {{ border-bottom: none; }}
@media (max-width: 640px) {{
  .p406-track {{ display: block; width: 100%; margin: 0 0 4px; }}
  .p406-years th {{ letter-spacing: 0.02em; white-space: normal; }}
  .p406-years .sense {{ display: block; margin-left: 0; }}
  .p406-years .sofar {{ display: block; font-size: 12px; }}
  .p406-years td.share {{ width: 42%; }}
}}

/* c: the quarters, in the running count's frame. */
.p406-q {{ padding-left: 4.4rem; margin-top: 0.9rem; }}
.p406-q .plot {{
  position: relative; height: 220px;
  border-left: 1px solid var(--text-mute); border-bottom: 1px solid var(--text-mute);
}}
.p406-q .data {{ position: absolute; inset: 24px 0 0 0; }}
.p406-q .tick {{
  position: absolute; left: 0; right: 0; height: 0; font-style: normal;
  border-top: 1px solid var(--border);
}}
.p406-q .tick {{
  font-size: 12px; color: var(--text-mute); font-variant-numeric: tabular-nums;
  line-height: 0; text-indent: -4.4rem; white-space: nowrap;
}}
.p406-q .tick:last-of-type {{ border-top-color: transparent; }}
.p406-q .years {{ position: absolute; inset: 0; display: flex; }}
.p406-q .year {{ flex: 1 1 0; display: flex; padding: 0 0.5rem; }}
.p406-q .year + .year {{ border-left: 1px dashed var(--border); }}
.p406-q .q {{
  position: relative; flex: 1 1 0; display: flex; align-items: flex-end;
  justify-content: center; gap: 2px; padding: 0 3px;
}}
.p406-q .col {{
  position: relative; flex: 1 1 0; max-width: 100%; box-sizing: border-box;
  height: calc(var(--share) / var(--top) * 100%); min-height: 2px;
  background: var(--hue); border-radius: 2px 2px 0 0;
}}
.p406-q .col.zero {{ background: var(--text-mute); opacity: 0.6; border-radius: 0; }}
.p406-q .q.thin .col:not(.zero) {{
  background: transparent; box-shadow: inset 0 0 0 1.5px var(--hue);
}}
.p406-q .q.thin .col.cut {{
  height: calc(100% + 9px); border-radius: 0;
  box-shadow: inset 1.5px 0 0 var(--hue), inset -1.5px 0 0 var(--hue);
}}
.p406-q .col em {{
  position: absolute; left: 50%; bottom: calc(100% + 3px); transform: translateX(-50%);
  font-style: normal; font-size: 11px; line-height: 1; color: var(--text-dim);
  font-variant-numeric: tabular-nums; white-space: nowrap;
}}
.p406-q .gone {{
  position: absolute; bottom: 6px; left: 50%; transform: translateX(-50%);
  font-size: 10px; line-height: 1.1; text-align: center; color: var(--text-mute);
}}
.p406-q .qn {{
  position: absolute; top: calc(100% + 5px); left: 50%; transform: translateX(-50%);
  font-size: 11px; color: var(--text-mute);
}}
.p406-q .ynames {{ display: flex; margin-top: 1.5rem; }}
.p406-q .yname {{
  flex: 1 1 0; min-width: 0; display: flex; flex-wrap: wrap; justify-content: center;
  align-items: baseline; gap: 0 0.6rem; text-align: center; font-size: 13px;
  color: var(--text-dim); font-variant-numeric: tabular-nums;
}}
.p406-q .yname b {{ flex: 1 0 100%; font-weight: 600; color: var(--text-dim); }}
.p406-q .yname > span {{ display: inline-flex; align-items: center; gap: 0.3rem; }}
.p406-q .yname > span:not(.of) {{ font-weight: 600; color: var(--text); }}
.p406-q .yname .n {{ font-weight: 400; color: var(--text-mute); }}
.p406-q .yname .of {{ display: block; flex: 1 0 100%; font-size: 12px; color: var(--text-mute); }}
.p406-q .yname .unit {{ color: var(--text-mute); }}
.p406-q:not(.paired) .yname .of {{ flex: 0 1 auto; }}
@media (max-width: 640px) {{
  .p406-q {{ padding-left: 2.6rem; }}
  .p406-q .fin-ytitle {{ margin-left: -2.6rem; }}
  .p406-q .tick {{ text-indent: -2.6rem; }}
  .p406-q .plot {{ height: 170px; }}
  .p406-q .data {{ inset: 8px 0 0 0; }}
  .p406-q .year {{ padding: 0 2px; }}
  .p406-q .q {{ padding: 0 1px; gap: 1px; }}
  .p406-q .col em, .p406-q .qn, .p406-q .gone {{ display: none; }}
  .p406-q .ynames {{ margin-top: 0.4rem; }}
  .p406-q .yname {{ font-size: 12px; gap: 0 0.35rem; }}
  .p406-q .yname .of {{ flex: 1 0 100%; font-size: 11px; }}
  .p406-q:not(.paired) .yname .of {{ flex: 1 0 100%; }}
  .p406-q .yname .sofar {{ font-size: 10px; }}
  .p406-q .yname .unit {{ display: none; }}
}}

#proto-bar a {{ white-space: nowrap; }}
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
    document.documentElement.dataset.p406 = key;
    url.searchParams.set("variant", key);
    history.replaceState(null, "", url);
    label.textContent = "#406 \\u00b7 " + (key === "today" ? "" : key.toUpperCase() + " ") + name;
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
    from graph7ph import app, theme

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=Path("data/graph"))
    args = parser.parse_args()

    kwargs = app.launch_kwargs()
    kwargs["css"] += _page_css().replace("var(--p406-display)", theme.DISPLAY_STACK)
    kwargs["js"] = (_PAGE_JS
                    .replace("__VARIANTS__", json.dumps(VARIANTS))
                    .replace("__CASES__", json.dumps(CASES)))
    app.build_app(args.db).launch(**kwargs)


if __name__ == "__main__":
    main()
