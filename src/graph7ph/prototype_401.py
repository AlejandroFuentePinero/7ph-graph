"""PROTOTYPE for issue #401. Throwaway: no tests, never merged into main.

The question: a deck builder asks "which decks run this card, and how much of each?"
What should answer it, in place of a node-link graph whose values are 41 edge labels
and which the list beside it and the table under it both restate?
Three variants of the Cards tab's "Card overview", on the real app and the real
record, switched by ``?variant=`` and by the pill at the foot of the page.

    GRADIO_SERVER_PORT=7401 uv run python -m graph7ph.prototype_401 --db ../graph-7ph/data/graph

The pill's numbers each draw an example card that many archetypes run.

Each variant leads with a different reading of the question:

- ``today``: the page as it is on main. The graph with its "Archetypes by share"
  list, the adoption chart, then the "Archetypes" table.
- ``a`` Table: leads with every number. The table is the Usage card: the broad
  classes head their archetypes as today, one number a column, and a bar draws
  each share on one 0 to 100% scale. No graph, no panel list. The four tiles stay.
- ``b`` Dots: leads with the shape. One row a broad class, one dot an archetype,
  placed by the share of its decks running the card and sized by how many decks it
  has. The five archetypes holding most of the card's decks take a hue and a name,
  the rest are grey. A dot, or the step, shows that archetype's counts in the
  panel. No graph, no list, no table. The four tiles stay.
- ``c`` Strip: leads with where the card's decks are, in the form a pilot's
  Specialisation card has (#419). A strip cuts the decks running the card by
  archetype, a table gives every archetype its counts and share and sorts on a
  heading, and a box asks the same of the broad classes. The tiles "Decks" and
  "Archetypes running it" become the card's opening lines, so the head keeps the
  two adoption tiles.

- ``d`` Filtered: the owner's shaping of 2026-12-14, after a look at the three.
  The shape of ``c`` with the four tiles of ``a``: no strip, no swatches, and no
  opening lines, since the tiles hold those counts. The table lists an archetype
  with 5 decks running the card or more, or with a quarter of its decks or more
  running it, or holding a tenth or more of the card's decks. The tile still
  counts every archetype. The class box is a pilot's own: the decks running the
  card cut by class, as bars and as a pie of the largest four. The third clause is what a card in few
  decks is listed
  by: without it 3,287 of the 5,610 cards on record (59%) had an empty table,
  and with it none has.

Held in all three: an archetype's share is of its own decks, with both counts; a
deck counts under its primary archetype (ADR 0023); the board control scopes every
figure; a share is ordered unrounded; an archetype's name is the way to its page;
the copy says "broad class". The adoption card is left as it is: #407 owns it.

How it is bolted on: ``app.py`` imports this module, gives the card overview one
more block for the variants' markup, and marks today's two cards so the page can
fold them. Each of those lines is marked ``PROTOTYPE #401``.
"""

import argparse
import html
import json
from dataclasses import dataclass
from pathlib import Path

from graph7ph import numfmt, palette, parts, theme
from graph7ph.db import open_for_reading, rows

VARIANTS = [("today", "Today"), ("a", "Table"), ("b", "Dots"), ("c", "Strip"),
            ("d", "Filtered")]



def _steps(n: int) -> list[str]:
    """``n`` steps of the class violet, from its fullest to its deepest on a pilot's
    card (`palette.CLASS_STEPS`), evenly spaced: the deepest is the one already
    held to 3.2:1 on the card, so a fourth step goes between and not below."""
    ends = [[int(hue[i:i + 2], 16) for i in (1, 3, 5)]
            for hue in (palette.CLASS_STEPS[0], palette.CLASS_STEPS[-1])]
    return ["#{:02x}{:02x}{:02x}".format(
        *(round(a + (b - a) * k / (n - 1)) for a, b in zip(*ends))) for k in range(n)]


# The classes ``d``'s pie names, the largest first: four, and the rest one grey slice
# (the owner's word of 2026-12-14; a pilot's pie names three).
PIE_STEPS = _steps(4)

# What ``d`` lists an archetype for: this many decks running the card, or this
# share of its decks running it, or this share of the card's decks.
FLOOR, QUARTER, TENTH = 5, 0.25, 0.10

# How many archetypes take a hue and a name, as on a pilot's page (#419).
HUES = 5
NEUTRAL = theme.TOKENS["text-mute"]
CLASS_HUE = palette.CLASS_STEPS[0]
BAR_HUE = palette.CATEGORICAL[0]

