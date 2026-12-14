"""PROTOTYPE for issue #395. Throwaway: no tests, never merged into main.

The question: on a pilot's page, how is a pilot shown what they play ("What do I
play? Am I a specialist or do I play everything?") without a node-link graph that
redraws the table printed beside it? Three variants of the Pilots tab's "Pilot
overview", on the real app and the real record, switched by ``?variant=`` and by the
pill at the foot of the page (arrow keys too). Built on main, where #411's Finishes
card is. #412 (the player card in the page head, #392's pick) is not merged yet, so
the head here is a stand-in for it, ported from the tag
``archive/prototype-392-pilot-standing``: its "Most-played archetype" box is in this
issue's blast zone and has to be on the page to be judged. For the same reason the
Finishes card states no average, as #412 leaves it.

Each variant gives the answer a different home:

  today  Today    the page as it is on main: the Archetype affinity graph with the
                  "Archetypes played" table in its panel
  a      Key      NO CARD. The Finishes chart's colour key is completed: every
                  archetype is named with its events and its link, where today five
                  are and the rest are "N other archetypes". A swatch (or a pointer
                  over a name) lights that archetype's dots, so the chart also says
                  when it was played and how it finished. Broad classes are one line
                  of counts under it
  b      Strips   a SHARE. One strip is the whole record, cut by archetype, the most
                  played first, in the chart's own hues: a specialist is one long
                  block, a pilot who plays everything is slivers. A second strip
                  cuts the same events by broad class. The names are a key under
                  each strip and nothing else is drawn
  c      Lanes    a TIMELINE. A lane an archetype, the most played first, a mark an
                  event, on the Finishes chart's own order of events: what a pilot
                  keeps coming back to, and when they left it. The broad class is a
                  tag under each name. Past eight archetypes, those played once
                  share the last lane

  d      Specialisation  after the owner's first look (2026-12-14): a is too empty,
                  the card should be about specialisation and mastery, and grey says
                  very little. So b's strip, with a hue for each of the eight most
                  played (the chart's dots take the same eight), and under it a row
                  for every archetype played three times or more: its events and
                  their share, the top 8s with it, the best finish with it, and where
                  the pilot stands among everyone who has played it, when that is in
                  the first three. Broad classes are labelled bars, where a bar's
                  length is the only thing its colour has to say

  e      Reviewed  d after a review of it (2026-12-14, one pass by its builder and
                  one by a reviewer who had not seen it built). The card opens on
                  the answer as a sentence ("37 of 61 events on Storm."). It is
                  there only for a pilot with an archetype played three times or
                  more (383 of the 588 with a chart): the others keep main's key and
                  get no card. The best finish column is gone (the head states it),
                  the standing is gone too (a note under the name at first, which the
                  owner found confusing), the strip's tail past the last hue is one segment, a pilot with one
                  archetype gets no strip, and the head's "Most-played archetype"
                  box is off the page wherever the card is on it. After the owner's
                  look at that: the strip names each segment that has the room (the
                  name alone, by his second note), a pointer over a segment or a row (or a tap) lights
                  the other and that archetype's dots in the chart, every archetype
                  has a row (no "Also played") counting its events, top 8s and wins
                  (wins by his later note, which also took the standing off; only
                  the top 8s keep a share, and a majors column came out, both after
                  he asked whether the table needs them), the five most played
                  keep main's five hues and the rest are "others" in grey, on the
                  strip, the rows and the chart alike, and the broad classes are a box of
                  their own beside the strip and the table, with their own sentence and,
                  by his note, a pie under the bars in steps of one hue, naming its three
                  largest classes and calling the rest "others"

Under b, c and d the Finishes key names its hues and counts nothing, since the card
under it does. Under every variant a pilot with one or two events gets no card: the
event blocks of the Finishes card already name each archetype.

Measured on the 2026-12-12 build: every event on record has one deck of the pilot's
and every deck one broad class, so events split cleanly both ways. The class is the
deck's and not the archetype's: 243 of the 588 pilots with a chart played some
archetype under two classes or more, which is why no variant sets archetypes under
their class as the graph does. One deck on record has no archetype and is in none of
the three.

Run from the worktree, against the main checkout's built graph (read-only)::

    GRADIO_SERVER_PORT=7395 uv run python -m graph7ph.prototype_395 --db ../graph-7ph/data/graph

The pill's buttons pick an example pilot. ``app.py`` carries the few lines that hand
the page its variants, each marked ``PROTOTYPE #395``.
"""

import argparse
import html
import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from graph7ph import numfmt, palette, parts, theme, trends
from graph7ph.db import open_for_reading, rows

VARIANTS = [("today", "Today"), ("a", "Key"), ("b", "Strips"), ("c", "Lanes"),
            ("d", "Specialisation"), ("e", "Reviewed")]

# The Finishes card's own two numbers (`app._FINISHES_CHART_FLOOR`, `_FINISHES_HUES`).
CHART_FLOOR = 3
HUES = 5

# Variant d gives a hue to this many archetypes, the whole of the chart palette, and a
# row to an archetype played this many times, the floor the chart and the head's
# boxes have. A pilot's standing among an archetype's pilots is stated when the
# archetype has this many pilots on record and the pilot is in the first few.
WIDE_HUES = len(palette.CATEGORICAL)
ROW_FLOOR = 3
STANDING_PILOTS = 10
STANDING_TOP = 3

# Variant c gives every archetype a lane up to this many, and past it folds the
# archetypes played once into one.
LANES = 8

NEUTRAL = theme.TOKENS["text-mute"]


def _app():
    # Imported late: `app` imports this module at load.
    from graph7ph import app
    return app


def _shown(variants: str, body: str, card: bool = False) -> str:
    """``body`` on show under the named variants (space separated) and no other."""
    classes = " ".join(f"p395-{key}" for key in variants.split())
    return f"<div class='p395{' p395-cardwrap' if card else ''} {classes}'>{body}</div>"


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


# --- the page head: a stand-in for #412 ----------------------------------------------

_FIELD: dict = {}


def _field(conn) -> dict:
    """What is read off the whole record once: the graph does not change under a run."""
    if not _FIELD:
        board = trends.run_series(conn, trends.PlayerLeaderboard())
        finishes, _, anchor = trends._major_finishes(conn)
        line = trends._months_before(anchor, trends.RACE_RECENCY_MONTHS)
        with_it: dict[str, Counter] = {}
        for name, who, events in rows(conn.execute(
            """MATCH (p:Pilot)<-[:PILOTED_BY]-(d:Deck)-[:PLAYED_AT]->(e:Event),
                     (d)-[:HAS_ARCHETYPE {isPrimary: true}]->(a:Archetype)
               RETURN a.name, p.pilot, count(DISTINCT e)""")):
            with_it.setdefault(name, Counter())[who] = events
        _FIELD.update(
            with_it=with_it,
            events=next(iter(rows(conn.execute("MATCH (e:Event) RETURN count(e)"))))[0],
            board={cell.pilot: cell for cell in board.cells},
            held={pilot: (len(majors), sum(1 for date, _ in majors if date > line))
                  for pilot, majors in finishes.items()},
        )
    return _FIELD


