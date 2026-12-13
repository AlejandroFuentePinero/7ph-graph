"""PROTOTYPE for issue #392. Throwaway: no tests, never merged into main.

The question: on the page #391 picked (one Finishes card, a dot an event), how is a
pilot told where they stand, "How am I doing? Am I getting better?", honestly about
how much evidence that rests on? Three variants of the Pilots tab's "Pilot overview",
on the real app and the real record, switched by ``?variant=`` and by the pill at the
foot of the page (arrow keys too). Built on the #391 prototype (variant b of
``prototype_391``, tag ``archive/prototype-391-pilot-record``), since #411 is not
built yet. Each states the standing as a different kind of thing:

  picked  As picked  the page as #391 left it: "33 events. Finishes ahead of 59% of
                     the field on average." The figure states no sample and no range,
                     and 294 of 1,431 pilots have one
  a       Level      an ESTIMATE, drawn where the finishes are: the average is a line
                     across the dots with the 90% range it could sit in as a band. A
                     hollow dot is not in it. Plain mean of every event with full
                     standings, from three of them (579 pilots)
  b       Tally      a COUNT, no average at all: how many finishes fell in each
                     quarter of the field, as bars in the margin on the chart's own
                     gridlines. Nothing is estimated, so nothing needs a range or a
                     floor (1,414 pilots). One or two events: each finish is placed
                     on a small track
  c       Standing   a RANK among players: the leaderboard place and the range it
                     could sit in, in the page head, or what the pilot is short of to
                     be ranked. The average leaves the page. Major events are the
                     diamonds (169 pilots ranked, 1,262 told why not). After the
                     owner's looks, four boxes of plain counts sit beside it for
                     a pilot with a chart: events played, top 8s with their share
                     of the events with full standings, the best finish, and the
                     archetype played most. The event count is then a box, so the
                     Finishes card states it no second time

None draws a change over time: measured on this record, a later half of a career
against its earlier half clears its own 90% bound for 33 of 317 pilots with six or
more scored events, where chance alone gives 32.

Run from the worktree, against the main checkout's built graph (read-only)::

    GRADIO_SERVER_PORT=7392 uv run python -m graph7ph.prototype_392 --db ../graph-7ph/data/graph

The pill's numbers pick an example pilot by how many events they have on record.
``app.py`` carries the few lines that hand the page its variants, each marked
``PROTOTYPE #392`` (they replace the ``PROTOTYPE #391`` ones).
"""

import argparse
import html
import json
from collections import Counter
from pathlib import Path

from graph7ph import palette, parts, prototype_391, theme, trends
from graph7ph.db import open_for_reading, rows
from graph7ph.prototype_391 import CHART_FLOOR, HUES, _app, _events, _score
from graph7ph.render import moxfield_url

VARIANTS = [("picked", "As picked"), ("a", "Level"), ("b", "Tally"), ("c", "Standing")]

# Variant a states an average from this many events with full standings: the chart's
# own floor. At three the 90% range is about 25 points either side, and it is drawn.
LEVEL_FLOOR = 3

_FIELD: dict = {}


def _field(conn) -> dict:
    """What is read off the whole record once: the graph does not change under a run."""
    if not _FIELD:
        skip = trends._cut_only_events(conn)
        board = trends.run_series(conn, trends.PlayerLeaderboard())
        finishes, _, anchor = trends._major_finishes(conn)
        line = trends._months_before(anchor, trends.RACE_RECENCY_MONTHS)
        _FIELD.update(
            skip=set(skip),
            events=next(iter(rows(conn.execute("MATCH (e:Event) RETURN count(e)"))))[0],
            sd=trends._within_pilot_sd(conn, skip),
            majors=trends.major_events(conn),
            board={cell.pilot: cell for cell in board.cells},
            held={pilot: (len(majors), sum(1 for date, _ in majors if date > line))
                  for pilot, majors in finishes.items()},
        )
    return _FIELD


def _shown(variants: str, body: str) -> str:
    classes = " ".join(f"p392-{key}" for key in variants.split())
    return f"<div class='p392 {classes}'>{body}</div>"


def _ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _pct(score: float) -> str:
    return f"{round(score * 100)}%"


