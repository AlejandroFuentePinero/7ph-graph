"""PROTOTYPE for issue #407. Throwaway: no tests, never merged into main.

The question: a deck builder asks "is this card played more or less than it was?".
Today a full-size line chart answers with four numbers, on both views of the Cards
tab. Three variants of a card's page, on the real app and the real record, switched
by ``?variant=`` and by the pill at the foot of the page.

    GRADIO_SERVER_PORT=7407 uv run python -m graph7ph.prototype_407 --db <graph>

The pill's four buttons draw the issue's cases: Thoughtseize (a deck in all four
years), Super Shredder (first seen in 2026), Thoughtseize and Orcish Bowmasters (a
pair), and Thoughtseize and Bilbo (a pair where one card has three years of none).
The tab's own controls still work under every variant: the board, the view, any card.

- ``today``: the page as it is on main.
- ``a`` Quarters: #406's pick carried to a card. The card keeps a chart and earns it
  with a column a quarter. Each year's exact share and decks are printed under its
  four quarters. A pair is three columns a quarter: each card and the decks running
  both. The "Co-occurrence by year" table stays.
- ``b`` Year table: no chart. A small table, a row a year, newest first. For a pair
  it is one table with the "Co-occurrence by year" table folded into it: each card,
  the decks running both, and what share of each card's decks those are.
- ``c`` Quarters in the head: no card at all. The same quarters as a small strip in
  the page head, on both views, with each year's share and decks under it. The
  "Co-occurrence by year" table stays.

In all three the tiles "Adoption in 2026" and "Change from 2025" (a pair's "Together
in 2026") go: the design under them prints those figures.

Held in all three: every year's share as the app writes a share (``numfmt.share``),
the decks behind each share, a year of none as a real zero, "so far" on the newest
year, the board narrowing what counts as running the card and never what it is a
share of, and for a pair the decks running both as a series of their own.

How it is bolted on: ``app.py`` imports this module, gives each view of the Cards tab
two more blocks (the variants' heads and their cards), a load that draws the case in
the address, and marks today's heads and cards so the page can fold them. Each of
those lines is marked ``PROTOTYPE #407``.
"""

import argparse
import html
import json
from dataclasses import dataclass
from pathlib import Path

from graph7ph import numfmt, palette, parts
from graph7ph.query import rows

VARIANTS = [("today", "Today"), ("a", "Quarters"), ("b", "Year table"),
            ("c", "Quarters in the head")]
CASES = [("Thoughtseize", "card_overview|thoughtseize|"),
         ("Super Shredder", "card_overview|super shredder|"),
         ("Thoughtseize + Bowmasters", "card_cooccurrence|thoughtseize|orcish bowmasters"),
         ("Thoughtseize + Bilbo",
          "card_cooccurrence|thoughtseize|bilbo, thief in the night")]

HUES = palette.CATEGORICAL[:3]
# A quarter of fewer decks than this is drawn hollow, as #406's pick draws it. On
# the 2026-12 record two are: 2023 Q1 (7 decks) and 2024 Q3 (14 decks).
THIN = 50
TOGETHER = "Together"
FAQ = "faq-adoption"


@dataclass
class Side:
    """One series of the page: a card, or the decks running both of a pair."""

    name: str
    hue: str
    cells: list  # its AdoptionCell a year, oldest first
    quarters: dict  # (year, quarter) -> decks


def _app():
    # Imported late: `app` imports this module at load.
    from graph7ph import app
    return app


# --- the record -------------------------------------------------------------------------

_EVENTS: dict[str, tuple[int, int, int]] = {}


def _events(conn) -> dict[str, tuple[int, int, int]]:
    """Every event as ``(year, quarter, decks)``, read once. The year is the one the
    adoption counts the event in, the quarter its registration date's (#406)."""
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


def _totals(conn) -> dict[tuple[int, int], int]:
    """Every deck of each quarter that holds an event."""
    out: dict[tuple[int, int], int] = {}
    for year, quarter, decks in _events(conn).values():
        out[year, quarter] = out.get((year, quarter), 0) + decks
    return out