def _rank_strip(conn, pilot: str) -> str:
    field = _field(conn)
    cell = field["board"].get(pilot)
    need = trends.MIN_CAREER_MAJORS
    if cell is not None:
        places = len(field["board"])
        said = html.escape(
            f"Could sit anywhere from {_ordinal(cell.rank_low)} to "
            f"{_ordinal(cell.rank_high)}, read off {cell.majors} major events", quote=True)
        return (
            f"<div class='p395-standing standings' style='--places:{places}'>"
            "<div class='p395-eyebrow'>Player leaderboard</div>"
            f"<div class='p395-rank'><span class='p395-rank-n'>{_ordinal(cell.rank)}</span>"
            f" of {places} ranked players</div>"
            f"<div class='p395-track' title='{said}'><span>1st</span>"
            f"<span class='rank-track' role='img' aria-label='{said}' "
            f"style='--low:{cell.rank_low};--high:{cell.rank_high};"
            f"--rank:{cell.rank}'><span class='rank-bar'></span>"
            f"<span class='rank-mark'></span></span><span>{_ordinal(places)}</span></div>"
            "</div>"
        )
    held, recent = field["held"].get(pilot, (0, 0))
    pips = "".join(
        f"<span class='p395-pip{' on' if at < held else ''}'></span>" for at in range(need))
    short = (f"{recent} of {trends.MIN_RECENT_MAJORS} in the last twelve months"
             if held >= need else f"{held} of {need} major events")
    return (
        "<div class='p395-standing'>"
        "<div class='p395-eyebrow'>Player leaderboard</div>"
        "<div class='p395-rank'>Not ranked yet</div>"
        f"<div class='p395-short'><span class='p395-pips'>{pips}</span>{short}</div></div>"
    )


def _box(label: str, value: str, note: str) -> str:
    return ("<div class='tile'>"
            f"<div class='tile-label'>{html.escape(label)}</div>"
            f"<div class='tile-value'>{value}</div>"
            f"<div class='tile-note'>{html.escape(note)}</div></div>")


def _card_boxes(conn, record, pages) -> str:
    """The four boxes beside the rank, for a pilot with a chart, as #392 picked."""
    events = {deck.event for deck in record}
    if len(events) < CHART_FLOOR:
        return ""
    app = _app()
    on_record = _field(conn)["events"]
    played = _box("Events played",
                  f"{len(events):,} ({numfmt.share(len(events) / on_record)})",
                  f"of {on_record:,} on record")
    best: dict[str, int] = {}
    for deck in record:
        if deck.placement is not None:
            best[deck.event] = min(deck.placement, best.get(deck.event, deck.placement))
    cuts = sum(1 for place in best.values() if place <= 8)
    top8 = _box("Top 8s", f"{cuts:,} ({round(cuts / len(events) * 100)}%)",
                f"of {app._counted(len(events), 'event')} played")
    placed = [deck for deck in record if deck.placement is not None]
    if placed:
        lowest = min(deck.placement for deck in placed)
        at_best = [deck for deck in placed if deck.placement == lowest]
        ours = all(deck.placement_imputed is not None for deck in at_best)
        finish = _box("Best finish", _ordinal(lowest) + (numfmt.IMPUTED_MARK if ours else ""),
                      "once" if len(at_best) == 1 else f"{len(at_best)} times")
    else:
        finish = _box("Best finish", html.escape(app._NOTHING), "No finish on record")
    archetypes = Counter(
        archetype for archetype, _ in sorted(
            {(d.archetype, d.event) for d in record if d.archetype}))
    if archetypes:
        (name, at), *_ = archetypes.most_common(1)
        level = sum(1 for count in archetypes.values() if count == at) - 1
        most = _box("Most-played archetype", pages.named("archetype", name),
                    f"at {app._counted(at, 'event')}"
                    + (f", level with {level} other" + ("" if level == 1 else "s")
                       if level else ""))
    else:
        most = _box("Most-played archetype", html.escape(app._NOTHING),
                    "No archetype on record")
    return played + top8 + finish + most.replace("class='tile'", "class='tile p395-most'", 1)


def _has_card(record) -> bool:
    """Whether e gives the pilot a card: some archetype played `ROW_FLOOR` times."""
    counts = Counter(deck.archetype for deck in record if deck.archetype)
    return max(counts.values(), default=0) >= ROW_FLOOR


def heads(conn, pilot: str, name: str, descriptor: str, record, pages) -> str:
    """The page head as #412 is to build it, the same under every variant here."""
    bare = parts.page_head(name, descriptor)
    card = (f"<div class='p395-head{' has-card' if _has_card(record) else ''}'>"
            f"{_rank_strip(conn, pilot)}{_card_boxes(conn, record, pages)}</div>")
    return bare[:-len("</div>")] + card + "</div>"


# --- what a pilot played --------------------------------------------------------------


@dataclass
class Played:
    """A pilot's record as the three variants read it, oldest event first."""

    decks: list                      # the record, oldest first
    counts: Counter                  # events by archetype
    ranked: list[str]                # archetypes, the most played first, then by name
    hue: dict[str, str]              # the chart's hue for the five most played
    wide: dict[str, str]             # d's hue for the eight most played
    classes: Counter                 # events by broad class
    of: dict[str, list[str]]         # an archetype's broad classes, the most played first

    def colour(self, name: str, wide: bool = False) -> str:
        return (self.wide if wide else self.hue).get(name, NEUTRAL)

    def width(self) -> str:
        app = _app()
        return (f"{app._counted(len(self.ranked), 'archetype')} in "
                f"{app._counted(len(self.classes), 'broad class', 'broad classes')}")


def _played(conn, pilot: str, record) -> Played:
    decks = record[::-1]
    counts = Counter(deck.archetype for deck in decks if deck.archetype)
    # The chart's own order, so a hue here is the hue of that archetype's dots.
    ranked = sorted(counts, key=lambda name: (-counts[name], name))
    klass = dict(rows(conn.execute(
        """MATCH (:Pilot {pilot: $pilot})<-[:PILOTED_BY]-(d:Deck)-[:HAS_MACRO]->(m:`Macro`)
           RETURN d.deckId, m.name""", {"pilot": pilot})))
    classes = Counter(klass[deck.deck_id] for deck in decks if deck.deck_id in klass)
    under: dict[str, Counter] = {}
    for deck in decks:
        if deck.archetype and deck.deck_id in klass:
            under.setdefault(deck.archetype, Counter())[klass[deck.deck_id]] += 1
    of = {name: sorted(found, key=lambda k: (-found[k], k)) for name, found in under.items()}
    return Played(decks, counts, ranked, dict(zip(ranked[:HUES], palette.CATEGORICAL)),
                  dict(zip(ranked[:WIDE_HUES], palette.CATEGORICAL)), classes, of)


