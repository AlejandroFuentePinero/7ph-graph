"""PROTOTYPE for issue #393. Throwaway: no tests, never merged into main.

The question: on the Player leaderboard tab, how is a player shown where they stand
among the players of the big events ("Where do I rank? Who are the leading
players?") without three-decimal scores claiming an order the record cannot support,
and so that all 169 ranked players, and the 1,262 who are not ranked, can find
themselves? Three variants of the tab, on the real app and the real record, switched
by ``?variant=`` and by the pill at the foot of the page (arrow keys too). Built on
the #392 prototype (tag ``archive/prototype-392-pilot-standing``, variant c, the
page #392 picked) with main merged in, since #411 and #412 are not built yet. Each
makes a different thing the unit of the tab:

  today  Today       the tab as it is on main: 50 of 169 rows, scores to three
                     decimals, "Rank CI", and the Score over time chart (#396)
  a      Groups      the GROUP: all 169 names on screen, in the runs of players the
                     record cannot tell apart (any player of a group could hold its
                     first place). No rank number, no score and no bar on the board;
                     inside a group the names are in alphabetical order
  b      Ladder      the ROW: all 169 players in rank order, one row each, the range
                     the rank could sit in drawn on one shared scale and written
                     beside it. The score is a whole percent, "Field beaten"
  c      Your place  the READER: the tab is a finder. Each player found gets a strip
                     with their rank and its range (the pilot page's own box, #392),
                     several on one scale. The board lists only the leading group,
                     the six who could be first, as a group and in no order

All three share one control, "Find players" (up to six): a ranked player is shown in
the variant's own idiom, a player who is not ranked reads what they are short of.
None draws the Score over time chart (#396, approved for removal) or its swatches.

On a pilot's page the leaderboard box of #392's pick is as picked under b and c.
Under a it places the pilot's group on a strip of the eight, in place of the bar.

Run from the worktree, against the main checkout's built graph (read-only)::

    GRADIO_SERVER_PORT=7393 uv run python -m graph7ph.prototype_393 --db ../graph-7ph/data/graph

The pill's buttons find an example player for each state the issue asks for.
``app.py`` carries the few lines that hand the tab its variants, each marked
``PROTOTYPE #393``.
"""

import argparse
import html
import json
from pathlib import Path

import gradio as gr

from graph7ph import parts, prototype_392, theme, trends
from graph7ph.db import open_for_reading, rows
from graph7ph.prototype_392 import _field, _ordinal

VARIANTS = [("today", "Today"), ("a", "Groups"), ("b", "Ladder"), ("c", "Your place")]

# How many players the finder holds at once: a reader and their friends.
FIND_LIMIT = 6


def _heading(title: str, captions: str) -> str:
    """A card's title with the link to the leaderboard's FAQ entry, then its captions.
    Today's standings card has no such link: it is a table, and only charts carry one."""
    return ("<div class='titled'>"
            f"<div class='t-result-title'>{html.escape(title)}</div>"
            "<a class='measured' href='#faq-race'>How this is measured</a></div>" + captions)


def _shown(variants: str, body: str) -> str:
    """``body`` on show under the named variants (space separated) and no other."""
    classes = " ".join(f"p393-{key}" for key in variants.split())
    return f"<div class='p393 {classes}'>{body}</div>"


def _cells(conn) -> list:
    """Every ranked player's career cell, in standing order."""
    return list(_field(conn)["board"].values())


def _groups(cells: list) -> list[list]:
    """The board as runs of players the record cannot tell apart.

    A group starts at a place and holds every following player whose range reaches
    that place: each of them could hold the group's first place. It ends at the first
    player who could not. On the 2026-12-12 record: 6, 7, 18, 22, 44, 36, 32 and 4.
    """
    groups, start = [], 0
    while start < len(cells):
        end = start
        while end + 1 < len(cells) and cells[end + 1].rank_low <= cells[start].rank:
            end += 1
        groups.append(cells[start:end + 1])
        start = end + 1
    return groups


def _majors(n: int) -> str:
    return f"{n} major event" + ("" if n == 1 else "s")