def _by_quarter(conn, per_event) -> dict[tuple[int, int], int]:
    events = _events(conn)
    out: dict[tuple[int, int], int] = {}
    for event, n in per_event:
        year, quarter, _ = events[event]
        out[year, quarter] = out.get((year, quarter), 0) + n
    return out


def _card_quarters(conn, canon: str, board: str | None) -> dict[tuple[int, int], int]:
    """The decks running a card each quarter, under the board picked: the quarterly
    form of ``trends.card_adoption_over_time``."""
    where = "WHERE cont.board = $board" if board else ""
    params = {"canon": canon, "board": board} if board else {"canon": canon}
    return _by_quarter(conn, rows(conn.execute(
        f"""MATCH (:Card {{canon: $canon}})<-[cont:CONTAINS]-(d:Deck)-[:PLAYED_AT]->(e:Event)
            {where}
            RETURN e.event, count(DISTINCT d)""", params)))


def _pair_quarters(conn, a: str, b: str) -> dict[tuple[int, int], int]:
    """The decks running both cards each quarter: the quarterly form of
    ``trends.pair_adoption_over_time``."""
    return _by_quarter(conn, rows(conn.execute(
        """MATCH (:Card {canon: $a})<-[:CONTAINS]-(d:Deck)-[:CONTAINS]->(:Card {canon: $b})
           MATCH (d)-[:PLAYED_AT]->(e:Event)
           RETURN e.event, count(DISTINCT d)""", {"a": a, "b": b})))


# --- shared markup ---------------------------------------------------------------------


def _shown(variants: str, body: str) -> str:
    classes = " ".join(f"p407-{key}" for key in variants.split())
    return f"<div class='p407 {classes}'>{body}</div>"


def _card(body: str) -> str:
    return f"<div class='insight-card'>{body}</div>"


def _measured() -> str:
    return f"<a class='measured' href='#{FAQ}'>How this is measured</a>"


def _title(title: str) -> str:
    return (f"<div class='titled'><div class='t-result-title'>{html.escape(title)}</div>"
            f"{_measured()}</div>")


def _swatch(hue: str) -> str:
    return _app()._swatch(hue)


def _names_key(sides: list[Side]) -> str:
    return "".join(f"<span class='who'>{_swatch(side.hue)}{html.escape(side.name)}</span>"
                   for side in sides)


def _year_name(year: int, latest: int) -> str:
    return f"{year}<span class='sofar'> so far</span>" if year == latest else str(year)


def _head(name, descriptor, tiles, lead=None) -> str:
    kept = [t for t in tiles
            if not t.label.startswith(("Adoption in", "Together in", "Change from"))]
    markup = parts.page_head(name, descriptor, kept, lead)
    return markup.replace("<div class='tiles'>", f"<div class='tiles p407-n{len(kept)}'>")


# --- the quarters, shared by a and c ---------------------------------------------------

_STEPS = [0.005, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.08, 0.1, 0.12, 0.15, 0.2, 0.25,
          0.3, 0.4, 0.5, 0.6, 0.8, 1]


def _top(sides: list[Side], totals) -> float:
    """The scale's top: the ladder's first step at or over the tallest quarter of
    ``THIN`` decks or more, as #406's pick sets it. A hollow column past it is cut."""
    shares = [(side.quarters.get(key, 0) / total, total)
              for side in sides for key, total in totals.items()]
    full = max((share for share, total in shares if total >= THIN), default=0)
    highest = full or max((share for share, _ in shares), default=0)
    return next(step for step in _STEPS if step >= highest)


def _slots(sides: list[Side], totals, top: float, year: int) -> tuple[str, bool]:
    """One year's four slots, and whether a hollow column is among them."""
    slots, thin = "", False
    for quarter in range(1, 5):
        total = totals.get((year, quarter))
        if total is None:
            slots += (f"<div class='q none' data-tip='No event' "
                      f"data-tip-more='{year} Q{quarter}'>"
                      "<span class='gone'>No event</span>"
                      f"<span class='qn'>Q{quarter}</span></div>")
            continue
        columns = ""
        for side in sides:
            n = side.quarters.get((year, quarter), 0)
            share = n / total
            thin = thin or (total < THIN and n > 0)
            strong = (f"{side.name} " if len(sides) > 1 else "") + numfmt.share(share)
            more = f"{numfmt.count_of(n, total, 'decks')} \u00b7 {year} Q{quarter}"
            columns += (
                f"<span class='col{'' if n else ' zero'}{' cut' if share > top else ''}' "
                f"style='--share:{min(share, top):.5f};--hue:{side.hue}' "
                f"data-tip='{html.escape(strong, quote=True)}' "
                f"data-tip-more='{html.escape(more, quote=True)}'>"
                f"<em>{numfmt.share(share) if n else ''}</em></span>")
        slots += (f"<div class='q{' thin' if total < THIN else ''}'>{columns}"
                  f"<span class='qn'>Q{quarter}</span></div>")
    return slots, thin


