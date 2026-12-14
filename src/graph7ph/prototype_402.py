"""PROTOTYPE for issue #402. Throwaway: no tests, never merged into main.

The question: a deck builder asks "what do decks with this card also run?" and "do
these two cards belong together?". What should answer it, in place of a fan of dots
beside the list that holds every number, whose top is the format's staples?
Three variants of the Cards tab's "Co-occurrence" view, on the real app and the
real record, switched by ``?variant=`` and by the pill at the foot of the page.

    GRADIO_SERVER_PORT=7402 uv run python -m graph7ph.prototype_402 --db data/graph

The pill's three buttons draw a staple, a narrower card and a pair.

One figure is new in all three, and it is what tells a card's own company from the
staples: beside the share of the picked card's decks running a card, the share of
every *other* deck running it. Force of Will is in 92% of Snapcaster Mage's decks
and 27% of the rest. Scalding Tarn is in 99% and 69%. Both values are kept, never
only the gap (ruled 2026-11-17).

For that comparison to be like with like, every variant counts a deck as running a
card in either board, as the two-card view already does. Today's one-card view
counts the two only in the same board (``query._cooccurrence_partners``), which is
what its FAQ entry has to explain. A pick would have to rule on that.

- ``today``: the page as it is on main. The graph with its "Played with" list, the
  adoption chart, and for a pair the tiles and the "Co-occurrence by year" table.
Every variant opens with one line of the list read out, which names both sides:
"Stoneforge Mystic is in 94% of the 33 decks with Kaldra Compleat, and in 5% of the
6,772 decks without it." The first look (2026-12-15) had "Its decks" and "Other
decks" for headings and a bar with a tick for the two shares, and the owner could
read neither, nor the map's x axis.

- ``a`` Table: leads with the ranking. The table is the card: one number a column,
  the two shares under headings that name their side ("With Kaldra Compleat",
  "Without Kaldra Compleat") and drawn as two bars in the headings' colours,
  listed by how much more often the card is beside the picked one than elsewhere.
  A heading sorts. "Cards to show" and "Filter out lands" work as today. A pair
  keeps its four tiles and its by-year table, and each "Of X's decks" tile gains
  the other card's share of the rest of the decks.
- ``b`` Map: leads with the shape. Every card that a tenth of either side runs is a
  dot: across by its share of the decks without the picked card, up by its share
  of the decks with it. Each axis names its decks and three corners say what a
  card there is. On the diagonal a card is as common beside it as anywhere, so the
  staples sit along it and the card's own company stands above it. The five
  furthest above take a hue and a name, the rest are grey; a dot, or the step,
  shows its counts. A pair has ``a``'s four tiles (the owner's word, 2026-12-15),
  and its by-year table with each share drawn as a bar.
- ``c`` Decklist: leads with the deck. Every card in half or more of the picked
  card's decks, set as a deck builder reads a list: by card type, lands last, each
  line with its decks together and the two shares. The lands filter takes the
  lands' group out. A pair is as in ``a``.

Held in all three: each share with its counts, the base said once in the caption;
both sides of a pair stated under their own card; the lands filter; each card's
name the way to its page. The adoption card is left as it is: #407 owns it.

How it is bolted on: ``app.py`` imports this module, gives the co-occurrence view
one more block for the variants' markup, and marks today's cards so the page can
fold them. Each of those lines is marked ``PROTOTYPE #402``.
"""

import argparse
import html
import json
from dataclasses import dataclass
from pathlib import Path

from graph7ph import numfmt, palette, parts, theme
from graph7ph.db import rows

VARIANTS = [("today", "Today"), ("a", "Table"), ("b", "Map"), ("c", "Decklist")]

# How many cards take a hue and a name on the map, as on a pilot's page (#419).
HUES = 5
NEUTRAL = theme.TOKENS["text-mute"]
BAR_HUE = palette.CATEGORICAL[0]

# The map draws a card that this share of either side runs.
MAP_FLOOR = 0.10
# The decklist holds a card that this share of the picked card's decks runs.
LIST_FLOOR = 0.5
# The decklist's groups, in the order a list is read. A type not named here goes
# before the lands.
TYPES = ["Creatures", "Planeswalkers", "Instants", "Sorceries", "Artifacts",
         "Enchantments"]
LANDS = "Lands"

