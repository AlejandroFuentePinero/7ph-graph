"""PROTOTYPE for issue #397. Throwaway: no tests, never merged into main.

The question: two pilots ask "where have we both played, and how did each of us do?"
What should answer it, in place of a pair graph that redraws the table beside it?
Three variants of the Pilots tab's "Head-to-head" view, on the real app and the real
record, switched by ``?variant=`` and by the pill at the foot of the page.

    GRADIO_SERVER_PORT=7397 uv run python -m graph7ph.prototype_397 --db ../graph-7ph/data/graph

The pill's numbers each draw an example pair with that many shared events.

Each variant leads with a different part of the question:

- ``today``: the page as it is on main. The pair graph with its "Shared events"
  table, then the timeline.
- ``a`` Table: leads with the events. The "Shared events" table is the card and
  grows the two things only the graph held: what each pilot played, and the way to
  each list. No graph. The timeline under it stays as it is, the one picture left.
- ``b`` Finishes: leads with how each did. The pilot page's Finishes chart (#411)
  with two dots an event, one a pilot, on one vertical line. A dot, or the Older /
  Newer step, shows that event with both pilots' deck, finish and list in the panel.
  Under three shared events it is the facts alone, as on a pilot's page. The
  timeline goes: this is the same finishes on the same scale.
  After the owner's looks of 2026-12-14: a head over the card in two rows. First
  each pilot's player leaderboard box, as on a pilot's page. Then one thin strip
  for the shared events: how often the first pilot finished ahead of the second,
  between what each did there (best finish, most-played archetype). Always the
  first pilot against the second.
  A strip of the gap at each event stood under the chart for one round and went:
  whether the comparison flips over time is #398's question, and each bar restated
  the two dots over it (the commit before this one has it).
- ``c`` Tracks: everything on screen, nothing behind a click. One row an event,
  newest first, the first pilot's deck and finish on the left, the second's on the
  right, and between them one track from last to 1st holding both finishes. The
  timeline goes for the same reason.

Rulings held in all three: both finishes are kept on their own scale; a finish is
place / field with the imputed mark and its legend; a deck with no finish says so
and is drawn at no bound. ``a`` and ``c`` count nothing between the two pilots.
``b`` does, at the owner's ask of 2026-12-14, which reverses his ruling of
2026-11-15 (no tally between two named pilots).

How it is bolted on: ``app.py`` imports this module, gives the head-to-head view one
more block for the variants' markup, and marks today's cards so the page can fold
them. Each of those lines is marked ``PROTOTYPE #397``.
"""

import argparse
import html
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from itertools import combinations
from pathlib import Path

from graph7ph import numfmt, palette, parts, theme
from graph7ph.db import open_for_reading, rows
from graph7ph.query import PilotDeck, pilot_record
from graph7ph.render import moxfield_url

VARIANTS = [("today", "Today"), ("a", "Table"), ("b", "Finishes"), ("c", "Tracks")]

# The Finishes card's own floor (`app._FINISHES_CHART_FLOOR`): under it, no chart.
CHART_FLOOR = 3

# The two pilots' hues: the first two of the chart palette, by slot, as the
# timeline takes them today.
HUE_A, HUE_B = palette.CATEGORICAL[0], palette.CATEGORICAL[1]

# Two finishes this close on the scale would be one dot over the other. They keep
# their one vertical line, and each is drawn as a half: the first pilot's the left.
CLOSE = 0.025


def _app():
    # Imported late: `app` imports this module at load.
    from graph7ph import app
    return app


@dataclass(frozen=True)
class Meeting:
    """One event both pilots entered, with each pilot's deck there."""

    event: str
    date: datetime
    a: PilotDeck
    b: PilotDeck


def _meetings(conn, a: str, b: str) -> list[Meeting]:
    """The events both pilots entered, oldest first. No pilot on record entered one
    event twice, so a pilot's record holds one deck an event."""
    mine = {deck.event: deck for deck in pilot_record(conn, a)}
    theirs = {deck.event: deck for deck in pilot_record(conn, b)}
    return sorted(
        (Meeting(event, mine[event].date, mine[event], theirs[event])
         for event in mine.keys() & theirs.keys()),
        key=lambda meeting: (meeting.date, meeting.event))


def _shown(variants: str, body: str) -> str:
    """``body`` on show under the named variants (space separated) and no other."""
    classes = " ".join(f"p397-{key}" for key in variants.split())
    return f"<div class='p397 {classes}'>{body}</div>"


def _card(body: str) -> str:
    return f"<div class='insight-card'>{body}</div>"


def _swatch(colour: str) -> str:
    return f"<span class='key-dot' style='background:{colour}'></span>"


def _archetype(deck: PilotDeck, pages) -> str:
    app = _app()
    return (pages.named("archetype", deck.archetype) if deck.archetype
            else html.escape(app._NOTHING))