def _eligible(conn) -> str:
    """Who is ranked, and what a major event is: said once on the tab, in every variant."""
    field = _field(conn)
    pilots = next(iter(rows(conn.execute("MATCH (p:Pilot) RETURN count(p)"))))[0]
    ranked = len(field["board"])
    return parts.caption(
        f"{ranked} players are ranked: {_spelled(trends.MIN_CAREER_MAJORS)} major events "
        f"or more, {_spelled(trends.MIN_RECENT_MAJORS)} of them in the last twelve months. "
        f"A major event has a field over {trends.MAJOR_FIELD_SIZE} and published its "
        f"standings. {pilots - ranked:,} other pilots are not ranked yet.")


def _spelled(n: int) -> str:
    return {2: "two", 5: "five"}.get(n, str(n))


def _short(conn, pilot: str) -> str:
    """What a player who is not ranked is short of: the pips and the count beside
    them, as #392's pick words it."""
    need = trends.MIN_CAREER_MAJORS
    held, recent = _field(conn)["held"].get(pilot, (0, 0))
    pips = "".join(
        f"<span class='p392-pip{' on' if at < held else ''}'></span>" for at in range(need))
    short = (f"{recent} of {trends.MIN_RECENT_MAJORS} in the last twelve months"
             if held >= need else f"{held} of {need} major events")
    return f"<span class='p392-pips'>{pips}</span>{short}"


def _said(cell) -> str:
    return html.escape(
        f"Could sit anywhere from {_ordinal(cell.rank_low)} to {_ordinal(cell.rank_high)}, "
        f"read off {_majors(cell.majors)}", quote=True)


def _track(cell) -> str:
    """The standings' own track: a tick at the rank on a bar over its range."""
    return (f"<span class='rank-track' role='img' aria-label='{_said(cell)}' "
            f"title='{_said(cell)}' style='--low:{cell.rank_low};--high:{cell.rank_high};"
            f"--rank:{cell.rank}'><span class='rank-bar'></span>"
            "<span class='rank-mark'></span></span>")


def _group_strip(groups: list[list], lit: int | None) -> str:
    """The eight groups as segments of one strip, first place at the left, each as
    wide as its players are many, the named group lit."""
    places = sum(len(group) for group in groups)
    segments = "".join(
        f"<span class='p393-seg{' lit' if at == lit else ''}' style='flex:{len(group)}'></span>"
        for at, group in enumerate(groups))
    return (f"<span class='p393-gstrip'><span>1st</span>"
            f"<span class='p393-segs'>{segments}</span>"
            f"<span>{_ordinal(places)}</span></span>")


def _group_of(groups: list[list], pilot: str) -> int:
    return next(at for at, group in enumerate(groups)
                if any(cell.pilot == pilot for cell in group))


# --- a: groups ---------------------------------------------------------------------------


def _a(conn, found: list[str], names: dict[str, str], pages) -> str:
    field = _field(conn)
    cells = _cells(conn)
    groups = _groups(cells)
    places = len(cells)

    strips = []
    for pilot in found:
        cell = field["board"].get(pilot)
        name = pages.link("pilot", pilot, names[pilot])
        if cell is None:
            strips.append(
                f"<div class='p393-you'><div class='p393-you-name'>{name}</div>"
                "<div class='p393-you-rank'>Not ranked yet</div>"
                f"<div class='p393-you-short'>{_short(conn, pilot)}</div></div>")
            continue
        at = _group_of(groups, pilot)
        strips.append(
            f"<div class='p393-you'><div class='p393-you-name'>{name}</div>"
            f"<div class='p393-you-rank'><b>{_ordinal(cell.rank)}</b> of {places} "
            "ranked players</div>"
            f"<div class='p393-you-short'>Could be {_ordinal(cell.rank_low)} to "
            f"{_ordinal(cell.rank_high)} · {_majors(cell.majors)}</div>"
            f"<div class='p393-you-strip'>{_group_strip(groups, at)}"
            f"<span class='p393-you-group'>In the group that could be "
            f"{_ordinal(groups[at][0].rank)}</span></div></div>")
    found_html = f"<div class='p393-found'>{''.join(strips)}</div>" if strips else ""

    blocks = []
    for group in groups:
        chips = "".join(
            f"<span class='p393-chip{' hit' if cell.pilot in found else ''}'>"
            f"{pages.link('pilot', cell.pilot, names[cell.pilot])}</span>"
            for cell in sorted(group, key=lambda cell: names[cell.pilot].casefold()))
        blocks.append(
            "<section class='p393-group'><header>"
            f"<span class='p393-group-name'>Could be {_ordinal(group[0].rank)}</span>"
            f"<span class='p393-group-n'>{len(group)} players</span></header>"
            f"<div class='p393-chips'>{chips}</div></section>")
    head = _heading("Standings", (
        parts.caption(
            f"{{}} in {len(groups)} groups. Any player of a group could hold its first "
            "place, so read a group as a group: inside one, the names are in "
            "alphabetical order.", f"{places} ranked players")
        + _eligible(conn)))
    return (f"<div class='insight-card'>{head}{found_html}"
            f"<div class='p393-groups'>{''.join(blocks)}</div></div>")


