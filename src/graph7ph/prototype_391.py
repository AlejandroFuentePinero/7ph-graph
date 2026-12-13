"""PROTOTYPE for issue #391. Throwaway: no tests, never merged into main.

The question: what should a pilot's page show in place of the Neighbourhood graph, so
that "what have I played, and how did I finish, over time?" is read at once? Three
variants of the Pilots tab's "Pilot overview", on the real app and the real record,
switched by ``?variant=`` and by the pill at the foot of the page (arrow keys too).
Each leads with a different part of the question, and each takes a position on every
item of the issue's blast zone:

  today  Today     the page as it ships: tiles, Neighbourhood graph with its "Latest
                   decks" list, Archetype affinity, Performance over time, Record
  a      Ledger    WHEN first. The Record moves to the top and is the page: one row a
                   deck, newest first under a heading per year, the finish drawn as a
                   bar in its row. The graph and its list go. Tiles, affinity and
                   performance stay as they are
  b      Finishes  HOW WELL first. One dot an event, oldest at the left, as high as
                   the share of the field it beat, coloured by archetype. A dot
                   answers a click in the panel beside it. No table, no tiles, and the
                   Performance card goes: its career line is this chart's caption.
                   Under three events there is no chart, only the facts
  c      Shelves   WHAT first. A shelf per archetype, most played first, each event a
                   tile with its finish as the figure. Archetypes played once share
                   the last shelf. The affinity card and the two archetype tiles go

Run from the worktree, against the main checkout's built graph (read-only)::

    GRADIO_SERVER_PORT=7391 uv run python -m graph7ph.prototype_391 --db ../graph-7ph/data/graph

The pill's numbers pick an example pilot by how many events they have on record, so
the three sizes the issue asks for are one click each. All the variants are on the
page at once and the stylesheet shows one, so a switch costs no redraw. ``app.py``
carries the few lines that hand the page its variants, each marked ``PROTOTYPE #391``.
"""

import argparse
import html
import json
from collections import Counter
from pathlib import Path

from graph7ph import palette, parts, theme
from graph7ph.db import open_for_reading, rows
from graph7ph.render import moxfield_url

VARIANTS = [("today", "Today"), ("a", "Ledger"), ("b", "Finishes"), ("c", "Shelves")]

# Under this many events variant b draws no chart: one or two dots in a plot is the
# four dots in an 800px box the issue starts from.
CHART_FLOOR = 3

# How many archetypes variant b gives a hue of their own; the rest share a neutral.
HUES = 5


def _app():
    # Imported late: `app` imports this module at load.
    from graph7ph import app
    return app


def _shown(variants: str, body: str) -> str:
    """``body`` on show under the named variants (space separated) and no other."""
    classes = " ".join(f"p391-{key}" for key in variants.split())
    return f"<div class='p391 {classes}'>{body}</div>"


def _score(deck) -> float | None:
    """The share of the field the deck finished ahead of: 1 a win, 0 last."""
    if deck.placement is None:
        return None
    return 1 - (deck.placement - 1) / max(deck.field_size - 1, 1)


def _legend(record) -> list[str]:
    app = _app()
    if any(app._finish_is_imputed(deck) for deck in record):
        return [parts.caption(f"{app._IMPUTED_LEGEND}.")]
    return []


def _events(n: int) -> str:
    return f"{n:,} event" + ("" if n == 1 else "s")


# --- the page head ---------------------------------------------------------------------


def heads(name: str, descriptor: str, tiles: list) -> str:
    """The head under each variant: every tile (today, a), none (b), and the two that
    are read off the record and not off the archetypes (c)."""
    return (
        _shown("today a", parts.page_head(name, descriptor, tiles))
        + _shown("b", parts.page_head(name, descriptor, []))
        + _shown("c", parts.page_head(
            name, descriptor,
            [tile for tile in tiles if tile.label in ("Events played", "Best finish")]))
    )


# --- a: the ledger ---------------------------------------------------------------------