def _finish(deck: PilotDeck) -> str:
    return html.escape(_app()._finish_of(deck) or "No finish on record")


def _list(deck: PilotDeck, text: str = "Open") -> str:
    return parts.link(text, moxfield_url(deck.deck_id))


def _legend(meetings: list[Meeting]) -> str:
    """The imputed mark's legend, once, where a finish on screen carries the mark."""
    app = _app()
    if any(app._finish_is_imputed(deck) for m in meetings for deck in (m.a, m.b)):
        return f"<div class='facts-note'>{html.escape(app._IMPUTED_LEGEND)}.</div>"
    return ""


def _subject(names: tuple[str, str]) -> str:
    """The pair, named once over the card with each pilot's hue: the subject line
    and the key in one, for the variants that draw in the two hues."""
    a, b = names
    return (
        "<div class='subject-line p397-subject'>Head-to-head "
        f"<span class='subject-name'>{_swatch(HUE_A)}{a}</span> vs "
        f"<span class='subject-name'>{_swatch(HUE_B)}{b}</span></div>"
    )


# --- a: the table ---------------------------------------------------------------------


def _table(meetings: list[Meeting], names: tuple[str, str], pages) -> str:
    """One row an event, newest first: the event, then for each pilot what they
    played, how they finished and the way to the list. One number a column."""
    app = _app()

    def side(key: str, name: str, deck: PilotDeck) -> str:
        return (
            f"<div class='p397-side {key}'>"
            f"<span class='who'>{name}</span>"
            f"<span class='deck'>{_archetype(deck, pages)}</span>"
            f"<span class='fin'>{_finish(deck)}</span>"
            f"<span class='lst'>{_list(deck)}</span></div>"
        )

    head = (
        "<div class='p397-led-row head'><div class='ev'></div>"
        f"<div class='span'>{names[0]}</div><div class='span'>{names[1]}</div></div>"
        "<div class='p397-led-row head cols'><div class='ev'>Event</div>"
        + "<div class='p397-side'><span class='deck'>Deck</span>"
          "<span class='fin'>Finish</span><span class='lst'>List</span></div>" * 2
        + "</div>"
    )
    body = "".join(
        "<div class='p397-led-row'>"
        f"<div class='ev'>{html.escape(m.event)}<span class='when'>{app._day(m.date)}</span></div>"
        f"{side('a', names[0], m.a)}{side('b', names[1], m.b)}</div>"
        for m in reversed(meetings))
    return _card(
        parts.card_head("Shared events", parts.caption(
            f"{app._counted(len(meetings), 'event')} both entered, newest first."))
        + f"<div class='p397-led'>{head}{body}</div>{_legend(meetings)}"
    )


# --- b: the Finishes chart, for two ------------------------------------------------------


def _meeting_facts(at: int, m: Meeting, names: tuple[str, str], pages, *,
                   shown: bool, explained: bool = False) -> str:
    """One shared event as the panel states it: its name and day, then each pilot's
    deck, finish and list under their name."""
    app = _app()

    def side(colour: str, name: str, deck: PilotDeck) -> str:
        return (
            f"<div class='p397-who'>{_swatch(colour)}{name}</div>"
            "<dl class='facts'>"
            f"<dt>Archetype</dt><dd>{_archetype(deck, pages)}</dd>"
            f"<dt>Finish</dt><dd>{_finish(deck)}</dd>"
            f"<dt>Decklist</dt><dd>{_list(deck)}</dd></dl>"
        )

    note = (f"<div class='facts-note'>{html.escape(app._IMPUTED_LEGEND)}.</div>"
            if not explained and any(app._finish_is_imputed(d) for d in (m.a, m.b)) else "")
    return (
        f"<div class='p397-meet fin-facts' data-at='{at}'{'' if shown else ' hidden'}>"
        f"<div class='node-name'>{html.escape(m.event)}</div>"
        f"<div class='p397-when'>Registered {app._day(m.date)}</div>"
        f"{side(HUE_A, names[0], m.a)}{side(HUE_B, names[1], m.b)}{note}</div>"
    )