def _year_said(sides: list[Side], at: int) -> str:
    """What is printed under a year: each series' share and decks, of the year's."""
    cells = [side.cells[at] for side in sides]
    if len(sides) == 1:
        return (f"<span>{numfmt.share(cells[0].share)}</span>"
                f"<span class='of'>{cells[0].count:,} / {cells[0].year_total:,}"
                "<span class='unit'>&nbsp;decks</span></span>")
    return "".join(
        f"<span>{_swatch(side.hue)}{numfmt.share(cell.share)}"
        f"<span class='n'> {cell.count:,}</span></span>"
        for side, cell in zip(sides, cells)
    ) + (f"<span class='of'>of {cells[0].year_total:,}"
         "<span class='unit'>&nbsp;decks</span></span>")


def _thin_key() -> str:
    return ("<span class='who'><span class='sq thin'></span>A quarter of fewer than "
            f"{THIN} decks</span>")


# --- a: the quarters, in a card ---------------------------------------------------------


def _quarters_card(sides: list[Side], totals, latest: int) -> str:
    paired = len(sides) > 1
    top = _top(sides, totals)
    years, names, thin = "", "", False
    for at, cell in enumerate(sides[0].cells):
        slots, hollow = _slots(sides, totals, top, cell.year)
        thin = thin or hollow
        years += f"<div class='year'>{slots}</div>"
        names += (f"<div class='yname{' now' if cell.year == latest else ''}'>"
                  f"<b>{_year_name(cell.year, latest)}</b>{_year_said(sides, at)}</div>")
    key = (_names_key(sides) if paired else "") + (_thin_key() if thin else "")
    return _card(
        _title("Adoption over time")
        + f"<div class='p407-key'>{key}</div>"
        f"<div class='p407-q{' paired' if paired else ''}' style='--top:{top:.5f}'>"
        "<div class='fin-ytitle'>Share of decks, a column a quarter</div>"
        "<div class='plot'><div class='data'>"
        f"<i class='tick' style='top:0'>{numfmt.share(top)}</i>"
        f"<i class='tick' style='top:50%'>{top * 50:g}%</i>"
        f"<i class='tick' style='top:100%'>0%</i>"
        f"<div class='years'>{years}</div></div></div>"
        f"<div class='ynames'>{names}</div></div>")


# --- b: the year table -----------------------------------------------------------------


def _years_card(sides: list[Side], latest: int) -> str:
    if len(sides) > 1:
        return _pair_years_card(sides, latest)
    side = sides[0]
    top = max(cell.share for cell in side.cells) or 1
    body = ""
    for at in reversed(range(len(side.cells))):
        cell = side.cells[at]
        change = (numfmt.share_change(cell.share, side.cells[at - 1].share) if at else "")
        body += (
            f"<tr><td class='yr'>{_year_name(cell.year, latest)}</td>"
            f"<td class='share'><span class='p407-track' style='--share:{cell.share:.5f};"
            f"--hue:{side.hue}'><span></span></span>"
            f"<span class='now'>{numfmt.share(cell.share)}</span>"
            f"<span class='sub'>{cell.count:,} / {cell.year_total:,} decks</span></td>"
            f"<td class='num wide-only'>{cell.count:,}</td>"
            f"<td class='num quiet wide-only'>{cell.year_total:,}</td>"
            f"<td class='num'>{change}</td></tr>")
    head = ("<tr><th>Year</th><th>Share of decks</th>"
            "<th class='num wide-only'>Running it</th>"
            "<th class='num quiet wide-only'>Decks</th>"
            "<th class='num'>Change <span class='sense'>from the year before</span></th></tr>")
    return _card(
        _title("Adoption by year")
        + f"<table class='data-table p407-years' style='--max:{top:.5f}'>"
        f"<thead>{head}</thead><tbody>{body}</tbody></table>")