def _ledger(record, pages) -> str:
    app = _app()

    def finish(deck) -> parts.Markup:
        score = _score(deck)
        if score is None:
            return parts.Markup("")
        return parts.Markup(
            f"<span class='fin-track' style='--score:{score:.4f}'>"
            "<span class='fin-bar'></span></span>"
            f"<span class='fin-numbers'>{html.escape(app._finish_of(deck))}</span>"
        )

    def row(deck) -> list[str]:
        day = app._day(deck.date)
        return [
            parts.folded(deck.event, day), day,
            pages.named("archetype", deck.archetype or ""), finish(deck),
            parts.link("Open", moxfield_url(deck.deck_id)),
        ]

    years = Counter(deck.date.year for deck in record)
    body: list = []
    seen = None
    for deck in record:
        # A heading per year, where the record has more than one to tell apart.
        if len(years) > 1 and deck.date.year != seen:
            seen = deck.date.year
            body.append(parts.Group(parts.Markup(
                f"{seen} <span class='base'>{_events(years[seen])}</span>")))
        body.append(row(deck))

    captions = [parts.caption(
        "{} deck" + ("" if len(record) == 1 else "s") + ", newest first by when "
        "each event's first deck was registered. A bar is the share of the field "
        "the deck finished ahead of.",
        f"{len(record):,}",
    )] + _legend(record)
    table = parts.table(
        [
            parts.Column("Event"), parts.Column("Registered", wide_only=True),
            parts.Column("Archetype"),
            parts.Column("Finish", numeric=True, title="Place / size of the field"),
            parts.Column("Decklist"),
        ],
        body,
    )
    return (f"<div class='insight-card p391-ledger'>"
            f"{parts.card_head('Record', *captions)}{table}</div>")


# --- b: the finishes chart -------------------------------------------------------------


def _facts(deck, pages, shown: bool) -> str:
    app = _app()
    finish = app._finish_of(deck) or "No finish on record"
    note = (f"<div class='facts-note'>{html.escape(app._IMPUTED_LEGEND)}.</div>"
            if app._finish_is_imputed(deck) else "")
    return (
        f"<div class='p391-facts' data-deck='{html.escape(deck.deck_id, quote=True)}'"
        f"{'' if shown else ' hidden'}>"
        f"<div class='node-name'>{html.escape(deck.event)}</div>"
        "<dl class='facts'>"
        f"<dt>Registered</dt><dd>{app._day(deck.date)}</dd>"
        f"<dt>Archetype</dt><dd>{pages.named('archetype', deck.archetype or '')}</dd>"
        f"<dt>Finish</dt><dd>{html.escape(finish)}</dd>"
        f"<dt>Decklist</dt><dd>{parts.link('Open', moxfield_url(deck.deck_id))}</dd>"
        f"</dl>{note}</div>"
    )


def _career(conn, pilot: str) -> str | None:
    """The Performance card's career figure, where the pilot has one: the share of
    the field finished ahead of on average, as that card's caption works it out
    (`app._performance_caption`). What this variant keeps of that card."""
    from graph7ph.trends import NotEnoughHistory, PilotPerformanceOverTime, run_series
    try:
        series = run_series(conn, PilotPerformanceOverTime(pilot))
    except NotEnoughHistory:
        return None
    scored = [c for c in series.cells if c.mean_norm is not None]
    if not scored:
        return None
    total = sum(c.events for c in scored)
    return f"{round(sum((1 - c.mean_norm) * c.events for c in scored) / total * 100)}%"


def _subtitle(conn, pilot: str, n: int) -> str:
    """The whole subtitle: how many events, and the career figure where there is one."""
    career = _career(conn, pilot)
    if career is None:
        return parts.caption(f"{_events(n)}.")
    return parts.caption(
        f"{_events(n)}. Finishes ahead of {{}} of the field on average.", career)