# --- b: ladder ---------------------------------------------------------------------------


def _b(conn, found: list[str], names: dict[str, str], pages) -> str:
    field = _field(conn)
    cells = _cells(conn)
    places = len(cells)

    def row(cell, kind: str = "") -> str:
        return (
            f"<tr class='{kind}'><td class='num quiet'>{cell.rank}</td>"
            f"<td>{pages.link('pilot', cell.pilot, names[cell.pilot])}</td>"
            f"<td class='num'>{cell.majors}</td>"
            f"<td class='num'>{round(cell.score * 100)}%</td>"
            f"<td class='num quiet'>{_track(cell)}<span class='rank-numbers'>"
            f"{cell.rank_low}&ndash;{cell.rank_high}</span></td></tr>")

    def unranked(pilot: str) -> str:
        return (
            "<tr class='p393-pin'><td class='num quiet'>&ndash;</td>"
            f"<td>{pages.link('pilot', pilot, names[pilot])}</td>"
            f"<td class='p393-short' colspan='3'>Not ranked yet "
            f"<span class='p393-short-what'>{_short(conn, pilot)}</span></td></tr>")

    body = []
    if found:
        body.append("<tr class='group'><th colspan='5' scope='rowgroup'>Found</th></tr>")
        for pilot in found:
            cell = field["board"].get(pilot)
            body.append(row(cell, "p393-pin") if cell is not None else unranked(pilot))
        body.append(f"<tr class='group'><th colspan='5' scope='rowgroup'>All {places} "
                    "ranked players</th></tr>")
    body += [row(cell, "p393-hit" if cell.pilot in found else "") for cell in cells]
    table = (
        f"<div class='standings p393-ladder' style='--places:{places}'>"
        "<table class='data-table'><thead><tr><th class='num quiet'>#</th><th>Player</th>"
        "<th class='num'>Major events</th><th class='num'>Field beaten</th>"
        "<th class='num quiet'><span class='rank-ends' aria-hidden='true'><span>1st</span>"
        f"<span>{_ordinal(places)}</span></span><span class='rank-numbers'>Could be</span>"
        f"</th></tr></thead><tbody>{''.join(body)}</tbody></table></div>")
    head = _heading("Standings", (
        parts.caption(
            "{}, best first. The tick is a player's rank and the bar is where it could "
            "sit, so read the leading group as a group, not as a 1-2-3.",
            f"All {places} ranked players")
        + _eligible(conn)))
    return f"<div class='insight-card'>{head}{table}</div>"


# --- c: your place -----------------------------------------------------------------------