def _swatch(colour: str) -> str:
    return f"<span class='key-dot' style='background:{colour}'></span>"


def _major_chip(played: Played, majors) -> str:
    held = sum(deck.event in majors for deck in played.decks)
    return ("<span class='key-chip'><span class='key-dot major'></span>"
            f"Major event ({held:,})</span>") if held else ""


def _class_line(played: Played) -> str:
    ranked = sorted(played.classes, key=lambda k: (-played.classes[k], k))
    return ", ".join(f"{html.escape(k)} ({played.classes[k]:,})" for k in ranked)


# --- a: the chart's key, completed ----------------------------------------------------


def _key_full(played: Played, pages, majors) -> str:
    app = _app()
    chips = "".join(
        f"<span class='key-chip p395-chip' data-arch='{at}'>"
        f"<button type='button' class='key-dot' style='background:{played.colour(name)}' "
        f"aria-pressed='false' title='Light the events on {html.escape(name, quote=True)}' "
        f"aria-label='Light the events on {html.escape(name, quote=True)}'></button>"
        f"<span>{pages.named('archetype', name)} ({played.counts[name]:,})</span></span>"
        for at, name in enumerate(played.ranked))
    major = _major_chip(played, majors)
    return (
        "<div class='p395-key'>"
        + (f"<div class='key-chips fin-key'>{major}</div>" if major else "")
        + f"<div class='p395-eyebrow'>{app._counted(len(played.ranked), 'archetype')}</div>"
        f"<div class='key-chips'>{chips}</div>"
        "<div class='p395-eyebrow'>"
        f"{app._counted(len(played.classes), 'broad class', 'broad classes')}</div>"
        f"<div class='p395-classline'>{_class_line(played)}</div></div>"
    )


def _key_bare(played: Played, majors, wide: bool = False) -> str:
    """Under b, c and d: the hues named and nothing counted, since the card under
    the chart counts. Under d grey says what it is where it can: played once."""
    app = _app()
    hues = played.wide if wide else played.hue
    chips = "".join(
        f"<span class='key-chip'>{_swatch(colour)}{html.escape(name)}</span>"
        for name, colour in hues.items())
    rest = played.ranked[len(hues):]
    if rest:
        once = wide and all(played.counts[name] == 1 for name in rest)
        chips += (f"<span class='key-chip'>{_swatch(NEUTRAL)}"
                  + (f"{len(rest):,} more, each played once" if once
                     else app._counted(len(rest), 'other archetype')) + "</span>")
    return f"<div class='key-chips fin-key'>{chips}{_major_chip(played, majors)}</div>"


def finishes(conn, pilot: str, record, pages, majors) -> str:
    """The Finishes card as #412 leaves it (no average), one chart under every
    variant, with the key each variant gives it."""
    app = _app()
    if len(record) < CHART_FLOOR:
        return app._finishes_card(record, None, pages, majors)
    played = _played(conn, pilot, record)
    chart = app._finishes_chart(played.decks, pages, majors)
    opened, closed = "<div class='key-chips fin-key'>", "</div></div><aside class='fin-panel'>"
    before, rest = chart.split(opened, 1)
    key, after = rest.split(closed, 1)
    # Each dot says which archetype it is, for a's swatches to light.
    index = {name: at for at, name in enumerate(played.ranked)}
    for deck in played.decks:
        if deck.archetype:
            mark = f"data-deck='{html.escape(deck.deck_id, quote=True)}' title="
            before = before.replace(
                mark, mark.replace(" title=", f" data-arch='{index[deck.archetype]}' title="))
    carded = _has_card(record)
    keys = (_shown("today" if carded else "today e", f"{opened}{key}</div>")
            + _shown("a", _key_full(played, pages, majors))
            + _shown("b c e" if carded else "b c", _key_bare(played, majors))
            + _shown("d", _key_bare(played, majors, wide=True)))
    return (app._chart_heading("Finishes") + before + keys
            + "</div><aside class='fin-panel'>" + after)


# --- b: the record as a strip, cut two ways -------------------------------------------


def _strips(played: Played, pages) -> str:
    n = len(played.decks)
    said = lambda name, count: html.escape(f"{name}, {count:,} of {n:,} events", quote=True)
    by_arch = "".join(
        f"<span class='p395-seg' title='{said(name, played.counts[name])}' "
        f"style='--w:{played.counts[name]};--c:{played.colour(name)}'></span>"
        for name in played.ranked)
    arch_key = "".join(
        f"<span class='key-chip'>{_swatch(played.colour(name))}"
        f"<span>{pages.named('archetype', name)} ({played.counts[name]:,})</span></span>"
        for name in played.ranked)
    classes = sorted(played.classes, key=lambda k: (-played.classes[k], k))
    by_class = "".join(
        f"<span class='p395-seg' title='{said(k, played.classes[k])}' "
        f"style='--w:{played.classes[k]}'></span>" for k in classes)
    return (
        "<div class='insight-card'>"
        + parts.card_head("Archetypes played", parts.caption(f"{played.width()}."))
        + "<div class='p395-eyebrow'>By archetype, the most played first</div>"
        f"<div class='p395-strip' role='img' aria-label='Events by archetype'>{by_arch}</div>"
        f"<div class='key-chips p395-under'>{arch_key}</div>"
        "<div class='p395-eyebrow'>By broad class, the same events</div>"
        f"<div class='p395-strip class' role='img' aria-label='Events by broad class'>"
        f"{by_class}</div>"
        f"<div class='p395-classline p395-under'>{_class_line(played)}</div>"
        "</div>"
    )


# --- c: a lane an archetype, over the events ------------------------------------------


def _lanes(played: Played, pages) -> str:
    app = _app()
    n = len(played.decks)
    runs: dict[int, list[int]] = {}
    for at, deck in enumerate(played.decks):
        runs.setdefault(deck.date.year, []).append(at)
    rules = "".join(f"<span class='p395-rule' style='--at:{run[0]}'></span>"
                    for run in list(runs.values())[1:])
    years = "".join(
        f"<span class='fin-year' style='--at:{(run[0] + run[-1] + 1) / 2:g}'>{year}</span>"
        for year, run in runs.items() if len(run) >= n / 10)

    def track(names: set[str]) -> str:
        cells = "".join(
            f"<span class='p395-cell' style='--at:{at};--c:{played.colour(deck.archetype)}' "
            f"title='{html.escape(f'{deck.event}, {app._day(deck.date)}', quote=True)}'></span>"
            for at, deck in enumerate(played.decks) if deck.archetype in names)
        return f"<div class='p395-track-lane'>{rules}{cells}</div>"

    fold = len(played.ranked) > LANES
    own = [name for name in played.ranked if not fold or played.counts[name] > 1]
    once = [name for name in played.ranked if name not in own]
    lanes = "".join(
        f"<div class='p395-lane-name'>{pages.named('archetype', name)}"
        f"<span>{html.escape(', '.join(played.of.get(name, [])))}</span></div>"
        f"{track({name})}<div class='p395-lane-n'>{played.counts[name]:,}</div>"
        for name in own)
    if once:
        listed = ", ".join(str(pages.named("archetype", name)) for name in sorted(once))
        lanes += (
            "<div class='p395-lane-name'>Played once</div>"
            f"{track(set(once))}<div class='p395-lane-n'>{len(once):,}</div>"
            f"<div class='p395-once'>{listed}</div>")
    return (
        "<div class='insight-card'>"
        + parts.card_head("Archetypes played", parts.caption(f"{played.width()}."))
        + f"<div class='p395-lanes' style='--n:{n}'>"
        "<div class='p395-lane-head'>Archetype</div><div></div>"
        "<div class='p395-lane-head n'>Events</div>"
        f"{lanes}"
        f"<div></div><div class='fin-years'>{years}</div><div></div>"
        "<div></div><div class='fin-xtitle'>Events, oldest to newest</div><div></div>"
        "</div></div>"
    )