def _finishes(conn, pilot: str, record, pages) -> str:
    played = list(reversed(record))  # oldest first, the order the dots stand in
    n = len(played)
    if n < CHART_FLOOR:
        captions = [_subtitle(conn, pilot, n)]
        blocks = "".join(_facts(deck, pages, True) for deck in record)
        return (f"<div class='insight-card p391-finishes'>"
                f"{parts.card_head('Finishes', *captions)}"
                f"<div class='p391-few'>{blocks}</div></div>")

    counts = Counter(deck.archetype for deck in played if deck.archetype)
    hue = dict(zip([name for name, _ in counts.most_common(HUES)], palette.CATEGORICAL))
    neutral = theme.TOKENS["text-mute"]

    dots = []
    for at, deck in enumerate(played):
        score = _score(deck)
        colour = hue.get(deck.archetype, neutral)
        place = (f"bottom:calc(10px + {score:.4f} * (100% - 20px))" if score is not None
                 else "bottom:-24px")
        label = html.escape(f"{deck.event}, {_app()._finish_of(deck) or 'no finish'}",
                            quote=True)
        dots.append(
            f"<button type='button' class='p391-dot"
            f"{'' if score is not None else ' unplaced'}{' picked' if at == n - 1 else ''}' "
            f"data-deck='{html.escape(deck.deck_id, quote=True)}' title='{label}' "
            f"aria-label='{label}' "
            f"style='left:calc({at + 0.5} / {n} * 100%);{place};--c:{colour}'></button>"
        )

    # Each year named at the middle of its run of events, a rule where the next starts.
    # A year whose run is under a tenth of the axis is marked by its rule alone: its
    # name ran into its neighbour's at phone width (as #335 found).
    runs: dict[int, list[int]] = {}
    for at, deck in enumerate(played):
        runs.setdefault(deck.date.year, []).append(at)
    years = "".join(
        f"<span class='p391-year' style='left:calc({(run[0] + run[-1] + 1) / 2} / {n} * 100%)'>"
        f"{year}</span>" for year, run in runs.items() if len(run) >= n / 10)
    rules = "".join(
        f"<span class='p391-rule' style='left:calc({run[0]} / {n} * 100%)'></span>"
        f"<span class='p391-tick' style='left:calc({run[0]} / {n} * 100%)'></span>"
        for run in list(runs.values())[1:])
    unplaced = any(_score(deck) is None for deck in played)

    key = "".join(
        f"<span class='key-chip'><span class='key-dot' style='background:{colour}'></span>"
        f"{html.escape(name)} ({counts[name]})</span>" for name, colour in hue.items())
    if len(counts) > len(hue):
        rest = sum(counts.values()) - sum(counts[name] for name in hue)
        key += (f"<span class='key-chip'><span class='key-dot' style='background:{neutral}'>"
                f"</span>{len(counts) - len(hue)} other archetypes ({rest})</span>")

    captions = [_subtitle(conn, pilot, n)]
    plot = (
        f"<div class='p391-plotwrap' style='--n:{n}'>"
        "<div class='p391-ytitle'>Place in the field</div>"
        f"<div class='p391-plot{' has-unplaced' if unplaced else ''}'>"
        "<span class='p391-grid' style='bottom:calc(100% - 10px)'><i>1st</i></span>"
        "<span class='p391-grid quarter' style='bottom:calc(10px + 0.75 * (100% - 20px))'></span>"
        "<span class='p391-grid' style='bottom:50%'><i>Mid field</i></span>"
        "<span class='p391-grid quarter' style='bottom:calc(10px + 0.25 * (100% - 20px))'></span>"
        "<span class='p391-grid' style='bottom:10px'><i>Last</i></span>"
        + ("<span class='p391-grid none' style='bottom:-24px'><i>No finish</i></span>"
           if unplaced else "")
        + f"{rules}{''.join(dots)}</div>"
        f"<div class='p391-years'>{years}</div>"
        "<div class='p391-xtitle'>Events, oldest to newest</div></div>"
        f"<div class='key-chips p391-key'>{key}</div>"
    )
    panel = (
        "<aside class='p391-panel'><div class='panel-eyebrow'>Selected</div>"
        + "".join(_facts(deck, pages, at == n - 1) for at, deck in enumerate(played))
        + "<div class='p391-step'><button type='button' data-step='-1'>‹ Older</button>"
        f"<span class='p391-at'>{n} of {n}</span>"
        "<button type='button' data-step='1'>Newer ›</button></div></aside>"
    )
    return (f"<div class='insight-card p391-finishes'>"
            f"{parts.card_head('Finishes', *captions)}"
            f"<div class='p391-split'><div>{plot}</div>{panel}</div></div>")


# --- c: the shelves --------------------------------------------------------------------


def _classes(conn, pilot: str) -> dict[str, str]:
    """Each deck's broad class by deck id."""
    found: dict[str, set[str]] = {}
    for deck, name in rows(conn.execute(
        """MATCH (:Pilot {pilot: $pilot})<-[:PILOTED_BY]-(d:Deck)-[:HAS_MACRO]->(m:`Macro`)
           RETURN d.deckId, m.name""", {"pilot": pilot})):
        found.setdefault(deck, set()).add(name)
    return {deck: ", ".join(sorted(names)) for deck, names in found.items()}