# The pill's examples: what each is shown for, the card, and the second card.
EXAMPLES = [("staple", "thoughtseize", ""), ("narrow", "kaldra compleat", ""),
            ("pair", "snapcaster mage", "lightning bolt")]


def _app():
    # Imported late: `app` imports this module at load.
    from graph7ph import app
    return app


# --- the figures ----------------------------------------------------------------------


@dataclass(frozen=True)
class Partner:
    """A card beside the subject (one card's decks, or the decks running two): the
    subject's decks running it, of how many, and the other decks running it, of
    how many."""

    canon: str
    name: str
    type: str
    shared: int
    decks: int
    rest: int
    others: int

    @property
    def beside(self) -> float:
        return self.shared / self.decks

    @property
    def elsewhere(self) -> float:
        return self.rest / self.others if self.others else 0.0

    @property
    def gap(self) -> float:
        return self.beside - self.elsewhere


_RECORD: tuple[int, dict[str, tuple[str, str, int]]] | None = None


def _record(conn) -> tuple[int, dict[str, tuple[str, str, int]]]:
    """Every deck on record, and each card's name, type and decks. Read once."""
    global _RECORD
    if _RECORD is None:
        total = next(rows(conn.execute(
            "MATCH (d:Deck)-[:CONTAINS]->(:Card) RETURN count(DISTINCT d)")))[0]
        _RECORD = total, {
            canon: (name, kind, decks) for canon, name, kind, decks in rows(conn.execute(
                """MATCH (c:Card)<-[:CONTAINS]-(d:Deck)
                   RETURN c.canon, c.name, c.type, count(DISTINCT d)"""))}
    return _RECORD


def partners(conn, canon: str, canon2: str | None) -> tuple[int, list[Partner]]:
    """The subject's decks, and every other card on record against them, furthest
    above its share of the other decks first. A deck runs a card in either board."""
    total, cards = _record(conn)
    if canon2:
        subject = next(rows(conn.execute(
            """MATCH (a:Card {canon: $a})<-[:CONTAINS]-(d:Deck)-[:CONTAINS]->(b:Card {canon: $b})
               RETURN count(DISTINCT d)""", {"a": canon, "b": canon2})))[0]
        found = conn.execute(
            """MATCH (a:Card {canon: $a})<-[:CONTAINS]-(d:Deck)-[:CONTAINS]->(b:Card {canon: $b})
               MATCH (d)-[:CONTAINS]->(o:Card)
               WITH o, count(DISTINCT d) AS shared RETURN o.canon, shared""",
            {"a": canon, "b": canon2})
    else:
        subject = cards[canon][2]
        found = conn.execute(
            """MATCH (:Card {canon: $a})<-[:CONTAINS]-(d:Deck)-[:CONTAINS]->(o:Card)
               WITH o, count(DISTINCT d) AS shared RETURN o.canon, shared""", {"a": canon})
    if not subject:
        return 0, []
    shared = dict(rows(found))
    listed = [
        Partner(key, name, kind, shared.get(key, 0), subject,
                decks - shared.get(key, 0), total - subject)
        for key, (name, kind, decks) in cards.items() if key not in (canon, canon2)]
    listed.sort(key=lambda p: (-p.gap, -p.shared, p.name, p.canon))
    return subject, listed


# --- shared markup --------------------------------------------------------------------


def _shown(variants: str, body: str) -> str:
    """``body`` on show under the named variants (space separated) and no other."""
    classes = " ".join(f"p402-{key}" for key in variants.split())
    return f"<div class='p402 {classes}'>{body}</div>"


def _card(body: str) -> str:
    return f"<div class='insight-card'>{body}</div>"


def _title(title: str, *captions: str) -> str:
    return (f"<div class='titled'><div class='t-result-title'>{title}</div>"
            "<a class='measured' href='#faq-cooccurrence'>How this is measured</a></div>"
            + "".join(captions))


def _link(pages, p: Partner) -> str:
    return pages.link("card", p.canon, p.name)


def _bars(share: float, other: float | None = None) -> str:
    """A share as a bar on a 0 to 100% track, and under it a second share as a grey
    bar on the same track."""
    second = f"<b style='--w:{other:.4f}'></b>" if other is not None else ""
    return f"<span class='p402-bars'><i style='--w:{share:.4f}'></i>{second}</span>"