def _pair_years_card(sides: list[Side], latest: int) -> str:
    """One table for a pair: the chart's three lines and the "Co-occurrence by
    year" table, a row a year."""
    first, second, both = sides
    body = ""
    for at in reversed(range(len(both.cells))):
        cells = [side.cells[at] for side in sides]
        year = cells[0].year
        row = (f"<tr><td class='yr'>{_year_name(year, latest)}</td>"
               f"<td class='num quiet wide-only'>{cells[0].year_total:,}</td>")
        for cell in cells:
            row += (f"<td class='num quiet wide-only grp'>{cell.count:,}</td>"
                    f"<td class='num share'>{numfmt.share(cell.share)}</td>")
        for cell in cells[:2]:
            row += ("<td class='num ofs'>"
                    + (numfmt.share(cells[2].count / cell.count) if cell.count
                       else "<span class='quiet'>No decks</span>") + "</td>")
        row += ("<td class='bar wide-only'><span class='p407-bars'>" + "".join(
            f"<i style='--w:{cell.share:.4f};background:{side.hue}'></i>"
            for side, cell in zip(sides, cells)) + "</span></td></tr>")
        body += row

    def group(side: Side, span: int) -> str:
        return (f"<th colspan='{span}' class='grp'>{_swatch(side.hue)}"
                f"{html.escape(side.name)}</th>")

    def of(side: Side) -> str:
        # On a phone a card is its swatch, named in the key over the table.
        return (f"<th class='num ofs'><span class='long'>Of {html.escape(side.name)}'s "
                f"decks</span><span class='short'>Of {_swatch(side.hue)} decks</span></th>")

    head = (
        "<tr class='groups'><th></th><th class='wide-only'></th>"
        + group(first, 2) + group(second, 2) + group(both, 4)
        + "<th class='bar wide-only'></th></tr><tr><th>Year</th>"
        "<th class='num quiet wide-only'>All decks</th>"
        + "".join("<th class='num quiet wide-only grp'>Decks</th><th class='num'>"
                  f"<span class='short'>{_swatch(side.hue)}</span>Share</th>"
                  for side in sides)
        + of(first) + of(second)
        + "<th class='bar wide-only'>Share of decks<span class='scale'>"
        "<span>0%</span><span>50%</span><span>100%</span></span></th></tr>")
    return _card(
        _title("By year")
        + f"<div class='p407-key short'>{_names_key(sides)}</div>"
        f"<table class='data-table p407-years paired'><thead>{head}</thead>"
        f"<tbody>{body}</tbody></table>")


# --- c: the quarters, in the head ------------------------------------------------------


def _strip(sides: list[Side], totals, latest: int) -> parts.Markup:
    paired = len(sides) > 1
    top = _top(sides, totals)
    years, thin = "", False
    for at, cell in enumerate(sides[0].cells):
        slots, hollow = _slots(sides, totals, top, cell.year)
        thin = thin or hollow
        years += (f"<div class='yr{' now' if cell.year == latest else ''}'>"
                  f"<div class='cols'>{slots}</div>"
                  f"<div class='name'>{_year_name(cell.year, latest)}</div>"
                  f"<div class='said'>{_year_said(sides, at)}</div></div>")
    key = (_names_key(sides) if paired else "") + (_thin_key() if thin else "")
    return parts.Markup(
        f"{_measured()}<div class='p407-key'>{key}</div>"
        f"<div class='p407-strip{' paired' if paired else ''}' style='--top:{top:.5f}'>"
        f"{years}</div>")


# --- the page --------------------------------------------------------------------------