# --- d: how far one archetype goes, and how it went ------------------------------------


def _standing(conn, pilot: str, name: str) -> str:
    """Where the pilot stands among everyone on record with an archetype, by events
    with it: said only for the first few, of an archetype with enough pilots. A
    ranking never shows its foot."""
    with_it = _field(conn)["with_it"].get(name, Counter())
    mine = with_it[pilot]
    ahead = sum(1 for events in with_it.values() if events > mine)
    if len(with_it) < STANDING_PILOTS or ahead >= STANDING_TOP:
        return ""
    level = sum(1 for events in with_it.values() if events == mine) > 1
    place = ("Level for most" if level else "Most") if not ahead else f"{_ordinal(ahead + 1)} most"
    return f"{place} events <i>of {len(with_it):,} pilots</i>"


def _mastery(conn, pilot: str, played: Played, pages) -> str:
    n = len(played.decks)
    strip = "".join(
        f"<span class='p395-seg' style='--w:{played.counts[name]};"
        f"--c:{played.colour(name, wide=True)}' title='"
        + html.escape(f"{name}, {played.counts[name]:,} of {n:,} events", quote=True)
        + "'></span>" for name in played.ranked)

    def named(name: str) -> str:
        return (f"{_swatch(played.colour(name, wide=True))}"
                f"<span>{pages.named('archetype', name)}</span>")

    rows_ = ""
    deep = [name for name in played.ranked if played.counts[name] >= ROW_FLOOR]
    for name in deep:
        with_it = [deck for deck in played.decks if deck.archetype == name]
        placed = [deck for deck in with_it if deck.placement is not None]
        cuts = sum(1 for deck in placed if deck.placement <= 8)
        if placed:
            lowest = min(deck.placement for deck in placed)
            at_best = [deck for deck in placed if deck.placement == lowest]
            ours = all(deck.placement_imputed is not None for deck in at_best)
            best = (_ordinal(lowest) + (numfmt.IMPUTED_MARK if ours else "") + " <i>"
                    + ("once" if len(at_best) == 1 else f"{len(at_best)} times") + "</i>")
        else:
            best = "<i>No finish on record</i>"
        events = len(with_it)
        rows_ += (
            "<div class='p395-mrow'>"
            f"<span class='p395-mname'>{named(name)}</span>"
            f"<span data-l='Events'>{events:,} <i>({round(events / n * 100)}%)</i></span>"
            f"<span data-l='Top 8s'>{cuts:,} <i>({round(cuts / events * 100)}%)</i></span>"
            f"<span data-l='Best finish'>{best}</span>"
            f"<span data-l='Among its pilots'>{_standing(conn, pilot, name)}</span></div>")
    table = (
        "<div class='p395-mast'><div class='p395-mrow head'><span>Archetype</span>"
        "<span>Events</span><span>Top 8s</span><span>Best finish</span>"
        f"<span>Among its pilots</span></div>{rows_}</div>") if deep else ""
    rest = [name for name in played.ranked if name not in deep]
    also = (
        f"<div class='p395-eyebrow'>{'Also played' if deep else 'Archetypes'}</div>"
        "<div class='key-chips p395-under'>" + "".join(
            f"<span class='key-chip'>{named(name)[:-len('</span>')]}"
            f" ({played.counts[name]:,})</span></span>" for name in rest)
        + "</div>") if rest else ""

    classes = sorted(played.classes, key=lambda k: (-played.classes[k], k))
    bars = "".join(
        f"<span>{html.escape(k)}</span>"
        f"<span class='p395-cbar'><i style='--w:{played.classes[k] / n:.4f}'></i></span>"
        f"<span>{played.classes[k]:,}</span>" for k in classes)
    return (
        "<div class='insight-card'>"
        + parts.card_head("Specialisation", parts.caption(f"{played.width()}."))
        + f"<div class='p395-strip' role='img' aria-label='Events by archetype'>{strip}</div>"
        "<div class='p395-split'>"
        f"<div>{table}{also}</div>"
        "<div><div class='p395-eyebrow'>Broad class</div>"
        f"<div class='p395-cbars'>{bars}</div></div>"
        "</div></div>"
    )


# --- e: d, reviewed --------------------------------------------------------------------