def _counted(conn, pilot: str) -> dict[str, float]:
    """The share of the field finished ahead of, by deck, for each deck that counts
    toward a level: ranked, and at an event that published its field (ADR 0021)."""
    skip = _field(conn)["skip"]
    return {
        deck: 1 - norm
        for deck, event, norm in rows(conn.execute(
            """MATCH (:Pilot {pilot: $pilot})<-[:PILOTED_BY]-(d:Deck)-[:PLAYED_AT]->(e:Event)
               WHERE d.placementNorm IS NOT NULL
               RETURN d.deckId, e.event, d.placementNorm""", {"pilot": pilot}))
        if event not in skip
    }


# --- the page head ---------------------------------------------------------------------


def _rank_strip(conn, pilot: str) -> str:
    """Variant c's head: the pilot's place on the player leaderboard with the range
    it could sit in, or what they are short of to be ranked."""
    field = _field(conn)
    cell = field["board"].get(pilot)
    if cell is not None:
        places = len(field["board"])
        return (
            f"<div class='p392-standing standings' style='--places:{places}'>"
            "<div class='p392-eyebrow'>Player leaderboard</div>"
            f"<div class='p392-rank'><span class='p392-rank-n'>{_ordinal(cell.rank)}</span>"
            f" of {places} ranked players</div>"
            "<div class='p392-track'><span>1st</span>"
            f"<span class='rank-track' style='--low:{cell.rank_low};--high:{cell.rank_high};"
            f"--rank:{cell.rank}'><span class='rank-bar'></span>"
            f"<span class='rank-mark'></span></span><span>{_ordinal(places)}</span></div>"
            f"<div class='p392-note'>Could sit anywhere from {_ordinal(cell.rank_low)} to "
            f"{_ordinal(cell.rank_high)}, the bar. Read off {cell.majors} major events."
            "</div></div>"
        )
    held, recent = field["held"].get(pilot, (0, 0))
    need = trends.MIN_CAREER_MAJORS
    pips = "".join(
        f"<span class='p392-pip{' on' if at < held else ''}'></span>" for at in range(need))
    if held >= need:
        has = (f"{held} on record, {recent} in the last twelve months.")
    else:
        has = ("None on record." if held == 0 else f"{held} of {need} on record.")
    return (
        "<div class='p392-standing'>"
        "<div class='p392-eyebrow'>Player leaderboard</div>"
        f"<div class='p392-rank'>Not ranked yet <span class='p392-pips'>{pips}</span></div>"
        f"<div class='p392-note'>It ranks players with {need} major events, "
        f"{trends.MIN_RECENT_MAJORS} of them in the last twelve months. {has} A major is "
        f"a field over {trends.MAJOR_FIELD_SIZE} that published its standings.</div></div>"
    )


def _box(label: str, value: str, note: str) -> str:
    """One box of the card: `parts.tiles`'s tile, with a value that may be a link."""
    return ("<div class='tile'>"
            f"<div class='tile-label'>{html.escape(label)}</div>"
            f"<div class='tile-value'>{value}</div>"
            f"<div class='tile-note'>{html.escape(note)}</div></div>")


def _card_boxes(conn, record, pages) -> str:
    """Variant c's four boxes beside the rank, each a count and no average.

    Only for a pilot with a chart: under three events each box could only repeat the
    event blocks under it (843 of 1,431 pilots)."""
    if len({deck.event for deck in record}) < CHART_FLOOR:
        return ""
    app = _app()
    field = _field(conn)
    events = {deck.event for deck in record}
    played = _box(
        "Events played",
        f"{len(events):,} ({app.numfmt.share(len(events) / field['events'])})",
        f"of {field['events']:,} on record")

    # Top 8s, as a count and as a share. The share is over the events that published
    # their full standings only (ADR 0021): at an event that published only its top
    # cut, 284 of the 286 finishes on record are top 8s, so counting those events
    # lifts the share for 135 of the 588 pilots with a chart, by ten points or more
    # for 58. Those top 8s are real, so they are stated, on a line of their own.
    best: dict[str, int] = {}
    for deck in record:
        if deck.placement is not None:
            best[deck.event] = min(deck.placement, best.get(deck.event, deck.placement))
    full = events - field["skip"]
    cuts = sum(1 for event in full if best.get(event, 9) <= 8)
    more = sum(1 for event in events & field["skip"] if best.get(event, 9) <= 8)
    if full:
        note = f"of {_events(len(full))} with full standings"
        # A whole percent: a share of thirty events does not carry decimals.
        value = f"{cuts:,} ({_pct(cuts / len(full))})"
    else:
        note, value = "No event with full standings on record", html.escape(app._NOTHING)
    if more:
        note += f", and {more} more at top cut only events"
    top8 = _box("Top 8s", value, note)

    # The best finish, as main's tile works it out and words it.
    placed = [deck for deck in record if deck.placement is not None]
    if placed:
        lowest = min(deck.placement for deck in placed)
        at_best = [deck for deck in placed if deck.placement == lowest]
        ours = all(deck.placement_imputed is not None for deck in at_best)
        finish = _box("Best finish",
                    _ordinal(lowest) + (app.numfmt.IMPUTED_MARK if ours else ""),
                    "once" if len(at_best) == 1 else f"{len(at_best)} times")
    else:
        finish = _box("Best finish", html.escape(app._NOTHING), "No finish on record")

    # The archetype played at the most events, saying so when others are level.
    # Sorted, so which of several level archetypes is named does not move by launch.
    archetypes = Counter(
        archetype for archetype, _ in sorted(
            {(d.archetype, d.event) for d in record if d.archetype}))
    if archetypes:
        (name, at), *_ = archetypes.most_common(1)
        level = sum(1 for count in archetypes.values() if count == at) - 1
        most = _box("Most-played archetype", pages.named("archetype", name),
                    f"at {_events(at)}"
                    + (f", level with {level} other" + ("" if level == 1 else "s")
                       if level else ""))
    else:
        most = _box("Most-played archetype", html.escape(app._NOTHING),
                    "No archetype on record")
    return played + top8 + finish + most