# The example cards of the pill: what each is shown for, and its name on record.
EXAMPLES = ["Goblin Lackey", "Time Walk", "Kaldra Compleat", "Snapcaster Mage",
            "Thoughtseize"]


def _app():
    # Imported late: `app` imports this module at load.
    from graph7ph import app
    return app


@dataclass(frozen=True)
class Slice:
    """An archetype or a broad class, and how many of its decks run the card."""

    key: str
    name: str
    run: int
    total: int
    klass: str = ""

    @property
    def share(self) -> float:
        return self.run / self.total


def _slices(usage) -> tuple[list[Slice], list[Slice]]:
    """The usage graph as two lists, each by unrounded share, largest first: the
    broad classes, and the archetypes with the class each is drawn under."""
    card = usage.nodes[0]
    names = {node.id: node.label for node in usage.nodes}

    def order(found: list[Slice]) -> list[Slice]:
        return sorted(found, key=lambda s: (-s.share, -s.total, s.name, s.key))

    classes = order([Slice(e.target, names[e.target].capitalize(), e.decks, e.total_decks)
                     for e in usage.edges if e.source == card.id])
    of = {s.key: s.name for s in classes}
    archetypes = order([Slice(e.target, names[e.target], e.decks, e.total_decks, of[e.source])
                        for e in usage.edges if e.source in of])
    return classes, archetypes


def _shown(variants: str, body: str) -> str:
    """``body`` on show under the named variants (space separated) and no other."""
    classes = " ".join(f"p401-{key}" for key in variants.split())
    return f"<div class='p401 {classes}'>{body}</div>"


def _card(body: str) -> str:
    return f"<div class='insight-card'>{body}</div>"


def _title(*captions: str) -> str:
    return ("<div class='titled'><div class='t-result-title'>Usage</div>"
            "<a class='measured' href='#faq-usage'>How this is measured</a></div>"
            + "".join(captions))


def _link(pages, s: Slice) -> str:
    return pages.link("archetype", _app()._keyed(s.key), s.name)


def _bar(share: float, colour: str) -> str:
    return f"<span class='p401-bar'><i style='--w:{share:.4f};--c:{colour}'></i></span>"


def _hues(archetypes: list[Slice]) -> dict[str, str]:
    """A hue for each of the archetypes holding most of the card's decks."""
    most = sorted(archetypes, key=lambda s: (-s.run, -s.share, s.name, s.key))
    return dict(zip((s.key for s in most[:HUES]), palette.CATEGORICAL))


# --- a: the table ---------------------------------------------------------------------


def _table(classes: list[Slice], archetypes: list[Slice], pages) -> str:
    """Every number on screen: a broad class heads its archetypes, and each line is
    the decks running the card, the decks it has, the share, and the share drawn."""
    def cells(s: Slice, colour: str) -> str:
        return (f"<td class='num'>{s.run:,}</td><td class='num quiet'>{s.total:,}</td>"
                f"<td class='num'>{numfmt.share(s.share)}</td>"
                f"<td class='bar'>{_bar(s.share, colour)}</td>")

    body = ""
    for klass in classes:
        body += (f"<tr class='group' style='--w:{klass.share:.4f};--c:{CLASS_HUE}'>"
                 f"<th scope='rowgroup'>{html.escape(klass.name)}</th>"
                 f"{cells(klass, CLASS_HUE)}</tr>")
        body += "".join(
            f"<tr style='--w:{s.share:.4f};--c:{BAR_HUE}'><td>{_link(pages, s)}</td>"
            f"{cells(s, BAR_HUE)}</tr>"
            for s in archetypes if s.klass == klass.name)
    said = ("{} archetype runs it." if len(archetypes) == 1 else
            "{} archetypes run it, listed by the share of their decks that do.")
    return _card(
        _title(parts.caption(said, f"{len(archetypes):,}"))
        + "<table class='data-table p401-table'><thead><tr><th>Archetype</th>"
        "<th class='num' title='Decks of it running the card'>Running it</th>"
        "<th class='num' title='Decks of it on record'>Decks</th>"
        "<th class='num' title='Running it, of its decks'>Share</th>"
        "<th class='bar'><span class='p401-scale'><span>0%</span><span>50%</span>"
        "<span>100%</span></span></th></tr></thead>"
        f"<tbody>{body}</tbody></table>")


# --- b: the dots ----------------------------------------------------------------------