def _shelves(conn, pilot: str, record, pages) -> str:
    app = _app()
    classes = _classes(conn, pilot)

    def tile(deck, named: bool) -> str:
        finish = app._finish_of(deck)
        place, _, field = finish.partition(" / ")
        figure = (f"<span class='p391-place'>{html.escape(place)}</span>"
                  f"<span class='p391-of'> / {html.escape(field)}</span>" if finish
                  else "<span class='p391-of'>No finish on record</span>")
        archetype = (f"<div class='p391-arch'>{pages.named('archetype', deck.archetype or '')}"
                     "</div>" if named else "")
        return (
            f"<div class='p391-result'><div>{figure}</div>{archetype}"
            f"<div class='p391-ev'>{html.escape(deck.event)}</div>"
            f"<div class='p391-when'>{app._day(deck.date)}</div>"
            f"{parts.link('Open list', moxfield_url(deck.deck_id))}</div>"
        )

    def shelf(name: str, meta: str, decks, named: bool = False) -> str:
        return (
            "<section class='p391-shelf'><div class='p391-shelf-head'>"
            f"<span class='p391-shelf-name'>{name}</span>"
            f"<span class='p391-shelf-meta'>{html.escape(meta)}</span></div>"
            f"<div class='p391-results'>{''.join(tile(deck, named) for deck in decks)}</div>"
            "</section>"
        )

    by: dict[str, list] = {}
    for deck in record:  # newest first, so each shelf is too
        by.setdefault(deck.archetype or "", []).append(deck)
    # Most played first; level archetypes by which was played latest.
    order = sorted(by, key=lambda name: (-len(by[name]), -by[name][0].date.timestamp()))
    once = [name for name in order if len(by[name]) == 1]
    fold = len(once) >= 2 and len(once) < len(order)

    out = []
    for name in order:
        if fold and name in once:
            continue
        decks = by[name]
        kinds = sorted({classes[d.deck_id] for d in decks if d.deck_id in classes})
        meta = ", ".join(kinds + [_events(len(decks))])
        label = (pages.named("archetype", name) if name
                 else html.escape("No archetype on record"))
        out.append(shelf(label, meta, decks))
    if fold:
        singles = sorted((by[name][0] for name in once), key=lambda d: d.date, reverse=True)
        out.append(shelf("Played once", f"{len(once)} archetypes", singles, named=True))

    archetypes = sum(1 for name in order if name)
    captions = [parts.caption(
        "{} over " + _events(len(record)) + ", most played first. A tile is one "
        "event: the place, then the size of the field.",
        f"{archetypes:,} archetype" + ("" if archetypes == 1 else "s"))] + _legend(record)
    return (f"<div class='insight-card p391-shelves'>"
            f"{parts.card_head('Decks played', *captions)}{''.join(out)}</div>")


def cards(conn, pilot: str, record, pages) -> str:
    """The three variants' own cards, the stylesheet showing one."""
    if not record:
        return ""
    return (_shown("a", _ledger(record, pages))
            + _shown("b", _finishes(conn, pilot, record, pages))
            + _shown("c", _shelves(conn, pilot, record, pages)))


# --- what is bolted onto the page ------------------------------------------------------