def _words(names: list[str], pair: bool) -> tuple[str, str, str, str]:
    """What the two sides are called: the decks with the subject and the decks
    without, at length and in short. A pair is named by its two cards: "with both"
    read to the owner as the two and the line's own card (2026-12-15)."""
    if pair:
        return (f"With {html.escape(names[0])} and {html.escape(names[1])}",
                "Without the pair", "With the pair", "Without the pair")
    name = html.escape(names[0])
    return f"With {name}", f"Without {name}", "With it", "Without it"


def _example(p: Partner, names: list[str], pair: bool) -> str:
    """How a line is read, said once with a card of the list: its two shares, and
    the decks each is a share of. Kept by the owner's word (2026-12-15), whatever
    #425 cuts of the app's explaining text: "for this occasion the subtitle
    explaining the first row is good"."""
    whose, rest = ((f"{names[0]} and {names[1]}", "decks without the pair") if pair
                   else (names[0], "decks without it"))
    return parts.caption(
        f"{p.name} is in {{}} of the {p.decks:,} decks with {whose}, and in "
        f"{numfmt.share(p.elsewhere)} of the {p.others:,} {rest}.",
        numfmt.share(p.beside))


def _heading(label: str, kind: str, classes: str = "", title: str = "",
             sorted_now: bool = False) -> str:
    return (f"<th{f' class={classes!r}' if classes else ''} data-sort='{kind}' "
            f"data-first='{'low' if kind == 'text' else 'high'}'"
            f"{' aria-sort=' + repr('descending') if sorted_now else ''}"
            f"{f' title={html.escape(title, quote=True)!r}' if title else ''}>"
            f"<button type='button'>{label}</button></th>")


def _cell(key, shown: str, classes: str = "", title: str = "") -> str:
    return (f"<td{f' class={classes!r}' if classes else ''} "
            f"data-v='{html.escape(str(key), quote=True)}'"
            f"{f' title={html.escape(title, quote=True)!r}' if title else ''}>{shown}</td>")


# --- a: the table ---------------------------------------------------------------------


def _table(found: list[Partner], top_n: int, pair: bool, pages, names: list[str]) -> str:
    """The ranking: the cards furthest above their share of the other decks, one
    number a column. Each side is named once over its two columns, with how many
    decks it is ("336 decks with the pair", "6,469 decks without the pair"), and
    under it the decks of it running the line's card and their share. The two
    shares are drawn as two bars in the sides' colours."""
    _, _, with_short, without_short = _words(names, pair)
    listed = found[:top_n]
    first = listed[0]
    # Short, since the sentence over the table names the cards: the owner did not
    # want "a massive column name" (2026-12-15).
    over_with = f"{first.decks:,} decks with {'the pair' if pair else 'it'}"
    over_without = f"{first.others:,} decks without {'the pair' if pair else 'it'}"

    def row(at: int, p: Partner) -> str:
        return (
            f"<tr data-at='{at}'>"
            + _cell(p.name.casefold(), f"{_link(pages, p)}<span class='sub'>"
                    f"{numfmt.count_of(p.shared, p.decks, 'decks')}</span>")
            + _cell(p.shared, f"{p.shared:,}", "num wide-only")
            + _cell(repr(p.beside), numfmt.share(p.beside), "num")
            + _cell(p.rest, f"{p.rest:,}", "num quiet wide-only")
            + _cell(repr(p.elsewhere), numfmt.share(p.elsewhere), "num quiet")
            + _cell(repr(p.gap), numfmt.share_change(p.beside, p.elsewhere), "num")
            + f"<td class='bar'>{_bars(p.beside, p.elsewhere)}</td></tr>")

    def share(short: str) -> str:
        return f"<span class='long'>Share</span><span class='short'>{short}</span>"

    table = (
        "<table class='data-table usage-table p402-table'><thead>"
        "<tr class='over'><th></th>"
        f"<th colspan='2'><span class='p402-sw with'></span>{over_with}</th>"
        f"<th colspan='2'><span class='p402-sw without'></span>{over_without}</th>"
        "<th></th><th class='bar'></th></tr><tr>"
        + _heading("Card", "text")
        + _heading("Run this card", "num", "num wide-only", "Decks of them running this card")
        + _heading(share(with_short), "num", "num", "Run this card, of those decks")
        + _heading("Run this card", "num", "num wide-only", "Decks of them running this card")
        + _heading(share(without_short), "num", "num", "Run this card, of those decks")
        + _heading("Difference", "num", "num", "The first share less the second",
                   sorted_now=True)
        + "<th class='bar'><span class='p402-scale'><span>0%</span><span>50%</span>"
        "<span>100%</span></span></th></tr></thead><tbody>"
        + "".join(row(at, p) for at, p in enumerate(listed))
        + "</tbody></table>")
    return _card("<div class='usage'>"
                 + _title("Played with", _example(first, names, pair))
                 + table + "</div>")