def _dots(classes: list[Slice], archetypes: list[Slice], pages) -> str:
    """One row a broad class, one dot an archetype: across by the share of its decks
    running the card, as large as its decks are many. The page's script stacks the
    dots that would sit on each other, at the width the row is drawn at."""
    hue = _hues(archetypes)
    largest = max(s.total for s in archetypes)
    at = {s.key: i for i, s in enumerate(archetypes)}
    first = max(archetypes, key=lambda s: (s.run, s.share)).key

    def dot(s: Slice) -> str:
        said = html.escape(
            f"{s.name}, {numfmt.count_of(s.run, s.total, 'decks')}, {numfmt.share(s.share)}",
            quote=True)
        named = " named" if s.key in hue else ""
        return (
            f"<button type='button' class='p401-dot{named}{' picked' if s.key == first else ''}' "
            f"data-at='{at[s.key]}' title='{said}' aria-label='{said}' "
            f"style='--x:{s.share:.4f};--d:{7 + 21 * (s.total / largest) ** 0.5:.1f}px;"
            f"--c:{hue.get(s.key, NEUTRAL)}'></button>")

    grid = "".join(f"<span class='p401-grid' style='--x:{x}'></span>"
                   for x in (0, 0.25, 0.5, 0.75, 1))
    lines = "".join(
        "<div class='p401-row'><div class='p401-class'>"
        f"<b>{html.escape(klass.name)}</b><span>{numfmt.share(klass.share)}</span>"
        f"<span class='base'>{numfmt.count_of(klass.run, klass.total)}</span></div>"
        f"<div class='p401-track'>{grid}"
        + "".join(dot(s) for s in archetypes if s.klass == klass.name)
        + "</div></div>"
        for klass in classes)
    scale = "".join(f"<span style='--x:{x}'>{label}</span>" for x, label in
                    ((0, "0%"), (0.25, "25%"), (0.5, "50%"), (0.75, "75%"), (1, "100%")))

    named = [s for s in sorted(archetypes, key=lambda s: -s.run) if s.key in hue]
    rest = len(archetypes) - len(named)
    chips = "".join(
        f"<span class='key-chip'><span class='key-dot' style='background:{hue[s.key]}'></span>"
        f"{html.escape(s.name)}</span>" for s in named)
    if rest:
        chips += (f"<span class='key-chip'><span class='key-dot' style='background:{NEUTRAL}'>"
                  f"</span>{_app()._counted(rest, 'other')}</span>")
    chips += ("<span class='key-chip p401-size'><span class='key-dot'></span>"
              "<span class='key-dot'></span>Larger archetype, larger dot</span>")

    def facts(s: Slice) -> str:
        return (
            f"<div class='fin-facts' data-at='{at[s.key]}'{'' if s.key == first else ' hidden'}>"
            f"<div class='node-name'>{_link(pages, s)}</div><dl class='facts'>"
            f"<dt>Broad class</dt><dd>{html.escape(s.klass)}</dd>"
            f"<dt>Running it</dt><dd>{numfmt.count_of(s.run, s.total, 'decks')}</dd>"
            f"<dt>Share</dt><dd>{numfmt.share(s.share)}</dd></dl></div>")

    n = len(archetypes)
    now = at[first]
    return _card(
        _title()
        + f"<div class='finishes p401-dots' data-n='{n}' data-now='{now}'><div>"
        f"<div class='key-chips'>{chips}</div>"
        f"<div class='p401-rows'>{lines}"
        f"<div class='p401-row axis'><div></div><div class='p401-axis'>{scale}</div></div>"
        "<div class='p401-row axis'><div></div><div class='fin-xtitle'>"
        "Share of the archetype's decks running it</div></div></div></div>"
        "<aside class='fin-panel'><div class='panel-eyebrow'>Selected</div>"
        + "".join(facts(s) for s in archetypes)
        + f"<div class='fin-step'><button type='button' data-step='1'"
        f"{' disabled' if now == n - 1 else ''}>‹ Lower</button>"
        f"<span class='fin-at'>{now + 1} of {n}</span>"
        f"<button type='button' data-step='-1'{' disabled' if now == 0 else ''}>"
        "Higher ›</button></div></aside></div>")


# --- c: the strip ---------------------------------------------------------------------