def _c(conn, found: list[str], names: dict[str, str], pages) -> str:
    field = _field(conn)
    cells = _cells(conn)
    places = len(cells)

    strips = []
    for pilot in found:
        cell = field["board"].get(pilot)
        name = pages.link("pilot", pilot, names[pilot])
        if cell is None:
            strips.append(
                f"<div class='p393-place'><div class='p393-place-name'>{name}</div>"
                "<div class='p393-place-rank'>Not ranked yet</div>"
                f"<div class='p393-place-short'>{_short(conn, pilot)}</div></div>")
            continue
        strips.append(
            f"<div class='p393-place'><div class='p393-place-name'>{name}</div>"
            f"<div class='p393-place-rank'><span class='p392-rank-n'>{_ordinal(cell.rank)}"
            f"</span> of {places} ranked players</div>"
            f"<div class='p393-place-track'><span>1st</span>{_track(cell)}"
            f"<span>{_ordinal(places)}</span></div>"
            f"<div class='p393-place-majors'>{_majors(cell.majors)}</div></div>")
    asked = (parts.caption("The tick is a player's rank and the bar is where it could sit.")
             if any(pilot in field["board"] for pilot in found)
             else "" if found
             else parts.caption("Find a player above to see where they stand."))
    standing = (
        f"<div class='insight-card'>{_heading('Standing', asked + _eligible(conn))}"
        + (f"<div class='p393-places standings' style='--places:{places}'>"
           f"{''.join(strips)}</div>" if strips else "")
        + "</div>")

    # The leading group: every player whose range reaches first place, as a group.
    # No rank, no tick and no order but the alphabet: the bars start at the same end.
    leaders = sorted((cell for cell in cells if cell.rank_low == 1),
                     key=lambda cell: names[cell.pilot].casefold())
    tiles = "".join(
        "<div class='tile'>"
        f"<div class='p393-lead-name'>{pages.link('pilot', cell.pilot, names[cell.pilot])}</div>"
        f"<span class='rank-track' role='img' aria-label='{_said(cell)}' "
        f"style='--low:{cell.rank_low};--high:{cell.rank_high}'>"
        "<span class='rank-bar'></span></span>"
        f"<div class='tile-note'>1st to {_ordinal(cell.rank_high)} · "
        f"{_majors(cell.majors)}</div></div>"
        for cell in leaders)
    group = (
        "<div class='insight-card'>"
        + _heading("Leading group", parts.caption(
            "{} could each be first on this record. Read them as a group, not as a "
            "1-2-3: they are in alphabetical order.",
            f"{_spelled_count(len(leaders))} players"))
        + f"<div class='p393-leaders standings' style='--places:{places}'>{tiles}</div></div>")
    return standing + group