# --- b: the map -----------------------------------------------------------------------


def _map(found: list[Partner], pair: bool, pages, names: list[str]) -> str:
    """Every card a tenth of either side runs, placed by its two shares. The five
    furthest above the diagonal take a hue and a name. Each axis names its decks,
    and three corners say what a card there is."""
    with_, without, _, _ = _words(names, pair)
    drawn = [p for p in found if p.beside >= MAP_FLOOR or p.elsewhere >= MAP_FLOOR]
    hue = dict(zip((p.canon for p in drawn[:HUES]), palette.CATEGORICAL))
    here, away = ("with the pair", "elsewhere") if pair else ("with it", "without it")

    def dot(at: int, p: Partner) -> str:
        said = html.escape(
            f"{p.name}: in {numfmt.share(p.beside)} of decks {here}, "
            f"{numfmt.share(p.elsewhere)} {away}", quote=True)
        return (
            f"<button type='button' class='p402-dot{' named' if p.canon in hue else ''}"
            f"{' picked' if at == 0 else ''}' data-at='{at}' title='{said}' "
            f"aria-label='{said}' style='--x:{p.elsewhere:.4f};--y:{p.beside:.4f};"
            f"--c:{hue.get(p.canon, NEUTRAL)}'></button>")

    def facts(at: int, p: Partner) -> str:
        return (
            f"<div class='fin-facts' data-at='{at}'{'' if at == 0 else ' hidden'}>"
            f"<div class='node-name'>{_link(pages, p)}</div><dl class='facts'>"
            f"<dt>Type</dt><dd>{html.escape(p.type)}</dd>"
            f"<dt>{with_}</dt><dd>{numfmt.share(p.beside)} "
            f"<span class='base'>({numfmt.count_of(p.shared, p.decks, 'decks')})</span></dd>"
            f"<dt>{without}</dt><dd>{numfmt.share(p.elsewhere)} "
            f"<span class='base'>({numfmt.count_of(p.rest, p.others, 'decks')})</span></dd>"
            f"<dt>Difference</dt><dd>{numfmt.share_change(p.beside, p.elsewhere)}</dd>"
            "</dl></div>")

    chips = "".join(
        f"<span class='key-chip'><span class='key-dot' style='background:{hue[p.canon]}'>"
        f"</span>{html.escape(p.name)}</span>" for p in drawn[:HUES])
    if drawn[HUES:]:
        chips += (f"<span class='key-chip'><span class='key-dot' style='background:{NEUTRAL}'>"
                  f"</span>{_app()._counted(len(drawn[HUES:]), 'other')}</span>")
    ticks = ((0, "0%"), (0.25, "25%"), (0.5, "50%"), (0.75, "75%"), (1, "100%"))
    grid = "".join(f"<span class='p402-gx' style='--x:{x}'></span>"
                   f"<span class='p402-gy' style='--y:{x}'></span>" for x, _ in ticks[1:])
    n = len(drawn)
    return _card(
        _title("Played with", _example(drawn[0], names, pair))
        + f"<div class='finishes p402-map' data-n='{n}' data-now='0'><div>"
        f"<div class='key-chips'>{chips}</div><div class='p402-chart'>"
        f"<div class='fin-ytitle'>Share of decks {with_[0].lower() + with_[1:]}</div>"
        f"<div class='p402-corners'><span>Common {here}, rare {away}</span>"
        "<span>Common everywhere</span></div>"
        "<div class='p402-plot'>"
        + "".join(f"<span class='p402-ty' style='--y:{y}'>{label}</span>" for y, label in ticks)
        + grid
        + "<svg viewBox='0 0 100 100' preserveAspectRatio='none' aria-hidden='true'>"
        "<line x1='0' y1='100' x2='100' y2='0'/></svg>"
        f"<span class='p402-corner'>Common {away}, rare {here}</span>"
        # The named dots last, so they are drawn over the grey ones.
        + "".join(dot(at, p) for at, p in reversed(list(enumerate(drawn))))
        + "</div><div class='p402-xaxis'>"
        + "".join(f"<span style='--x:{x}'>{label}</span>" for x, label in ticks)
        + "</div><div class='fin-xtitle'>Share of "
        + f"decks {without[0].lower() + without[1:]}"
        + "</div></div></div>"
        "<aside class='fin-panel'><div class='panel-eyebrow'>Selected</div>"
        + "".join(facts(at, p) for at, p in enumerate(drawn))
        + "<div class='fin-step'><button type='button' data-step='-1' disabled>"
        f"‹ Previous</button><span class='fin-at'>1 of {n:,}</span>"
        f"<button type='button' data-step='1'{' disabled' if n == 1 else ''}>"
        "Next ›</button></div></aside></div>")