def _strip(classes: list[Slice], archetypes: list[Slice], card, pages) -> str:
    """A pilot's Specialisation card (#419), asked of a card: the decks running it
    cut by archetype, a table of every archetype, and the broad classes in a box."""
    app = _app()
    hue = _hues(archetypes)
    most = sorted(archetypes, key=lambda s: (-s.run, -s.share, s.name, s.key))
    at = {s.key: i for i, s in enumerate(most)}

    head = _title(
        parts.caption("{} decks on record run it.", f"{card.decks:,} of {card.total_decks:,}"),
        "<div class='spec-breadth'>"
        f"{app._counted(len(archetypes), 'archetype')} in "
        f"{app._counted(len(classes), 'broad class', 'broad classes')}.</div>")

    def segment(key: str, name: str, run: int, colour: str) -> str:
        said = html.escape(f"{name}, {run:,} of the {card.decks:,} decks running it", quote=True)
        return (f"<span class='spec-seg' data-spec='{key}' title='{said}' "
                f"style='--w:{run};--c:{colour};--ink:{theme.ink_on(colour)}'>"
                f"<b></b><span>{html.escape(name)}</span></span>")

    strip = ""
    if len(most) > 1:
        segments = "".join(segment(str(at[s.key]), s.name, s.run, hue[s.key])
                           for s in most[:HUES])
        if most[HUES:]:
            segments += segment("tail", app._counted(len(most[HUES:]), "other"),
                                sum(s.run for s in most[HUES:]), NEUTRAL)
        strip = ("<div class='spec-strip' role='img' aria-label='Decks running it, by "
                 f"archetype'>{segments}</div>")

    def row(s: Slice) -> str:
        thin = "" if s.run >= 5 else " class='thin'"
        return (
            f"<tr data-spec='{at[s.key]}'{thin}><td data-v='{html.escape(s.name, quote=True)}'>"
            "<span class='spec-name'><span class='key-dot' "
            f"style='background:{hue.get(s.key, NEUTRAL)}'></span><span>{_link(pages, s)}"
            f"<span class='sub'>{html.escape(s.klass)}</span></span></span></td>"
            f"<td class='wide-only quiet' data-v='{html.escape(s.klass, quote=True)}'>"
            f"{html.escape(s.klass)}</td>"
            f"<td class='num' data-v='{s.run}'>{s.run:,}</td>"
            f"<td class='num quiet' data-v='{s.total}'>{s.total:,}</td>"
            f"<td class='num' data-v='{s.share:.6f}'>{numfmt.share(s.share)}</td></tr>")

    table = (
        "<table class='data-table spec-table p401-sort'><thead><tr>"
        "<th data-sort='text'>Archetype</th>"
        "<th class='wide-only' data-sort='text'>Broad class</th>"
        "<th class='num' data-sort='num' aria-sort='descending' "
        "title='Decks of it running the card'>Running it</th>"
        "<th class='num' data-sort='num' title='Decks of it on record'>Decks</th>"
        "<th class='num' data-sort='num' title='Running it, of its decks'>Share</th>"
        f"</tr></thead><tbody>{''.join(row(s) for s in most)}</tbody></table>")

    return _card(f"<div class='specialisation p401-spec'>{head}<div class='spec-split'>"
                 f"<div>{strip}{table}</div>{_class_box(classes)}</div></div>")


def _class_box(classes: list[Slice], pie: bool = False) -> str:
    """The broad classes in a box. Under ``c``: the largest share as a sentence,
    then a bar a class, as long as the share of its decks running the card.

    With ``pie`` (``d``, the owner's asks of 2026-12-14), the box is a pilot's own
    (#419) asked of a card, and one figure throughout: the decks running the card,
    cut by class. A bar a class, as long as its share of those decks, then a pie
    of the four classes holding most of them in steps of violet and one grey slice
    for the rest. So a bar and its slice are the same number in the same colour.
    What goes is the share of the class's own decks running the card."""
    app = _app()
    if not pie:
        bars = "".join(
            f"<span>{html.escape(klass.name)}</span>{_bar(klass.share, CLASS_HUE)}"
            f"<span>{numfmt.share(klass.share)} "
            f"<i>({numfmt.count_of(klass.run, klass.total)})</i></span>"
            for klass in classes)
        lead = classes[0]
        said = parts.caption(f"{{}} {lead.name.lower()} decks run it.",
                             f"{lead.run:,} of {lead.total:,}")
        return ("<aside class='spec-classes'><div class='panel-eyebrow'>By broad class"
                f"</div>{said}<div class='spec-bars p401-classes'>{bars}</div></aside>")

    most = sorted(classes, key=lambda k: (-k.run, k.name))
    n = sum(k.run for k in most)
    fill = dict(zip((k.key for k in most), PIE_STEPS))
    bars = "".join(
        f"<span>{html.escape(klass.name)}</span>"
        f"{_bar(klass.run / n, fill.get(klass.key, NEUTRAL))}"
        f"<span>{klass.run:,} <i>({numfmt.share(klass.run / n)})</i></span>"
        for klass in most)
    lead = most[0]
    said = parts.caption(f"{{}} decks running it are {lead.name.lower()}.",
                         f"{lead.run:,} of {n:,}")
    drawn = ""
    if len(most) > 1:
        named, rest = most[:len(PIE_STEPS)], most[len(PIE_STEPS):]
        drawn = app._class_pie(
            [(k.name, k.run, fill[k.key]) for k in named]
            + ([(app._counted(len(rest), "other"), sum(k.run for k in rest), NEUTRAL)]
               if rest else []),
            n,
        ).replace("Events by broad class", "Decks running it, by broad class").replace(
            " events<", " decks running it<")
    return ("<aside class='spec-classes'><div class='panel-eyebrow'>By broad class</div>"
            f"{said}<div class='spec-bars p401-classes'>{bars}</div>{drawn}</aside>")