def page(conn, canons, board, head_parts, series, together=None) -> tuple[str, str]:
    """The two blocks for one draw: the variants' heads and their cards. ``canons``
    is the card or the two, ``board`` the board picked (``None`` for either),
    ``head_parts`` today's head as name, descriptor and tiles, ``series`` each card's
    adoption by display name, and ``together`` the pair's, where there is one."""
    name, descriptor, tiles = head_parts
    sides = [Side(label, HUES[at], sorted(run.cells, key=lambda c: c.year),
                  _card_quarters(conn, canon, board or None))
             for at, (canon, (label, run)) in enumerate(zip(canons, series))]
    if together is not None:
        sides.append(Side(TOGETHER, HUES[2], sorted(together.cells, key=lambda c: c.year),
                          _pair_quarters(conn, *canons)))
    totals = _totals(conn)
    latest = sides[0].cells[-1].year
    lead = parts.Lead("Adoption, a column a quarter", _strip(sides, totals, latest))
    heads = (_shown("a b", _head(name, descriptor, tiles))
             + _shown("c", _head(name, descriptor, tiles, lead)))
    cards = (_shown("a", _quarters_card(sides, totals, latest))
             + _shown("b", _years_card(sides, latest)))
    return heads, cards


# --- what is bolted onto the page -------------------------------------------------------