def _years(names: list[str], together, series) -> str:
    """``b``, for a pair: the "Co-occurrence by year" table with each share drawn.
    The figures and the caption are today's (``app._pair_years_card``)."""
    def side(both: int, own: int) -> str:
        if not own:
            return "<td class='num'>No decks</td><td class='bar'></td>"
        return (f"<td class='num'>"
                f"{parts.with_base(numfmt.share(both / own), numfmt.count_of(both, own))}"
                f"</td><td class='bar'>{_bars(both / own)}</td>")

    body = "".join(
        f"<tr><td>{both.year}</td>"
        + "".join(side(both.count, s.cells[at].count) for _, s in series) + "</tr>"
        for at, both in enumerate(together.cells))
    head = "".join(f"<th class='num'>Of {html.escape(name)}'s decks</th><th class='bar'></th>"
                   for name in names)
    return _card(
        parts.card_head("Co-occurrence by year", parts.caption(
            "Each figure is the share of that card's decks in the year that also run "
            "the other."))
        + f"<table class='data-table p402-years'><thead><tr><th>Year</th>{head}</tr></thead>"
        f"<tbody>{body}</tbody></table>")


# --- c: the decklist ------------------------------------------------------------------


def _decklist(subject: int, found: list[Partner], pair: bool, pages,
              names: list[str]) -> str:
    """The deck around the subject: every card in half its decks or more, by type,
    lands last. The lands' group is what the lands filter takes out."""
    _, _, with_, without = _words(names, pair)
    held = sorted((p for p in found if p.beside >= LIST_FLOOR),
                  key=lambda p: (-p.shared, p.name, p.canon))
    if not held:
        return _card(_title("Played with") + _app()._state_message(
            "No card is in half of these decks."))
    order = TYPES + sorted({p.type for p in held} - set(TYPES) - {LANDS}) + [LANDS]

    def group(kind: str) -> str:
        lines = [p for p in held if p.type == kind]
        if not lines:
            return ""
        body = "".join(
            f"<tr><td>{_link(pages, p)}</td><td class='num'>{p.shared:,}</td>"
            f"<td class='num' title='{numfmt.count_of(p.shared, p.decks, 'decks')}'>"
            f"{numfmt.share(p.beside)}</td>"
            f"<td class='num quiet' title='{numfmt.count_of(p.rest, p.others, 'decks')}'>"
            f"{numfmt.share(p.elsewhere)}</td></tr>" for p in lines)
        return (
            f"<table class='data-table p402-group{' lands' if kind == LANDS else ''}'>"
            f"<thead><tr><th>{html.escape(kind)} <span class='n'>{len(lines)}</span></th>"
            "<th class='num' title='Decks running this card too'>Decks</th>"
            f"<th class='num'>{with_}</th><th class='num'>{without}</th></tr></thead>"
            f"<tbody>{body}</tbody></table>")

    said = parts.caption(
        f"{{}} are in half or more of the {subject:,} decks with "
        f"{f'{names[0]} and {names[1]}' if pair else names[0]}.", _app()._counted(len(held), "card"))
    # The example is a card of the list: the one furthest above its other share.
    return _card(_title("Played with", said, _example(min(held, key=found.index), names, pair))
                 + f"<div class='p402-list'>{''.join(group(kind) for kind in order)}</div>")


# --- what the page is handed ------------------------------------------------------------