def _chart(meetings: list[Meeting], names: tuple[str, str], labels: tuple[str, str],
           pages, majors) -> str:
    """The Finishes card's chart with two dots an event. Same scale, same lines,
    same year marks, same panel and step (`app._finishes_chart`)."""
    app = _app()
    n = len(meetings)
    marks = []
    for at, m in enumerate(meetings):
        scores = [app._field_beaten(m.a), app._field_beaten(m.b)]
        placed = [score for score in scores if score is not None]
        if len(placed) == 2:
            marks.append(
                f"<span class='p397-join' style='--at:{at};--lo:{min(placed):.4f};"
                f"--hi:{max(placed):.4f}'></span>")
        # Level finishes (two team mates share a place), two a place apart in a big
        # field, or two decks with no finish: each dot is a half, on the one line.
        level = scores[0] == scores[1] or (
            len(placed) == 2 and abs(placed[0] - placed[1]) < CLOSE)
        major = m.event in majors
        for key, colour, label, deck, score in (
                ("a", HUE_A, labels[0], m.a, scores[0]),
                ("b", HUE_B, labels[1], m.b, scores[1])):
            said = html.escape(
                f"{label} at {m.event}, {app._finish_of(deck) or 'no finish'}"
                + (", major event" if major else ""), quote=True)
            classes = ("fin-dot" + ("" if score is not None else " unplaced")
                       + (" major" if major else "") + (" picked" if at == n - 1 else "")
                       + (f" level-{key}" if level else ""))
            height = f"--score:{score:.4f};" if score is not None else ""
            marks.append(
                f"<button type='button' class='{classes}' data-at='{at}' title='{said}' "
                f"aria-label='{said}' style='--at:{at};{height}--c:{colour}'></button>")

    runs: dict[int, list[int]] = {}
    for at, m in enumerate(meetings):
        runs.setdefault(m.date.year, []).append(at)
    starts = "".join(
        f"<span class='fin-rule' style='--at:{run[0]}'></span>"
        f"<span class='fin-tick' style='--at:{run[0]}'></span>"
        for run in list(runs.values())[1:])
    years = "".join(
        f"<span class='fin-year' style='--at:{(run[0] + run[-1] + 1) / 2:g}'>{year}</span>"
        for year, run in runs.items() if len(run) >= n / 10)

    def line(score: float, label: str = "") -> str:
        named = f"<i>{label}</i>" if label else ""
        return (f"<span class='fin-grid{'' if label else ' quarter'}' "
                f"style='--score:{score:g}'>{named}</span>")

    unplaced = any(deck.placement is None for m in meetings for deck in (m.a, m.b))
    lines = (line(1, "1st") + line(0.75) + line(0.5, "Mid field") + line(0.25)
             + line(0, "Last")
             + ("<span class='fin-grid none'><i>No finish</i></span>" if unplaced else ""))
    band = f"<span class='p397-band' style='--at:{n - 1}'></span>"
    held = sum(m.event in majors for m in meetings)
    # The pilots' key is the head over the card: this one holds the mark it cannot.
    key = ("<span class='key-chip'><span class='key-dot major'></span>"
           f"Major event ({held:,})</span>" if held else "")
    return (
        f"<div class='finishes p397-fin' data-n='{n}'><div class='fin-chart' style='--n:{n}'>"
        "<div class='fin-ytitle'>Place in the field</div>"
        f"<div class='fin-plot{' has-unplaced' if unplaced else ''}'>"
        f"{band}{lines}{starts}{''.join(marks)}</div>"
        f"<div class='fin-years'>{years}</div>"
        "<div class='fin-xtitle'>Shared events, oldest to newest</div>"
        f"<div class='key-chips fin-key'>{key}</div></div>"
        "<aside class='fin-panel'><div class='panel-eyebrow'>Selected</div>"
        + "".join(_meeting_facts(at, m, names, pages, shown=at == n - 1)
                  for at, m in enumerate(meetings))
        + "<div class='fin-step'><button type='button' data-step='-1'>‹ Older</button>"
        f"<span class='fin-at'>{n} of {n}</span>"
        "<button type='button' data-step='1' disabled>Newer ›</button></div>"
        "</aside></div>"
    )


def _here(colour: str, label: str, decks: list[PilotDeck], pages) -> str:
    """What one pilot did at the shared events, at their end of the head's strip: their
    best finish there and how often, and the archetype they played most there.
    Both are a pilot's own boxes (`app._pilot_tiles`), read off these events alone.

    Measured over the 29,065 pairs with a chart on 2026-12-14: a best finish is
    there to state for every pilot with a finish, and one archetype is clearly the
    most played for 74% of pilots. Top 8s were left out: for 48% of pairs neither
    pilot has one at a shared event, and the best finish already says so.
    """
    app = _app()
    placed = [deck for deck in decks if deck.placement is not None]
    note = ""
    if placed:
        lowest = min(deck.placement for deck in placed)
        at_best = [deck for deck in placed if deck.placement == lowest]
        ours = all(deck.placement_imputed is not None for deck in at_best)
        best = (app._ordinal(lowest) + (numfmt.IMPUTED_MARK if ours else "")
                + " <span class='base'>"
                + ("once" if len(at_best) == 1 else f"{len(at_best)} times") + "</span>")
        if ours:
            note = f"<div class='facts-note'>{html.escape(app._IMPUTED_LEGEND)}.</div>"
    else:
        best = html.escape(app._NOTHING)
    counts = Counter(deck.archetype for deck in decks if deck.archetype)
    if counts:
        name = min(counts, key=lambda name: (-counts[name], name))
        level = sum(n == counts[name] for n in counts.values()) - 1
        most = (f"{pages.named('archetype', name)} <span class='base'>"
                f"at {app._counted(counts[name], 'event')}"
                + (f", level with {app._counted(level, 'other')}" if level else "")
                + "</span>")
    else:
        most = html.escape(app._NOTHING)
    return (f"<div class='side'><div class='tile-label'>{_swatch(colour)}"
            f"{html.escape(label)}</div><dl class='facts'>"
            f"<dt>Best finish</dt><dd>{best}</dd>"
            f"<dt>Most played</dt><dd>{most}</dd></dl>{note}</div>")