def heads(conn, pilot: str, name: str, descriptor: str, record, pages) -> str:
    """The head under each variant: no tiles (#391's pick), and under c the card."""
    bare = parts.page_head(name, descriptor, [])
    card = (f"<div class='p392-card'>{_rank_strip(conn, pilot)}"
            f"{_card_boxes(conn, record, pages)}</div>")
    return _shown("picked a b", bare) + _shown(
        "c", bare.replace("<div class='tiles'></div>", card))


# --- the Finishes card -----------------------------------------------------------------


def _facts(deck, pages, shown: bool, track: bool = False) -> str:
    """One event's facts, as #391 picked them. ``track`` (variant b, one or two
    events) places the finish on a small Last-to-1st track under its numbers."""
    app = _app()
    finish = app._finish_of(deck) or "No finish on record"
    note = (f"<div class='facts-note'>{html.escape(app._IMPUTED_LEGEND)}.</div>"
            if app._finish_is_imputed(deck) else "")
    score = _score(deck)
    placed = (
        f"<div class='p392-place' style='--score:{score:.4f}'><span>Last</span>"
        "<span class='p392-place-track'><span class='p392-place-dot'></span></span>"
        "<span>1st</span></div>" if track and score is not None else "")
    return (
        f"<div class='p391-facts' data-deck='{html.escape(deck.deck_id, quote=True)}'"
        f"{'' if shown else ' hidden'}>"
        f"<div class='node-name'>{html.escape(deck.event)}</div>"
        "<dl class='facts'>"
        f"<dt>Registered</dt><dd>{app._day(deck.date)}</dd>"
        f"<dt>Archetype</dt><dd>{pages.named('archetype', deck.archetype or '')}</dd>"
        f"<dt>Finish</dt><dd>{html.escape(finish)}{placed}</dd>"
        f"<dt>Decklist</dt><dd>{parts.link('Open', moxfield_url(deck.deck_id))}</dd>"
        f"</dl>{note}</div>"
    )


def _level(conn, counted: dict[str, float]):
    """Variant a's average: the plain mean of every counted finish with its 90% range
    (the field's pooled spread, ADR 0013), or None under the floor."""
    if len(counted) < LEVEL_FLOOR:
        return None
    mean = sum(sorted(counted.values())) / len(counted)
    # `_interval` works on the raw scale (0 a win); the bounds flip with the score.
    low, high = trends._interval(1 - mean, len(counted), _field(conn)["sd"])
    return mean, 1 - high, 1 - low


def _subtitle(conn, pilot: str, n: int, variant: str, counted: dict[str, float]) -> str:
    if variant == "picked":
        return prototype_391._subtitle(conn, pilot, n)
    if variant == "a":
        level = _level(conn, counted)
        if level is not None:
            return parts.caption(
                f"{_events(n)}. Finishes ahead of {{}} of the field on average.",
                _pct(level[0]))
    if variant == "b" and counted and n >= CHART_FLOOR:
        top = sum(1 for score in counted.values() if score >= 0.5)
        return parts.caption(
            f"{_events(n)}. {{}} finish" + ("" if len(counted) == 1 else "es")
            + " in the top half of the field.", f"{top} of {len(counted)}")
    if variant == "c" and n >= CHART_FLOOR:
        return ""
    return parts.caption(f"{_events(n)}.")