def pair_head(names: list[str], descriptor: str, today: list, together, series) -> str:
    """A pair's head, once for each set of tiles. The variants: today's four, each
    "Of X's decks" tile with the other card's share of the rest of the decks (``b``
    had two tiles and a "Together" card: the owner asked for ``a``'s tiles there,
    2026-12-15)."""
    name = f"{names[0]} and {names[1]}"
    both = sum(cell.count for cell in together.cells)
    total = sum(cell.year_total for cell in together.cells)
    own = [sum(cell.count for cell in s.cells) for _, s in series]
    told = list(today[:2])
    for side in (0, 1):
        mine, other = own[side], own[1 - side]
        if not mine:
            told.append(today[2 + side])
            continue
        rest = (other - both) / (total - mine) if total > mine else 0.0
        told.append(parts.Tile(
            f"Of {names[side]}'s decks", numfmt.share(both / mine),
            f"{numfmt.count_of(both, mine)} run both. {numfmt.share(rest)} of the "
            f"other decks run {names[1 - side]}."))
    return (_shown("today", parts.page_head(name, descriptor, today))
            + _shown("a b c", parts.page_head(name, descriptor, told)))


def cards(conn, canon: str, canon2: str | None, top_n: int, drop_lands: bool,
          pages, names: list[str], together=None, series=None) -> str:
    """The co-occurrence view's variants for one draw, each under its own key."""
    canon2 = canon2 if canon2 and canon2 != canon else None
    subject, found = partners(conn, canon, canon2)
    if drop_lands:
        found = [p for p in found if p.type != LANDS]
    if not subject or not found:
        return _shown("a b c", _card(_title("Played with") + _app()._state_message(
            "No deck runs both." if canon2 else "No deck runs it.")))
    pair = canon2 is not None
    return (
        _shown("a", _table(found, top_n, pair, pages, names))
        + _shown("b", _map(found, pair, pages, names)
                 + (_years(names, together, series) if pair else ""))
        + _shown("c", _decklist(subject, found, pair, pages, names)))


# The hidden block that answers a click on one of the pill's examples: it hands the
# cards' keys to the app, which sets the pickers, and the pickers draw.
PICK_JS = """
document.addEventListener('click', (event) => {
  const link = event.target.closest('a[data-p402]');
  if (!link) return;
  event.preventDefault();
  const tab = [...document.querySelectorAll('[role=tablist] [role=tab]')]
    .find((tab) => tab.textContent.trim() === 'Cards');
  if (tab.getAttribute('aria-selected') !== 'true') tab.click();
  trigger('click', {card: link.dataset.p402, second: link.dataset.second});
});
"""


# --- what is bolted onto the page -----------------------------------------------------