def _page_css() -> str:
    keys = [key for key, _ in VARIANTS]
    hide = ",\n".join(
        f'html[data-proto-variant="{key}"] .p391:not(.p391-{key})' for key in keys)
    # One of the page's own cards that is not on show keeps its width and gives up
    # its height, so a graph or a chart in it is drawn at the size it is shown at.
    fold = ",\n".join(
        f'html[data-proto-variant="{key}"] .p391g:not(.p391-{key})' for key in keys)
    blue = palette.CATEGORICAL[0]
    return f"""
{hide} {{ display: none !important; }}
{fold} {{
  height: 0 !important; min-height: 0 !important; overflow: hidden !important;
  visibility: hidden !important; padding: 0 !important; margin: 0 !important;
  border: 0 !important;
}}

/* A variant's card keeps the stack's gap: as padding on its wrapper, since a margin
   falls outside the block Gradio sets it in. */
.p391 > .insight-card {{ margin-bottom: 0; }}
#pilot-overview .results-stack .p391 {{ padding-bottom: 1.25rem; }}

/* a: the finish, drawn in its row as the share-of-field bar and then written. */
.p391-ledger {{ --track: clamp(4rem, 16vw, 13rem); }}
.p391-ledger .data-table {{ margin-top: 0.6rem; }}
.p391-ledger td {{ vertical-align: middle; }}
.p391-ledger .fin-track {{
  display: inline-block; vertical-align: middle; position: relative;
  width: var(--track); height: 8px; margin-right: 0.7rem;
  border-radius: 2px; background: var(--border);
}}
.p391-ledger .fin-bar {{
  position: absolute; left: 0; top: 0; bottom: 0; border-radius: 2px;
  width: calc(var(--score) * 100%); background: {blue};
}}
.p391-ledger .fin-numbers {{ display: inline-block; min-width: 5rem; color: inherit; }}
.p391-ledger .group .base {{
  font-family: {theme.FONT_STACK}; font-size: 13px; font-weight: 400;
  color: var(--text-mute); margin-left: 0.5rem;
}}
@media (max-width: 640px) {{
  .p391-ledger {{ --track: 4.5rem; }}
  .p391-ledger .fin-track {{ display: block; margin: 0 0 4px auto; }}
  .p391-ledger .fin-numbers {{ min-width: 0; }}
}}

/* b: the plot, its key, and the panel that answers a dot. */
.p391-split {{
  display: grid; grid-template-columns: minmax(0, 1fr) 18rem; gap: 0 1.5rem;
  margin-top: 0.9rem; align-items: start;
}}
.p391-plotwrap {{
  padding-left: 4.4rem;
  max-width: calc(4.4rem + max(18rem, var(--n) * 2.6rem));
}}
.p391-ytitle, .p391-xtitle {{
  font-size: 12px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;
  color: var(--text-mute);
}}
.p391-ytitle {{ margin: 0 0 0.5rem -4.4rem; }}
.p391-xtitle {{ text-align: center; margin-top: 0.15rem; }}
.p391-plot {{
  position: relative; height: 280px;
  border-left: 1px solid var(--text-mute); border-bottom: 1px solid var(--text-mute);
}}
.p391-grid.quarter {{ border-top-style: dotted; }}
.p391-tick {{
  position: absolute; top: 100%; height: 7px; width: 0;
  border-left: 1px solid var(--text-mute);
}}
.p391-plot.has-unplaced {{ margin-bottom: 34px; }}
.p391-grid {{
  position: absolute; left: 0; right: 0; height: 0; border-top: 1px solid var(--border);
}}
.p391-grid.none {{ border-top-style: dashed; }}
.p391-grid i {{
  position: absolute; right: calc(100% + 0.6rem); top: 0; transform: translateY(-50%);
  white-space: nowrap; font-style: normal; font-size: 12px; color: var(--text-mute);
}}
.p391-rule {{
  position: absolute; top: 0; bottom: 0; width: 0; border-left: 1px dashed var(--border);
}}
.p391-dot {{
  position: absolute; width: 11px; height: 11px; min-width: 0; padding: 0; border: 0;
  border-radius: 999px; transform: translate(-50%, 50%); cursor: pointer;
  background: var(--c);
}}
.p391-dot::after {{ content: ""; position: absolute; inset: -7px; }}
.p391-dot.unplaced {{ background: transparent; border: 1.5px solid var(--c); }}
.p391-dot:hover {{ box-shadow: 0 0 0 3px var(--surface), 0 0 0 4px var(--text-mute); z-index: 2; }}
.p391-dot.picked {{ box-shadow: 0 0 0 3px var(--surface), 0 0 0 5px var(--text); z-index: 3; }}
.p391-years {{ position: relative; height: 1.6rem; margin-top: 0.35rem; }}
.p391-year {{
  position: absolute; transform: translateX(-50%); font-size: 13px; font-weight: 600;
  color: var(--text-dim); font-variant-numeric: tabular-nums;
}}
.p391-key {{ margin-top: 0.6rem; }}
.p391-panel {{
  min-width: 0; border-left: 1px solid var(--border); padding-left: 1.25rem;
}}
.p391-panel [hidden] {{ display: none; }}
.p391-step {{
  display: flex; align-items: center; justify-content: space-between; gap: 0.5rem;
  margin-top: 1rem; padding-top: 0.75rem; border-top: 1px solid var(--border);
}}
.p391-step button {{
  padding: 0.3rem 0.7rem; border: 1px solid var(--border); border-radius: 8px;
  background: var(--surface-2); color: var(--text); font: inherit; font-size: 13px;
  cursor: pointer;
}}
.p391-step button:disabled {{ color: var(--text-mute); cursor: default; }}
.p391-at {{ font-size: 13px; color: var(--text-mute); font-variant-numeric: tabular-nums; }}
.p391-finishes .facts a {{ color: var(--accent-bright); text-decoration: none; }}
.p391-few {{
  display: grid; grid-template-columns: repeat(auto-fit, minmax(15rem, 22rem));
  gap: 0.75rem; margin-top: 0.9rem;
}}
.p391-few .p391-facts {{
  background: var(--surface-2); border: 1px solid var(--border); border-radius: 10px;
  padding: 0.75rem 1rem 0.9rem;
}}
@media (max-width: 760px) {{
  .p391-split {{ grid-template-columns: minmax(0, 1fr); gap: 1rem 0; }}
  .p391-panel {{
    border-left: 0; padding-left: 0; border-top: 1px solid var(--border);
    padding-top: 0.85rem;
  }}
  .p391-plotwrap {{ padding-left: 3.9rem; }}
  .p391-ytitle {{ margin-left: -3.9rem; }}
  .p391-plot {{ height: 220px; }}
  .p391-dot {{ width: 9px; height: 9px; }}
}}

/* c: a shelf an archetype, a tile an event. */
.p391-shelf {{ padding: 1rem 0 0.35rem; border-top: 1px solid var(--border); }}
.p391-shelf:first-of-type {{ border-top: 0; padding-top: 0.75rem; }}
.p391-shelf-head {{
  display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between;
  gap: 0 1rem;
}}
.p391-shelf-name, .p391-shelf-name a {{
  font-family: {theme.DISPLAY_STACK}; font-size: 17px; font-weight: 600;
}}
.p391-shelf-name {{ color: var(--text); }}
.p391-shelf-meta {{ font-size: 13px; color: var(--text-mute); }}
.p391-results {{
  display: grid; grid-template-columns: repeat(auto-fill, minmax(10rem, 1fr));
  gap: 0.6rem; margin: 0.6rem 0 0.75rem;
}}
.p391-result {{
  min-width: 0; background: var(--surface-2); border: 1px solid var(--border);
  border-radius: 10px; padding: 0.55rem 0.75rem 0.65rem;
}}
.p391-place {{
  font-family: {theme.DISPLAY_STACK}; font-size: 24px; font-weight: 600; line-height: 1.2;
  color: var(--text); font-variant-numeric: tabular-nums;
}}
.p391-of {{ font-size: 13px; color: var(--text-mute); font-variant-numeric: tabular-nums; }}
.p391-arch {{ font-size: 13px; margin-top: 0.2rem; }}
.p391-ev {{ font-size: 14px; line-height: 1.35; margin-top: 0.25rem; overflow-wrap: anywhere; color: var(--text); }}
.p391-when {{ font-size: 12px; color: var(--text-mute); margin-bottom: 0.3rem; }}
.p391-result > a {{ font-size: 13px; color: var(--accent-bright); text-decoration: none; }}
.p391-result > a:hover {{ text-decoration: underline; }}
@media (max-width: 640px) {{
  .p391-results {{ grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.5rem; }}
  .p391-place {{ font-size: 21px; }}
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
  const say = document.createElement("span"); say.textContent = "events:"; bar.append(say);
  for (const [events, key] of EXAMPLES) {
    // The page's own name link (issue #333): the app's listener draws the pilot.
    const pick = document.createElement("a");
    pick.href = "#"; pick.dataset.opens = "pilot"; pick.dataset.key = key;
    pick.textContent = events; pick.title = "A pilot with " + events + " on record";
    bar.append(pick);
  }
  document.body.append(bar);
  function apply() {
    const [key, name] = VARIANTS[at];
    document.documentElement.dataset.protoVariant = key;
    url.searchParams.set("variant", key);
    history.replaceState(null, "", url);
    label.textContent = "#391 \\u00b7 " + key.toUpperCase() + " " + name;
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

  // b: a dot, or a step along the dots, shows that event's facts in the panel.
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


def _examples(db: Path) -> list[tuple[str, str]]:
    """A pilot for each size the issue asks to be shown: one event, the median two,
    the issue's own 33, and the longest record there is. The first by key at each
    size, so the pick does not move between launches."""
    conn = open_for_reading(db)
    counts = sorted(
        (events, pilot) for pilot, events in rows(conn.execute(
            """MATCH (p:Pilot)<-[:PILOTED_BY]-(:Deck)-[:PLAYED_AT]->(e:Event)
               RETURN p.pilot, count(DISTINCT e)""")))
    longest = counts[-1][0]
    picked = []
    for size in (1, 2, 33, longest):
        key = next((pilot for events, pilot in counts if events == size), None)
        if key is not None:
            picked.append((str(size), key))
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
                    .replace("__EXAMPLES__", json.dumps(_examples(args.db))))
    app.build_app(args.db).launch(**kwargs)


if __name__ == "__main__":
    main()