# --- d: the filtered table --------------------------------------------------------------


def _filtered(classes: list[Slice], archetypes: list[Slice], card, pages) -> str:
    """``c`` without its strip, its swatches and its opening lines: the table of the
    archetypes worth a row (:data:`FLOOR`, :data:`QUARTER`, :data:`TENTH`), most
    decks running the card first, beside the box of broad classes."""
    most = sorted(archetypes, key=lambda s: (-s.run, -s.share, s.name, s.key))
    listed = [s for s in most if s.run >= FLOOR or s.share >= QUARTER
              or s.run >= TENTH * card.decks]

    def row(s: Slice) -> str:
        return (
            f"<tr><td data-v='{html.escape(s.name, quote=True)}'>{_link(pages, s)}"
            f"<span class='sub'>{html.escape(s.klass)}</span></td>"
            f"<td class='wide-only quiet' data-v='{html.escape(s.klass, quote=True)}'>"
            f"{html.escape(s.klass)}</td>"
            f"<td class='num' data-v='{s.run}'>{s.run:,}</td>"
            f"<td class='num quiet' data-v='{s.total}'>{s.total:,}</td>"
            f"<td class='num' data-v='{s.share:.6f}'>{numfmt.share(s.share)}</td></tr>")

    table = (
        "<table class='data-table spec-table p401-sort'><thead><tr>"
        "<th data-sort='text'>Archetype</th>"
        "<th class='wide-only' data-sort='text'>Broad class</th>"
        "<th class='num' data-sort='num' aria-sort='descending' "
        "title='Decks of it running the card'>Running it</th>"
        "<th class='num' data-sort='num' title='Decks of it on record'>Decks</th>"
        "<th class='num' data-sort='num' title='Running it, of its decks'>Share</th>"
        f"</tr></thead><tbody>{''.join(row(s) for s in listed)}</tbody></table>")
    return _card(f"<div class='specialisation p401-spec'>{_title()}<div class='spec-split'>"
                 f"<div>{table}</div>{_class_box(classes, pie=True)}</div></div>")


# --- what the page is handed ------------------------------------------------------------


def heads(name: str, descriptor: str, tiles: list) -> str:
    """The page head, once for each set of tiles: all four, or under ``c`` the two
    adoption tiles, since that variant's card opens on the other two."""
    return (_shown("today a b d", parts.page_head(name, descriptor, tiles))
            + _shown("c", parts.page_head(name, descriptor, tiles[:2])))


def cards(usage, pages) -> str:
    """The card overview's variants for one usage graph, each under its own key."""
    classes, archetypes = _slices(usage)
    if not archetypes:
        return _shown("a b c d", _card(_title() + _app()._state_message(
            "No archetype runs it under these filters.")))
    return (_shown("a", _table(classes, archetypes, pages))
            + _shown("b", _dots(classes, archetypes, pages))
            + _shown("c", _strip(classes, archetypes, usage.nodes[0], pages))
            + _shown("d", _filtered(classes, archetypes, usage.nodes[0], pages)))


# The hidden block that answers a click on one of the pill's example cards: it hands
# the card's key to the app, which sets the picker, and the picker draws.
PICK_JS = """
document.addEventListener('click', (event) => {
  const link = event.target.closest('a[data-p401]');
  if (!link) return;
  event.preventDefault();
  const tab = [...document.querySelectorAll('[role=tablist] [role=tab]')]
    .find((tab) => tab.textContent.trim() === 'Cards');
  if (tab.getAttribute('aria-selected') !== 'true') tab.click();
  trigger('click', {card: link.dataset.p401});
});
"""


# --- what is bolted onto the page -----------------------------------------------------