def _ink(colour: str) -> str:
    """The ink that reads better on a fill: the page's dark ground or white."""
    def lum(code: str) -> float:
        parts_ = [int(code[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        r, g, b = (c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in parts_)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    dark = "#14110f"
    on_dark = (lum(colour) + 0.05) / (lum(dark) + 0.05)
    on_white = 1.05 / (lum(colour) + 0.05)
    return dark if on_dark >= on_white else "#ffffff"


# The pie names this many broad classes and calls the rest "others" (the owner's note).
PIE_NAMED = 3


def _class_steps() -> list[str]:
    """A step of one hue for each class the pie names, the largest the fullest. The
    hue is the palette's violet, which no archetype on the card has now that they
    take five: a class is never the colour of an archetype. Steps of one hue and
    not three hues, since they are only ever drawn touching, in share order. The
    deepest still clears 3:1 on the card."""
    top = [int(palette.CATEGORICAL[6][i:i + 2], 16) for i in (1, 3, 5)]
    ground = [int(theme.TOKENS["surface"][i:i + 2], 16) for i in (1, 3, 5)]
    return ["#{:02x}{:02x}{:02x}".format(
        *(round(a + (b - a) * 0.17 * at) for a, b in zip(top, ground)))
        for at in range(PIE_NAMED)]


def _pie(shares: list[tuple[str, int, str]], n: int) -> str:
    """The broad classes as a pie, the largest first from twelve o'clock, each slice
    named beside it. The names keep clear of each other down each side."""
    slices, turned, labels = "", 0.0, []
    for name, events, colour in shares:
        start, turned = turned, turned + events / n
        (x0, y0), (x1, y1) = ((math.sin(2 * math.pi * t), -math.cos(2 * math.pi * t))
                              for t in (start, turned))
        said = html.escape(f"{name}, {events:,} of {n:,} events")
        slices += (f"<path d='M0 0 L{x0:.4f} {y0:.4f} A1 1 0 {int(events / n > 0.5)} 1 "
                   f"{x1:.4f} {y1:.4f} Z' fill='{colour}'><title>{said}</title></path>")
        mid = 2 * math.pi * (start + turned) / 2
        labels.append([math.sin(mid), -math.cos(mid), name])
    marks = ""
    for side in (1, -1):
        down = sorted((label for label in labels if (label[0] >= 0) == (side > 0)),
                      key=lambda label: label[1])
        heights = []
        for x, y, _ in down:
            heights.append(max(y * 1.16, heights[-1] + 0.24) if heights else y * 1.16)
        over = max(heights[-1] - 1.16, 0) if heights else 0
        for (x, y, name), at in zip(down, heights):
            at -= over
            # A name moved down its side still stands clear of the pie.
            out = side * max(abs(x) * 1.16, math.sqrt(max(1.16 ** 2 - at ** 2, 0)), 0.12)
            marks += (
                f"<line x1='{x * 1.03:.3f}' y1='{y * 1.03:.3f}' x2='{out:.3f}' y2='{at:.3f}'/>"
                f"<text x='{out + side * 0.06:.3f}' y='{at + 0.055:.3f}' "
                f"text-anchor='{'start' if side > 0 else 'end'}'>{html.escape(name)}</text>")
    return ("<svg class='p395-pie' viewBox='-1.95 -1.4 3.9 2.8' role='img' "
            f"aria-label='Events by broad class'>{slices}{marks}</svg>")


def _reviewed(played: Played, pages) -> str:
    n = len(played.decks)
    top = played.ranked[0]
    most = played.counts[top]
    level = sum(1 for events in played.counts.values() if events == most) > 1
    if len(played.ranked) == 1:
        answer = parts.caption(f"All {{}} on {top}.", f"{n:,} events")
    elif level:
        answer = parts.caption("No archetype at more than {} events.", f"{most:,} of {n:,}")
    elif most / n >= 0.5:
        answer = parts.caption(f"{{}} events on {top}.", f"{most:,} of {n:,}")
    else:
        answer = parts.caption(f"Most played: {top}, at {{}} events.", f"{most:,} of {n:,}")
    answer += f"<div class='caption p395-breadth'>{html.escape(played.width())}.</div>"

    def seg(key: str, events: int, colour: str, name: str) -> str:
        said = html.escape(f"{name}, {events:,} of {n:,} events", quote=True)
        return (f"<span class='p395-seg' data-spec='{key}' title='{said}' "
                f"style='--w:{events};--c:{colour};--ink:{_ink(colour)}'><b></b>"
                f"<span>{html.escape(name)}</span></span>")

    strip = ""
    if len(played.ranked) > 1:
        segs = "".join(seg(str(at), played.counts[name], played.hue[name], name)
                       for at, name in enumerate(played.ranked[:HUES]))
        tail = played.ranked[HUES:]
        if tail:
            segs += seg("tail", sum(played.counts[name] for name in tail), NEUTRAL,
                        _app()._counted(len(tail), "other"))
        strip = f"<div class='p395-strip' role='img' aria-label='Events by archetype'>{segs}</div>"

    rows_ = ""
    for at, name in enumerate(played.ranked):
        with_it = [deck for deck in played.decks if deck.archetype == name]
        events = len(with_it)
        deep = events >= ROW_FLOOR
        # Counts of the events with the archetype. One share is stated, the top 8
        # rate, the only one that orders a pilot's rows differently from its count
        # often enough to matter and means something when it does (measured on the
        # owner's question, 2026-12-14). A zero is a bare 0; the slot stays, so the
        # counts line up. Major events had a column for an hour: the count follows
        # the events column (within one event of it times the pilot's own share of
        # majors in 89% of rows), and the chart's diamonds already mark them.
        cuts = sum(1 for deck in with_it if deck.placement is not None and deck.placement <= 8)
        wins = sum(1 for deck in with_it if deck.placement == 1)
        rate = f"({round(cuts / events * 100)}%)" if cuts else ""
        rows_ += (
            f"<div class='p395-mrow{'' if deep else ' thin'}' data-spec='{at}'>"
            f"<span class='p395-mname'>{_swatch(played.colour(name))}"
            f"<span>{pages.named('archetype', name)}</span></span>"
            f"<span>{events:,}</span><span>{cuts:,} <i>{rate}</i></span>"
            f"<span>{wins:,}</span></div>")

    classes = sorted(played.classes, key=lambda k: (-played.classes[k], k))
    lead = classes[0]
    said = parts.caption(f"{{}} events in {lead} decks.", f"{played.classes[lead]:,} of {n:,}")
    # The three largest classes take the steps, on the bars and in the pie; the rest
    # are grey on the bars and one grey slice, "others", in the pie.
    steps = _class_steps() + [NEUTRAL] * max(len(classes) - PIE_NAMED, 0)
    bars = "".join(
        f"<span>{html.escape(k)}</span>"
        f"<span class='p395-cbar'><i style='--w:{played.classes[k] / n:.4f};--c:{step}'></i></span>"
        f"<span>{played.classes[k]:,} <i>({round(played.classes[k] / n * 100)}%)</i></span>"
        for k, step in zip(classes, steps))
    # The pie the owner asked for under the bars, in the bars' own steps. One class
    # would be a disc, so it gets none.
    rest = classes[PIE_NAMED:]
    pie = (_pie([(k, played.classes[k], step) for k, step in zip(classes[:PIE_NAMED], steps)]
                + ([(_app()._counted(len(rest), "other"),
                     sum(played.classes[k] for k in rest), NEUTRAL)] if rest else []), n)
           if len(classes) > 1 else "")
    return (
        "<div class='insight-card'>"
        + parts.card_head("Specialisation", answer)
        + "<div class='p395-split'><div>" + strip
        + "<div class='p395-mast'><div class='p395-mrow head'><span>Archetype</span>"
        "<span title='Events with the archetype'>Events</span>"
        "<span title='Top 8 finishes with it, and their share of its events'>Top 8s</span>"
        "<span title='Events won with it'>Wins</span>"
        f"</div>{rows_}</div></div>"
        "<aside class='p395-classbox'><div class='p395-eyebrow'>By broad class</div>"
        f"{said}<div class='p395-cbars'>{bars}</div>{pie}</aside>"
        "</div></div>"
    )


def cards(conn, pilot: str, record, pages) -> str:
    """The cards b and c put under the Finishes card, the stylesheet showing one. A
    pilot with one or two events gets none."""
    if len(record) < CHART_FLOOR:
        return ""
    played = _played(conn, pilot, record)
    return (_shown("b", _strips(played, pages), card=True)
            + _shown("c", _lanes(played, pages), card=True)
            + _shown("d", _mastery(conn, pilot, played, pages), card=True)
            + (_shown("e", _reviewed(played, pages), card=True)
               if _has_card(record) else ""))


# --- what is bolted onto the page -----------------------------------------------------


def _page_css() -> str:
    keys = [key for key, _ in VARIANTS]
    hide = ",\n".join(f'html[data-p395="{key}"] .p395:not(.p395-{key})' for key in keys)
    # One of the page's own cards that is not on show keeps its width and gives up
    # its height, so the graph in it is drawn at the size it is shown at.
    fold = ",\n".join(f'html[data-p395="{key}"] .p395g:not(.p395-{key})' for key in keys)
    return f"""
{hide} {{ display: none !important; }}
{fold} {{
  height: 0 !important; min-height: 0 !important; overflow: hidden !important;
  visibility: hidden !important; padding: 0 !important; margin: 0 !important;
  border: 0 !important;
}}
.p395-cardwrap > .insight-card {{ margin-bottom: 0; }}
#pilot-overview .results-stack .p395-cardwrap {{ padding-bottom: 1.25rem; }}
.p395 .insight-card a[data-opens], .p395-key a[data-opens] {{
  color: var(--accent-bright); text-decoration: none;
}}
.p395-eyebrow, .p395-lane-head {{
  font-size: 11px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;
  color: var(--text-mute);
}}

/* The head: a stand-in for #412, from the #392 prototype. */
.p395-head {{
  display: grid; gap: 0.75rem; align-items: stretch;
  grid-template-columns: minmax(0, 34rem);
}}
.p395-head:has(.tile) {{ grid-template-columns: minmax(0, 1.7fr) repeat(4, minmax(0, 1fr)); }}
@media (max-width: 1100px) and (min-width: 761px) {{
  .p395-head:has(.tile) {{ grid-template-columns: repeat(4, minmax(0, 1fr)); }}
  .p395-head .p395-standing {{ grid-column: 1 / -1; }}
}}
.p395-head .tile-value a {{ color: var(--accent-bright); text-decoration: none; }}
.p395-standing {{
  min-width: 0; background: var(--surface); border: 1px solid var(--border);
  border-radius: 12px; padding: 0.75rem 1rem 0.85rem; --track: 100%;
}}
.p395-rank {{ font-size: 15px; color: var(--text-dim); margin-top: 0.1rem; }}
.p395-rank-n {{
  font-family: {theme.DISPLAY_STACK}; font-size: 26px; font-weight: 600; color: var(--text);
}}
.p395-track {{
  display: flex; align-items: center; gap: 0.6rem; margin: 0.45rem 0 0.1rem;
  font-size: 12px; color: var(--text-mute);
}}
.p395-track > span {{ color: inherit; }}
.p395-track .rank-track {{ flex: 1 1 auto; margin: 0; }}
.p395-short {{ font-size: 13px; color: var(--text-mute); margin-top: 0.45rem; }}
.p395-pips {{ display: inline-flex; gap: 4px; margin-right: 0.5rem; vertical-align: middle; }}
.p395-pip {{
  width: 10px; height: 10px; border-radius: 999px; border: 1.5px solid var(--text-mute);
  box-sizing: border-box;
}}
.p395-pip.on {{ background: var(--text); border-color: var(--text); }}
@media (max-width: 760px) {{
  .p395-head:has(.tile) {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .p395-head .p395-standing {{ grid-column: 1 / -1; }}
}}

/* a: the key, completed. A swatch is a button; a lit archetype dims the other dots. */
.p395-key {{ margin-top: 0.6rem; }}
.p395-key .p395-eyebrow {{ margin: 0.9rem 0 0.4rem; }}
.p395-key .key-chip, .p395-under .key-chip {{ font-size: 13px; }}
.p395-key .key-chip span, .p395-under .key-chip span {{ color: var(--text-dim); }}
.p395-chip button.key-dot {{
  position: relative; min-width: 0; margin: 0; padding: 0; border: 0; cursor: pointer;
}}
.p395-chip button.key-dot::after {{ content: ""; position: absolute; inset: -7px; }}
.p395-chip.lit button.key-dot {{
  box-shadow: 0 0 0 2px var(--surface), 0 0 0 3.5px var(--text);
}}
.p395-chip.lit span, .p395-chip.lit a {{ color: var(--text) !important; }}
.fin-dot.p395-dim {{ opacity: 0.14; }}
.p395-classline {{ font-size: 13px; color: var(--text-dim); }}

/* b: the record as a strip. A segment is as wide as its events. */
.p395-b .p395-eyebrow {{ margin: 1.1rem 0 0.45rem; }}
.p395-strip {{ display: flex; gap: 2px; height: 28px; }}
.p395-strip.class {{ height: 16px; }}
.p395-seg {{
  flex: var(--w) 0 0; min-width: 2px; border-radius: 2px; background: var(--c, {NEUTRAL});
}}
.p395-under {{ margin-top: 0.55rem; }}

/* c: lanes. A mark sits where its event does among the pilot's events. */
.p395-lanes {{
  display: grid; grid-template-columns: minmax(7rem, 13rem) minmax(0, 1fr) 3rem;
  column-gap: 1rem; row-gap: 0.5rem; align-items: center; margin-top: 1rem;
}}
.p395-lane-head.n, .p395-lane-n {{ text-align: right; }}
.p395-lane-name {{ min-width: 0; font-size: 14px; line-height: 1.25; color: var(--text); }}
.p395-lane-name span {{ display: block; font-size: 12px; color: var(--text-mute); }}
.p395-lane-n {{
  font-size: 14px; color: var(--text); font-variant-numeric: tabular-nums;
}}
.p395-track-lane {{
  position: relative; height: 18px; border-radius: 2px; background: var(--surface-2);
}}
.p395-cell {{
  position: absolute; top: 2px; bottom: 2px; border-radius: 2px; background: var(--c);
  left: calc((var(--at) + 0.5) / var(--n) * 100%); transform: translateX(-50%);
  width: clamp(2px, calc(100% / var(--n) - 2px), 22px);
}}
.p395-rule {{
  position: absolute; top: -4px; bottom: -4px; width: 0;
  left: calc(var(--at) / var(--n) * 100%); border-left: 1px dashed var(--border);
}}
.p395-once {{
  grid-column: 2 / -1; margin-top: -0.25rem; font-size: 13px; line-height: 1.5;
  color: var(--text-mute);
}}
.p395-lanes .fin-years {{ margin-top: 0; }}
@media (max-width: 760px) {{
  .p395-lanes {{ grid-template-columns: 6.2rem minmax(0, 1fr) auto; column-gap: 0.6rem; }}
  .p395-lane-name {{ font-size: 13px; overflow-wrap: anywhere; }}
}}

/* d: the chart's dots take the eight hues the strip has, by the place each dot's
   archetype holds among the pilot's own. */
html[data-p395="d"] .fin-dot[data-arch="0"] {{ --c: #3987e5 !important; }}
html[data-p395="d"] .fin-dot[data-arch="1"] {{ --c: #d95926 !important; }}
html[data-p395="d"] .fin-dot[data-arch="2"] {{ --c: #199e70 !important; }}
html[data-p395="d"] .fin-dot[data-arch="3"] {{ --c: #c98500 !important; }}
html[data-p395="d"] .fin-dot[data-arch="4"] {{ --c: #d55181 !important; }}
html[data-p395="d"] .fin-dot[data-arch="5"] {{ --c: #008300 !important; }}
html[data-p395="d"] .fin-dot[data-arch="6"] {{ --c: #9085e9 !important; }}
html[data-p395="d"] .fin-dot[data-arch="7"] {{ --c: #e66767 !important; }}
.p395-d .p395-strip {{ margin-top: 1rem; }}
.p395-split {{
  display: grid; grid-template-columns: minmax(0, 1fr) 17rem; gap: 0 2.5rem;
  margin-top: 1.1rem; align-items: start;
}}
.p395-split .p395-eyebrow {{ margin: 0 0 0.5rem; }}
.p395-mast + .p395-eyebrow {{ margin-top: 1.1rem; }}
.p395-mrow {{
  display: grid; align-items: baseline; column-gap: 1rem; padding: 0.5rem 0;
  grid-template-columns: minmax(7rem, 1.3fr) 5.5rem 5.5rem 7rem minmax(0, 1.5fr);
  border-top: 1px solid var(--border); font-size: 14px; color: var(--text);
  font-variant-numeric: tabular-nums;
}}
.p395-mrow span {{ color: var(--text); min-width: 0; }}
.p395-mrow i {{ font-style: normal; color: var(--text-mute); }}
.p395-mrow.head {{ border-top: 0; padding: 0 0 0.4rem; }}
.p395-mrow.head span {{
  font-size: 11px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;
  color: var(--text-mute);
}}
.p395-mname {{ display: inline-flex; align-items: center; gap: 0.5rem; }}
.p395-cbars {{
  display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 0.5rem 0.7rem;
  align-items: center; font-size: 13px;
}}
.p395-cbars > span {{ color: var(--text-dim); font-variant-numeric: tabular-nums; }}
.p395-cbar {{ height: 10px; }}
.p395-cbar i {{
  display: block; height: 100%; width: calc(var(--w) * 100%); min-width: 2px;
  border-radius: 2px; background: var(--text-mute);
}}
@media (max-width: 900px) {{
  .p395-split {{ grid-template-columns: minmax(0, 1fr); gap: 1.25rem 0; }}
}}
@media (max-width: 760px) {{
  .p395-d .p395-mrow.head {{ display: none; }}
  .p395-d .p395-mrow {{ grid-template-columns: repeat(3, minmax(0, 1fr)); row-gap: 0.35rem; }}
  .p395-d .p395-mrow:nth-child(2) {{ border-top: 0; padding-top: 0; }}
  .p395-d .p395-mname, .p395-d .p395-mrow span[data-l='Among its pilots'] {{ grid-column: 1 / -1; }}
  .p395-d .p395-mrow span[data-l]:empty {{ display: none; }}
  .p395-d .p395-mrow span[data-l]:not([data-l='Among its pilots'])::before {{
    content: attr(data-l); display: block; font-size: 11px; font-weight: 600;
    letter-spacing: 0.06em; text-transform: uppercase; color: var(--text-mute);
  }}
}}

/* e: d, reviewed. The chart keeps main's five hues (the owner's note): the strip and
   the rows take the same five, and every archetype past the fifth is "others". */
html[data-p395="e"] .p395-head.has-card .p395-most {{ display: none; }}
/* Gradio serves a prefixed copy of every rule here, which outranks one keyed on the
   html element, so these say !important. */
html[data-p395="e"] .p395-head.has-card:has(.tile) {{
  grid-template-columns: minmax(0, 1.7fr) repeat(3, minmax(0, 1fr)) !important;
}}
@media (max-width: 1100px) and (min-width: 761px) {{
  html[data-p395="e"] .p395-head.has-card:has(.tile) {{ grid-template-columns: repeat(3, minmax(0, 1fr)) !important; }}
}}
@media (max-width: 760px) {{
  html[data-p395="e"] .p395-head.has-card:has(.tile) {{ grid-template-columns: repeat(2, minmax(0, 1fr)) !important; }}
  html[data-p395="e"] .p395-head.has-card .tile:nth-child(4) {{ grid-column: 1 / -1 !important; }}
}}
.p395-e .caption .figure {{ font-size: 1.15em; }}
.p395-e .caption.p395-breadth {{ color: var(--text-mute); font-size: 13px; margin-top: 0.1rem; }}
.p395-e .p395-split {{ grid-template-columns: minmax(0, 1fr) 20rem; gap: 0 1.5rem; }}
/* A segment names itself where it has the room: the name is a flex item after an
   empty first one, so it drops to a second line, which the strip cuts off, when it
   no longer fits on the first. */
.p395-e .p395-strip {{ height: 34px; margin-bottom: 1rem; }}
.p395-e .p395-seg {{
  display: flex; flex-wrap: wrap; align-content: flex-start; overflow: hidden;
  min-width: 3px; cursor: default; transition: opacity 0.12s;
}}
.p395-e .p395-seg b {{ flex: 0 0 0; width: 0; height: 34px; }}
.p395-e .p395-seg span {{
  height: 34px; line-height: 34px; white-space: nowrap; font-size: 12px; font-weight: 650;
  color: var(--ink); margin: 0 0.3rem 0 0.55rem;
}}
/* A pointer over a segment or a row lights both, and the dots in the chart. */
.p395-e .p395-seg.off {{ opacity: 0.25; }}
.p395-e .p395-mrow[data-spec] {{ cursor: default; }}
.p395-e .p395-mrow.on {{ background: var(--surface-2); box-shadow: -0.5rem 0 0 var(--surface-2), 0.5rem 0 0 var(--surface-2); }}
.p395-e .p395-mrow.thin {{ padding: 0.3rem 0; font-size: 13px; }}
.p395-e .p395-mrow.thin > span, .p395-e .p395-mrow.thin .p395-mname a {{ font-weight: 400; }}
.p395-e .p395-mrow.thin > span:not(:first-child) {{ color: var(--text-dim); }}
/* The broad classes: a box of their own, the same question asked one level up. */
.p395-classbox {{
  border: 1px solid var(--border); border-radius: 10px; padding: 0.85rem 1rem 1rem;
}}
.p395-classbox .p395-eyebrow {{ margin: 0 0 0.35rem; }}
.p395-classbox .caption {{ font-size: 13px; margin-bottom: 0.85rem; }}
.p395-classbox .p395-cbars > span i {{ font-style: normal; color: var(--text-mute); }}
.p395-classbox .p395-cbars > span:last-child, .p395-classbox .p395-cbars > span:nth-child(3n) {{ text-align: right; }}
.p395-classbox .p395-cbar i {{ background: var(--c); }}
.p395-pie {{ display: block; width: 100%; max-width: 18rem; margin: 0.9rem auto 0; }}
.p395-pie path {{ stroke: var(--surface); stroke-width: 0.03; stroke-linejoin: round; }}
.p395-pie line {{ stroke: var(--text-mute); stroke-width: 0.012; }}
.p395-pie text {{ font-size: 0.17px; fill: var(--text-dim); }}
@media (max-width: 900px) {{
  .p395-e .p395-split {{ grid-template-columns: minmax(0, 1fr); gap: 1.25rem 0; }}
}}
.p395-e .p395-mrow {{ grid-template-columns: minmax(0, 1fr) 5rem 7rem 5rem; }}
.p395-e .p395-mrow > span:not(:first-child) {{ text-align: right; }}
.p395-e .p395-mrow > span i {{ display: inline-block; min-width: 2.9rem; text-align: right; }}
.p395-e .p395-mname {{ align-items: baseline; }}
@media (max-width: 760px) {{
  .p395-e .p395-mrow {{ grid-template-columns: minmax(0, 1fr) 3.4rem 5rem 2.8rem; column-gap: 0.4rem; }}
  .p395-e .p395-mrow > span i {{ font-size: 12px; min-width: 2.5rem; }}
  .p395-e .p395-mrow.head span {{ letter-spacing: 0.02em; }}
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
  for (const [text, title, key] of EXAMPLES) {
    // The page's own name link (issue #333): the app's listener draws the pilot.
    const pick = document.createElement("a");
    pick.href = "#"; pick.dataset.opens = "pilot"; pick.dataset.key = key;
    pick.textContent = text; pick.title = title;
    bar.append(pick);
  }
  document.body.append(bar);

  // a: a swatch lights its archetype's dots and holds; a pointer over a name
  // lights them while it is there.
  function light(card, arch) {
    card.querySelectorAll(".fin-dot").forEach((dot) =>
      dot.classList.toggle("p395-dim", arch !== "" && dot.dataset.arch !== arch));
    card.querySelectorAll(".p395-chip").forEach((chip) => {
      chip.classList.toggle("lit", arch !== "" && chip.dataset.arch === arch);
      chip.querySelector("button").setAttribute(
        "aria-pressed", String((card.dataset.p395Held || "") === chip.dataset.arch));
    });
  }
  const chipAt = (event) => event.target.closest && event.target.closest(".p395-chip");
  document.addEventListener("mouseover", (event) => {
    const chip = chipAt(event);
    if (chip) light(chip.closest(".finishes"), chip.dataset.arch);
  });
  document.addEventListener("mouseout", (event) => {
    const chip = chipAt(event);
    if (chip) { const card = chip.closest(".finishes"); light(card, card.dataset.p395Held || ""); }
  });
  document.addEventListener("click", (event) => {
    const swatch = event.target.closest(".p395-chip button");
    if (!swatch) return;
    const chip = swatch.closest(".p395-chip"), card = chip.closest(".finishes");
    card.dataset.p395Held = card.dataset.p395Held === chip.dataset.arch ? "" : chip.dataset.arch;
    light(card, card.dataset.p395Held);
  });

  // e: a pointer over a segment of the strip or a row of the table lights both, and
  // that archetype's dots in the chart above. A click holds it. "tail" is the one
  // segment every archetype past the fifth shares.
  const HUES = 5;
  const same = (a, b) => a === b || (a === "tail" && Number(b) >= HUES)
    || (b === "tail" && Number(a) >= HUES);
  function spec(card, arch) {
    card.querySelectorAll("[data-spec]").forEach((el) => {
      el.classList.toggle("on", arch !== "" && same(arch, el.dataset.spec));
      el.classList.toggle("off", arch !== "" && !same(arch, el.dataset.spec));
    });
    document.querySelectorAll("#pilot-overview .fin-dot").forEach((dot) =>
      dot.classList.toggle("p395-dim", arch !== "" && !same(arch, dot.dataset.arch)));
  }
  const specAt = (event) => event.target.closest && event.target.closest(".p395-e [data-spec]");
  document.addEventListener("mouseover", (event) => {
    const el = specAt(event);
    if (el) spec(el.closest(".insight-card"), el.dataset.spec);
  });
  document.addEventListener("mouseout", (event) => {
    const el = specAt(event);
    if (el) { const card = el.closest(".insight-card"); spec(card, card.dataset.p395Held || ""); }
  });
  document.addEventListener("click", (event) => {
    const el = specAt(event);
    if (!el || event.target.closest("a")) return;
    const card = el.closest(".insight-card");
    card.dataset.p395Held = card.dataset.p395Held === el.dataset.spec ? "" : el.dataset.spec;
    spec(card, card.dataset.p395Held);
  });

  function apply() {
    const [key, name] = VARIANTS[at];
    document.documentElement.dataset.p395 = key;
    url.searchParams.set("variant", key);
    history.replaceState(null, "", url);
    label.textContent = "#395 \\u00b7 " + (key === "today" ? "" : key.toUpperCase() + " ") + name;
    // A lit archetype belongs to a's key: no other variant keeps the dots dimmed.
    document.querySelectorAll(".finishes").forEach((card) => {
      card.dataset.p395Held = ""; light(card, "");
    });
    document.querySelectorAll(".p395-e .insight-card").forEach((card) => {
      card.dataset.p395Held = ""; spec(card, "");
    });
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
    """A pilot for each size the issue asks to be shown (one event, the median two,
    30 or more), plus four events, the longest record, and the two ends of the
    question among pilots with a chart: the longest record held on one archetype,
    and the most archetypes. The first by key in each case."""
    conn = open_for_reading(db)
    events: dict[str, set[str]] = {}
    archetypes: dict[str, set[str]] = {}
    for pilot, event, archetype in rows(conn.execute(
        """MATCH (p:Pilot)<-[:PILOTED_BY]-(d:Deck)-[:PLAYED_AT]->(e:Event)
           OPTIONAL MATCH (d)-[:HAS_ARCHETYPE {isPrimary: true}]->(a:Archetype)
           RETURN p.pilot, e.event, a.name""")):
        events.setdefault(pilot, set()).add(event)
        if archetype:
            archetypes.setdefault(pilot, set()).add(archetype)
    size = {pilot: len(found) for pilot, found in events.items()}
    wide = {pilot: len(archetypes.get(pilot, ())) for pilot in events}
    longest = max(size.values())
    picked = []
    for n in (1, 2, 4, 33, longest):
        key = min((pilot for pilot in size if size[pilot] == n), default=None)
        if key is not None:
            picked.append((str(n), f"A pilot with {n} events on record", key))
    one = max((pilot for pilot in size if wide[pilot] == 1), key=lambda p: (size[p], p))
    most = max(size, key=lambda p: (wide[p], p))
    picked.append(("one archetype",
                   f"The longest record on one archetype: {size[one]} events", one))
    picked.append((f"{wide[most]} archetypes",
                   f"The most archetypes on record: {wide[most]}, over {size[most]} events",
                   most))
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