def _head(meetings: list[Meeting], names: tuple[str, str], labels: tuple[str, str],
          boxes, pages) -> str:
    """Over the card, in two rows (the owner's look of 2026-12-14: one row of three
    left the middle box far taller than what it held).

    First each pilot's player leaderboard box, as their own page leads with, under
    their name in their hue. Then, with a chart, one thin strip for the shared
    events: how often the first pilot finished ahead of the second, in the owner's
    words, beside a bar split between the two, and at each end what that pilot
    did at those events."""
    def pilot(colour: str, name: str, lead) -> str:
        return (f"<div class='tile lead'><div class='p397-who'>{_swatch(colour)}{name}</div>"
                f"<div class='tile-label'>{html.escape(lead.label)}</div>{lead.body}</div>")

    top = (f"<div class='tiles p397-head'>{pilot(HUE_A, names[0], boxes[0])}"
           f"{pilot(HUE_B, names[1], boxes[1])}</div>")
    if len(meetings) < CHART_FLOOR:
        return top
    mid = ""
    both = [m for m in meetings if m.a.placement is not None and m.b.placement is not None]
    if both:
        app = _app()
        ahead = sum(m.a.placement < m.b.placement for m in both)
        behind = sum(m.a.placement > m.b.placement for m in both)
        of = (app._counted(len(both), "shared event") if len(both) == len(meetings)
              else f"{app._counted(len(both), 'event')} both finished")
        said = html.escape(
            f"{labels[0]} ahead at {ahead:,}, {labels[1]} ahead at {behind:,}"
            + (f", level at {len(both) - ahead - behind:,}" if ahead + behind < len(both)
               else ""), quote=True)
        mid = (
            "<div class='mid'>"
            f"<div class='tile-label'>{html.escape(labels[0])} finished ahead of "
            f"{html.escape(labels[1])}</div>"
            "<div class='figure'>"
            f"<span class='tile-value'>{(200 * ahead + len(both)) // (2 * len(both))}%</span>"
            f"<div class='lb-track' title='{said}'><span>{ahead:,}</span>"
            f"<span class='p397-split' role='img' aria-label='{said}' "
            f"style='--a:{ahead};--b:{behind};--n:{len(both)}'><i></i><i></i></span>"
            f"<span>{behind:,}</span></div></div>"
            f"<div class='tile-note'>{ahead:,} of {of}</div></div>")
    return (f"{top}<div class='tile p397-shared'>"
            f"{_here(HUE_A, labels[0], [m.a for m in meetings], pages)}{mid}"
            f"{_here(HUE_B, labels[1], [m.b for m in meetings], pages)}</div>")


def _finishes(meetings: list[Meeting], names: tuple[str, str], labels: tuple[str, str],
              pages, majors) -> str:
    app = _app()
    if len(meetings) >= CHART_FLOOR:
        return _card(app._chart_heading("Finishes at shared events")
                     + _chart(meetings, names, labels, pages, majors))
    head = app._chart_heading(
        "Finishes at shared events",
        caption_html=parts.caption(f"{app._counted(len(meetings), 'shared event')}."))
    blocks = "".join(
        _meeting_facts(at, m, names, pages, shown=True, explained=True)
        for at, m in reversed(list(enumerate(meetings))))
    return _card(f"{head}<div class='finishes few p397-fin'>{blocks}</div>{_legend(meetings)}")


# --- c: the tracks ----------------------------------------------------------------------