def _page_css() -> str:
    keys = [key for key, _ in VARIANTS]
    hide = ",\n".join(f'html[data-p407="{key}"] .p407:not(.p407-{key})' for key in keys)
    fold = ",\n".join(f'html[data-p407="{key}"] .p407g:not(.p407-{key})' for key in keys)
    return f"""
{hide} {{ display: none !important; }}
{fold} {{
  height: 0 !important; min-height: 0 !important; overflow: hidden !important;
  visibility: hidden !important; padding: 0 !important; margin: 0 !important;
  border: 0 !important;
}}
/* The gap under a card is the system's 1.25rem. As padding on the wrapper: Gradio
   sets an HTML block as tall as its content box, so the card's own bottom margin
   fell outside it and the next card sat 1px under this one. The build draws the
   card in a `gr.Group` of its own, as every other card is, and needs none of this. */
.p407 > .insight-card {{ margin-bottom: 0; }}
.p407:has(> .insight-card) {{ padding-bottom: 1.25rem; }}
.p407 .sense {{
  font-weight: 400; letter-spacing: 0; text-transform: none; margin-left: 0.3rem;
  color: inherit;
}}
.p407 .sofar {{ font-weight: 400; color: var(--text-mute); }}
.p407 .measured {{ white-space: nowrap; }}
.p407 .quiet {{ color: var(--text-mute); }}
.p407-key {{
  display: flex; flex-wrap: wrap; align-items: center; gap: 0.3rem 1.1rem;
  font-size: 13px; color: var(--text-dim);
}}
.p407-key .who {{ display: inline-flex; align-items: center; gap: 0.4rem; }}
.p407 .sq.thin {{
  display: inline-block; width: 10px; height: 12px; border-radius: 2px 2px 0 0;
  box-shadow: inset 0 0 0 1.5px var(--text-dim);
}}
@media (min-width: 641px) {{
  .tiles.p407-n2 {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
}}

/* The columns, shared by a and c. */
.p407 .q {{
  position: relative; flex: 1 1 0; display: flex; align-items: flex-end;
  justify-content: center; gap: 2px; padding: 0 3px;
}}
.p407 .col {{
  position: relative; flex: 1 1 0; max-width: 100%; box-sizing: border-box;
  height: calc(var(--share) / var(--top) * 100%); min-height: 2px;
  background: var(--hue); border-radius: 2px 2px 0 0;
}}
.p407 .col.hot {{ filter: brightness(1.25); }}
.p407 .col.zero {{ background: var(--text-mute); opacity: 0.6; border-radius: 0; }}
.p407 .q.thin .col:not(.zero) {{
  background: transparent; box-shadow: inset 0 0 0 1.5px var(--hue);
}}
.p407 .q.thin .col.cut {{
  height: calc(100% + 9px); border-radius: 0;
  box-shadow: inset 1.5px 0 0 var(--hue), inset -1.5px 0 0 var(--hue);
}}
.p407 .col em {{
  position: absolute; left: 50%; bottom: calc(100% + 3px); transform: translateX(-50%);
  font-style: normal; font-size: 11px; line-height: 1; color: var(--text-dim);
  font-variant-numeric: tabular-nums; white-space: nowrap;
}}
.p407 .gone {{
  position: absolute; bottom: 6px; left: 50%; transform: translateX(-50%);
  font-size: 10px; line-height: 1.1; text-align: center; color: var(--text-mute);
}}
.p407 .qn {{
  position: absolute; top: calc(100% + 5px); left: 50%; transform: translateX(-50%);
  font-size: 11px; color: var(--text-mute);
}}

/* a: the quarters, in the running count's frame. */
.p407-q {{ padding-left: 4.4rem; margin-top: 0.9rem; }}
.p407-q .plot {{
  position: relative; height: 220px;
  border-left: 1px solid var(--text-mute); border-bottom: 1px solid var(--text-mute);
}}
.p407-q .data {{ position: absolute; inset: 24px 0 0 0; }}
.p407-q .tick {{
  position: absolute; left: 0; right: 0; height: 0; font-style: normal;
  border-top: 1px solid var(--border);
  font-size: 12px; color: var(--text-mute); font-variant-numeric: tabular-nums;
  line-height: 0; text-indent: -4.4rem; white-space: nowrap;
}}
.p407-q .tick:last-of-type {{ border-top-color: transparent; }}
.p407-q .years {{ position: absolute; inset: 0; display: flex; }}
.p407-q .year {{ flex: 1 1 0; display: flex; padding: 0 0.5rem; }}
.p407-q .year + .year {{ border-left: 1px dashed var(--border); }}
.p407-q.paired .q {{ gap: 1px; padding: 0 4px; }}
.p407-q.paired .col em {{ display: none; }}
.p407-q .ynames {{ display: flex; margin-top: 1.5rem; }}
.p407-q .yname {{
  flex: 1 1 0; min-width: 0; display: flex; flex-wrap: wrap; justify-content: center;
  align-items: baseline; gap: 0 0.6rem; text-align: center; font-size: 13px;
  color: var(--text-dim); font-variant-numeric: tabular-nums;
}}
.p407 .yname b, .p407-strip .name {{ font-weight: 600; color: var(--text-dim); }}
.p407-q .yname b {{ flex: 1 0 100%; }}
.p407-q .yname > span, .p407-strip .said > span {{
  display: inline-flex; align-items: center; gap: 0.3rem;
}}
.p407-q .yname > span:not(.of), .p407-strip .said > span:not(.of) {{
  font-weight: 600; color: var(--text);
}}
.p407 .yname .n, .p407-strip .said .n {{ font-weight: 400; color: var(--text-mute); }}
.p407-q .yname .of {{ display: block; flex: 1 0 100%; font-size: 12px; color: var(--text-mute); }}
.p407 .unit {{ color: var(--text-mute); }}
.p407-q:not(.paired) .yname .of {{ flex: 0 1 auto; }}
@media (max-width: 640px) {{
  .p407-q {{ padding-left: 2.6rem; }}
  .p407-q .fin-ytitle {{ margin-left: -2.6rem; }}
  .p407-q .tick {{ text-indent: -2.6rem; }}
  .p407-q .plot {{ height: 170px; }}
  .p407-q .data {{ inset: 8px 0 0 0; }}
  .p407-q .year {{ padding: 0 2px; }}
  .p407-q .q, .p407-q.paired .q {{ padding: 0 1px; gap: 1px; }}
  .p407-q .col em, .p407-q .qn, .p407-q .gone {{ display: none; }}
  .p407-q .ynames {{ margin-top: 0.4rem; }}
  .p407-q .yname {{ font-size: 12px; gap: 0 0.35rem; }}
  .p407-q .yname .of, .p407-q:not(.paired) .yname .of {{ flex: 1 0 100%; font-size: 11px; }}
  .p407-q.paired .yname > span {{ flex: 1 0 100%; justify-content: center; }}
  .p407-q.paired .yname .n {{ display: none; }}
  .p407 .yname .sofar {{ font-size: 10px; }}
  .p407-q .unit {{ display: none; }}
}}

/* b: the year table. */
.p407-years {{ margin-top: 0.6rem; }}
.p407-years td.yr {{ white-space: nowrap; font-weight: 600; font-variant-numeric: tabular-nums; }}
.p407-years td.share {{ white-space: nowrap; }}
.p407-track {{
  display: inline-block; vertical-align: middle; position: relative;
  width: clamp(8rem, 30vw, 30rem); height: 8px; margin-right: 0.7rem;
  border-radius: 2px; background: var(--surface-2);
}}
.p407-track span {{
  position: absolute; left: 0; top: 0; bottom: 0; border-radius: 2px; min-width: 2px;
  width: calc(var(--share) * 100%); background: var(--hue);
}}
.p407-years .now {{ display: inline-block; min-width: 2.6rem; font-variant-numeric: tabular-nums; }}
.p407-years.paired th.grp {{ text-align: right; white-space: nowrap; }}
.p407-years.paired tr.groups th {{ border-bottom: 0; padding-bottom: 0; }}
.p407-years.paired tr.groups th.grp {{
  text-align: center; white-space: normal; box-shadow: inset 0 -1px 0 var(--border);
}}
.p407-years.paired th.grp .key-dot {{ margin-right: 0.4rem; }}
.p407 .short {{ display: none; }}
.p407-years th span {{ color: inherit; }}
.p407-years.paired th.ofs {{ white-space: normal; max-width: 9rem; }}
.p407-years.paired td.grp, .p407-years.paired th.grp {{ padding-left: 1.4rem; }}
.p407-years.paired td.share {{ font-weight: 600; }}
.p407-years.paired .bar {{ width: 22%; padding-right: 0; vertical-align: middle; }}
.p407-years.paired th.bar {{ vertical-align: bottom; }}
.p407-years .scale {{
  display: flex; justify-content: space-between; font-weight: 400; letter-spacing: 0;
  font-variant-numeric: tabular-nums; color: inherit; margin-top: 0.2rem;
}}
.p407-years .scale span {{ color: inherit; }}
.p407-bars {{
  display: grid; gap: 2px; padding: 2px 0; border-radius: 2px; background: var(--surface-2);
}}
.p407-bars i {{
  display: block; height: 6px; width: calc(var(--w) * 100%); min-width: 2px;
  border-radius: 2px;
}}
@media (max-width: 640px) {{
  .p407-track {{ display: block; width: 100%; margin: 0 0 4px; }}
  .p407-years th {{ letter-spacing: 0.02em; white-space: normal; }}
  .p407-years .sense {{ display: block; margin-left: 0; }}
  .p407-years .sofar {{ display: block; font-size: 12px; }}
  .p407-years td.share {{ width: 46%; }}
  .p407-years.paired td.share {{ width: auto; }}
  .p407 .long {{ display: none; }}
  .p407 .short {{ display: inline; }}
  .p407-key.short {{ display: flex; margin-top: 0.3rem; }}
  .p407-years.paired tr.groups {{ display: none; }}
  .p407-years.paired th, .p407-years.paired td {{
    padding-left: 0.25rem; padding-right: 0.25rem;
  }}
  .p407-years.paired thead th {{ white-space: nowrap; }}
  .p407-years.paired th .key-dot {{ margin: 0 0.25rem; vertical-align: baseline; }}
}}

/* c: the quarters, in the head. */
.p407 .tile.lead {{ position: relative; }}
.p407 .tile.lead > .measured {{
  position: absolute; top: 0.7rem; right: 1rem; font-size: 12px;
  color: var(--accent-bright); text-decoration: none;
}}
.p407 .tile.lead .p407-key {{ margin-top: 0.2rem; font-size: 12px; }}
.p407-strip {{ display: flex; margin-top: 0.5rem; }}
.p407-strip .yr {{ flex: 1 1 0; min-width: 0; padding: 0 0.35rem; }}
.p407-strip .yr + .yr {{ border-left: 1px dashed var(--border); }}
.p407-strip .cols {{
  display: flex; height: 56px; padding-top: 9px; box-sizing: border-box;
  border-bottom: 1px solid var(--text-mute);
}}
.p407-strip .q {{ padding: 0 2px; gap: 1px; }}
.p407-strip .col em, .p407-strip .qn, .p407-strip .gone {{ display: none; }}
.p407-strip .name {{
  margin-top: 0.3rem; font-size: 13px; text-align: center;
  font-variant-numeric: tabular-nums;
}}
.p407-strip .said {{
  display: flex; flex-wrap: wrap; justify-content: center; align-items: baseline;
  gap: 0 0.5rem; text-align: center; font-size: 13px; color: var(--text-dim);
  font-variant-numeric: tabular-nums;
}}
.p407-strip:not(.paired) .said > span:not(.of) {{
  font-family: var(--p407-display); font-size: 18px; line-height: 1.25;
}}
.p407-strip:not(.paired) .yr.now .said > span:not(.of) {{ font-size: 24px; }}
.p407-strip .said .of {{ flex: 1 0 100%; display: block; font-size: 12px; color: var(--text-mute); }}
.p407-strip.paired .said > span {{ flex: 1 0 100%; justify-content: center; }}
@media (max-width: 640px) {{
  .p407-strip .yr {{ padding: 0 2px; }}
  .p407-strip .q {{ padding: 0 1px; }}
  .p407-strip .said, .p407-strip .name {{ font-size: 12px; }}
  .p407-strip .said .of {{ font-size: 11px; }}
  .p407-strip .unit, .p407-strip.paired .said .n {{ display: none; }}
  .p407-strip .sofar {{ font-size: 10px; }}
  .p407 .tile.lead > .measured {{ position: static; display: block; margin-top: 0.2rem; }}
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
  white-space: nowrap;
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
    .find((tab) => tab.textContent.trim() === "Cards");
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
    document.documentElement.dataset.p407 = key;
    url.searchParams.set("variant", key);
    history.replaceState(null, "", url);
    label.textContent = "#407 \\u00b7 " + (key === "today" ? "" : key.toUpperCase() + " ") + name;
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

  // A column says its value in one box, the Community page's (`.cm-tip`): under
  // the pointer at once, and under a finger, where a tap leaves it up until the
  // next tap or a scroll. The whole height of a column's lane answers, so a flat
  // stub and a thin column are as easy to point at as a tall one.
  const tip = document.createElement("div");
  tip.className = "cm-tip";
  tip.setAttribute("role", "status");
  (document.querySelector(".gradio-container") || document.body).append(tip);
  let hot = null;
  const hush = () => {
    tip.style.display = "none";
    if (hot) hot.classList.remove("hot");
    hot = null;
  };
  const mark = (event) => {
    const slot = event.target.closest && event.target.closest(".p407 .q");
    if (!slot) return null;
    const columns = [...slot.querySelectorAll(".col")];
    if (!columns.length) return slot;
    const far = (column) => {
      const box = column.getBoundingClientRect();
      return Math.abs(event.clientX - (box.left + box.width / 2));
    };
    return columns.reduce((best, column) => (far(column) < far(best) ? column : best));
  };
  const point = (event) => {
    const at = mark(event);
    if (!at) { if (event.pointerType !== "touch" || event.type === "pointerdown") hush(); return; }
    if (at === hot) return;
    hush();
    hot = at;
    at.classList.add("hot");
    tip.textContent = "";
    tip.appendChild(document.createElement("b")).textContent = at.dataset.tip;
    tip.appendChild(document.createTextNode(at.dataset.tipMore));
    tip.style.display = "block";
    const box = at.getBoundingClientRect();
    const x = box.left + box.width / 2, y = at.classList.contains("col") ? box.top : box.bottom - 40;
    const w = tip.offsetWidth, h = tip.offsetHeight;
    tip.style.left = Math.max(8, Math.min(x - w / 2, innerWidth - w - 8)) + "px";
    tip.style.top = (y - h - 14 < 8 ? y + 18 : y - h - 14) + "px";
  };
  document.addEventListener("pointermove", point);
  document.addEventListener("pointerdown", point);
  addEventListener("scroll", hush, {passive: true});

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
    kwargs["css"] += _page_css().replace("var(--p407-display)", theme.DISPLAY_STACK)
    kwargs["js"] = (_PAGE_JS
                    .replace("__VARIANTS__", json.dumps(VARIANTS))
                    .replace("__CASES__", json.dumps(CASES)))
    app.build_app(args.db).launch(**kwargs)


if __name__ == "__main__":
    main()