def _page_css() -> str:
    keys = [key for key, _ in VARIANTS]
    hide = ",\n".join(f'html[data-p401="{key}"] .p401:not(.p401-{key})' for key in keys)
    # One of the page's own cards that is not on show keeps its width and gives up
    # its height, so the graph in it is drawn at the size it is shown at.
    fold = ",\n".join(f'html[data-p401="{key}"] .p401g:not(.p401-{key})' for key in keys)
    stack = theme.GRAPH_STACK_PX
    return f"""
{hide} {{ display: none !important; }}
{fold} {{
  height: 0 !important; min-height: 0 !important; overflow: hidden !important;
  visibility: hidden !important; padding: 0 !important; margin: 0 !important;
  border: 0 !important;
}}
.p401 a[data-opens] {{ color: var(--accent-bright); text-decoration: none; }}
.p401 a[data-opens]:hover {{ text-decoration: underline; }}
.p401 .titled + .caption {{ margin-bottom: 0.2rem; }}
/* The space under a variant's card is the wrapper's padding: the block Gradio sets
   it in is as tall as its content box, so the card's own margin fell outside it. */
.p401 > .insight-card {{ margin-bottom: 0; }}
.p401:has(> .insight-card) {{ padding-bottom: 1.25rem; }}
/* The head with two tiles: each the width a tile has among four. */
.p401-c .tiles {{ grid-template-columns: repeat(2, minmax(0, 17rem)); }}

/* A share drawn: a track from 0 to 100%, filled as far as the share. */
.p401-bar {{
  display: block; height: 10px; border-radius: 2px; background: var(--surface-2);
}}
.p401-bar i {{
  display: block; height: 100%; width: calc(var(--w) * 100%); min-width: 2px;
  border-radius: 2px; background: var(--c);
}}

/* a: the table. The last column is the bar, under its own scale. */
.p401-table {{ margin-top: 0.6rem; }}
.p401-table :is(th, td):first-child {{ padding-left: 0; }}
.p401-table th.num {{ width: 5.5rem; }}
.p401-table .bar {{ width: 34%; padding-right: 0; vertical-align: middle; }}
.p401-table .group .p401-bar {{ height: 12px; }}
.p401-scale {{
  display: flex; justify-content: space-between; font-weight: 400; letter-spacing: 0;
  font-variant-numeric: tabular-nums;
}}
/* On a phone the bar's column goes, and the share is a line under its row. */
@media (max-width: 640px) {{
  .p401-table .bar {{ display: none; }}
  .p401-table th.num {{ width: 3.9rem; letter-spacing: 0.02em; }}
  .p401-table tbody tr {{
    background: linear-gradient(var(--c), var(--c)) left bottom / calc(var(--w) * 100%) 2px
      no-repeat;
  }}
}}

/* b: the dots. A row is the class and its own share, then the track. */
.p401-dots .key-chips {{ margin-bottom: 0.9rem; }}
.p401-size .key-dot {{ background: transparent; border: 1.5px solid var(--text-mute); }}
.p401-size .key-dot:first-child {{ width: 6px; height: 6px; margin-right: -0.2rem; }}
.p401-size .key-dot:nth-child(2) {{ width: 13px; height: 13px; }}
.p401-row {{
  display: grid; grid-template-columns: 9.5rem minmax(0, 1fr); column-gap: 0.75rem;
  align-items: center; border-top: 1px solid var(--border);
}}
.p401-row.axis {{ border-top: 0; }}
.p401-row.axis:nth-last-child(2) {{ border-top: 1px solid var(--text-mute); }}
.p401-class {{
  display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: baseline;
  column-gap: 0.5rem; font-size: 14px; font-variant-numeric: tabular-nums;
}}
.p401-class b {{ font-weight: 600; color: var(--text); }}
.p401-class span {{ color: var(--text); }}
.p401-class .base {{ grid-column: 1 / -1; font-size: 12px; color: var(--text-mute); }}
.p401-track {{ position: relative; height: 44px; margin: 0 16px; isolation: isolate; }}
.p401-grid {{
  position: absolute; top: 0; bottom: 0; left: calc(var(--x) * 100%); width: 0;
  border-left: 1px dotted var(--border); z-index: -1;
}}
.p401-dot {{
  position: absolute; left: calc(var(--x) * 100% - var(--d) / 2);
  top: calc(50% + var(--y, 0px) - var(--d) / 2);
  width: var(--d); height: var(--d); min-width: 0; margin: 0; padding: 0;
  border: 1px solid var(--surface); border-radius: 999px; cursor: pointer;
  background: var(--c); opacity: 0.55; box-shadow: var(--ring, none);
}}
.p401-dot.named {{ opacity: 1; z-index: 1; }}
.p401-dot:hover {{ --ring: 0 0 0 2px var(--surface), 0 0 0 3px var(--text-mute); opacity: 1; }}
.p401-dot.picked {{
  --ring: 0 0 0 2px var(--surface), 0 0 0 4px var(--text); opacity: 1; z-index: 2;
}}
.p401-axis {{ position: relative; height: 1.5rem; margin: 0 16px; }}
.p401-axis span {{
  position: absolute; top: 0.3rem; left: calc(var(--x) * 100%); transform: translateX(-50%);
  font-size: 12px; color: var(--text-mute); font-variant-numeric: tabular-nums;
}}
@media (max-width: {stack}px) {{
  .p401-row {{ grid-template-columns: minmax(0, 1fr); padding-top: 0.45rem; }}
  .p401-row.axis {{ padding-top: 0; }}
  .p401-row.axis > div:first-child {{ display: none; }}
  .p401-class {{ grid-template-columns: auto auto minmax(0, 1fr); }}
  .p401-class .base {{ grid-column: auto; }}
}}

/* c: the strip, in the Specialisation card's own classes. */
.p401-spec .spec-table th {{ white-space: nowrap; }}
.p401-spec .spec-table th.num {{ width: 6.4rem; }}
.p401-spec .spec-table th.wide-only {{ width: 7.5rem; }}
.p401-spec .spec-name .sub {{ margin-top: 0.05rem; }}
.p401-sort th[data-sort] {{ cursor: pointer; user-select: none; }}
.p401-sort th[data-sort]:hover {{ color: var(--text); }}
.p401-sort th[aria-sort] {{ color: var(--text); }}
.p401-sort th[aria-sort='descending']::after {{ content: ' \\2193'; }}
.p401-sort th[aria-sort='ascending']::after {{ content: ' \\2191'; }}
.p401-classes > span:nth-child(3n) {{ color: var(--text); }}
@media (max-width: 640px) {{
  .p401-spec .spec-table th.num {{ width: 3.9rem; letter-spacing: 0.02em; }}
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
  background: #111; color: #fdf6e3; font: inherit; padding: 0 0.45rem;
  display: inline-flex; align-items: center; justify-content: center; text-decoration: none;
}}
#proto-bar span {{ padding: 0 0.45rem; white-space: nowrap; color: #111; }}
#proto-bar .sep {{ width: 1px; height: 18px; padding: 0; background: #11111155; margin: 0 0.3rem; }}
"""