def _tracks(meetings: list[Meeting], names: tuple[str, str], labels: tuple[str, str],
            pages) -> str:
    """One row an event, newest first. The first pilot's deck and finish to the left
    of a track, the second's to the right, and both finishes on the track between:
    last at its left end, 1st at its right."""
    app = _app()

    def side(key: str, colour: str, name: str, deck: PilotDeck) -> str:
        return (
            f"<div class='p397-side {key}'>"
            f"<span class='who'>{_swatch(colour)}{name}</span>"
            f"<span class='deck'>{_archetype(deck, pages)}"
            f"<span class='lst'>{_list(deck, 'List')}</span></span>"
            f"<span class='fin'>{_finish(deck)}</span></div>"
        )

    def track(m: Meeting) -> str:
        scores = [app._field_beaten(m.a), app._field_beaten(m.b)]
        placed = [score for score in scores if score is not None]
        level = len(placed) == 2 and abs(placed[0] - placed[1]) < CLOSE / 2
        marks = ""
        if len(placed) == 2:
            marks += (f"<span class='join' style='--lo:{min(placed):.4f};"
                      f"--hi:{max(placed):.4f}'></span>")
        for key, colour, label, deck, score in (
                ("a", HUE_A, labels[0], m.a, scores[0]),
                ("b", HUE_B, labels[1], m.b, scores[1])):
            if score is None:
                continue
            said = html.escape(f"{label}, {app._finish_of(deck)}", quote=True)
            marks += (f"<span class='mark{f' level-{key}' if level else ''}' title='{said}' "
                      f"style='--score:{score:.4f};--c:{colour}'></span>")
        return f"<div class='trk'><span class='mid'></span>{marks}</div>"

    head = (
        "<div class='p397-trk-row head'><div class='ev'>Event</div>"
        f"<div class='p397-side a'><span class='name'>{names[0]}{_swatch(HUE_A)}</span></div>"
        "<div class='scale'><span>Last</span><span>Mid field</span><span>1st</span></div>"
        f"<div class='p397-side b'><span class='name'>{_swatch(HUE_B)}{names[1]}</span></div>"
        "</div>"
    )
    body = "".join(
        "<div class='p397-trk-row'>"
        f"<div class='ev'>{html.escape(m.event)}<span class='when'>{app._day(m.date)}</span></div>"
        f"{side('a', HUE_A, names[0], m.a)}{track(m)}{side('b', HUE_B, names[1], m.b)}</div>"
        for m in reversed(meetings))
    return _card(
        parts.card_head("Shared events", parts.caption(
            f"{app._counted(len(meetings), 'event')} both entered, newest first. "
            "Each track runs from last place to 1st."))
        + f"<div class='p397-trk'>{head}{body}</div>{_legend(meetings)}"
    )


# --- what the page is handed ------------------------------------------------------------


def cards(conn, a: str, b: str, pilot_labels: dict[str, str], pages, majors, box) -> str:
    """The head-to-head view's variants for a pair, each on show under its own key."""
    app = _app()
    if a == b:
        return _shown("a b c", _card(app._state_message(
            "Pick two different pilots to compare.")))
    labels = (pilot_labels[a], pilot_labels[b])
    # A name is the way to that pilot's page (issue #333).
    names = (pages.link("pilot", a, labels[0]), pages.link("pilot", b, labels[1]))
    plain = app._subject_line("Head-to-head", *labels)
    meetings = _meetings(conn, a, b)
    if not meetings:
        # Under `a` the timeline's card stays, and says this itself.
        return (_shown("a", plain)
                + _shown("b c", plain + _card(app._state_message(
                    f"{labels[0]} and {labels[1]} have never met."))))
    return (
        _shown("a", plain + _table(meetings, names, pages))
        + _shown("b", plain + _head(meetings, names, labels, (box(a), box(b)), pages)
                 + _finishes(meetings, names, labels, pages, majors))
        + _shown("c", _subject(names) + _tracks(meetings, names, labels, pages))
    )


# The hidden block that answers a click on one of the pill's example pairs: it hands
# the two keys to the app, which sets both pickers and draws.
PICK_JS = """
document.addEventListener('click', (event) => {
  const link = event.target.closest('a[data-p397-a]');
  if (!link) return;
  event.preventDefault();
  const tab = [...document.querySelectorAll('[role=tablist] [role=tab]')]
    .find((tab) => tab.textContent.trim() === 'Pilots');
  if (tab.getAttribute('aria-selected') !== 'true') tab.click();
  trigger('click', {a: link.dataset.p397A, b: link.dataset.p397B});
});
"""

# Between setting the pickers and drawing: the pickers' own change steps take the
# drawn result down, and have to land first.
SETTLE_JS = "async () => { await new Promise((done) => setTimeout(done, 900)); }"


# --- what is bolted onto the page -----------------------------------------------------