def _spelled_count(n: int) -> str:
    words = ["No", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten"]
    return words[n] if n < len(words) else str(n)


# --- what the app's own page is handed ---------------------------------------------------

_LEDES = {
    "a": "The players of the biggest events, in the groups the record can tell apart.",
    "b": "Every ranked player of the biggest events, and how far each rank could move.",
    "c": "Where a player stands among the players of the biggest events.",
}


def ledes() -> gr.HTML:
    """The tab's first line under each variant. Today's is the app's own, kept for
    the today view: its second half describes the chart #396 removes."""
    return gr.HTML(
        "".join(_shown(key, f"<p class='t-lede'>{html.escape(line)}</p>")
                for key, line in _LEDES.items()),
        padding=False,
    )


def tab(catalogue, pilots: list[tuple[str, str]], names: dict[str, str], pages) -> None:
    """The finder and the standings under each variant, as blocks of the tab being
    built. Drawn again on every find: the board is 169 rows, and this is a prototype."""

    def render(found) -> str:
        found = [pilot for pilot in (found or []) if pilot in names]
        return "".join(_shown(key, draw(catalogue, found, names, pages))
                       for key, draw in (("a", _a), ("b", _b), ("c", _c)))

    with gr.Group(elem_classes="control-panel p393 p393-a p393-b p393-c"):
        find = gr.Dropdown(
            choices=pilots, value=[], multiselect=True, max_choices=FIND_LIMIT,
            label=f"Find players (up to {_spelled_count(FIND_LIMIT).lower()})",
            elem_id="p393-find",
        )
        find._skip_api = True
    body = gr.HTML(value=render([]), padding=False)
    find.change(render, inputs=find, outputs=body, show_progress="hidden")

    # The pill's examples: a click on one sets the finder, which draws.
    def example(event: gr.EventData):
        return gr.update(value=[pilot for pilot in event.picks if pilot in names])

    gr.HTML("", visible="hidden", js_on_load=_FIND_JS).click(
        example, outputs=find, show_progress="hidden")


def heads(conn, pilot: str, name: str, descriptor: str, record, pages) -> str:
    """A pilot's page head: #392's pick (its variant c), and under a the same card
    with the pilot's group on a strip of the eight in place of the bar."""
    picked = prototype_392.heads(conn, pilot, name, descriptor, record, pages)
    cell = _field(conn)["board"].get(pilot)
    if cell is None:
        return picked
    groups = _groups(_cells(conn))
    at = _group_of(groups, pilot)
    said = html.escape(
        f"In the group that could be {_ordinal(groups[at][0].rank)}. ", quote=True) + _said(cell)
    grouped = (
        "<div class='p392-standing'>"
        "<div class='p392-eyebrow'>Player leaderboard</div>"
        f"<div class='p392-rank'><span class='p392-rank-n'>{_ordinal(cell.rank)}</span>"
        f" of {len(_cells(conn))} ranked players</div>"
        f"<div class='p393-box-strip' title='{said}'>{_group_strip(groups, at)}</div></div>")
    bare = parts.page_head(name, descriptor, [])
    card = (f"<div class='p392-card'>{grouped}"
            f"{prototype_392._card_boxes(conn, record, pages)}</div>")
    under_a = prototype_392._shown(
        "c", bare.replace("<div class='tiles'></div>", card))
    return _shown("today b c", picked) + _shown("a", under_a)


# --- what is bolted onto the page --------------------------------------------------------


def _page_css() -> str:
    hide = ",\n".join(
        f'html[data-p393="{key}"] .p393:not(.p393-{key})' for key, _ in VARIANTS)
    accent = theme.TOKENS["accent"]
    return prototype_392._page_css() + f"""
{hide} {{ display: none !important; }}
/* Today's own blocks (its lede, the Standings card, the Score over time card) are
   tagged for the today view in `app.py`, so the rule above hides them elsewhere. */
.p393 .caption + .caption {{ color: var(--text-mute); font-size: 13px; margin-top: 0.15rem; }}
.p393 p.t-lede {{ margin: 0 0 0.6rem; }}
/* Wide only: on a phone the panel is a column, where a flex basis is a height. */
@media (min-width: 761px) {{ .control-panel.p393 .block {{ flex: 1 1 22rem; }} }}

/* a: the board as groups of names. */
.p393-groups {{ display: grid; gap: 1.1rem; margin-top: 1rem; }}
.p393-group header {{
  display: flex; align-items: baseline; gap: 0.6rem; margin-bottom: 0.45rem;
  padding-bottom: 0.3rem; border-bottom: 1px solid var(--border);
}}
.p393-group-name {{
  font-family: {theme.DISPLAY_STACK}; font-size: 19px; font-weight: 600; color: var(--text);
}}
.p393-group-n {{ font-size: 13px; color: var(--text-mute); }}
.p393-chips {{ display: flex; flex-wrap: wrap; gap: 0.35rem 0.4rem; }}
.p393-chip {{
  display: inline-flex; padding: 0.2rem 0.6rem; border-radius: 999px;
  border: 1px solid var(--border); background: var(--surface-2); font-size: 14px;
  line-height: 1.35;
}}
.p393-chip a {{ color: var(--accent-bright); text-decoration: none; }}
.p393-chip.hit {{
  border-color: {accent}; background: {theme._rgba(accent, 0.2)};
  box-shadow: 0 0 0 1px {accent};
}}
.p393-found {{ display: grid; gap: 0.5rem; margin-top: 0.9rem; }}
.p393-you {{
  display: grid; grid-template-columns: minmax(9rem, 1.1fr) minmax(11rem, 1.2fr) minmax(0, 2fr);
  gap: 0.15rem 1.25rem; align-items: center; padding: 0.6rem 0.9rem;
  border: 1px solid {accent}; border-radius: 10px; background: {theme._rgba(accent, 0.08)};
}}
.p393-you-name {{ font-family: {theme.DISPLAY_STACK}; font-size: 18px; font-weight: 600; }}
.p393-you-name a {{ color: var(--accent-bright); text-decoration: none; }}
.p393-you-rank {{ font-size: 15px; color: var(--text-dim); }}
.p393-you-rank b {{
  font-family: {theme.DISPLAY_STACK}; font-size: 24px; font-weight: 600; color: var(--text);
}}
.p393-you-short {{ font-size: 13px; color: var(--text-dim); grid-column: 2; }}
.p393-you-strip {{ grid-column: 3; grid-row: 1 / span 2; min-width: 0; }}
.p393-you-group {{ display: block; font-size: 13px; color: var(--text-dim); margin-top: 0.3rem; }}
.p393-gstrip {{
  display: flex; align-items: center; gap: 0.6rem; font-size: 12px; color: var(--text-mute);
}}
.p393-gstrip > span {{ color: inherit; }}
.p393-segs {{ flex: 1 1 auto; display: flex; gap: 2px; height: 10px; }}
.p393-seg {{ min-width: 3px; border-radius: 2px; background: var(--border); }}
.p393-seg.lit {{ background: var(--text); }}
.p393-box-strip {{ margin: 0.55rem 0 0.1rem; }}

/* b: every player a row on one scale. */
.p393-ladder {{ margin-top: 0.8rem; }}
/* The bar is what the row is for, so its track takes the room the score left. */
@media (min-width: 761px) {{ .p393-ladder {{ --track: clamp(8rem, 34vw, 30rem); }} }}
.p393-ladder .data-table td {{ padding-top: 0.28rem; padding-bottom: 0.28rem; }}
.p393-ladder tr.p393-pin td, .p393-ladder tr.p393-hit td {{ background: {theme._rgba(accent, 0.16)}; }}
.p393-ladder tr.p393-pin td:first-child, .p393-ladder tr.p393-hit td:first-child {{
  box-shadow: inset 3px 0 0 {accent}; padding-left: 0.5rem;
}}
.p393-ladder td.p393-short {{ color: var(--text-dim); text-align: right; }}
.p393-short-what {{ margin-left: 0.75rem; color: var(--text-mute); }}

/* c: the players found, each a strip on one scale, and the leading group. */
.p393-places {{ display: grid; gap: 0.5rem; margin-top: 0.9rem; --track: 100%; }}
.p393-place {{
  display: grid; grid-template-columns: minmax(9rem, 1.1fr) minmax(12rem, 1.1fr) minmax(0, 2.4fr) auto;
  gap: 0.2rem 1.25rem; align-items: center; padding: 0.65rem 0.9rem 0.7rem;
  border: 1px solid var(--border); border-radius: 12px; background: var(--surface-2);
}}
.p393-place-name {{ font-family: {theme.DISPLAY_STACK}; font-size: 19px; font-weight: 600; }}
.p393-place-name a {{ color: var(--accent-bright); text-decoration: none; }}
.p393-place-rank {{ font-size: 15px; color: var(--text-dim); }}
.p393-place-track {{
  display: flex; align-items: center; gap: 0.6rem; font-size: 12px; color: var(--text-mute);
}}
.p393-place-track > span {{ color: inherit; }}
.p393-place-track .rank-track {{ flex: 1 1 auto; margin: 0; }}
.p393-place-majors {{ font-size: 13px; color: var(--text-mute); white-space: nowrap; }}
.p393-place-short {{ font-size: 13px; color: var(--text-mute); grid-column: 3 / -1; }}
.p393-leaders {{
  display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 0.6rem;
  margin-top: 0.9rem; --track: 100%;
}}
.p393-leaders .tile {{ background: var(--surface-2); }}
.p393-lead-name {{
  font-family: {theme.DISPLAY_STACK}; font-size: 18px; font-weight: 600; line-height: 1.25;
  overflow-wrap: anywhere; min-height: 2.5em;
}}
.p393-lead-name a {{ color: var(--accent-bright); text-decoration: none; }}
.p393-leaders .rank-track {{ display: block; margin: 0.45rem 0 0.4rem; }}
@media (max-width: 1100px) {{
  .p393-leaders {{ grid-template-columns: repeat(3, minmax(0, 1fr)); }}
}}
@media (max-width: 760px) {{
  .p393-you, .p393-place {{ grid-template-columns: minmax(0, 1fr); gap: 0.25rem; }}
  .p393-you-short, .p393-you-strip, .p393-place-short {{ grid-column: 1; grid-row: auto; }}
  .p393-leaders {{ grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.5rem; }}
  .p393-lead-name {{ font-size: 16px; }}
  .p393-chip {{ font-size: 13px; padding: 0.15rem 0.5rem; }}
  .p393-ladder th:nth-child(4), .p393-ladder td:nth-child(4) {{ display: none; }}
}}
"""


# The hidden block that answers a click on one of the pill's examples.
_FIND_JS = """
document.addEventListener('click', (event) => {
  const pick = event.target.closest('[data-p393-find]');
  if (!pick) return;
  event.preventDefault();
  trigger('click', {picks: JSON.parse(pick.dataset.p393Find)});
});
"""


_PAGE_JS = """
() => {
  const VARIANTS = __VARIANTS__;
  const EXAMPLES = __EXAMPLES__;
  const url = new URL(location.href);
  let at = VARIANTS.findIndex((v) => v[0] === url.searchParams.get("variant"));
  if (at < 0) at = 1;
  // The pilot page under every variant here is the one #392 picked.
  document.documentElement.dataset.p392 = "c";
  const bar = document.createElement("div");
  bar.id = "proto-bar";
  const prev = document.createElement("button"); prev.textContent = "\\u2190";
  const label = document.createElement("span");
  const next = document.createElement("button"); next.textContent = "\\u2192";
  bar.append(prev, label, next);
  const sep = document.createElement("span"); sep.className = "sep"; bar.append(sep);
  const say = document.createElement("span"); say.textContent = "find:"; bar.append(say);
  const board = () => [...document.querySelectorAll("[role=tablist] [role=tab]")]
    .find((tab) => tab.textContent.trim() === "Player leaderboard");
  for (const [text, title, keys] of EXAMPLES) {
    const pick = document.createElement("a");
    pick.href = "#"; pick.dataset.p393Find = JSON.stringify(keys);
    pick.textContent = text; pick.title = title;
    pick.addEventListener("click", () => board().click());
    bar.append(pick);
  }
  document.body.append(bar);
  function apply() {
    const [key, name] = VARIANTS[at];
    document.documentElement.dataset.p393 = key;
    url.searchParams.set("variant", key);
    history.replaceState(null, "", url);
    label.textContent = "#393 \\u00b7 " + (key === "today" ? "" : key.toUpperCase() + " ") + name;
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
  // The prototype opens on the tab it is about, once the tabs are in the page.
  let tries = 0;
  const open = setInterval(() => {
    if (board()) { board().click(); clearInterval(open); }
    else if (++tries > 40) clearInterval(open);
  }, 100);

  // A dot, or a step along the dots, shows that event's facts in the panel (#391),
  // on the pilot's page a found name opens.
  function pick(card, dot) {
    const dots = [...card.querySelectorAll(".p391-dot")];
    dots.forEach((other) => other.classList.toggle("picked", other === dot));
    card.querySelectorAll(".p391-panel .p391-facts").forEach((facts) => {
      facts.hidden = facts.dataset.deck !== dot.dataset.deck;
    });
    const now = dots.indexOf(dot);
    card.querySelector(".p391-at").textContent = (now + 1) + " of " + dots.length;
    const [older, newer] = card.querySelectorAll(".p391-step button");
    older.disabled = now === 0; newer.disabled = now === dots.length - 1;
  }
  document.addEventListener("click", (event) => {
    const card = event.target.closest(".p391-finishes");
    if (!card) return;
    const dot = event.target.closest(".p391-dot");
    if (dot) return pick(card, dot);
    const stepper = event.target.closest(".p391-step button");
    if (!stepper) return;
    const dots = [...card.querySelectorAll(".p391-dot")];
    const now = dots.findIndex((other) => other.classList.contains("picked"));
    const to = dots[now + Number(stepper.dataset.step)];
    if (to) pick(card, to);
  });
}
"""


def _examples(db: Path) -> list[tuple[str, str, list[str]]]:
    """A player for each state the issue asks to be shown: the top of the board, a
    rank between 51 and 169 (the 94th, #392's 33-event example), and a pilot who is
    not ranked, three ways (three major events of the five, five but one recent,
    and none). The first by key in each case. Then the first three at once, and none."""
    conn = open_for_reading(db)
    field = _field(conn)
    cells = _cells(conn)
    need = trends.MIN_CAREER_MAJORS
    unranked = sorted(pilot for pilot in field["held"] if pilot not in field["board"])
    every = sorted(pilot for (pilot,) in rows(conn.execute("MATCH (p:Pilot) RETURN p.pilot")))
    three = next(pilot for pilot in unranked if field["held"][pilot][0] == 3)
    stale = next(pilot for pilot in unranked if field["held"][pilot][0] >= need)
    none = next(pilot for pilot in every if pilot not in field["held"])
    top, mid = cells[0].pilot, cells[93].pilot
    return [
        ("1st", "The top of the board", [top]),
        ("94th", "A player ranked between 51 and 169", [mid]),
        ("3 of 5", "Not ranked: three major events of the five", [three]),
        ("not recent", "Not ranked: five major events, short on recent ones", [stale]),
        ("0 of 5", "Not ranked: no major event on record", [none]),
        ("three", "The 1st, the 94th and the 3 of 5 at once", [top, mid, three]),
        ("none", "Nobody found", []),
    ]


def main() -> None:
    from graph7ph import app

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=Path("data/graph"))
    args = parser.parse_args()

    kwargs = app.launch_kwargs()
    kwargs["css"] += _page_css()
    kwargs["js"] = (_PAGE_JS
                    .replace("__VARIANTS__", json.dumps(VARIANTS))
                    .replace("__EXAMPLES__", json.dumps(_examples(args.db))))
    app.build_app(args.db).launch(**kwargs)


if __name__ == "__main__":
    main()