def _page_css() -> str:
    keys = [key for key, _ in VARIANTS]
    hide = ",\n".join(f'html[data-p402="{key}"] .p402:not(.p402-{key})' for key in keys)
    # One of the page's own cards that is not on show keeps its width and gives up
    # its height, so the graph in it is drawn at the size it is shown at.
    fold = ",\n".join(f'html[data-p402="{key}"] .p402g:not(.p402-{key})' for key in keys)
    stack = theme.GRAPH_STACK_PX
    return f"""
{hide} {{ display: none !important; }}
{fold} {{
  height: 0 !important; min-height: 0 !important; overflow: hidden !important;
  visibility: hidden !important; padding: 0 !important; margin: 0 !important;
  border: 0 !important;
}}
/* "Cards to show" is the table's and today's: the map and the decklist each list
   by a floor of their own. */
html[data-p402="b"] .p402-topn, html[data-p402="c"] .p402-topn {{ display: none !important; }}
.p402 a[data-opens] {{ color: var(--accent-bright); text-decoration: none; }}
.p402 a[data-opens]:hover {{ text-decoration: underline; }}
.p402 .titled + .caption {{ margin-bottom: 0.2rem; }}
/* The space under a variant's card is the wrapper's padding: the block Gradio sets
   it in is as tall as its content box, so the card's own margin fell outside it. */
.p402 > .insight-card {{ margin-bottom: 0; }}
.p402 > .insight-card + .insight-card {{ margin-top: 1.25rem; }}
.p402:has(> .insight-card) {{ padding-bottom: 1.25rem; }}

/* A share as a bar on a track from 0 to 100%, and a second share under it in
   grey. A heading wears its bar's colour. */
.p402-bars {{
  display: grid; gap: 2px; padding: 2px 0; border-radius: 2px; background: var(--surface-2);
}}
.p402-bars i, .p402-bars b {{
  display: block; height: 7px; width: calc(var(--w) * 100%); min-width: 2px;
  border-radius: 2px;
}}
.p402-bars i {{ background: {BAR_HUE}; }}
.p402-bars b {{ background: {NEUTRAL}; }}
.p402-sw {{
  display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 0.35rem;
  background: {BAR_HUE};
}}
.p402-sw.without {{ background: var(--text-mute); }}
.p402 .short {{ display: none; }}
.p402 .caption + .caption {{ margin-top: 0.15rem; }}

/* a: the table. A side is named once over its two columns, with a rule under
   the name as wide as the two. The last column is the two shares drawn, under
   its own scale. */
.p402-table {{ margin-top: 0.7rem; table-layout: auto; }}
.p402-table th.num {{ width: 5.2rem; }}
.p402-table th.num.wide-only {{ width: 7.6rem; }}
.p402-table .over th {{
  text-transform: none; letter-spacing: 0; font-size: 13px; font-weight: 600;
  color: var(--text); text-align: right; white-space: normal; vertical-align: bottom;
  border-bottom: 0; padding-bottom: 0.15rem;
}}
.p402-table .over th[colspan] {{ box-shadow: inset 0 -1px 0 var(--border); }}
.p402-table .bar {{ width: 26%; padding-right: 0; vertical-align: middle; }}
.p402-scale {{
  display: flex; justify-content: space-between; font-weight: 400; letter-spacing: 0;
  font-variant-numeric: tabular-nums;
}}
@media (max-width: 640px) {{
  .p402-table .bar, .p402-table .over, .p402 .long {{ display: none; }}
  .p402 .short {{ display: inline; }}
  .p402-table th.num, .p402-table th.num:nth-child(n) {{
    width: 4.3rem; letter-spacing: 0; white-space: normal;
  }}
  .p402-table th.num:nth-child(6) {{ width: 5.4rem; }}
  .p402-table th button {{ text-align: right; white-space: normal; }}
}}

/* b: the map. The plot takes its side of the card, and is square where that is
   narrower than it is tall. */
.p402-map .key-chips {{ margin-bottom: 0.9rem; }}
.p402-chart {{ padding-left: 2.6rem; padding-right: 10px; }}
.p402-chart .fin-ytitle {{ margin: 0 0 0.7rem -2.6rem; }}
.p402-plot {{
  position: relative; isolation: isolate; aspect-ratio: 1; max-height: 440px; width: 100%;
  border-left: 1px solid var(--text-mute); border-bottom: 1px solid var(--text-mute);
}}
.p402-plot svg {{ position: absolute; inset: 0; width: 100%; height: 100%; z-index: -1; }}
.p402-plot line {{
  stroke: var(--text-mute); stroke-width: 1; stroke-dasharray: 5 4;
  vector-effect: non-scaling-stroke;
}}
.p402-gx, .p402-gy {{ position: absolute; z-index: -2; }}
.p402-gx {{ top: 0; bottom: 0; left: calc(var(--x) * 100%); border-left: 1px dotted var(--border); }}
.p402-gy {{ left: 0; right: 0; bottom: calc(var(--y) * 100%); border-top: 1px dotted var(--border); }}
.p402-ty {{
  position: absolute; right: calc(100% + 8px); bottom: calc(var(--y) * 100%);
  transform: translateY(50%); font-size: 12px; color: var(--text-mute);
  font-variant-numeric: tabular-nums;
}}
/* What a card in a corner is: two over the plot, one inside its foot. */
.p402-corners {{
  display: flex; justify-content: space-between; gap: 1rem; margin-bottom: 0.3rem;
  font-size: 12px; color: var(--text-dim);
}}
.p402-corners span:last-child {{ text-align: right; }}
.p402-corner {{
  position: absolute; right: 10px; bottom: 8px; z-index: -1; text-align: right;
  font-size: 12px; color: var(--text-dim);
}}
.p402-dot {{
  position: absolute; left: calc(var(--x) * 100% - var(--d) / 2);
  bottom: calc(var(--y) * 100% - var(--d) / 2);
  --d: 8px; width: var(--d); height: var(--d); min-width: 0; margin: 0; padding: 0;
  border: 1px solid var(--surface); border-radius: 999px; cursor: pointer;
  background: var(--c); opacity: 0.6; box-shadow: var(--ring, none);
}}
.p402-dot.named {{ --d: 13px; opacity: 1; z-index: 1; }}
.p402-dot:hover {{ --ring: 0 0 0 2px var(--surface), 0 0 0 3px var(--text-mute); opacity: 1; }}
.p402-dot.picked {{
  --ring: 0 0 0 2px var(--surface), 0 0 0 4px var(--text); opacity: 1; z-index: 2;
}}
.p402-xaxis {{ position: relative; height: 1.5rem; }}
.p402-xaxis span {{
  position: absolute; top: 0.35rem; left: calc(var(--x) * 100%); transform: translateX(-50%);
  font-size: 12px; color: var(--text-mute); font-variant-numeric: tabular-nums;
}}
.p402-map .facts .base {{ color: var(--text-mute); }}
@media (max-width: {stack}px) {{
  .p402-chart {{ padding-right: 14px; }}
}}

/* b, for a pair: the by-year table. A share, then the share drawn. */
.p402-years {{ margin-top: 0.4rem; }}
.p402-years :is(th, td):first-child {{ padding-left: 0; width: 6rem; }}
.p402-years .bar {{ width: 22%; vertical-align: middle; }}
@media (max-width: 640px) {{
  .p402-years .bar {{ display: none; }}
  .p402-years th {{ white-space: normal; letter-spacing: 0; }}
  .p402-years :is(th, td):first-child {{ width: 4.2rem; }}
}}

/* c: the decklist. A group a card type, set in as many columns as fit. */
.p402-list {{ columns: 3 23rem; column-gap: 2.25rem; margin-top: 0.9rem; }}
.p402-group {{ break-inside: avoid; margin: 0 0 1.4rem; table-layout: fixed; }}
.p402-group :is(th, td):first-child {{ padding-left: 0; }}
.p402-group th:first-child {{ color: var(--text); }}
.p402-group th .n {{ color: var(--text-mute); font-weight: 400; margin-left: 0.3rem; }}
.p402-group th.num {{ width: 4.6rem; white-space: normal; letter-spacing: 0.02em; }}
.p402-group td {{ padding-top: 0.3rem; padding-bottom: 0.3rem; }}
@media (max-width: 640px) {{
  .p402-group th.num {{ width: 3.9rem; letter-spacing: 0; }}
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
  const EXAMPLES = __EXAMPLES__;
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
  for (const [text, card, second] of EXAMPLES) {
    const pick = document.createElement("a");
    pick.href = "#"; pick.dataset.p402 = card; pick.dataset.second = second;
    pick.textContent = text;
    bar.append(pick);
  }
  document.body.append(bar);

  // b: a dot, or a step, selects its card: its dot, and its facts.
  function pick(card, now) {
    const n = Number(card.dataset.n);
    card.querySelectorAll(".p402-dot").forEach((dot) =>
      dot.classList.toggle("picked", Number(dot.dataset.at) === now));
    card.querySelectorAll(".fin-facts").forEach((facts) => {
      facts.hidden = Number(facts.dataset.at) !== now;
    });
    card.querySelector(".fin-at").textContent =
      (now + 1).toLocaleString("en") + " of " + n.toLocaleString("en");
    const [before, after] = card.querySelectorAll(".fin-step button");
    before.disabled = now === 0;
    after.disabled = now === n - 1;
    card.dataset.now = now;
  }
  document.addEventListener("click", (event) => {
    const card = event.target.closest(".p402-map");
    if (!card) return;
    const dot = event.target.closest(".p402-dot");
    if (dot) return pick(card, Number(dot.dataset.at));
    const step = event.target.closest(".fin-step button");
    if (step) pick(card, Number(card.dataset.now) + Number(step.dataset.step));
  });

  function apply() {
    const [key, name] = VARIANTS[at];
    document.documentElement.dataset.p402 = key;
    url.searchParams.set("variant", key);
    history.replaceState(null, "", url);
    label.textContent = "#402 \\u00b7 " + (key === "today" ? "" : key.toUpperCase() + " ") + name;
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
                    .replace("__EXAMPLES__", json.dumps(EXAMPLES)))
    app.build_app(args.db).launch(**kwargs)


if __name__ == "__main__":
    main()