_PAGE_JS = """
() => {
  const VARIANTS = __VARIANTS__;
  const EXAMPLES = __EXAMPLES__;
  const HUES = __HUES__;
  const url = new URL(location.href);
  let at = VARIANTS.findIndex((v) => v[0] === url.searchParams.get("variant"));
  if (at < 0) at = VARIANTS.length - 1;
  const bar = document.createElement("div");
  bar.id = "proto-bar";
  const prev = document.createElement("button"); prev.textContent = "\\u2190";
  const label = document.createElement("span");
  const next = document.createElement("button"); next.textContent = "\\u2192";
  bar.append(prev, label, next);
  const sep = document.createElement("span"); sep.className = "sep"; bar.append(sep);
  const say = document.createElement("span"); say.textContent = "archetypes:"; bar.append(say);
  for (const [text, title, card] of EXAMPLES) {
    const pick = document.createElement("a");
    pick.href = "#"; pick.dataset.p401 = card;
    pick.textContent = text; pick.title = title;
    bar.append(pick);
  }
  document.body.append(bar);

  // b: the dots of a row that would sit on each other are stacked either side of
  // its middle line, the largest kept on it, at the width the row is drawn at.
  function swarm() {
    document.querySelectorAll(".p401-track").forEach((track) => {
      const width = track.clientWidth;
      if (!width) return;
      const placed = [];
      let reach = 0;
      [...track.querySelectorAll(".p401-dot")]
        .map((dot) => ({
          dot, r: parseFloat(dot.style.getPropertyValue("--d")) / 2,
          x: parseFloat(dot.style.getPropertyValue("--x")) * width,
          lead: dot.classList.contains("named"),
        }))
        .sort((a, b) => b.lead - a.lead || b.r - a.r)
        .forEach((p) => {
          for (let k = 0; ; k++) {
            p.y = (k % 2 ? 1 : -1) * Math.ceil(k / 2) * 3;
            if (placed.every((q) => Math.hypot(p.x - q.x, p.y - q.y) >= p.r + q.r + 1)) break;
          }
          placed.push(p);
          p.dot.style.setProperty("--y", p.y + "px");
          reach = Math.max(reach, Math.abs(p.y) + p.r);
        });
      track.style.height = Math.max(44, 2 * reach + 12) + "px";
    });
  }
  let due = 0;
  const later = () => { clearTimeout(due); due = setTimeout(swarm, 60); };
  new MutationObserver(later).observe(document.body, {childList: true, subtree: true});
  window.addEventListener("resize", later);

  // b: a dot, or a step, selects its archetype: its dot, and its facts.
  function pick(card, now) {
    const n = Number(card.dataset.n);
    card.querySelectorAll(".p401-dot").forEach((dot) =>
      dot.classList.toggle("picked", Number(dot.dataset.at) === now));
    card.querySelectorAll(".fin-facts").forEach((facts) => {
      facts.hidden = Number(facts.dataset.at) !== now;
    });
    card.querySelector(".fin-at").textContent = (now + 1) + " of " + n;
    const [lower, higher] = card.querySelectorAll(".fin-step button");
    lower.disabled = now === n - 1;
    higher.disabled = now === 0;
    card.dataset.now = now;
  }

  // c: a heading sorts the table by its column, and again turns the order round.
  function sort(th) {
    const table = th.closest("table");
    const col = [...th.parentNode.children].indexOf(th);
    const text = th.dataset.sort === "text";
    const down = th.getAttribute("aria-sort")
      ? th.getAttribute("aria-sort") !== "descending" : !text;
    table.querySelectorAll("th").forEach((other) => other.removeAttribute("aria-sort"));
    th.setAttribute("aria-sort", down ? "descending" : "ascending");
    const body = table.tBodies[0];
    const value = (row) => row.children[col].dataset.v;
    [...body.rows]
      .sort((a, b) => (text ? value(a).localeCompare(value(b)) : value(a) - value(b))
        * (down ? -1 : 1))
      .forEach((row) => body.append(row));
  }

  // c: a pointer over a segment or a row lights both and dims the rest of the strip.
  const same = (a, b) => a === b || (a === "tail" && Number(b) >= HUES)
    || (b === "tail" && Number(a) >= HUES);
  function light(card, lit) {
    card.querySelectorAll("[data-spec]").forEach((el) => {
      el.classList.toggle("on", lit !== "" && same(lit, el.dataset.spec));
      el.classList.toggle("off", lit !== "" && !same(lit, el.dataset.spec));
    });
  }
  for (const [type, on] of [["mouseover", true], ["mouseout", false]]) {
    document.addEventListener(type, (event) => {
      const el = event.target.closest(".p401-spec [data-spec]");
      if (el) light(el.closest(".p401-spec"), on ? el.dataset.spec : "");
    });
  }

  document.addEventListener("click", (event) => {
    const th = event.target.closest(".p401-sort th[data-sort]");
    if (th) return sort(th);
    const card = event.target.closest(".p401-dots");
    if (!card) return;
    const dot = event.target.closest(".p401-dot");
    if (dot) return pick(card, Number(dot.dataset.at));
    const step = event.target.closest(".fin-step button");
    if (step) pick(card, Number(card.dataset.now) + Number(step.dataset.step));
  });

  function apply() {
    const [key, name] = VARIANTS[at];
    document.documentElement.dataset.p401 = key;
    url.searchParams.set("variant", key);
    history.replaceState(null, "", url);
    label.textContent = "#401 \\u00b7 " + (key === "today" ? "" : key.toUpperCase() + " ") + name;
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


def _examples(db: Path) -> list[tuple[str, str, str]]:
    """Each example card with the number of archetypes running it, which is what
    the pill calls it by."""
    conn = open_for_reading(db)
    picked = []
    for name in EXAMPLES:
        canon, archetypes = next(rows(conn.execute(
            """MATCH (a:Archetype)<-[:HAS_ARCHETYPE {isPrimary: true}]-(d:Deck)
                     -[:CONTAINS]->(c:Card {name: $name})
               RETURN c.canon, count(DISTINCT a)""", {"name": name})))
        picked.append((str(archetypes), f"{name}, in {archetypes} archetypes", canon))
    return picked


def main() -> None:
    from graph7ph import app

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", type=Path, default=Path("data/graph"))
    args = parser.parse_args()

    kwargs = app.launch_kwargs()
    kwargs["css"] += _page_css()
    kwargs["js"] = (_PAGE_JS
                    .replace("__VARIANTS__", json.dumps(VARIANTS))
                    .replace("__EXAMPLES__", json.dumps(_examples(args.db)))
                    .replace("__HUES__", str(HUES)))
    app.build_app(args.db).launch(**kwargs)


if __name__ == "__main__":
    main()