def _page_css() -> str:
    keys = [key for key, _ in VARIANTS]
    hide = ",\n".join(f'html[data-p397="{key}"] .p397:not(.p397-{key})' for key in keys)
    # One of the page's own cards that is not on show keeps its width and gives up
    # its height, so the graph in it is drawn at the size it is shown at.
    fold = ",\n".join(f'html[data-p397="{key}"] .p397g:not(.p397-{key})' for key in keys)
    stack = theme.GRAPH_STACK_PX
    return f"""
{hide} {{ display: none !important; }}
{fold} {{
  height: 0 !important; min-height: 0 !important; overflow: hidden !important;
  visibility: hidden !important; padding: 0 !important; margin: 0 !important;
  border: 0 !important;
}}
.p397 > .insight-card {{ margin-bottom: 1.25rem; }}
.p397 a[data-opens], .p397 a[target] {{ color: var(--accent-bright); text-decoration: none; }}
.p397 a[data-opens]:hover, .p397 a[target]:hover {{ text-decoration: underline; }}
.p397-subject .subject-name {{ display: inline-flex; align-items: baseline; gap: 0.4rem; }}
.p397-subject .subject-name a {{ color: inherit; }}
.p397-subject .key-dot {{ align-self: center; }}
.p397 .when {{ display: block; font-size: 12px; color: var(--text-mute); }}

/* a: the table. One grid for the head and every row, a side three columns of it. */
.p397-led {{ margin-top: 0.9rem; font-size: 14px; }}
.p397-led-row {{
  display: grid; align-items: baseline; column-gap: 0.9rem;
  grid-template-columns: minmax(9rem, 1.5fr) repeat(2, minmax(6rem, 1.2fr) 6.2rem 2.6rem);
  padding: 0.5rem 0; border-bottom: 1px solid var(--border);
}}
.p397-led-row:last-child {{ border-bottom: 0; }}
.p397-led .p397-side {{ display: contents; }}
.p397-led .who {{ display: none; }}
.p397-led .fin {{ text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }}
.p397-led .ev, .p397-led .deck {{ min-width: 0; overflow-wrap: anywhere; }}
.p397-led-row.head {{
  font-size: 11px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;
  color: var(--text-mute); padding: 0.3rem 0;
}}
.p397-led-row.head .span {{
  grid-column: span 3; font-size: 13px; letter-spacing: 0; text-transform: none;
  color: var(--text); border-bottom: 1px solid var(--border); padding-bottom: 0.3rem;
}}
.p397-led-row.head:first-child {{ border-bottom: 0; padding-bottom: 0; }}
@media (max-width: {stack}px) {{
  .p397-led-row.head {{ display: none; }}
  .p397-led-row {{ display: block; padding: 0.65rem 0; }}
  .p397-led .ev {{ font-weight: 600; margin-bottom: 0.35rem; }}
  .p397-led .p397-side {{
    display: grid; grid-template-columns: minmax(0, 1fr) max-content 2.6rem;
    column-gap: 0.7rem; align-items: baseline; padding: 0.15rem 0;
  }}
  .p397-led .who {{
    display: block; grid-column: 1 / -1; font-size: 12px; color: var(--text-dim);
  }}
}}

/* b: the Finishes chart's own classes, with two dots an event and a line between. */
.p397-join {{
  position: absolute; left: calc((var(--at) + 0.5) / var(--n) * 100%); width: 0;
  bottom: calc(10px + var(--lo) * (100% - 20px));
  height: calc((var(--hi) - var(--lo)) * (100% - 20px));
  border-left: 1px solid var(--text-mute); pointer-events: none; z-index: -1;
}}
.p397-fin .fin-dot.level-a {{ clip-path: inset(-6px 50% -6px -6px); }}
.p397-fin .fin-dot.level-b {{ clip-path: inset(-6px -6px -6px 50%); }}
/* The selected event: a band up its column. */
.p397-band {{
  position: absolute; top: 0; bottom: 0; z-index: -2; pointer-events: none;
  left: calc(var(--at) / var(--n) * 100%); width: calc(100% / var(--n));
  background: var(--surface-2); border-left: 1px solid var(--border);
  border-right: 1px solid var(--border); box-sizing: border-box;
}}
/* The head, in two rows: each pilot's leaderboard box, then one thin strip for
   the shared events, the share the first finished ahead of the second between
   what each pilot did there. */
.p397-head {{ grid-template-columns: repeat(2, minmax(0, 1fr)); margin-bottom: 0.75rem; }}
.p397-head .p397-who {{ margin: 0 0 0.45rem; font-size: 16px; }}
.p397-shared {{
  display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr) minmax(0, 1fr);
  gap: 0.75rem 2rem; align-items: start; margin-bottom: 1.25rem;
}}
.p397-shared .side:last-child {{ grid-column: 3; }}
.p397-shared .tile-label {{ display: flex; align-items: center; gap: 0.4rem; }}
.p397-shared .tile-label .key-dot {{ width: 8px; height: 8px; }}
.p397-shared .facts {{ margin-top: 0.3rem; }}
.p397-shared .facts .base {{ color: var(--text-mute); }}
.p397-shared .facts a {{ color: var(--accent-bright); text-decoration: none; }}
.p397-shared .figure {{ display: flex; align-items: center; gap: 1rem; margin-top: 0.1rem; }}
.p397-shared .figure .tile-value {{ margin: 0; }}
/* The bar beside the share: the first pilot's events at its left in their hue, the
   second's at its right in theirs, a level finish the ground between. */
.p397-shared .lb-track {{ flex: 1 1 auto; margin: 0; font-variant-numeric: tabular-nums; }}
.p397-split {{
  flex: 1 1 auto; display: flex; justify-content: space-between; height: 8px;
  border-radius: 4px; overflow: hidden; background: var(--border);
}}
.p397-split i {{ display: block; height: 100%; }}
.p397-split i:first-child {{ width: calc(var(--a) / var(--n) * 100%); background: {HUE_A}; }}
.p397-split i:last-child {{ width: calc(var(--b) / var(--n) * 100%); background: {HUE_B}; }}
@media (max-width: {stack}px) {{
  .p397-head, .p397-shared {{ grid-template-columns: minmax(0, 1fr); }}
  .p397-shared .mid {{ order: -1; }}
  .p397-shared .side:last-child {{ grid-column: auto; }}
}}
.p397-when {{ margin: -0.4rem 0 0.6rem; font-size: 12px; color: var(--text-mute); }}
.p397-who {{
  display: flex; align-items: center; gap: 0.4rem; margin: 0.75rem 0 0.3rem;
  font-size: 14px; font-weight: 600; color: var(--text);
}}
.p397-who a {{ color: inherit; }}
.p397-fin .key-chip a {{ color: inherit; }}

/* c: the tracks. A row is the event, the first pilot, the track, the second pilot. */
.p397-trk {{ margin-top: 0.9rem; font-size: 14px; }}
.p397-trk-row {{
  display: grid; align-items: center; column-gap: 1rem;
  grid-template-columns: minmax(8rem, 1fr) minmax(0, 1fr) minmax(10rem, 2fr) minmax(0, 1fr);
  padding: 0.55rem 0; border-bottom: 1px solid var(--border);
}}
.p397-trk-row:last-child {{ border-bottom: 0; }}
.p397-trk .ev {{ min-width: 0; overflow-wrap: anywhere; }}
.p397-trk .p397-side {{
  display: grid; grid-template-columns: minmax(0, 1fr) max-content; column-gap: 0.8rem;
  align-items: baseline; min-width: 0;
}}
.p397-trk .p397-side.a {{ text-align: right; }}
.p397-trk .p397-side.b {{ grid-template-columns: max-content minmax(0, 1fr); }}
.p397-trk .p397-side.b .fin {{ order: -1; }}
.p397-trk .who {{ display: none; }}
.p397-trk .deck {{ min-width: 0; overflow-wrap: anywhere; }}
.p397-trk .lst {{ display: block; font-size: 12px; }}
.p397-trk .fin {{ font-variant-numeric: tabular-nums; white-space: nowrap; }}
.p397-trk .trk {{
  position: relative; height: 26px; margin: 0 7px;
  background: linear-gradient(var(--border), var(--border)) center / 100% 1px no-repeat;
}}
.p397-trk .trk::before, .p397-trk .trk::after, .p397-trk .trk .mid {{
  content: ""; position: absolute; top: 7px; bottom: 7px; width: 0;
  border-left: 1px solid var(--text-mute);
}}
.p397-trk .trk::before {{ left: 0; }}
.p397-trk .trk::after {{ left: 100%; }}
.p397-trk .trk .mid {{ left: 50%; top: 9px; bottom: 9px; border-left-color: var(--border); }}
.p397-trk .trk .join {{
  position: absolute; top: 50%; height: 0; left: calc(var(--lo) * 100%);
  width: calc((var(--hi) - var(--lo)) * 100%); border-top: 2px solid var(--text-mute);
  translate: 0 -1px;
}}
.p397-trk .trk .mark {{
  position: absolute; top: 50%; left: calc(var(--score) * 100%); width: 12px; height: 12px;
  border-radius: 50%; background: var(--c); translate: -50% -50%;
  box-shadow: 0 0 0 2px var(--surface);
}}
.p397-trk .trk .mark.level-a {{ translate: -50% -100%; }}
.p397-trk .trk .mark.level-b {{ translate: -50% 0; }}
.p397-trk-row.head {{
  font-size: 11px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;
  color: var(--text-mute); padding: 0.3rem 0 0.4rem;
}}
.p397-trk-row.head .name {{
  display: inline-flex; align-items: center; gap: 0.4rem; font-size: 13px;
  letter-spacing: 0; text-transform: none; color: var(--text);
}}
.p397-trk-row.head .p397-side {{ display: block; }}
.p397-trk-row.head a {{ color: inherit; }}
.p397-trk .scale {{ display: flex; justify-content: space-between; margin: 0 7px; }}
.p397-trk .scale span {{ flex: 1 1 0; text-align: center; }}
.p397-trk .scale span:first-child {{ text-align: left; translate: -7px 0; }}
.p397-trk .scale span:last-child {{ text-align: right; translate: 7px 0; }}
@media (max-width: {stack}px) {{
  .p397-trk-row {{
    grid-template-columns: minmax(0, 1fr); row-gap: 0.3rem; padding: 0.7rem 0;
  }}
  .p397-trk-row.head .ev, .p397-trk-row.head .p397-side {{ display: none; }}
  .p397-trk .ev {{ font-weight: 600; }}
  .p397-trk .trk {{ order: 1; }}
  .p397-trk .p397-side.a {{ order: 2; text-align: left; }}
  .p397-trk .p397-side.b {{ order: 3; }}
  .p397-trk .p397-side, .p397-trk .p397-side.b {{
    grid-template-columns: minmax(0, 1fr) max-content;
  }}
  .p397-trk .p397-side.b .fin {{ order: 0; }}
  .p397-trk .who {{
    display: flex; align-items: center; gap: 0.4rem; grid-column: 1 / -1;
    font-size: 12px; color: var(--text-dim);
  }}
  .p397-trk .lst {{ display: inline; margin-left: 0.6rem; }}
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
  const say = document.createElement("span"); say.textContent = "shared events:"; bar.append(say);
  for (const [text, title, a, b] of EXAMPLES) {
    const pick = document.createElement("a");
    pick.href = "#"; pick.dataset.p397A = a; pick.dataset.p397B = b;
    pick.textContent = text; pick.title = title;
    bar.append(pick);
  }
  document.body.append(bar);

  // b: a dot, or a step, selects its event: both of its dots, and its facts.
  function pick(card, now) {
    const n = Number(card.dataset.n);
    card.querySelectorAll(".fin-dot").forEach((dot) =>
      dot.classList.toggle("picked", Number(dot.dataset.at) === now));
    card.querySelectorAll(".p397-band").forEach((band) => band.style.setProperty("--at", now));
    card.querySelectorAll(".p397-meet").forEach((meet) => {
      meet.hidden = Number(meet.dataset.at) !== now;
    });
    card.querySelector(".fin-at").textContent = (now + 1) + " of " + n;
    const [older, newer] = card.querySelectorAll(".fin-step button");
    older.disabled = now === 0;
    newer.disabled = now === n - 1;
    card.dataset.now = now;
  }
  document.addEventListener("click", (event) => {
    const card = event.target.closest(".p397-fin[data-n]");
    if (!card) return;
    const dot = event.target.closest(".fin-dot");
    if (dot) return pick(card, Number(dot.dataset.at));
    const step = event.target.closest(".fin-step button");
    if (!step) return;
    const now = "now" in card.dataset ? Number(card.dataset.now) : Number(card.dataset.n) - 1;
    pick(card, now + Number(step.dataset.step));
  });

  function apply() {
    const [key, name] = VARIANTS[at];
    document.documentElement.dataset.p397 = key;
    url.searchParams.set("variant", key);
    history.replaceState(null, "", url);
    label.textContent = "#397 \\u00b7 " + (key === "today" ? "" : key.toUpperCase() + " ") + name;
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


def _examples(db: Path) -> list[tuple[str, str, str, str]]:
    """A pair for each size the issue asks to be shown (two shared events, four,
    twenty or more), plus a pair that never met, one that met once, the pair with
    the most shared events, and a pair with a meeting where one has no finish. The
    first by key in each case."""
    conn = open_for_reading(db)
    field: dict[str, dict[str, int | None]] = defaultdict(dict)
    for pilot, event, placement in rows(conn.execute(
        """MATCH (p:Pilot)<-[:PILOTED_BY]-(d:Deck)-[:PLAYED_AT]->(e:Event)
           RETURN p.pilot, e.event, d.placement""")):
        field[event][pilot] = placement
    shared: Counter = Counter()
    gaps: Counter = Counter()
    for entered in field.values():
        for a, b in combinations(sorted(entered), 2):
            shared[a, b] += 1
            if entered[a] is None or entered[b] is None:
                gaps[a, b] += 1
    pilots = sorted({pilot for entered in field.values() for pilot in entered})
    picked = []
    never = next((a, b) for a, b in combinations(pilots, 2) if (a, b) not in shared)
    picked.append(("0", "A pair that never met", *never))
    most = max(shared.values())
    for n in (1, 2, 4, 20, most):
        pair = min((pair for pair, k in shared.items() if k == n), default=None)
        if pair is not None:
            picked.append((str(n), f"A pair with {n} shared events", *pair))
    gap = min(pair for pair in gaps if shared[pair] == 4)
    picked.append(("no finish", "Four shared events, one of them with no finish for one pilot",
                   *gap))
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