def _finishes(conn, pilot: str, record, pages, variant: str) -> str:
    field = _field(conn)
    counted = _counted(conn, pilot)
    played = list(reversed(record))  # oldest first, the order the dots stand in
    n = len(played)
    if n < CHART_FLOOR:
        captions = [_subtitle(conn, pilot, n, variant, counted)]
        blocks = "".join(_facts(deck, pages, True, track=variant == "b") for deck in record)
        return (f"<div class='insight-card p391-finishes'>"
                f"{parts.card_head('Finishes', *captions)}"
                f"<div class='p391-few'>{blocks}</div></div>")

    counts = Counter(deck.archetype for deck in played if deck.archetype)
    hue = dict(zip([name for name, _ in counts.most_common(HUES)], palette.CATEGORICAL))
    neutral = theme.TOKENS["text-mute"]
    # a and b read a level off the events that published a field, and say which dots
    # those are: a placed dot that is not one of them is drawn hollow.
    marks = variant in ("a", "b")
    left_out = [deck for deck in played
                if deck.placement is not None and deck.deck_id not in counted]
    majors = [deck for deck in played
              if deck.event in field["majors"] and deck.deck_id in counted]

    dots = []
    for at, deck in enumerate(played):
        score = _score(deck)
        colour = hue.get(deck.archetype, neutral)
        place = (f"bottom:calc(10px + {score:.4f} * (100% - 20px))" if score is not None
                 else "bottom:-24px")
        label = html.escape(f"{deck.event}, {_app()._finish_of(deck) or 'no finish'}",
                            quote=True)
        kind = ""
        if score is None:
            kind = " unplaced"
        elif marks and deck.deck_id not in counted:
            kind = " unplaced p392-out"
        elif variant == "c" and deck in majors:
            kind = " p392-major"
        dots.append(
            f"<button type='button' class='p391-dot{kind}{' picked' if at == n - 1 else ''}' "
            f"data-deck='{html.escape(deck.deck_id, quote=True)}' title='{label}' "
            f"aria-label='{label}' "
            f"style='left:calc({at + 0.5} / {n} * 100%);{place};--c:{colour}'></button>"
        )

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

    # What each variant adds to the plot, and the line of key that reads it.
    extra, reading, side = "", [], ""
    level = _level(conn, counted) if variant == "a" else None
    if level is not None:
        mean, low, high = level
        side = " p392-side-a"
        extra = (
            f"<span class='p392-band' style='bottom:calc(10px + {low:.4f} * (100% - 20px));"
            f"height:calc({high - low:.4f} * (100% - 20px))'></span>"
            f"<span class='p392-mean' style='bottom:calc(10px + {mean:.4f} * (100% - 20px))'>"
            f"<i>{_pct(mean)}<small>average</small></i></span>"
        )
        reading.append(
            "<span class='key-chip'><span class='p392-key-band'></span>"
            f"Average of the {len(counted)} events with full standings. The band is "
            f"where it could sit, {_pct(low)} to {_pct(high)}.</span>")
    if variant == "b" and counted:
        side = " p392-side-b"
        bins = [0, 0, 0, 0]
        for score in counted.values():
            bins[min(int(score * 4), 3)] += 1
        most = max(bins)
        extra = "".join(
            f"<span class='p392-bin' style='bottom:calc(10px + {q / 4} * (100% - 20px));"
            f"--w:{count / most:.4f}'><span class='p392-bar'></span><b>{count}</b></span>"
            for q, count in enumerate(bins))
        reading.append(
            "<span class='key-chip'><span class='p392-key-bar'></span>"
            f"Finishes in each quarter of the field, of the {len(counted)} events with "
            "full standings.</span>")
    if marks and left_out:
        what = "the average" if variant == "a" else "the count"
        reading.append(
            "<span class='key-chip'><span class='key-dot p392-key-out'></span>"
            f"Top cut only, not in {what} ({len(left_out)})</span>")
    if variant == "c" and majors:
        reading.append(
            "<span class='key-chip'><span class='p392-key-major'></span>"
            f"Major event ({len(majors)})</span>")

    captions = [_subtitle(conn, pilot, n, variant, counted)]
    plot = (
        f"<div class='p391-plotwrap{side}' style='--n:{n}'>"
        "<div class='p391-ytitle'>Place in the field</div>"
        f"<div class='p391-plot{' has-unplaced' if unplaced else ''}'>"
        "<span class='p391-grid' style='bottom:calc(100% - 10px)'><i>1st</i></span>"
        "<span class='p391-grid quarter' style='bottom:calc(10px + 0.75 * (100% - 20px))'></span>"
        "<span class='p391-grid' style='bottom:50%'><i>Mid field</i></span>"
        "<span class='p391-grid quarter' style='bottom:calc(10px + 0.25 * (100% - 20px))'></span>"
        "<span class='p391-grid' style='bottom:10px'><i>Last</i></span>"
        + ("<span class='p391-grid none' style='bottom:-24px'><i>No finish</i></span>"
           if unplaced else "")
        + f"{rules}{extra}{''.join(dots)}</div>"
        f"<div class='p391-years'>{years}</div>"
        "<div class='p391-xtitle'>Events, oldest to newest</div></div>"
        f"<div class='key-chips p391-key'>{key}</div>"
        + (f"<div class='key-chips p392-reading'>{''.join(reading)}</div>" if reading else "")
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


def cards(conn, pilot: str, record, pages) -> str:
    """The Finishes card under each variant, the stylesheet showing one."""
    if not record:
        return ""
    return "".join(_shown(key, _finishes(conn, pilot, record, pages, key))
                   for key, _ in VARIANTS)


# --- what is bolted onto the page ------------------------------------------------------


def _page_css() -> str:
    hide = ",\n".join(
        f'html[data-p392="{key}"] .p392:not(.p392-{key})' for key, _ in VARIANTS)
    blue = palette.CATEGORICAL[0]
    return prototype_391._page_css() + f"""
{hide} {{ display: none !important; }}
/* The cards #391's pick takes off the page: kept in the document for the app's own
   wiring, with no height. */
.p392-gone {{
  height: 0 !important; min-height: 0 !important; overflow: hidden !important;
  visibility: hidden !important; padding: 0 !important; margin: 0 !important;
  border: 0 !important;
}}
.p392 > .insight-card {{ margin-bottom: 0; }}
#pilot-overview .results-stack .p392 {{ padding-bottom: 1.25rem; }}
/* The plot fills its side of the card whatever the number of events (the owner's
   look, 2026-12-13): #391's prototype capped it at 2.6rem an event, which left a
   four-event chart in a third of the box. */
.p391-plotwrap {{ max-width: none; }}
.p392-reading {{ margin-top: 0.45rem; }}
.p391-dot.p392-out {{ background: var(--surface); }}
.p392-key-out {{ background: transparent; border: 1.5px solid var(--text-mute); box-sizing: border-box; }}

/* a: the average as a line across the dots, its range as a band. */
.p392-side-a {{ padding-right: 3.6rem; }}
.p392-band {{
  position: absolute; left: 0; right: 0; background: {theme._rgba(blue, 0.16)};
}}
.p392-mean {{
  position: absolute; left: 0; right: 0; height: 0; border-top: 2px solid {blue};
}}
.p392-mean i {{
  position: absolute; left: calc(100% + 0.5rem); top: 0; transform: translateY(-50%);
  font-style: normal; font-size: 15px; font-weight: 650; line-height: 1.1; color: {blue};
  font-variant-numeric: tabular-nums;
}}
.p392-mean small {{
  display: block; font-size: 11px; font-weight: 400; color: var(--text-mute);
}}
.p392-key-band {{
  flex: 0 0 auto; width: 16px; height: 10px; background: {theme._rgba(blue, 0.16)};
  border-top: 2px solid {blue}; box-sizing: border-box;
}}

/* b: a bar a quarter of the field, in the margin, on the plot's own gridlines. */
.p392-side-b {{ padding-right: 5.2rem; }}
.p392-bin {{
  position: absolute; left: calc(100% + 0.5rem); width: 4.6rem;
  height: calc(0.25 * (100% - 20px)); display: flex; align-items: center; gap: 0.35rem;
}}
.p392-bar {{
  flex: 0 0 auto; height: 58%; min-width: 2px; border-radius: 0 2px 2px 0;
  width: calc(var(--w) * (100% - 1.9rem)); background: {blue};
}}
.p392-bin b {{
  font-size: 14px; font-weight: 650; color: var(--text); font-variant-numeric: tabular-nums;
}}
.p392-key-bar {{ flex: 0 0 auto; width: 16px; height: 8px; border-radius: 0 2px 2px 0; background: {blue}; }}
.p392-place {{
  display: flex; align-items: center; gap: 0.5rem; margin-top: 0.35rem;
  font-size: 11px; letter-spacing: 0.06em; text-transform: uppercase; color: var(--text-mute);
}}
.p392-place span {{ color: inherit; }}
.p392-place-track {{
  position: relative; flex: 1 1 auto; max-width: 11rem; height: 4px; border-radius: 2px;
  background: var(--border);
}}
.p392-place-dot {{
  position: absolute; top: 50%; left: calc(var(--score) * 100%); width: 11px; height: 11px;
  border-radius: 999px; transform: translate(-50%, -50%); background: {blue};
}}

/* c: the card in the head where the tiles were: the rank, then three counts. */
.p392-card {{
  display: grid; gap: 0.75rem; align-items: stretch;
  grid-template-columns: minmax(0, 34rem);
}}
.p392-card:has(.tile) {{ grid-template-columns: minmax(0, 1.7fr) repeat(4, minmax(0, 1fr)); }}
@media (max-width: 1100px) and (min-width: 761px) {{
  .p392-card:has(.tile) {{ grid-template-columns: repeat(4, minmax(0, 1fr)); }}
  .p392-card .p392-standing {{ grid-column: 1 / -1; }}
}}
.p392-card .tile-value a {{ color: var(--accent-bright); text-decoration: none; }}
.p392-standing {{
  min-width: 0; background: var(--surface); border: 1px solid var(--border);
  border-radius: 12px; padding: 0.75rem 1rem 0.85rem; --track: 100%;
}}
.p392-eyebrow {{
  font-size: 11px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;
  color: var(--text-mute);
}}
.p392-rank {{ font-size: 15px; color: var(--text-dim); margin-top: 0.1rem; }}
.p392-rank-n {{
  font-family: {theme.DISPLAY_STACK}; font-size: 26px; font-weight: 600; color: var(--text);
}}
.p392-track {{
  display: flex; align-items: center; gap: 0.6rem; margin: 0.45rem 0 0.5rem;
  font-size: 12px; color: var(--text-mute);
}}
.p392-track > span {{ color: inherit; }}
.p392-track .rank-track {{ flex: 1 1 auto; margin: 0; }}
.p392-note {{ font-size: 13px; line-height: 1.45; color: var(--text-mute); }}
.p392-pips {{ display: inline-flex; gap: 4px; margin-left: 0.5rem; vertical-align: middle; }}
.p392-pip {{
  width: 10px; height: 10px; border-radius: 999px; border: 1.5px solid var(--text-mute);
  box-sizing: border-box;
}}
.p392-pip.on {{ background: var(--text); border-color: var(--text); }}
.p391-dot.p392-major {{ border-radius: 1px; transform: translate(-50%, 50%) rotate(45deg); }}
.p392-key-major {{
  flex: 0 0 auto; width: 8px; height: 8px; margin: 0 2px; transform: rotate(45deg);
  background: var(--text-mute);
}}
@media (max-width: 760px) {{
  /* On a phone the average's label is the subtitle's figure, in the same blue: the
     margin goes back to the dots, which crowd without it. */
  .p392-side-a {{ padding-right: 0; }}
  .p392-mean i {{ display: none; }}
  .p392-side-b {{ padding-right: 3.4rem; }}
  .p392-card:has(.tile) {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .p392-card .p392-standing {{ grid-column: 1 / -1; }}
  .p392-bin {{ width: 3rem; left: calc(100% + 0.35rem); }}
  .p392-bar {{ width: calc(var(--w) * (100% - 1.6rem)); }}
}}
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
    document.documentElement.dataset.p392 = key;
    url.searchParams.set("variant", key);
    history.replaceState(null, "", url);
    label.textContent = "#392 \\u00b7 " + (key === "picked" ? "" : key.toUpperCase() + " ") + name;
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

  // A dot, or a step along the dots, shows that event's facts in the panel (#391).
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
    """A pilot for each size the issue asks to be shown (one event, the median two,
    30 or more), plus four events, where an average is at its thinnest, and the
    longest record there is. The first by key at each size, as #391's were."""
    conn = open_for_reading(db)
    counts = sorted(
        (events, pilot) for pilot, events in rows(conn.execute(
            """MATCH (p:Pilot)<-[:PILOTED_BY]-(:Deck)-[:PLAYED_AT]->(e:Event)
               RETURN p.pilot, count(DISTINCT e)""")))
    longest = counts[-1][0]
    picked = []
    for size in (1, 2, 4, 33, longest):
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
