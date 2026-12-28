"""What a pilot's or a card's page states in numbers (issue #329).

The page head's tiles and the tables under the graphs, as the pure functions the app
builds them with. Each is read off the same query result the page's graph or chart
draws, so the two cannot disagree; the tests here hold each figure to the fixture's
own files, and on the real record to a second, independent reading.
"""

import html
import math
import re
import statistics
from collections import Counter
from datetime import datetime, timedelta

import pytest

from graph7ph import numfmt, palette
from graph7ph.app import (
    AtMajors,
    _at_majors,
    Pages,
    _archetype_count_card,
    _archetype_steps,
    _archetype_pair_tiles,
    _example_archetypes,
    _field_card,
    _archetype_tiles,
    _leaderboard_box,
    _card_tiles,
    _finishes_card,
    _head_to_head,
    _pair_tiles,
    _pair_years_card,
    _pilot_descriptor,
    _pilot_tiles,
    _played_with_card,
    _running_count,
    _running_count_card,
    _shared_events,
    _ShareRun,
    _archetype_runs,
    _share_card,
    _specialisation_card,
    _usage_card,
    build_app,
)
from graph7ph.build import build_graph
from graph7ph.db import rows
from graph7ph.models import load_snapshot
from graph7ph.query import (
    CardCooccurrence,
    Cooccurrence,
    DeckExample,
    Edge,
    Node,
    Partner,
    PilotDeck,
    Subgraph,
    archetypes_on_record,
    card_classes,
    card_deck_counts,
    card_usage_subgraph,
    pilot_classes,
    pilot_record,
    run_query,
)
from graph7ph.trends import (
    AdoptionCell,
    ArchetypeTimelinePoint,
    LandscapeCell,
    QuarterCell,
    RaceCell,
    Series,
    SeriesCell,
    archetype_events_played,
    archetype_landscape,
    archetype_timeline,
    archetypes_with_history,
    card_adoption_over_time,
    latest_deck_year,
    major_events,
    majors_held,
    meta_share_by_quarter,
    meta_share_over_time,
    most_played,
    pair_adoption_over_time,
    player_leaderboard,
)


def _facts(tiles) -> list[tuple]:
    return [(tile.label, tile.value, tile.note) for tile in tiles]


def _deck(**changed) -> PilotDeck:
    base = dict(event="SSWam", date=datetime(2024, 3, 12), archetype="Storm",
                placement=3, placement_imputed=None, field_size=24,
                field_imputed=None, deck_id="d1")
    return PilotDeck(**{**base, **changed})


def test_what_a_pilot_did_at_the_major_events_counts_an_event_once_at_the_better_place():
    # Issue #417: the standings' Top 8s, Best finish and Most-played archetype. On
    # a record written by hand, since the build never hands one pilot two decks at
    # one event (ADR 0004) and the rule has to hold if a record ever does.
    majors = frozenset({"MajA", "MajB", "MajC", "MajD", "MajE"})
    record = [
        # Two decks at one major: one event, a top 8, at 3rd. The 12th is no
        # second event, and the two Lands decks are Lands at one event.
        _deck(event="MajA", placement=3, archetype="Lands", deck_id="a1"),
        _deck(event="MajA", placement=12, archetype="Lands", deck_id="a2"),
        # 3rd again, so the best finish was reached at two events.
        _deck(event="MajB", placement=3, deck_id="b"),
        # 8th is a top 8 and 9th is not.
        _deck(event="MajC", placement=8, deck_id="c"),
        _deck(event="MajE", placement=9, archetype="Bots", deck_id="f"),
        # A deck with no finish is not among the events the score counts.
        _deck(event="MajD", placement=None, archetype="Bots", deck_id="d"),
        # A win, at an event that is no major event: not counted here at all.
        _deck(event="Local", placement=1, archetype="Bots", deck_id="e"),
    ]

    # Storm at two events. Lands by decks would be level with it and first by
    # name, and Bots with the two decks that do not count would be at three.
    assert _at_majors(record, majors) == AtMajors(
        top8s=3, best=3, times=2, imputed=False, archetype="Storm", archetype_events=2)

    # The mark is the best finish's when every finish at that place is one the
    # project worked out, and not when one of them is the source's own.
    ours = [_deck(event="MajA", placement=3, placement_imputed="cut", deck_id="a"),
            _deck(event="MajB", placement=3, placement_imputed="cut", deck_id="b")]
    assert _at_majors(ours, majors).imputed
    assert not _at_majors(ours[:1] + [_deck(event="MajB", placement=3, deck_id="b")],
                          majors).imputed
    # Level archetypes: the first by name, whatever order the record is in.
    level = [_deck(event="MajA", archetype="Storm", deck_id="a"),
             _deck(event="MajB", archetype="Grixis", deck_id="b")]
    assert _at_majors(level, majors).archetype == "Grixis"
    assert _at_majors(level[::-1], majors).archetype == "Grixis"
    # A record with no archetype at a major event names none.
    assert _at_majors([_deck(event="MajA", archetype=None)], majors).archetype is None


def _table_rows(markup: str) -> list[list[str]]:
    """A table's body rows, each as its cells' markup."""
    body = markup.split("<tbody>")[1]
    return [re.findall(r"<t[dh](?: [^>]*)?>(.*?)</t[dh]>", row)
            for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body)]


def test_a_pilots_descriptor_says_the_years_they_are_on_record():
    assert _pilot_descriptor([_deck()]) == "Player, on record in 2024."
    assert _pilot_descriptor(
        [_deck(date=datetime(2026, 1, 9)), _deck(date=datetime(2023, 5, 1))]
    ) == "Player, on record from 2023 to 2026."


# --- The player card in a pilot's head (issue #412) ---


def _ranked(rank: int, low: int, high: int, majors: int) -> RaceCell:
    return RaceCell(pilot="p", rank=rank, score=0.6, majors=majors, major_events=25,
                    rank_low=low, rank_high=high, as_of=datetime(2026, 12, 1),
                    as_of_score=0.6, as_of_majors=majors, as_of_rank=rank,
                    as_of_contenders=169)


def _said(markup: str) -> str:
    """What a reader is shown of some markup: its text, each element's on its own."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def test_a_ranked_pilots_box_is_their_rank_of_the_field_and_the_leaderboards_track():
    box = _leaderboard_box(_ranked(94, 29, 151, majors=19), places=169, held=(19, 4))

    assert box.label == "Player leaderboard"
    # The rank as an ordinal in the title role, of how many, and the track's two
    # ends. No sentence: the owner took it off ("it is too much and not needed").
    assert "<span class='tile-value'>94th</span> of 169 ranked players" in box.body
    assert _said(box.body) == "94th of 169 ranked players 1st 169th"
    # The standings table's own track, on its scale: every place of the field, the
    # bar from the low end of the range to the high, the tick at the rank.
    (scale,) = re.findall(r"style='(--places:[^']*)'", box.body)
    assert scale == "--places:169"
    (track,) = re.findall(r"<span class='rank-track'[^>]*>", box.body)
    assert _stated(track) == {"--low": "29", "--high": "151", "--rank": "94"}
    assert "<span class='rank-bar'></span><span class='rank-mark'></span>" in box.body
    # The range in numbers and what it was read off are the track's name, for a
    # screen reader, and what the box says under a pointer (#448), with no title.
    said = "Could sit anywhere from 29th to 151st, read off 19 major events"
    assert _attributes(track)["aria-label"] == said and _attributes(track)["role"] == "img"
    assert _tips(box.body) == [("Could sit anywhere from 29th to 151st",
                                "read off 19 major events")]
    assert " title=" not in box.body


def _pips(box) -> list[bool]:
    return ["on" in classes.split()
            for classes in re.findall(r"<span class='(pip[^']*)'>", box.body)]


def test_a_pilot_who_is_not_ranked_reads_the_major_events_they_hold_of_the_five():
    # 1,262 of the record's 1,431 pilots. Five pips, one filled for each major event
    # held, and the count beside them. Nothing else: no rank, no track, no sentence.
    none, some, one = (_leaderboard_box(None, places=169, held=held)
                       for held in ((0, 0), (3, 1), (1, 1)))

    assert _said(none.body) == "Not ranked yet 0 of 5 major events"
    assert _pips(none) == [False] * 5
    assert _said(some.body) == "Not ranked yet 3 of 5 major events"
    assert _pips(some) == [True, True, True, False, False]
    assert _said(one.body) == "Not ranked yet 1 of 5 major events"
    for box in (none, some, one):
        assert box.label == "Player leaderboard"
        assert "rank-track" not in box.body and "ranked players" not in box.body


def test_a_pilot_with_the_five_but_short_on_recent_ones_reads_how_many_of_the_two():
    # 30 pilots: the first gate is cleared, so the pips are full and what is said
    # is the gate they are short of.
    box = _leaderboard_box(None, places=169, held=(7, 1))

    assert _said(box.body) == "Not ranked yet 1 of 2 in the last twelve months"
    assert _pips(box) == [True] * 5
    assert _said(_leaderboard_box(None, places=169, held=(5, 0)).body) == (
        "Not ranked yet 0 of 2 in the last twelve months")


def _played(*events: tuple[str, int | None, str | None], **changed) -> list[PilotDeck]:
    """A record of one deck per ``(event, place, archetype)``, a week apart."""
    return [
        _deck(event=event, deck_id=f"d{i}", placement=place, archetype=archetype,
              field_size=30, date=datetime(2024, 1, 1) + timedelta(weeks=i), **changed)
        for i, (event, place, archetype) in enumerate(events)
    ]


# Five decks at four events. 8th is a top 8 and 9th is not. The third event holds
# no finish. At the fourth the pilot entered two decks, 12th and 2nd.
_FOUR_EVENTS = _played(
    ("E0", 8, "Storm"), ("E1", 9, "Grixis"), ("E2", None, "Storm"),
    ("E3", 12, "Grixis"), ("E3", 2, "Grixis"))
# The same record with the fourth event's two decks the other way round: which
# deck is listed first changes no box.
_FOUR_EVENTS_TURNED = _played(
    ("E0", 8, "Storm"), ("E1", 9, "Grixis"), ("E2", None, "Storm"),
    ("E3", 2, "Grixis"), ("E3", 12, "Grixis"))


def test_a_pilots_four_boxes_are_events_top_8s_best_finish_and_most_played_archetype():
    assert [tile.label for tile in _pilot_tiles(_FOUR_EVENTS, 170)] == [
        "Events played", "Top 8s", "Best finish", "Most-played archetype"]


def test_events_played_is_the_count_and_its_share_of_every_event_on_record():
    # Four events of 170 are 2.35% of them, written 2%: two decks at one event are
    # one event.
    events = _pilot_tiles(_FOUR_EVENTS, 170)[0]

    assert _facts([events]) == [("Events played", "4 (2%)", "of 170 on record")]


def test_top_8s_is_the_events_that_ended_in_one_and_their_share_of_the_events_played():
    # The owner's ruling of 2026-12-13: "the % of the event played that ended in top
    # 8, so if it played 61 how many of those ended top 8". E0 ended in one (8th) and
    # so did E3, at the better of its two places (2nd). E1 (9th) did not, and E2,
    # with no finish on record, counts as played and not as a top 8. Two of four.
    assert _facts([_pilot_tiles(_FOUR_EVENTS, 170)[1]]) == [
        ("Top 8s", "2 (50%)", "of 4 events played")]
    # Whichever of E3's two decks is listed first.
    assert _facts(_pilot_tiles(_FOUR_EVENTS_TURNED, 170)) == _facts(
        _pilot_tiles(_FOUR_EVENTS, 170))
    # A whole percent, a half going up: one of eight is 12.5%.
    eight = _played(("E0", 1, None), *((f"E{i}", 20, None) for i in range(1, 8)))
    assert _pilot_tiles(eight, 170)[1].value == "1 (13%)"
    # No top 8 is a count of none, of the events played all the same.
    assert _facts([_pilot_tiles(eight[1:], 170)[1]]) == [
        ("Top 8s", "0 (0%)", "of 7 events played")]


def test_best_finish_is_the_best_place_and_how_many_times_with_the_imputed_mark():
    assert _facts([_pilot_tiles(_FOUR_EVENTS, 170)[2]]) == [("Best finish", "2nd", "once")]
    twice = _played(("E0", 3, None), ("E1", 3, None), ("E2", 7, None))
    assert _facts([_pilot_tiles(twice, 170)[2]]) == [("Best finish", "3rd", "2 times")]
    # The mark only where every finish at that place is one the project worked out.
    ours = _played(("E0", 3, None), ("E1", 7, None), ("E2", 9, None),
                   placement_imputed="title")
    assert _pilot_tiles(ours, 170)[2].value == f"3rd{numfmt.IMPUTED_MARK}"
    mixed = ours[:1] + _played(("E3", 3, None))
    assert _pilot_tiles(mixed, 170)[2].value == "3rd"
    # A record with no finish at all says so.
    unplaced = _played(("E0", None, None), ("E1", None, None), ("E2", None, None))
    assert _facts([_pilot_tiles(unplaced, 170)[2]]) == [
        ("Best finish", "None", "No finish on record")]


def test_the_most_played_archetype_is_by_events_and_says_when_others_are_level():
    # Storm at E0 and E2, Grixis at E1 and E3: three decks, and two events. Level,
    # so the note says so.
    most = _pilot_tiles(_FOUR_EVENTS, 170)[3]

    assert _facts([most]) == [
        ("Most-played archetype", "Grixis", "at 2 events, level with 1 other")]
    # One archetype ahead of the rest is named alone.
    clear = _played(("E0", 1, "Storm"), ("E1", 1, "Storm"), ("E2", 1, "Grixis"))
    assert _facts([_pilot_tiles(clear, 170)[3]]) == [
        ("Most-played archetype", "Storm", "at 2 events")]
    three = _played(("E0", 1, "Zoo"), ("E1", 1, "Storm"), ("E2", 1, "Grixis"))
    assert _pilot_tiles(three, 170)[3].note == "at 1 event, level with 2 others"
    # A record whose decks carry no archetype says so.
    assert _facts([_pilot_tiles(_played(("E0", 1, None)), 170)[3]]) == [
        ("Most-played archetype", "None", "No archetype on record")]


def test_a_pilot_with_the_specialisation_card_has_no_most_played_box_in_the_head():
    # Issue #419: where the card is on the page it states the most-played archetype,
    # with the evidence, so the head does not state it a second time. Storm at three
    # events is the card's floor. The other three boxes are as they were.
    carded = _played(("E0", 8, "Storm"), ("E1", 9, "Storm"), ("E2", None, "Storm"),
                     ("E3", 2, "Grixis"))

    assert _facts(_pilot_tiles(carded, 170)) == [
        ("Events played", "4 (2%)", "of 170 on record"),
        ("Top 8s", "2 (50%)", "of 4 events played"),
        ("Best finish", "2nd", "once")]
    # Storm at two events is under it: the box stays.
    assert [tile.label for tile in _pilot_tiles(carded[1:], 170)] == [
        "Events played", "Top 8s", "Best finish", "Most-played archetype"]


def test_which_of_several_level_archetypes_is_named_does_not_depend_on_the_order_read():
    # The first by name, whatever order the record's decks come in.
    import itertools

    record = _played(("E0", 1, "Zoo"), ("E1", 1, "Storm"), ("E2", 1, "Grixis"),
                     ("E3", 1, "Storm"), ("E4", 1, "Zoo"))
    named = {_pilot_tiles(list(order), 170)[3].value
             for order in itertools.permutations(record)}

    assert named == {"Storm"}


def test_the_most_played_archetype_is_the_way_to_its_page_where_it_has_one():
    pages = Pages(archetypes={"grixis": "Grixis"})

    linked = _pilot_tiles(_FOUR_EVENTS, 170, pages)[3].value

    assert _opened(linked) == [("archetype", "grixis", "Grixis")]


def test_every_class_the_player_card_emits_is_one_the_stylesheet_draws():
    from graph7ph import parts, theme

    markup = (
        parts.page_head("A", "Pilot.", _pilot_tiles(_FOUR_EVENTS, 170),
                        _leaderboard_box(_ranked(94, 29, 151, majors=19), 169, (19, 4)))
        + parts.page_head("A", "Pilot.", lead=_leaderboard_box(None, 169, (3, 1)))
    )
    css = theme.build_css()

    classes = {name for group in re.findall(r"class='([^']+)'", markup)
               for name in group.split()}
    assert {"led", "alone", "lead", "lb-rank", "lb-track", "rank-track", "rank-bar",
            "rank-mark", "lb-short", "pips", "pip", "on"} <= classes
    for name in classes:
        assert f".{name}" in css, name


def test_every_pilots_head_states_the_real_record(live_graph):
    # Every pilot on the record, each box against a reading of its own off the
    # graph's raw rows and never off the record query or the leaderboard's own
    # gates. The majors are the tool's (`major_events`), which has its own tests.
    from collections import Counter
    from decimal import ROUND_HALF_UP, Decimal

    conn = live_graph
    raw: dict[str, list[tuple]] = {}
    for pilot, event, place, norm, archetype in rows(conn.execute(
        """MATCH (p:Pilot)<-[:PILOTED_BY]-(d:Deck)-[:PLAYED_AT]->(e:Event)
           OPTIONAL MATCH (d)-[:HAS_ARCHETYPE {isPrimary: true}]->(a:Archetype)
           RETURN p.pilot, e.event, d.placement, d.placementNorm, a.name"""
    )):
        raw.setdefault(pilot, []).append((event, place, norm, archetype))
    ((on_record,),) = rows(conn.execute("MATCH (e:Event) RETURN count(e)"))
    registered = dict(rows(conn.execute(
        "MATCH (d:Deck)-[:PLAYED_AT]->(e:Event) RETURN e.event, min(d.createdAt)")))
    newest = max(registered.values())
    # Twelve months back from the newest event on record.
    line = newest.replace(year=newest.year - 1)
    majors = major_events(conn)

    standing = {cell.pilot: cell for cell in player_leaderboard(conn).cells}
    held = majors_held(conn)
    states = Counter()
    for pilot in _every_pilot(conn):
        decks = raw[pilot]
        box = _said(_leaderboard_box(
            standing.get(pilot), len(standing), held.get(pilot, (0, 0))).body)

        scored = {event for event, _, norm, _ in decks if norm is not None and event in majors}
        recent = sum(registered[event] > line for event in scored)
        if len(scored) >= 5 and recent >= 2:
            states["ranked"] += 1
            assert pilot in standing and standing[pilot].majors == len(scored), pilot
            assert re.search(rf" of {len(standing)} ranked players 1st "
                             rf"{len(standing)}(st|nd|rd|th)$", box), (pilot, box)
        elif len(scored) >= 5:
            states["short on recent ones"] += 1
            assert box == f"Not ranked yet {recent} of 2 in the last twelve months", pilot
        else:
            states["some" if scored else "none"] += 1
            assert box == f"Not ranked yet {len(scored)} of 5 major events", pilot

        events = {event for event, *_ in decks}
        if len(decks) < 3:
            continue
        states["charted"] += 1
        at = Counter(archetype for event, archetype in {
            (event, archetype) for event, _, _, archetype in decks if archetype})
        # With an archetype at three events the Specialisation card is on the page
        # and states the most played: the head has three boxes (issue #419).
        carded = max(at.values(), default=0) >= 3
        states["carded" if carded else "no card"] += 1
        played, top8s, best, *rest = _pilot_tiles(pilot_record(conn, pilot), on_record)
        assert [tile.label for tile in rest] == (
            [] if carded else ["Most-played archetype"]), pilot
        assert played.value.startswith(f"{len(events):,} (") and played.note == (
            f"of {on_record:,} on record"), pilot
        cut = {event for event, place, _, _ in decks if place is not None and place <= 8}
        share = (Decimal(100 * len(cut)) / len(events)).quantize(Decimal(1), ROUND_HALF_UP)
        assert (top8s.value, top8s.note) == (
            f"{len(cut):,} ({share}%)", f"of {len(events):,} events played"), pilot
        places = [place for _, place, _, _ in decks if place is not None]
        if places:
            assert best.value.rstrip(numfmt.IMPUTED_MARK)[:-2] == str(min(places)), pilot
            assert best.note in ("once", f"{places.count(min(places))} times"), pilot
        else:
            assert best.value == "None", pilot
        if at and not carded:
            (most,) = rest
            assert at[html.unescape(most.value)] == max(at.values()), pilot
            assert most.note.startswith(f"at {max(at.values()):,} event"), pilot
            level = sum(n == max(at.values()) for n in at.values()) - 1
            assert ("level with" in most.note) == bool(level), pilot
            if level:
                assert html.unescape(most.value) == min(
                    name for name, n in at.items() if n == max(at.values())), pilot

    # Each state is well represented, or the claims above graded nothing.
    assert states["ranked"] == len(standing) > 100
    assert states["none"] > 100 and states["some"] > 100
    assert states["short on recent ones"] > 5 and states["charted"] > 300
    assert states["carded"] > 300 and states["no card"] > 100


# --- The Finishes card (issue #411) ---


def _attributes(tag: str) -> dict[str, str]:
    return {name: html.unescape(value)
            for name, value in re.findall(r"([\w-]+)='([^']*)'", tag)}


def _stated(tag: str) -> dict[str, str]:
    """What an element's style states: each custom property and its value."""
    return dict(part.split(":", 1) for part in _attributes(tag)["style"].split(";") if part)


def _dots(card: str) -> list[dict]:
    """Each dot of a Finishes chart, in the order drawn: the deck it stands for, its
    name, its classes, and what its style states (its place in order, the share of
    the field it is as high as, its colour)."""
    return [
        {"deck": tag["data-deck"], "name": tag["aria-label"],
         "classes": tag["class"].split(), **_stated(raw)}
        for raw in re.findall(r"<button[^>]*class='fin-dot[^>]*>", card)
        for tag in [_attributes(raw)]
    ]


def _event_facts(card: str) -> list[dict]:
    """Each event's facts in a Finishes card, in the order written: the deck, whether
    it is on show, its name, its rows as label and value markup, and any note."""
    found = []
    for opening, body in re.findall(
            r"(<div class='fin-facts'[^>]*>)(.*?)</dl>(?:<div class='facts-note'>.*?</div>)?</div>",
            card):
        found.append({
            "deck": _attributes(opening)["data-deck"],
            "shown": " hidden" not in opening,
            "name": html.unescape(re.search(r"<div class='node-name'>(.*?)</div>", body)[1]),
            "rows": re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", body),
        })
    return found


def _season(*finishes: tuple[int | None, int], year: int = 2024, **changed) -> list[PilotDeck]:
    """A record of one deck per ``(place, field)``, a week apart, handed over as the
    record is: newest first. The first finish given is the oldest event's."""
    return [
        _deck(event=f"E{i}", deck_id=f"d{i}", placement=place, field_size=field,
              date=datetime(year, 1, 1) + timedelta(weeks=i), **changed)
        for i, (place, field) in enumerate(finishes)
    ][::-1]


def test_the_finishes_card_has_no_first_line_with_a_chart_and_the_event_count_without():
    # Issue #412: the event count is a box in the head for a pilot with a chart, so
    # the card states nothing under its title. A pilot with one or two events has no
    # such box, and the card keeps the count. No average either way.
    def under_the_title(card: str) -> list[str]:
        return [re.sub(r"<[^>]+>", "", line)
                for line in re.findall(r"<div class='caption'>.*?</div>", card)]

    charted = _finishes_card(_season((1, 9), (2, 9), (3, 9)))
    assert under_the_title(charted) == []
    assert "<div class='t-result-title'>Finishes</div>" in charted
    assert under_the_title(_finishes_card(_season((1, 9), (2, 9)))) == ["2 events."]
    assert under_the_title(_finishes_card(_season((1, 9)))) == ["1 event."]
    for card in (charted, _finishes_card(_season((1, 9), (2, 9)))):
        assert "on average" not in card and "%" not in card


def test_three_events_or_more_are_a_dot_each_oldest_first_as_high_as_the_field_beaten():
    # 1st of 9 beat everyone, 9th of 9 nobody, 3rd of 9 six of the other eight, and
    # 13th of 25 half of the other twenty-four.
    card = _finishes_card(_season((1, 9), (9, 9), (3, 9), (13, 25)))

    dots = _dots(card)
    assert [dot["deck"] for dot in dots] == ["d0", "d1", "d2", "d3"]
    assert [float(dot["--at"]) for dot in dots] == [0, 1, 2, 3]
    assert [float(dot["--score"]) for dot in dots] == [1, 0, 0.75, 0.5]
    # The plot states how many events share its axis, so a dot's place is a share of it.
    assert "style='--n:4'" in card
    # A dot is a button named by the event and its finish.
    assert [dot["name"] for dot in dots] == [
        "E0, 1 / 9", "E1, 9 / 9", "E2, 3 / 9", "E3, 13 / 25"]
    assert card.count("<button type='button' class='fin-dot") == 4


def test_the_chart_names_its_axes_in_words_and_shows_no_scale():
    card = _finishes_card(_season((1, 9), (9, 9), (3, 9)))

    assert "<div class='fin-ytitle'>Place in the field</div>" in card
    assert "<div class='fin-xtitle'>Events, oldest to newest</div>" in card
    # 1st, mid field and last are named, on the dots' own scale, with a quarter line
    # between each pair.
    lines = [(float(_stated(tag)["--score"]), re.sub(r"<[^>]+>", "", label))
             for tag, label in re.findall(r"(<span class='fin-grid[^>]*>)(.*?)</span>", card)]
    assert lines == [(1, "1st"), (0.75, ""), (0.5, "Mid field"), (0.25, ""), (0, "Last")]
    assert "No finish" not in card


def test_a_deck_with_no_finish_sits_on_its_own_row_and_is_never_drawn_at_a_bound():
    # ADR 0024: a finish nobody published is not drawn where it might have been.
    record = _season((1, 9), (None, 9), (3, 9), placement_imputed=None)

    card = _finishes_card(record)

    unplaced = [dot for dot in _dots(card) if "unplaced" in dot["classes"]]
    assert [dot["deck"] for dot in unplaced] == ["d1"]
    assert "--score" not in unplaced[0]
    assert unplaced[0]["name"] == "E1, no finish"
    # Its row is named under the axis, and only then.
    assert "<i>No finish</i>" in card and "fin-plot has-unplaced" in card
    # In the panel the finish says so in words.
    assert dict(_event_facts(card)[1]["rows"])["Finish"] == "No finish on record"


def test_a_dot_takes_its_archetypes_hue_for_the_five_most_played_and_the_key_counts_them():
    from graph7ph import palette, theme

    # Seven archetypes over 2 + 2 + 2 + 1 + 1 + 1 + 1 events: the five most played take
    # the chart hues in that order, names deciding between archetypes level on
    # events, and the last two share the neutral ink. None is at three events, so
    # the Specialisation card is not on the page and the key counts (issue #419).
    played = ["Storm", "Grixis", "Lands", "Storm", "Grixis", "Lands",
              "Oracle", "Jund", "Zoo", "Walks"]
    record = [
        _deck(event=f"E{i}", deck_id=f"d{i}", archetype=name,
              date=datetime(2024, 1, 1) + timedelta(weeks=i))
        for i, name in enumerate(played)
    ][::-1]

    card = _finishes_card(record)

    hue = dict(zip(["Grixis", "Lands", "Storm", "Jund", "Oracle"], palette.CATEGORICAL))
    neutral = "var(--text-mute)"
    assert [dot["--c"] for dot in _dots(card)] == [hue.get(name, neutral) for name in played]
    key = re.findall(
        r"<span class='key-chip'><span class='key-dot' style='background:([^']*)'></span>"
        r"(.*?)</span>", card)
    assert key == [
        (hue["Grixis"], "Grixis (2)"), (hue["Lands"], "Lands (2)"), (hue["Storm"], "Storm (2)"),
        (hue["Jund"], "Jund (1)"), (hue["Oracle"], "Oracle (1)"),
        (neutral, "2 other archetypes (2)"),
    ]
    # With five archetypes or fewer nothing is left over to count.
    assert "other archetype" not in _finishes_card(_season((1, 9), (2, 9), (3, 9)))


def test_a_dot_at_a_major_event_is_a_diamond_and_the_key_says_how_many():
    # The owner's ask at his look of 2026-12-14. A major is told by its shape and
    # keeps its archetype's colour, and its name says so too: a shape says nothing
    # to a reader the page is read out to.
    record = _season((1, 9), (2, 9), (3, 9), (4, 9))

    card = _finishes_card(record, majors=frozenset({"E1", "E3", "Not theirs"}))

    dots = _dots(card)
    assert [dot["deck"] for dot in dots if "major" in dot["classes"]] == ["d1", "d3"]
    assert len({dot["--c"] for dot in dots}) == 1
    assert [dot["name"] for dot in dots] == [
        "E0, 1 / 9", "E1, 2 / 9, major event", "E2, 3 / 9", "E3, 4 / 9, major event"]
    assert re.findall(r"<span class='key-dot major'></span>(.*?)</span>", card) == [
        "Major event (2)"]
    # A pilot with none is told nothing about them.
    for without in (_finishes_card(record),
                    _finishes_card(record, majors=frozenset({"Not theirs"}))):
        assert "major" not in without.lower()


def test_a_year_is_ticked_where_it_starts_and_named_only_where_it_has_the_room():
    # Twelve events: one in 2022, ten in 2023, one in 2024. Each later year has a
    # rule and a tick where it starts. A year is named under the middle of its run
    # when the run is a tenth of the axis or more, so the two single events' years
    # are not: at a twelfth of a phone's axis a name ran into its neighbour's (#335).
    record = [
        _deck(event=f"E{i}", deck_id=f"d{i}", date=when)
        for i, when in enumerate(
            [datetime(2022, 6, 1)]
            + [datetime(2023, 1, 1) + timedelta(weeks=i) for i in range(10)]
            + [datetime(2024, 2, 1)])
    ][::-1]

    card = _finishes_card(record)

    starts = [float(_stated(tag)["--at"])
              for tag in re.findall(r"<span class='fin-tick'[^>]*>", card)]
    assert starts == [1, 11]
    assert [float(_stated(tag)["--at"])
            for tag in re.findall(r"<span class='fin-rule'[^>]*>", card)] == starts
    assert [(float(_stated(tag)["--at"]), year) for tag, year in re.findall(
        r"(<span class='fin-year'[^>]*>)(\d+)</span>", card)] == [(6, "2023")]


def test_the_panel_opens_on_the_newest_event_and_holds_every_events_facts():
    record = _season((1, 9), (9, 9), (3, 9), archetype="Grixis")
    pages = Pages(archetypes={"grixis": "Grixis"})

    card = _finishes_card(record, pages)

    facts = _event_facts(card)
    # Oldest first, as the dots stand, and only the newest on show.
    assert [(event["deck"], event["shown"]) for event in facts] == [
        ("d0", False), ("d1", False), ("d2", True)]
    assert [dot["deck"] for dot in _dots(card) if "picked" in dot["classes"]] == ["d2"]
    newest = facts[2]
    assert newest["name"] == "E2"
    assert [label for label, _ in newest["rows"]] == [
        "Registered", "Archetype", "Finish", "Decklist"]
    rows = dict(newest["rows"])
    assert rows["Registered"] == "15 Jan 2024" and rows["Finish"] == "3 / 9"
    assert _opened(rows["Archetype"]) == [("archetype", "grixis", "Grixis")]
    assert rows["Decklist"] == (
        "<a href='https://moxfield.com/decks/d2' target='_blank' rel='noopener'>Open</a>")
    # Under "Selected", with a step either way and where the selection stands. There
    # is nothing newer than the newest to step to.
    assert "<div class='panel-eyebrow'>Selected</div>" in card
    assert re.search(
        r"<button type='button' data-step='-1'>[^<]*Older</button>"
        r"<span class='fin-at'>3 of 3</span>"
        r"<button type='button' data-step='1' disabled>Newer[^<]*</button>", card)


def test_one_or_two_events_are_their_facts_newest_first_and_no_chart():
    # 843 of the record's 1,431 pilots: one or two dots in a plot say nothing a line
    # of facts does not.
    record = _season((12, 31), (5, 19))

    card = _finishes_card(record)

    assert _dots(card) == [] and "fin-plot" not in card and "fin-step" not in card
    assert "Selected" not in card
    facts = _event_facts(card)
    assert [(event["deck"], event["shown"]) for event in facts] == [("d1", True), ("d0", True)]
    assert [dict(event["rows"])["Finish"] for event in facts] == ["5 / 19", "12 / 31"]
    assert [dict(event["rows"])["Registered"] for event in facts] == ["8 Jan 2024", "1 Jan 2024"]
    assert all("moxfield.com/decks/" + event["deck"] in dict(event["rows"])["Decklist"]
               for event in facts)


def test_the_marks_legend_is_under_the_facts_that_carry_the_mark_and_nowhere_else():
    mark = numfmt.IMPUTED_MARK
    legend = "this project worked out"
    # Three events, the middle one's field settled by the project.
    record = _season((1, 9), (2, 9), (3, 9))
    record[1] = _deck(event="E1", deck_id="d1", placement=2, field_size=24,
                      field_imputed="floor", date=record[1].date)

    card = _finishes_card(record)

    blocks = re.findall(r"<div class='fin-facts'.*?(?=<div class='fin-facts'|<div class='fin-step')",
                        card)
    assert [legend in block for block in blocks] == [False, True, False]
    assert f"2 / 24{mark}" in blocks[1] and card.count(legend) == 1
    # A finish with no mark leaves the card with no legend at all.
    assert legend not in _finishes_card(_season((1, 9), (2, 9), (3, 9)))
    # With one or two events every block is on screen, so the legend is said once.
    few = _finishes_card(
        [_deck(placement_imputed="title"), _deck(deck_id="d2", field_imputed="floor")])
    assert few.count(legend) == 1 and few.index(legend) > few.rindex("fin-facts")
    assert legend not in _finishes_card([_deck()])


def test_every_class_the_finishes_card_emits_is_one_the_stylesheet_draws():
    # Raw markup on a dark card, as the parts' own test has it: a class named in the
    # card and nowhere in the stylesheet draws as the browser's default.
    from graph7ph import theme

    record = _season((1, 9), (None, 9), (3, 9), (2, 9))
    record += [_deck(event="Older", deck_id="older", date=datetime(2023, 6, 1))]
    markup = (_finishes_card(record, majors=frozenset({"Older"}))
              + _finishes_card(record[:2]))
    css = theme.build_css()

    classes = {name for group in re.findall(r"class='([^']+)'", markup)
               for name in group.split()}
    assert {"fin-dot", "unplaced", "major", "picked", "fin-rule", "fin-year",
            "few"} <= classes
    for name in classes:
        assert f".{name}" in css, name


# --- The pilots' head-to-head (issue #422) ---


_PAIR = (("ann", "Ann Q"), ("bob", "Bob R"))


def _met(*places: tuple[int | None, int | None], field: int = 9,
         **changed) -> tuple[list[PilotDeck], list[PilotDeck]]:
    """Two pilots' records over the same events, a week apart, each handed over as a
    record is: newest first. Each of ``places`` is one event, oldest first: the first
    pilot's place there, then the second's, in a field of ``field``."""
    def record(side: str, at: int) -> list[PilotDeck]:
        return [
            _deck(event=f"E{i}", deck_id=f"{side}{i}", placement=pair[at], field_size=field,
                  date=datetime(2024, 1, 1) + timedelta(weeks=i), **changed)
            for i, pair in enumerate(places)
        ][::-1]
    return record("a", 0), record("b", 1)


def _h2h(*places, boxes=None, **kwargs) -> tuple[str, str]:
    """The head and the card of Ann's head-to-head with Bob over ``places``."""
    boxes = boxes or (_leaderboard_box(None, 169, (1, 0)), _leaderboard_box(None, 169, (2, 0)))
    return _head_to_head(_PAIR, _met(*places), boxes, **kwargs)


def _text(markup: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", markup))).strip()


def _boxes(head: str) -> list[str]:
    """Each box of a head-to-head's head, in the order drawn, as its markup."""
    return re.split(r"(?=<div class='tile lead)", head)[1:]


def _middle(head: str) -> dict | None:
    """What the box between the two pilots states, or ``None`` where there is none:
    its label, its figure line, the counts at the ends of its bar, and the bar's
    parts as its style states them."""
    found = [box for box in _boxes(head) if "h2h-split" in box]
    if not found:
        return None
    box = found[0]
    ends = re.search(r"<div class='lb-track'[^>]*><span>([^<]*)</span>.*<span>([^<]*)</span></div>",
                     box)
    return {
        "about": _text(re.search(r"<div class='h2h-about'>(.*?)</div>", box)[1]),
        "label": _text(re.search(r"<div class='tile-label'>(.*?)</div>", box)[1]),
        "figure": _text(re.search(r"<div class='lb-rank'>(.*?)</div>", box)[1]),
        "ends": (ends[1], ends[2]),
        "bar": _stated(re.search(r"<span class='h2h-split'[^>]*>", box)[0]),
    }


@pytest.mark.parametrize("places, figure, ends, bar", [
    # Every event both finished: Ann placed better at two of four.
    ([(1, 2), (3, 2), (2, 5), (4, 1)], "50% of 4 events", ("2", "2"),
     {"--a": "2", "--b": "2", "--n": "4"}),
    # Bob has no finish at one: it is out of the count, which says so.
    ([(1, 2), (1, None), (2, 1)], "50% of 2 events both finished", ("1", "1"),
     {"--a": "1", "--b": "1", "--n": "2"}),
    # A level finish counts for neither, and is the ground between the two parts.
    ([(1, 1), (1, 2), (3, 2)], "33% of 3 events", ("1", "1"),
     {"--a": "1", "--b": "1", "--n": "3"}),
    # Ahead at every event, and at none.
    ([(1, 2), (1, 3), (2, 3)], "100% of 3 events", ("3", "0"),
     {"--a": "3", "--b": "0", "--n": "3"}),
    ([(2, 1), (3, 1), (3, 2)], "0% of 3 events", ("0", "3"),
     {"--a": "0", "--b": "3", "--n": "3"}),
])
def test_the_middle_box_is_the_share_of_events_both_finished_the_first_placed_better_at(
        places, figure, ends, bar):
    # The owner's ruling of 2026-12-14, which reverses that of 2026-11-15: the pair
    # is stated as a count between the two, always the first pilot against the
    # second, as a share of the events both finished.
    head, _ = _h2h(*places)

    assert _middle(head) == {"about": "Shared events",
                             "label": "Ann Q finished ahead of Bob R",
                             "figure": figure, "ends": ends, "bar": bar}


def test_the_head_is_the_first_pilots_box_the_shared_events_then_the_seconds():
    from graph7ph import palette

    ranked = _leaderboard_box(_ranked(94, 29, 151, majors=19), places=169, held=(19, 4))
    unranked = _leaderboard_box(None, places=169, held=(3, 1))
    pages = Pages(pilots=dict(_PAIR))

    head, _ = _h2h((1, 2), (2, 1), (3, 4), boxes=(ranked, unranked), pages=pages)

    first, middle, second = _boxes(head)
    assert "h2h-split" in middle
    # Each pilot's box is their leaderboard box, under their name in their hue,
    # the name the way to their page.
    for box, lead, (key, name), hue in ((first, ranked, _PAIR[0], palette.CATEGORICAL[0]),
                                        (second, unranked, _PAIR[1], palette.CATEGORICAL[1])):
        about = re.search(r"<div class='h2h-about'>(.*?)</div>", box)[1]
        assert f"background:{hue}" in about
        assert _opened(about) == [("pilot", key, name)]
        assert (f"</div><div class='tile-label'>Player leaderboard</div>{lead.body}</div>"
                in box)


@pytest.mark.parametrize("events", [1, 2])
def test_under_three_shared_events_the_head_is_the_two_pilots_boxes(events):
    head, _ = _h2h(*[(1, 2)] * events)

    assert len(_boxes(head)) == 2 and _middle(head) is None
    assert "tiles h2h-head two" in head


def test_a_pair_who_share_no_event_have_no_head_and_one_sentence():
    head, card = _head_to_head(_PAIR, (_season((1, 9)), [_deck(event="Elsewhere")]),
                               (_leaderboard_box(None, 169, (0, 0)),) * 2)

    assert head == ""
    assert _text(card) == "Ann Q and Bob R have never met."


def _pair_dots(card: str) -> list[dict]:
    """Each dot of a head-to-head's chart, in the order drawn: the event it is at,
    its name, its classes and what its style states."""
    return [
        {"at": tag["data-at"], "name": tag["aria-label"],
         "classes": tag["class"].split(), **_stated(raw)}
        for raw in re.findall(r"<button[^>]*class='fin-dot[^>]*>", card)
        for tag in [_attributes(raw)]
    ]


def _meeting_facts(card: str) -> list[dict]:
    """Each shared event's facts in a head-to-head's card, in the order written:
    the event it is, whether it is on show, its name and day, and for each pilot
    their name and rows."""
    found = []
    for opening, body in re.findall(
            r"(<div class='fin-facts' data-at[^>]*>)(.*?)(?=<div class='fin-facts|"
            r"<div class='fin-step'|</div><div class='facts-note'|$)", card):
        sides = re.findall(r"<div class='h2h-about'>(.*?)</div><dl class='facts'>(.*?)</dl>",
                           body)
        found.append({
            "at": _attributes(opening).get("data-at"),
            "shown": " hidden" not in opening,
            "name": _text(re.search(r"<div class='node-name'>(.*?)</div>", body)[1]),
            "when": _text(re.search(r"<div class='h2h-when'>(.*?)</div>", body)[1]),
            "sides": [(about, re.findall(r"<dt>(.*?)</dt><dd>(.*?)</dd>", rows))
                      for about, rows in sides],
            "noted": "facts-note" in body,
        })
    return found


def test_from_three_shared_events_the_card_is_a_chart_of_two_dots_an_event():
    from graph7ph import palette

    _, card = _h2h((1, 2), (9, 5), (3, 9), (5, 9))

    assert "<div class='t-result-title'>Finishes at shared events</div>" in card
    assert "href='#faq-head-to-head'>How this is measured</a>" in card
    assert "<div class='fin-xtitle'>Shared events, oldest to newest</div>" in card
    assert "<div class='fin-ytitle'>Place in the field</div>" in card
    assert "style='--n:4'" in card
    dots = _pair_dots(card)
    # One vertical line an event: both its dots state its place, the first pilot's
    # in the first hue and the second's in the second.
    assert [(dot["at"], dot["--at"]) for dot in dots] == [
        (str(at), str(at)) for at in range(4) for _ in range(2)]
    assert [dot["--c"] for dot in dots] == list(palette.CATEGORICAL[:2]) * 4
    assert [float(dot["--score"]) for dot in dots[:4]] == [1, 0.875, 0, 0.5]
    assert [dot["name"] for dot in dots[:2]] == ["Ann Q at E0, 1 / 9", "Bob R at E0, 2 / 9"]
    # The two dots of an event are joined, from the lower to the higher.
    joins = [_stated(tag) for tag in re.findall(r"<span class='h2h-join'[^>]*>", card)]
    assert [(j["--at"], float(j["--lo"]), float(j["--hi"])) for j in joins][:2] == [
        ("0", 0.875, 1), ("1", 0, 0.5)]
    # The head is the key to the two hues: the card's holds no pilot.
    assert "<span class='key-chip'>" not in card
    # Selected: the newest event.
    assert [dot["at"] for dot in dots if "picked" in dot["classes"]] == ["3", "3"]
    assert "No finish" not in card


def test_a_major_event_is_two_diamonds_and_the_only_thing_the_key_counts():
    _, card = _h2h((1, 2), (2, 1), (3, 4), majors=frozenset({"E1", "Elsewhere"}))

    assert [dot["at"] for dot in _pair_dots(card) if "major" in dot["classes"]] == ["1", "1"]
    assert re.findall(r"<span class='key-dot major'></span>(.*?)</span>", card) == [
        "Major event (1)"]
    assert "major" not in _h2h((1, 2), (2, 1), (3, 4))[1].lower()


@pytest.mark.parametrize("places, field, halved", [
    # A level finish (team mates share a place).
    ((4, 4), 9, True),
    # Two places apart in a field of a hundred: 0.0202 of the scale.
    ((10, 12), 100, True),
    # Three apart: 0.0303, drawn whole.
    ((10, 13), 100, False),
])
def test_two_finishes_closer_than_the_dots_can_part_are_two_half_dots(places, field, halved):
    # 5,213 of the 29,065 pairs with a chart have such an event on the 2026-12-12
    # record: one dot would cover the other. Each is half a dot on the event's
    # line, the first pilot's the left.
    _, card = _head_to_head(_PAIR, _met((1, 9), (9, 1), places, field=field),
                            (_leaderboard_box(None, 169, (0, 0)),) * 2)

    last = [dot for dot in _pair_dots(card) if dot["at"] == "2"]
    assert [[c for c in dot["classes"] if c.startswith("level")] for dot in last] == (
        [["level-a"], ["level-b"]] if halved else [[], []])
    assert not [dot for dot in _pair_dots(card) if dot["at"] != "2"
                and any(c.startswith("level") for c in dot["classes"])]


def test_a_pilot_with_no_finish_sits_on_the_no_finish_row_and_the_row_is_there_only_then():
    _, card = _h2h((1, 2), (1, None), (None, None), (2, 1))

    dots = _pair_dots(card)
    assert [(dot["at"], "unplaced" in dot["classes"]) for dot in dots] == [
        ("0", False), ("0", False), ("1", False), ("1", True),
        ("2", True), ("2", True), ("3", False), ("3", False)]
    assert all("--score" not in dot for dot in dots if "unplaced" in dot["classes"])
    assert dots[3]["name"] == "Bob R at E1, no finish"
    # Neither finished: two half dots on the row.
    assert [[c for c in dot["classes"] if c.startswith("level")] for dot in dots[4:6]] == [
        ["level-a"], ["level-b"]]
    # No line joins a finish to a missing one.
    assert [_stated(tag)["--at"] for tag in re.findall(
        r"<span class='h2h-join'[^>]*>", card)] == ["0", "3"]
    assert "<i>No finish</i>" in card and "fin-plot has-unplaced" in card
    assert "No finish" not in _h2h((1, 2), (2, 1), (3, 4))[1]


def test_the_panel_opens_on_the_newest_shared_event_with_both_pilots_facts():
    from graph7ph import palette

    pages = Pages(pilots=dict(_PAIR), archetypes={"grixis": "Grixis"})
    _, card = _h2h((1, 2), (9, 5), (3, None), boxes=None, pages=pages)

    facts = _meeting_facts(card)
    assert [(event["at"], event["shown"]) for event in facts] == [
        ("0", False), ("1", False), ("2", True)]
    newest = facts[2]
    assert newest["name"] == "E2" and newest["when"] == "Registered 15 Jan 2024"
    (ann, ann_rows), (bob, bob_rows) = newest["sides"]
    assert f"background:{palette.CATEGORICAL[0]}" in ann and _opened(ann) == [
        ("pilot", "ann", "Ann Q")]
    assert f"background:{palette.CATEGORICAL[1]}" in bob and _opened(bob) == [
        ("pilot", "bob", "Bob R")]
    assert [label for label, _ in ann_rows] == ["Archetype", "Finish", "Decklist"]
    assert dict(ann_rows)["Finish"] == "3 / 9"
    assert dict(bob_rows)["Finish"] == "No finish on record"
    assert dict(ann_rows)["Decklist"] == (
        "<a href='https://moxfield.com/decks/a2' target='_blank' rel='noopener'>Open</a>")
    assert "moxfield.com/decks/b2'" in dict(bob_rows)["Decklist"]
    assert "<div class='panel-eyebrow'>Selected</div>" in card
    assert re.search(
        r"<button type='button' data-step='-1'>[^<]*Older</button>"
        r"<span class='fin-at'>3 of 3</span>"
        r"<button type='button' data-step='1' disabled>Newer[^<]*</button>", card)


def test_an_archetype_is_written_as_its_family_and_opens_its_page():
    pages = Pages(archetypes={"grixis": "Grixis"})
    records = _met((1, 2), (2, 1), (3, 4), archetype="Grixis")

    _, card = _head_to_head(_PAIR, records, (_leaderboard_box(None, 169, (0, 0)),) * 2, pages)

    rows = dict(_meeting_facts(card)[0]["sides"][0][1])
    assert _opened(rows["Archetype"]) == [("archetype", "grixis", "Grixis")]


def test_the_marks_legend_follows_a_shared_event_whose_finish_carries_it():
    legend = "this project worked out"
    mine, theirs = _met((1, 2), (2, 1), (3, 4))
    theirs[1] = _deck(event="E1", deck_id="b1", placement=1, field_size=9,
                      placement_imputed="title", date=theirs[1].date)

    _, card = _head_to_head(_PAIR, (mine, theirs), (_leaderboard_box(None, 169, (0, 0)),) * 2)

    assert [event["noted"] for event in _meeting_facts(card)] == [False, True, False]
    assert card.count(legend) == 1
    assert legend not in _h2h((1, 2), (2, 1), (3, 4))[1]


def test_one_or_two_shared_events_are_their_facts_newest_first_and_no_chart():
    legend = "this project worked out"
    mine, theirs = _met((12, 3), (None, 5), field=31)
    mine[1] = _deck(event="E0", deck_id="a0", placement=12, field_size=31,
                    field_imputed="floor", date=mine[1].date)

    _, card = _head_to_head(_PAIR, (mine, theirs), (_leaderboard_box(None, 169, (0, 0)),) * 2)

    assert _pair_dots(card) == [] and "fin-plot" not in card and "fin-step" not in card
    assert "Selected" not in card
    assert re.findall(r"<div class='caption'>(.*?)</div>", card) == ["2 shared events."]
    facts = _meeting_facts(card)
    assert [(event["name"], event["shown"]) for event in facts] == [("E1", True), ("E0", True)]
    assert [[dict(rows)["Finish"] for _, rows in event["sides"]] for event in facts] == [
        ["No finish on record", "5 / 31"], [f"12 / 31{numfmt.IMPUTED_MARK}", "3 / 31"]]
    # Every block is on screen at once, so the legend is said once, under them.
    assert card.count(legend) == 1 and card.index(legend) > card.rindex("fin-facts")
    assert re.findall(r"<div class='caption'>(.*?)</div>",
                      _h2h((1, 2))[1]) == ["1 shared event."]


def test_every_class_the_head_to_head_emits_is_one_the_stylesheet_draws():
    from graph7ph import theme

    places = ((1, 1), (None, None), (1, None), (3, 2))
    markup = "".join(_h2h(*places, majors=frozenset({"E3"}))) + "".join(_h2h((1, 2)))
    css = theme.build_css()

    classes = {name for group in re.findall(r"class='([^']+)'", markup)
               for name in group.split()}
    assert {"h2h-head", "h2h-split", "h2h-join", "h2h-band", "level-a", "level-b",
            "two"} <= classes
    for name in classes:
        assert f".{name}" in css, name


# --- The running count at shared events (issue #433) ---


def test_the_running_count_moves_up_where_the_first_finished_ahead_and_down_where_the_second():
    # Worked by hand, oldest first: Ann ahead (up), Bob ahead (down), level (flat),
    # Bob with no finish (flat), Ann ahead (up), then Bob ahead twice (down, down).
    places = [(1, 2), (3, 2), (2, 2), (1, None), (1, 5), (4, 1), (6, 2)]

    count = _running_count(_shared_events(_met(*places)))

    assert count == [1, 0, 0, 0, 1, 0, -1]
    # It ends at the middle box's two counts less each other: 2 ahead, 3 behind.
    assert _middle(_h2h(*places)[0])["ends"] == ("2", "3")


def _count_card(*places, pilots=_PAIR) -> str:
    """The running count card of Ann's head-to-head with Bob over ``places``."""
    return _running_count_card(_shared_events(_met(*places)), (pilots[0][1], pilots[1][1]))


def _scale(card: str) -> list[str]:
    return re.findall(r"<i class='count-[a-z]+'>(.*?)</i>", card)


def test_the_running_count_card_is_titled_named_in_its_corners_and_says_where_it_ends():
    from graph7ph import palette

    card = _count_card((2, 1), (3, 1), (1, 2), (4, 1), (1, 2))

    assert "<div class='t-result-title'>Running count at shared events</div>" in card
    assert "href='#faq-head-to-head'>How this is measured</a>" in card
    assert "<div class='fin-ytitle'>Events ahead</div>" in card
    assert "<div class='fin-xtitle'>Shared events, oldest to newest</div>" in card
    # The first pilot at the top right, the second at the bottom, each by their hue.
    first, second = re.findall(r"<div class='count-who (\w+)'>(.*?)</div>", card)
    assert first[0] == "first" and _text(first[1]) == "Ann Q ahead"
    assert f"background:{palette.CATEGORICAL[0]}" in first[1]
    assert second[0] == "second" and _text(second[1]) == "Bob R ahead"
    assert f"background:{palette.CATEGORICAL[1]}" in second[1]
    # The plot is an image whose label says where the count ends: -1, -2, -1, -2, -1.
    plot = _attributes(re.search(r"<svg[^>]*>", card)[0])
    assert plot["role"] == "img"
    assert plot["aria-label"] == "Running count over 5 shared events: Bob R 1 ahead"
    assert "Ann Q 1 ahead" in _count_card((1, 2), (1, 2), (2, 1))
    assert "3 shared events: level" in _count_card((1, 2), (2, 1), (3, 3))
    # No sentence explains the card: its head is its title and the link alone.
    assert "t-caption" not in card and "class='caption'" not in card


@pytest.mark.parametrize("places, scale", [
    # Furthest from level is 2, below it: +2 at either end.
    ([(2, 1), (3, 1), (1, 2), (4, 1), (1, 2)], ["+2", "Level", "+2"]),
    # Furthest is 3, above it.
    ([(1, 2), (1, 2), (1, 2), (2, 1)], ["+3", "Level", "+3"]),
    # Never off level: the scale is 1 either way.
    ([(1, 1), (None, 2), (3, 3)], ["+1", "Level", "+1"]),
])
def test_the_running_counts_scale_reaches_as_far_as_the_count_either_way(places, scale):
    assert _scale(_count_card(*places)) == scale


@pytest.mark.parametrize("pilots, records", [
    ("under three", _met((1, 2), (2, 1))),
    ("never met", (_season((1, 9)), [_deck(event="Elsewhere")])),
])
def test_a_pair_under_three_shared_events_or_who_never_met_has_no_running_count(
        pilots, records):
    assert _running_count_card(_shared_events(records), ("Ann Q", "Bob R")) == ""


def test_the_running_counts_year_marks_are_the_finishes_charts_for_the_same_pair():
    # Twelve events a month apart from November 2024: 2024 has two (under a tenth of
    # twelve is under 1.2, so two are named), 2025 ten.
    def record(side: int) -> list[PilotDeck]:
        return [_deck(event=f"E{i}", deck_id=f"{side}{i}", placement=1 + (i + side) % 3,
                      field_size=9, date=datetime(2024, 11, 1) + timedelta(days=31 * i))
                for i in range(12)][::-1]
    records = (record(0), record(1))
    _, finishes = _head_to_head(_PAIR, records, (_leaderboard_box(None, 169, (0, 0)),) * 2)
    count = _running_count_card(_shared_events(records), ("Ann Q", "Bob R"))

    def marks(markup: str) -> list[str]:
        return re.findall(r"<span class='fin-(?:rule|tick|year)'[^>]*>[^<]*</span>", markup)

    assert marks(count) == marks(finishes)
    assert [_text(m) for m in marks(count) if "fin-year" in m] == ["2024", "2025"]
    assert "style='--n:12'" in count


def test_every_class_the_running_count_emits_is_one_the_stylesheet_draws():
    from graph7ph import theme

    css = theme.build_css()
    markup = _count_card((1, 2), (2, 1), (1, None), (3, 2))
    classes = {name for group in re.findall(r"class='([^']+)'", markup)
               for name in group.split()}
    assert {"count-chart", "count-plot", "count-who", "count-line"} <= classes
    for name in classes:
        assert f".{name}" in css, name


@pytest.fixture(scope="module")
def live_demo(live_graph):
    """The app built over the real record (it skips with :func:`live_graph`)."""
    from graph7ph.db import artifact_path

    return build_app(artifact_path())


def _shared_on_record(conn) -> dict[tuple[str, str], list[bool]]:
    """Each pair of pilots who entered one event together, by key in order, and for
    each such event whether both have a finish there. Off the graph's raw rows."""
    from collections import defaultdict
    from itertools import combinations

    entered: dict[str, dict[str, bool]] = defaultdict(dict)
    for pilot, event, place in rows(conn.execute(
        "MATCH (p:Pilot)<-[:PILOTED_BY]-(d:Deck)-[:PLAYED_AT]->(e:Event) "
        "RETURN p.pilot, e.event, d.placement")):
        entered[event][pilot] = place is not None
    pairs: dict = defaultdict(list)
    for at in entered.values():
        for a, b in combinations(sorted(at), 2):
            pairs[a, b].append(at[a] and at[b])
    return pairs


def test_each_pilots_box_in_a_head_to_head_is_the_box_of_their_own_page(live_graph, live_demo):
    # Issue #422: the leaderboard box of a pilot's page (#412), in every state that
    # box has. A ranked pilot against one who is not, who share three events or more.
    standing = {cell.pilot for cell in player_leaderboard(live_graph).cells}
    pair = min((a, b) for (a, b), met in _shared_on_record(live_graph).items()
               if len(met) >= 3 and (a in standing) != (b in standing))

    _, _, head, *_ = _drawn(live_demo, "draw_head_to_head_view", *pair)
    shown = {}
    for pilot in pair:
        own, *_ = _drawn(live_demo, "draw_pilots", "pilot_overview", pilot)
        shown[pilot] = re.search(
            r"<div class='tile-label'>Player leaderboard</div>(.*?)</div>"
            r"(?=<div class='tile'>|</div>$)", own)[1]
    assert "ranked players" in "".join(shown.values())
    assert "Not ranked yet" in "".join(shown.values())
    first, *_, second = re.split(r"(?=<div class='tile lead'>)", head)[1:]
    for box, pilot in ((first, pair[0]), (second, pair[1])):
        assert f"<div class='tile-label'>Player leaderboard</div>{shown[pilot]}</div>" in box


def test_a_pair_who_share_an_event_see_it_even_where_a_finish_is_missing(live_graph, live_demo):
    # On main 43 pairs who share one event read "have never met", and 8 who share
    # two read "share only 1 event": the timeline counted only meetings it could
    # compare. Each shared event is now stated, a finish or not.
    shared = _shared_on_record(live_graph)
    misread = sorted(pair for pair, met in shared.items() if len(met) <= 2 and not all(met))
    assert len(misread) > 40
    for pair in misread[:12] + misread[-12:]:
        _, _, head, card, _, count = _drawn(live_demo, "draw_head_to_head_view", *pair)
        assert count == "", pair
        said = _text(card)
        assert "never met" not in said and "share only" not in said, pair
        assert said.startswith("Finishes at shared events How this is measured "
                               f"{len(shared[pair])} shared event"), (pair, said)
        assert head.count("<div class='tile lead'>") == 2, pair


def test_a_pair_with_three_shared_events_or_more_is_drawn_with_its_running_count(
        live_graph, live_demo):
    # Issue #433: from three shared events the view's third card is the running
    # count, ending where the middle box's two counts less each other put it.
    shared = _shared_on_record(live_graph)
    draw = next(dep.fn for dep in live_demo.fns.values()
                if getattr(dep.fn, "__name__", "") == "draw_head_to_head_view")
    for pair in sorted(pair for pair, met in shared.items() if len(met) >= 3)[:20]:
        *_, head, _, counted, count = draw(*pair)
        assert counted["visible"], pair
        said = _attributes(re.search(r"<svg[^>]*>", count["value"])[0])["aria-label"]
        ahead, behind = (int(end.replace(",", "")) for end in _middle(head["value"])["ends"])
        assert said.startswith(f"Running count over {len(shared[pair])} shared events: "), pair
        assert said.endswith("level" if ahead == behind else f" {abs(ahead - behind)} ahead"), (
            pair, said)


def _every_pilot(conn):
    return [key for (key,) in rows(conn.execute("MATCH (p:Pilot) RETURN p.pilot"))]


def _decks_on_record(conn) -> dict[str, dict[str, tuple]]:
    """Per pilot, each deck's event, place and field. Off the graph's raw rows, not
    the record query the card is built from."""
    found: dict = {}
    for pilot, deck, event, place, field in rows(conn.execute(
        """MATCH (p:Pilot)<-[:PILOTED_BY]-(d:Deck)-[:PLAYED_AT]->(e:Event)
           RETURN p.pilot, d.deckId, e.event, d.placement, e.fieldSize"""
    )):
        found.setdefault(pilot, {})[deck] = (event, place, field)
    return found


def _assert_the_card_states_the_record(conn, pilot: str, on_record: dict) -> None:
    """One pilot's Finishes card against their decks on the graph: every deck once,
    under its own event, with the place and the field the graph holds."""
    card = _finishes_card(pilot_record(conn, pilot))
    facts = _event_facts(card)

    assert sorted(f["deck"] for f in facts) == sorted(on_record), pilot
    for said in facts:
        event, place, field = on_record[said["deck"]]
        assert said["name"] == event, (pilot, said)
        finish = dict(said["rows"])["Finish"].replace(numfmt.IMPUTED_MARK, "")
        assert finish == ("No finish on record" if place is None
                          else f"{place:,} / {field:,}"), (pilot, said)
    # A chart from three events up, a dot for each deck, and a deck with no finish
    # drawn on the row for those and at no height.
    dots = _dots(card)
    if len(on_record) < 3:
        assert not dots and sum(f["shown"] for f in facts) == len(facts), pilot
        return
    assert sorted(dot["deck"] for dot in dots) == sorted(on_record), pilot
    assert sum(f["shown"] for f in facts) == 1, pilot
    for dot in dots:
        unplaced = on_record[dot["deck"]][1] is None
        assert ("unplaced" in dot["classes"]) == unplaced == ("--score" not in dot), (
            pilot, dot)


def test_a_pilots_finishes_card_states_the_record(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)
    on_record = _decks_on_record(conn)
    for pilot in _every_pilot(conn):
        _assert_the_card_states_the_record(conn, pilot, on_record.get(pilot, {}))


def test_every_pilots_finishes_card_states_the_real_record(live_graph):
    # Every pilot on the record, not a sample: the claim is about the page, and any
    # pilot's page can be opened. Both forms of the card are well represented: most
    # pilots have one or two events, and several hundred have a chart.
    pilots = _every_pilot(live_graph)
    assert len(pilots) > 1000
    on_record = _decks_on_record(live_graph)
    sizes = [len(on_record.get(pilot, {})) for pilot in pilots]
    assert sum(size >= 3 for size in sizes) > 300 and sum(size < 3 for size in sizes) > 300
    for pilot in pilots:
        # The card counts a deck as an event, which holds while nobody has entered
        # one event twice.
        entered = [event for event, _, _ in on_record.get(pilot, {}).values()]
        assert len(set(entered)) == len(entered), pilot
        _assert_the_card_states_the_record(live_graph, pilot, on_record.get(pilot, {}))


def test_a_cards_tiles_are_its_decks_and_its_archetypes(tmp_path, snapshot_dir, built_graph):
    # The fixture's Daze: in both Grixis decks and not the Storm one, so 2 of the 3
    # decks of 2025, the record's only year. Two tiles since #447: the adoption in
    # the latest year and its change went, as Adoption over time prints every year.
    conn = built_graph(tmp_path, snapshot_dir)

    # The record's archetypes are Grixis and Storm, each the primary tag of a deck.
    assert archetypes_on_record(conn) == 2

    tiles = _card_tiles(card_usage_subgraph(conn, "daze"), archetypes_on_record(conn),
                        card_classes(conn, "daze"))

    assert _facts(tiles) == [
        ("Decks", "2 (67%)", "of 3 on record"),
        ("Archetypes running it", "1 (50%)", "of 2 on record, in 1 broad class"),
    ]


def _adoption(*year_count_total) -> Series:
    return Series(cells=[AdoptionCell(year, count, count / total, total)
                         for year, count, total in year_count_total])


# --- A card's Usage card (issue #432) ---


def _usage_graph(decks: int, classes: dict[str, tuple[int, int]],
                 archetypes: list[tuple[str, str, int, int]], on_record: int = 10_000,
                 ) -> Subgraph:
    """A usage query's result written by hand: the card in ``decks`` decks of
    ``on_record``, each broad class with the decks of it running the card and the
    decks it has, and each archetype as its name, the class it is drawn under, the
    decks of it running the card and the decks it has."""
    nodes = [Node("card:x", "X", "Card", decks=decks, total_decks=on_record)]
    edges = []
    for name, (run, total) in classes.items():
        nodes.append(Node(f"macro:{name}", name, "Macro"))
        edges.append(Edge("card:x", f"macro:{name}", "", decks=run, total_decks=total))
    for name, klass, run, total in archetypes:
        tag = name.lower().replace(" ", "-")
        nodes.append(Node(f"arch:{tag}", name, "Archetype"))
        edges.append(Edge(f"macro:{klass}", f"arch:{tag}", "", decks=run, total_decks=total))
    return Subgraph(nodes=nodes, edges=edges)


def _usage_card_of(usage: Subgraph, pages: Pages = Pages()) -> str:
    """The Usage card of a graph written by hand, with the decks running the card
    counted by class as the graph's own classes state them. The record's own count
    is another query's (``card_classes``), which a test of the box hands over."""
    card = usage.nodes[0]
    return _usage_card(usage, {names: edge.decks for edge in usage.edges
                               if edge.source == card.id
                               for names in [edge.target.partition(":")[2]]}, pages)


def _usage_table(card: str) -> dict:
    """A Usage card's table: its headings, the one a row is sorted by, and each row
    as a reader is shown its cells, as what each cell sorts by, and as the line
    under its name on a phone."""
    head, body = card.split("<tbody>")
    body = body.split("</tbody>")[0]
    rows = [re.findall(r"<td([^>]*)>(.*?)</td>", row)
            for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body)]
    return {
        "headings": [_said(heading) for heading in re.findall(r"<th[^>]*>(.*?)</th>", head)],
        "sorted": [(_said(said), _attributes(opening)["aria-sort"]) for opening, said
                   in re.findall(r"<th([^>]*)>(.*?)</th>", head) if "aria-sort" in opening],
        "rows": [[_said(re.sub(r"<span class='sub(?:-example)?'>.*?</span>", "", cell))
                  for _, cell in row] for row in rows],
        "keys": [[_attributes(opening)["data-v"] for opening, _ in row] for row in rows],
        "under": [re.search(r"<span class='sub'>(.*?)</span>", row[0][1])[1] for row in rows],
    }


def test_a_usage_row_links_the_best_recent_deck_of_it_running_the_card():
    # #430: the last column, "Deck example", links the best recent deck of the
    # archetype that runs the card (the caller hands the card's picks, under the
    # board picked), reading its event's month and year. It sorts by that date,
    # newest first on the first click, a row with no deck last. Where the table has
    # no room for the column (ruled 2026-12-15) it goes and the link is a line under
    # the name, naming itself there: both are drawn, and the stylesheet shows one.
    usage = _usage_graph(
        30, {"tempo": (30, 500)},
        [("Grixis", "tempo", 12, 120), ("Delver", "tempo", 9, 20), ("Zoo", "tempo", 5, 50)])
    picks = {"grixis": DeckExample("g-deck", datetime(2026, 11, 20, 8, 0)),
             "zoo": DeckExample("z-deck", datetime(2025, 2, 1))}
    card = _usage_card(usage, {"tempo": 30}, Pages(), picks)

    table = _usage_table(card)
    assert table["headings"][-1] == "Deck example"
    assert [row[-1] for row in table["rows"]] == ["Nov 2026 \u2197", "", "Feb 2025 \u2197"]
    # Once under the name and once in the column, only one of the two shown.
    assert re.findall(r"href='(https://moxfield[^']*)'", card) == [
        "https://moxfield.com/decks/g-deck"] * 2 + ["https://moxfield.com/decks/z-deck"] * 2
    # Keyed by the event's date, and a row with none by nothing, which the page's
    # sort reads as 0 (`theme.STANDINGS_JS`): last when the newest come first.
    newest, none, oldest = (row[-1] for row in table["keys"])
    assert float(newest) > float(oldest) > 0 and none == ""
    (heading,) = [opening for opening, said in re.findall(
        r"<th([^>]*)>(.*?)</th>", card) if _said(said) == "Deck example"]
    assert _attributes(heading)["data-sort"] == "num"
    assert _attributes(heading)["data-first"] == "high"
    assert "example" in _attributes(heading)["class"]
    assert [re.findall(r"<span class='sub-example'>(.*?)</span>", row)
            for row in re.findall(r"<tr[^>]*>(.*?)</tr>", card.split("<tbody>")[1])] == [
        ["<a href='https://moxfield.com/decks/g-deck' target='_blank' rel='noopener'>"
         "Deck example, Nov 2026 \u2197</a>"],
        [],
        ["<a href='https://moxfield.com/decks/z-deck' target='_blank' rel='noopener'>"
         "Deck example, Feb 2025 \u2197</a>"],
    ]


def test_a_usage_row_is_an_archetype_its_broad_class_and_one_number_a_column():
    # Worked by hand. X is in 40 decks: 31 tempo and 9 control.
    #   Grixis       12 of its 120 decks   10%      tempo
    #   Delver <UR>   9 of its 20          45%      tempo
    #   Blue Moon     9 of its 90          10%      control
    #   Aggro Loam    5 of its 50          10%      tempo
    #   Zoo           5 of its 50          10%      tempo
    # The most decks running it first. Delver and Blue Moon are level at 9, so the
    # larger share leads, and Aggro Loam and Zoo are level on both, so the name does.
    usage = _usage_graph(
        40, {"tempo": (31, 500), "control": (9, 300)},
        [("Zoo", "tempo", 5, 50), ("Blue Moon", "control", 9, 90),
         ("Grixis", "tempo", 12, 120), ("Aggro Loam", "tempo", 5, 50),
         ("Delver <UR>", "tempo", 9, 20)])

    table = _usage_table(_usage_card_of(usage))

    # No deck example is handed over, so that column is empty (#430).
    assert table["headings"] == ["Archetype", "Broad class", "Running it", "Decks", "Share",
                                 "Deck example"]
    assert table["rows"] == [
        ["Grixis", "Tempo", "12", "120", "10%", ""],
        ["Delver <UR>", "Tempo", "9", "20", "45%", ""],
        ["Blue Moon", "Control", "9", "90", "10%", ""],
        ["Aggro Loam", "Tempo", "5", "50", "10%", ""],
        ["Zoo", "Tempo", "5", "50", "10%", ""],
    ]
    # On a phone the class's column goes, and the class is the line under the name.
    assert table["under"] == ["Tempo", "Tempo", "Control", "Tempo", "Tempo"]
    # The heading the table opens sorted by says so, and which way.
    assert table["sorted"] == [("Running it", "descending")]


def test_a_usage_cell_says_what_a_heading_sorts_it_by_and_the_share_is_unrounded():
    # A heading sorts in the page, by what each cell states. 169 of 1,000 is 16.9%
    # and 43 of 250 is 17.2%: both are written 17%, and Small sorts over Big on
    # Share all the same. A name sorts whatever its capitals.
    usage = _usage_graph(
        212, {"tempo": (212, 1250)},
        [("Big", "tempo", 169, 1000), ("small", "tempo", 43, 250)])

    card = _usage_card_of(usage)
    table = _usage_table(card)

    assert [row[4] for row in table["rows"]] == ["17%", "17%"]
    assert table["keys"] == [["big", "tempo", "169", "1000", "0.169", ""],
                             ["small", "tempo", "43", "250", "0.172", ""]]
    # A row says its place as the table opens, which rows level on a column keep.
    assert re.findall(r"<tr data-at='(\d+)'>", card) == ["0", "1"]
    # A number sorts from the largest on a first press, and a name from A.
    assert [(_attributes(opening)["data-sort"], _attributes(opening)["data-first"])
            for opening in re.findall(r"<th( [^>]*)>", card)] == [
        ("text", "low"), ("text", "low"), ("num", "high"), ("num", "high"), ("num", "high"),
        ("num", "high")]


def _usage_listed(usage: Subgraph) -> list[str]:
    """The archetypes a Usage card's table lists, in the order it opens in."""
    return [row[0] for row in _usage_table(_usage_card_of(usage))["rows"]]


def test_an_archetype_with_five_decks_running_the_card_is_listed_and_one_with_four_is_not():
    # Issue #432, the first of the three clauses, each row worked by hand. X is in
    # 100 decks, so a tenth of them is 10 and no row here reaches it.
    #   Staple        86 of 200   43%   listed on every clause
    #   Five           5 of 100    5%   listed: 5 decks, and under a quarter
    #   Four           4 of 100    4%   not listed: under all three
    usage = _usage_graph(
        100, {"control": (86, 300), "tempo": (14, 400)},
        [("Four", "tempo", 4, 100), ("Five", "tempo", 5, 100),
         ("Staple", "control", 86, 200), ("Rest", "tempo", 5, 20)])

    assert _usage_listed(usage) == ["Staple", "Rest", "Five"]


def test_an_archetype_with_a_quarter_of_its_decks_running_the_card_is_listed():
    # The second clause. X is in 100 decks again, so a tenth is 10.
    #   Staple        91 of 200         listed on every clause
    #   Quarter        1 of 4    25%    listed: a quarter exactly, on 1 deck
    #   Short          4 of 17   23.5%  not listed: the nearest under a quarter that
    #                                   4 decks can be, and under the other two
    #   Fifth          4 of 20   20%    not listed
    usage = _usage_graph(
        100, {"control": (91, 300), "tempo": (9, 400)},
        [("Short", "tempo", 4, 17), ("Quarter", "tempo", 1, 4),
         ("Staple", "control", 91, 200), ("Fifth", "tempo", 4, 20)])

    assert _usage_listed(usage) == ["Staple", "Quarter"]


def test_an_archetype_holding_a_tenth_of_the_cards_decks_is_listed():
    # The third clause, which is what lists a card in few decks at all. Hold is
    # 4 of its 100 decks, 4%: under 5 decks and under a quarter.
    #   X in 40 decks: Hold's 4 are a tenth of them exactly, so it is listed.
    #   X in 41 decks: a tenth is 4.1, and it is not.
    # Three is 3 of its 100 and is listed in neither.
    at_a_tenth = _usage_graph(
        40, {"control": (33, 300), "tempo": (7, 400)},
        [("Hold", "tempo", 4, 100), ("Three", "tempo", 3, 100),
         ("Staple", "control", 33, 200)])
    under_it = _usage_graph(
        41, {"control": (34, 300), "tempo": (7, 400)},
        [("Hold", "tempo", 4, 100), ("Three", "tempo", 3, 100),
         ("Staple", "control", 34, 200)])

    assert _usage_listed(at_a_tenth) == ["Staple", "Hold"]
    assert _usage_listed(under_it) == ["Staple"]


def test_the_archetypes_tile_counts_every_archetype_and_the_table_lists_some():
    # The owner's ruling on #401: an archetype left out of the table is still one
    # of the archetypes running the card. Four run X here and the table lists two.
    usage = _usage_graph(
        100, {"control": (91, 300), "tempo": (9, 400)},
        [("Short", "tempo", 4, 17), ("Quarter", "tempo", 1, 4),
         ("Staple", "control", 91, 200), ("Fifth", "tempo", 4, 20)])

    tile = _card_tiles(usage, 40, {"control": 91, "tempo": 9})[1]

    assert (tile.label, tile.value) == ("Archetypes running it", "4 (10%)")
    assert len(_usage_listed(usage)) == 2


# The four steps of violet a card's broad classes take, the class holding most of
# its decks the fullest, and the grey every class past the fourth shares.
_FOUR_VIOLETS = [f"var(--card-class-{n})" for n in range(1, 5)]


def test_the_archetypes_tile_counts_the_broad_classes_the_box_draws():
    # The tile said "in 1 broad class" over a box of two bars: it counted the classes
    # an archetype is drawn under, and the box counts each deck under its own. On
    # the 2026-12 record the two differed for 1,394 of 5,610 cards. One archetype
    # here, drawn under tempo, with 6 of its 8 decks running the card tempo and 2
    # control: the tile counts the two classes the box draws.
    usage = _usage_graph(8, {"tempo": (8, 50)}, [("Delver", "tempo", 8, 20)])
    classes = {"tempo": 6, "control": 2}

    tile = _card_tiles(usage, 40, classes)[1]

    assert (tile.value, tile.note) == ("1 (3%)", "of 40 on record, in 2 broad classes")
    assert [name for name, *_ in _class_box(_usage_card(usage, classes))["bars"]] == [
        "Tempo", "Control"]


def test_the_box_cuts_the_decks_running_the_card_by_broad_class_as_bars_and_a_pie():
    # Worked by hand: X is in 100 decks, 50 of them control, 20 tempo, 12 midrange
    # and 6 each of aggro, combo and ramp. One figure throughout: a bar is its
    # class's count and its share of the 100, and so is its slice, in its colour.
    # The four classes holding most take the four violets, the name deciding
    # between the three at 6, and the other two are grey: two bars, and one slice
    # of their 12 decks.
    #
    # A deck is counted under its own class, so the counts are not the graph's:
    # Staple is drawn under control with 62 decks running X, 12 of which are
    # midrange decks, and no archetype is drawn under midrange or ramp at all.
    usage = _usage_graph(
        100,
        {"combo": (6, 400), "tempo": (20, 500), "aggro": (6, 300), "control": (50, 1000)},
        [("Staple", "control", 62, 200), ("Delver", "tempo", 20, 100),
         ("Zoo", "aggro", 6, 100), ("Storm", "combo", 12, 100)])
    classes = {"ramp": 6, "combo": 6, "tempo": 20, "aggro": 6, "control": 50, "midrange": 12}

    card = _usage_card(usage, classes)
    box = _class_box(card)

    assert box["eyebrow"] == "By broad class"
    assert box["said"] == "[50 of 100] decks running it are control."
    assert box["bars"] == [
        ("Control", _FOUR_VIOLETS[0], 0.5, "50 (50%)"),
        ("Tempo", _FOUR_VIOLETS[1], 0.2, "20 (20%)"),
        ("Midrange", _FOUR_VIOLETS[2], 0.12, "12 (12%)"),
        ("Aggro", _FOUR_VIOLETS[3], 0.06, "6 (6%)"),
        ("Combo", _GREY, 0.06, "6 (6%)"), ("Ramp", _GREY, 0.06, "6 (6%)")]
    assert [(fill, said) for _, fill, said in box["slices"]] == [
        (_FOUR_VIOLETS[0], ("50 of 100 decks running it", "Control")),
        (_FOUR_VIOLETS[1], ("20 of 100 decks running it", "Tempo")),
        (_FOUR_VIOLETS[2], ("12 of 100 decks running it", "Midrange")),
        (_FOUR_VIOLETS[3], ("6 of 100 decks running it", "Aggro")),
        (_GREY, ("12 of 100 decks running it", "2 others"))]
    # A bar's row says what it prints, the figure first (#448).
    assert box["tips"] == [(beside, name) for name, _, _, beside in box["bars"]]
    assert sorted(box["names"]) == ["2 others", "Aggro", "Control", "Midrange", "Tempo"]
    # Half the decks: the first slice runs from twelve o'clock to six.
    assert box["slices"][0][0] == "M0 0 L0.0000 -1.0000 A1 1 0 0 1 0.0000 1.0000 Z"
    assert "aria-label='Decks running it, by broad class'" in card
    assert "events" not in card.lower()
    # The table's class is still the one the archetype is drawn under.
    # Last, the deck example (#430), empty: none is handed over here.
    assert _usage_table(card)["rows"][0] == ["Staple", "Control", "62", "200", "31%", ""]


def test_a_card_in_four_broad_classes_has_no_grey_slice_and_one_in_a_single_class_no_pie():
    # Four classes: a violet each, and nothing left over to share a grey slice.
    four = _class_box(_usage_card_of(_usage_graph(
        10, {"tempo": (4, 50), "combo": (3, 50), "aggro": (2, 50), "ramp": (1, 50)},
        [("Delver", "tempo", 4, 10), ("Storm", "combo", 3, 10), ("Zoo", "aggro", 2, 10),
         ("Tron", "ramp", 1, 10)])))
    assert [fill for _, fill, _ in four["slices"]] == _FOUR_VIOLETS
    assert [fill for _, fill, _, _ in four["bars"]] == _FOUR_VIOLETS
    assert sorted(four["names"]) == ["Aggro", "Combo", "Ramp", "Tempo"]

    # One class would be a disc: the sentence and the bar, and no pie.
    card = _usage_card_of(_usage_graph(
        7, {"tempo": (7, 50)}, [("Delver", "tempo", 4, 10), ("Grixis", "tempo", 3, 10)]))
    one = _class_box(card)
    assert (one["said"], one["bars"]) == (
        "[7 of 7] decks running it are tempo.", [("Tempo", _FOUR_VIOLETS[0], 1.0, "7 (100%)")])
    assert "spec-pie" not in card and not one["slices"]


def test_a_usage_card_is_its_title_the_way_to_how_it_is_measured_and_no_caption():
    # Issue #432: nothing on the card explains the table, the bars or the pie. The
    # one sentence on it is the box's own figure, and the FAQ holds the rest.
    card = _usage_card_of(_usage_graph(
        7, {"tempo": (7, 50)}, [("Delver", "tempo", 4, 10), ("Grixis", "tempo", 3, 10)]))

    head, rest = card.split("<div class='spec-split'>")
    assert head == ("<div class='usage'><div class='titled'><div class='t-result-title'>"
                    "Usage</div><a class='measured' href='#faq-usage'>How this is measured"
                    "</a></div>")
    assert re.findall(r"<div class='caption'>(.*?)</div>", rest) == [
        "<span class='figure'>7 of 7</span> decks running it are tempo."]


def test_an_archetype_in_the_usage_table_is_the_way_to_its_page_where_it_has_one():
    usage = _usage_graph(
        7, {"tempo": (7, 50)}, [("Delver", "tempo", 4, 10), ("Soul Sisters", "tempo", 3, 10)])

    card = _usage_card_of(usage, Pages(archetypes={"delver": "Delver"}))

    assert _opened(card) == [("archetype", "delver", "Delver")]
    # An archetype with no page is in the muted ink, as everywhere else.
    assert "<span class='no-page'>Soul Sisters</span>" in card


def test_a_card_no_archetype_runs_has_its_title_and_one_line():
    # A card under a board no deck runs it on: the usage query hands back the card
    # alone. The card keeps its title and says so, with no table and no box.
    card = _usage_card(Subgraph(
        nodes=[Node("card:x", "X (0% of meta)", "Card", decks=0, total_decks=1000)],
        edges=[]), {})

    assert "<div class='t-result-title'>Usage</div>" in card
    assert _said(card.split("</a></div>")[1]) == "No archetype runs it under these filters."
    assert "<table" not in card and "spec-classes" not in card


def test_the_usage_table_lists_by_the_counts_under_the_board_picked(tmp_path, built_graph):
    # The board control scopes the counts the three clauses read. A record written
    # by hand: 60 Azorius decks all run X in the main, and of the 40 Rakdos decks 2
    # run it in the main and 3 others in the side.
    #   Either board: X is in 65 decks. Rakdos 5 of 40, listed on its 5 decks.
    #   Main: X is in 62. Rakdos 2 of 40 is 5%, and a tenth of 62 is 6.2: not listed.
    #   Side: X is in 3, all Rakdos, so its 3 of 40 are every deck running it: listed.
    from test_query import _write_snapshot

    boards = [{"m": ["x"]}] * 2 + [{"s": ["x"]}] * 3 + [{}] * 35
    decks = [
        {"id": f"a{i}", "tag": "azorius", "norm": 0.0, "macro": "control",
         "pilot": f"pa{i}", "m": ["x", f"pad-a{i}"]} for i in range(60)
    ] + [
        {"id": f"r{i}", "tag": "rakdos", "norm": 0.0, "macro": "aggro", "pilot": f"pr{i}",
         "m": [*board.get("m", []), f"pad-r{i}"], "s": board.get("s", [])}
        for i, board in enumerate(boards)
    ]
    _write_snapshot(tmp_path, decks, ["x", *(f"pad-a{i}" for i in range(60)),
                                      *(f"pad-r{i}" for i in range(40))])
    conn = built_graph(tmp_path, tmp_path)

    def card(board):
        return _usage_card(card_usage_subgraph(conn, "x", board),
                           card_classes(conn, "x", board))

    def listed(board):
        return [row[0] for row in _usage_table(card(board))["rows"]]

    assert listed(None) == ["Azorius", "Rakdos"]
    assert listed("Main") == ["Azorius"]
    assert listed("Side") == ["Rakdos"]
    # On the main board the tile still counts both archetypes.
    main = card_usage_subgraph(conn, "x", "Main")
    assert _card_tiles(main, 2, card_classes(conn, "x", "Main"))[1].value == "2 (100%)"
    assert _usage_table(card("Main"))["rows"] == [
        ["Azorius", "Control", "60", "60", "100%", ""]]
    # The box is scoped with the table: the 62 decks running it in the main, and
    # in the side the 3 Rakdos decks alone.
    assert _class_box(card("Main"))["bars"] == [
        ("Control", _FOUR_VIOLETS[0], 0.9677, "60 (97%)"),
        ("Aggro", _FOUR_VIOLETS[1], 0.0323, "2 (3%)")]
    assert _class_box(card("Side"))["said"] == "[3 of 3] decks running it are aggro."


def _cooccurrence(*partners: tuple[str, int, int], decks: int, others: int,
                  cards: tuple[str, ...] = ("kaldra",)) -> Cooccurrence:
    """A co-occurrence written by hand: ``(card, decks with, decks without)`` in the
    order the query lists them, over ``decks`` with the subject and ``others``
    without."""
    return Cooccurrence(cards, decks, others, tuple(
        Partner(name.casefold(), name, "Creatures", with_it, decks, without, others)
        for name, with_it, without in partners))


def _played_table(card: str) -> dict:
    """A Played with card's table as :func:`_usage_table` reads one, and each
    heading's short form, the one a phone shows."""
    table = _usage_table(card.replace("<td class='bar wide-only' ",
                                      "<td class='bar wide-only' data-v='' "))
    head = card.split("<tbody>")[0]
    table["short"] = [_said(re.sub(r"<span class='long'>.*?</span>", "", heading))
                      for heading in re.findall(r"<th[^>]*>(.*?)</th>", head)]
    table["headings"] = [_said(re.sub(r"<span class='short'>.*?</span>", "", heading))
                         for heading in re.findall(r"<th[^>]*>(.*?)</th>", head)]
    return table


def test_a_played_with_row_is_a_card_and_one_number_a_column():
    # Worked by hand. Kaldra Compleat is in 33 decks and 6,772 are without it.
    #   Stoneforge Mystic  31 of 33 (94%)    329 of 6,772 (4.86%, written 5%)   +89%
    #   Batterskull        20 of 33 (61%)    500 of 6,772 (7.38%, written 7%)   +54%
    card = _played_with_card(
        _cooccurrence(("Stoneforge Mystic", 31, 329), ("Batterskull", 20, 500),
                      decks=33, others=6772),
        ["Kaldra Compleat"], Pages(cards={"stoneforge mystic": "Stoneforge Mystic"}))
    table = _played_table(card)

    assert table["headings"] == [
        "Card", "Decks with it", "Share", "Decks without it", "Share", "Difference",
        "0% 50% 100%"]
    assert table["rows"] == [
        ["Stoneforge Mystic", "31", "94%", "329", "5%", "+89%", ""],
        ["Batterskull", "20", "61%", "500", "7%", "+54%", ""]]
    # It opens by the difference, and says so.
    assert table["sorted"] == [("Difference", "descending")]
    # The sentence under the title reads the first row out, its first share lit.
    assert _said(card).startswith(
        "Played with How this is measured Stoneforge Mystic is in 94% of the 33 decks "
        "with Kaldra Compleat, and in 5% of the 6,772 decks without it.")
    assert "<span class='figure'>94%</span>" in card
    assert "<a class='measured' href='#faq-cooccurrence'>" in card
    # A card's name opens its page where it has one.
    assert "data-opens='card' data-key='stoneforge mystic'>Stoneforge Mystic</a>" in card
    # On a phone the two counts and the bars go, the shares are named for their side,
    # and the count is a line under the card's name.
    assert table["short"][2] == "With it" and table["short"][4] == "Without it"
    assert table["under"] == ["31 / 33 decks", "20 / 33 decks"]
    assert re.findall(r"<t[hd] class='([^']*)'", card.split("<tbody>")[0]) == [
        "num wide-only", "num", "num wide-only", "num", "num", "bar wide-only"]


def test_a_played_with_cell_sorts_by_its_share_unrounded_and_the_difference_as_written():
    # 329 of 6,772 is 4.858%; 31 of 33 is 93.94%. The difference sorts as written.
    card = _played_with_card(
        _cooccurrence(("Stoneforge Mystic", 31, 329), decks=33, others=6772),
        ["Kaldra Compleat"])

    assert _played_table(card)["keys"] == [[
        "stoneforge mystic", "31", repr(31 / 33), "329", repr(329 / 6772), "89", ""]]
    # Each count heading wears the colour of its bar: blue with it, the mute without.
    (bars,) = re.findall(r"<span class='both-bars' data-tip-at>(.*?)</span>", card)
    assert [_stated(bar) for bar in re.findall(r"<i [^>]*>", bars)] == [
        {"--w": f"{31 / 33:.4f}"}, {"--w": f"{329 / 6772:.4f}"}]
    assert re.findall(r"<span class='swatch (with|without)'></span>", card) == [
        "with", "without"]
    # The two bars say both shares and their decks in one box (#448), no title.
    assert _tips(card) == [("94% with it · 5% without",
                            "31 / 33 decks with it\n329 / 6,772 decks without")]
    assert " title=" not in card.split("<tbody>")[1]


def test_a_pairs_played_with_card_names_its_sides_for_the_pair():
    # Snapcaster Mage and Lightning Bolt are in 336 decks together; 6,469 are not.
    # Steam Vents: 296 of 336 (88%), 1,041 of 6,469 (16.09%, written 16%), +72%.
    card = _played_with_card(
        _cooccurrence(("Steam Vents", 296, 1041), decks=336, others=6469,
                      cards=("snapcaster mage", "lightning bolt")),
        ["Snapcaster Mage", "Lightning Bolt"])
    table = _played_table(card)

    assert table["headings"][:6] == [
        "Card", "Decks with the pair", "Share", "Decks without the pair", "Share",
        "Difference"]
    assert table["short"][2] == "With the pair" and table["short"][4] == "Without the pair"
    assert table["rows"] == [["Steam Vents", "296", "88%", "1,041", "16%", "+72%", ""]]
    assert ("Steam Vents is in 88% of the 336 decks with Snapcaster Mage and Lightning "
            "Bolt, and in 16% of the 6,469 decks without the pair.") in _said(card)


def test_two_cards_sharing_no_deck_have_the_title_and_one_line():
    card = _played_with_card(
        _cooccurrence(decks=0, others=6805, cards=("a", "b")), ["A", "B"])

    assert "<table" not in card
    assert _said(card) == "Played with How this is measured No deck runs both."
    # A card no deck runs has the same, said of the one card.
    assert _said(_played_with_card(_cooccurrence(decks=0, others=6805), ["A"])).endswith(
        "No deck runs it.")


def _real_cards(conn) -> list[str]:
    """A spread of the real record's cards: the thirty in the most decks, then every
    fortieth of the rest that any deck runs."""
    by_decks = sorted(card_deck_counts(conn).items(), key=lambda kv: (-kv[1], kv[0]))
    run = [canon for canon, decks in by_decks if decks]
    return run[:30] + run[30::40]


def test_a_cards_tiles_lists_and_pictures_agree_on_the_real_record(live_graph):
    # The card page's figures against readings they are not built from: the Decks
    # tile (the usage query's card node) against the adoption chart's own counts,
    # the archetype tile, every row of the Usage table and every bar of its box
    # against the graph's raw rows, and the played-with list's denominator against
    # the Decks tile. Under each board filter, since a filter scopes every one of
    # them.
    conn = live_graph
    totals = dict(rows(conn.execute(
        "MATCH (a:Archetype)<-[:HAS_ARCHETYPE {isPrimary: true}]-(d:Deck) "
        "RETURN a.tag, count(DISTINCT d)")))
    # The whole each count is a share of: every deck, and every archetype that is the
    # primary tag of one (the archetype nodes include a few that never are).
    deck_total = next(rows(conn.execute("MATCH (d:Deck) RETURN count(d)")))[0]
    assert archetypes_on_record(conn) == len(totals)
    cards = _real_cards(conn)
    assert len(cards) > 100

    for canon in cards:
        for board in (None, "Main", "Side"):
            usage = card_usage_subgraph(conn, canon, board)
            adoption = card_adoption_over_time(conn, canon, board)
            classes = card_classes(conn, canon, board)
            decks, archetypes = _card_tiles(usage, len(totals), classes)
            where = (canon, board)

            counted = sum(cell.count for cell in adoption.cells)
            assert decks.value == f"{counted:,} ({numfmt.share(counted / deck_total)})", where

            running = list(rows(conn.execute(
                "MATCH (a:Archetype)<-[:HAS_ARCHETYPE {isPrimary: true}]-(d:Deck)"
                "-[c:CONTAINS]->(:Card {canon: $canon}) "
                + ("WHERE c.board = $board " if board else "")
                + "RETURN a.tag, a.name, count(DISTINCT d)",
                {"canon": canon, "board": board} if board else {"canon": canon},
            )))
            assert archetypes.value == (
                f"{len(running):,} ({numfmt.share(len(running) / len(totals))})"), where

            # The Usage card (#432), off a row per deck running the card: its broad
            # class, and the archetype it is first tagged with where it has one.
            scope = ("WHERE c.board = $board " if board else "")
            asked = {"canon": canon, "board": board} if board else {"canon": canon}
            klass = dict(rows(conn.execute(
                "MATCH (m:`Macro`)<-[:HAS_MACRO]-(d:Deck)-[c:CONTAINS]->(:Card {canon: $canon}) "
                + scope + "RETURN DISTINCT d.deckId, m.name", asked)))
            tagged = list(rows(conn.execute(
                "MATCH (a:Archetype)<-[:HAS_ARCHETYPE {isPrimary: true}]-(d:Deck)"
                "-[c:CONTAINS]->(:Card {canon: $canon}) "
                + scope + "RETURN DISTINCT d.deckId, a.tag", asked)))
            # Every deck running it has a class, so the box is the Decks tile cut up.
            assert len(klass) == counted, where
            card = _usage_card(usage, classes)
            if not counted:
                assert "<table" not in card and "No archetype runs it" in card, where
                continue
            by_class = Counter(klass.values())
            # The tile counts the classes the box draws a bar for.
            assert archetypes.note == (
                f"of {len(totals):,} on record, in {len(by_class)} broad "
                + ("class" if len(by_class) == 1 else "classes")), where
            assert [(name, beside) for name, _, _, beside in _class_box(card)["bars"]] == [
                (name.capitalize(), f"{n:,} ({numfmt.share(n / counted)})")
                for name, n in sorted(by_class.items(), key=lambda kv: (-kv[1], kv[0]))
            ], where
            # A row is an archetype under the class most of its decks running the
            # card are in, and it is listed on any of the three clauses.
            names = {tag: name for tag, name, _ in running}
            placed: dict[str, Counter] = {}
            for deck, tag in tagged:
                placed.setdefault(tag, Counter())[klass[deck]] += 1
            expected = []
            for tag, n in ((tag, sum(classes.values())) for tag, classes in placed.items()):
                if n >= 5 or n / totals[tag] >= 0.25 or n / counted >= 0.1:
                    under = min(placed[tag].items(), key=lambda kv: (-kv[1], kv[0]))[0]
                    expected.append((names[tag], under.capitalize(), n, totals[tag]))
            expected.sort(key=lambda row: (-row[2], -row[2] / row[3], row[0]))
            # Last, the deck example (#430), empty: none is handed over here.
            assert _usage_table(card)["rows"] == [
                [name, under, f"{n:,}", f"{total:,}", numfmt.share(n / total), ""]
                for name, under, n, total in expected], where

        # One card's view has no board: its decks are every deck running it, the
        # Decks tile's count, and the rest are every other deck on record.
        played = run_query(conn, CardCooccurrence(canon, top_n=5))
        either = _card_tiles(card_usage_subgraph(conn, canon), len(totals),
                             card_classes(conn, canon))[0]
        assert f"{played.decks_with:,}" == either.value.split(" (")[0], canon
        assert played.decks_with + played.decks_without == deck_total, canon


# --- The Specialisation card (issue #419) ---


def _classed(record: list[PilotDeck], *classes: str) -> dict[str, str]:
    """Each deck's broad class, by deck id, as the card is handed them: the classes
    given in the record's order, the last one for every deck after it."""
    classes = classes or ("combo",)
    return {deck.deck_id: classes[min(at, len(classes) - 1)]
            for at, deck in enumerate(record)}


def _spec_head(record: list[PilotDeck], *classes: str) -> list[str]:
    """What a Specialisation card says under its title: its answer, with the figure
    it lights in brackets, then how wide the record is."""
    card = _specialisation_card(record, _classed(record, *classes))
    head = card.split("<div class='spec-split'>")[0]
    lit = re.sub(r"<span class='figure'>(.*?)</span>", r"[\1]", head)
    return [_said(line) for line in re.findall(
        r"<div class='(?:caption|spec-breadth)'>(.*?)</div>", lit)]


def test_the_specialisation_card_opens_on_the_answer_for_each_kind_of_record():
    # The four sentences of issue #419, each on a record written by hand, with the
    # one figure the sentence lights.
    one = _played(("E0", 1, "Grixis"), ("E1", 9, "Grixis"), ("E2", 4, "Grixis"))
    assert _spec_head(one) == ["All [3 events] on Grixis.", "1 archetype in 1 broad class."]

    # Storm at three of five events: half or more.
    half = _played(("E0", 1, "Storm"), ("E1", 9, "Storm"), ("E2", 4, "Storm"),
                   ("E3", 4, "Grixis"), ("E4", 4, "Lands"))
    assert _spec_head(half, "combo", "combo", "combo", "tempo") == [
        "[3 of 5] events on Storm.", "3 archetypes in 2 broad classes."]

    # Tron at three of seven: it leads, with less than half.
    leads = half + _played(("E5", 4, "Grixis"), ("E6", 2, "Zoo"))
    leads = [d if d.archetype != "Storm" else _deck(
        **{**d.__dict__, "archetype": "Tron"}) for d in leads]
    assert _spec_head(leads)[0] == "Most played: Tron, at [3 of 7] events."

    # Storm and Grixis level at three of seven.
    level = half + _played(("E5", 4, "Grixis"), ("E6", 2, "Grixis"))
    assert _spec_head(level)[0] == "No archetype at more than [3 of 7] events."


def test_a_pilot_with_no_archetype_at_three_events_gets_no_specialisation_card():
    # The floor the Finishes chart has (issue #419): some archetype at three events
    # or more. Counted in events, so three Storm decks over two events are short of
    # it, and so are two Storm events beside a deck with no archetype.
    def card(record):
        return _specialisation_card(record, _classed(record))

    assert card(_played(("E0", 1, "Storm"), ("E1", 2, "Storm"), ("E2", 3, "Grixis"),
                        ("E3", 4, "Grixis"))) == ""
    assert card(_played(("E0", 1, "Storm"), ("E1", 2, "Storm"), ("E1", 3, "Storm"))) == ""
    assert card(_played(("E0", 1, "Storm"), ("E1", 2, "Storm"), ("E2", 3, None))) == ""
    assert card([]) == ""
    assert "Specialisation" in card(
        _played(("E0", 1, "Storm"), ("E1", 2, "Storm"), ("E2", 3, "Storm")))


def _spec_rows(card: str) -> list[dict]:
    """Each row of a Specialisation card's table, in the order written: what links
    it to the strip, whether it is set smaller, its swatch's colour, and its cells
    as a reader is shown them."""
    body = card.split("<tbody>")[1].split("</tbody>")[0]
    return [
        {"spec": _attributes(opening)["data-spec"], "thin": "thin" in opening,
         "swatch": re.search(r"class='key-dot' style='background:([^']*)'", cells)[1],
         "cells": [_said(cell) for cell in re.findall(r"<td[^>]*>(.*?)</td>", cells)]}
        for opening, cells in re.findall(r"(<tr[^>]*>)(.*?)</tr>", body)
    ]


def test_each_row_of_the_table_counts_events_their_share_top_8s_and_wins():
    # Worked by hand, on a record the build never writes: seven decks at six events.
    #   E0  Storm 1st            E1  Storm 8th          E2  Storm 9th
    #   E3  two Storm decks, 12th and 1st: one event, a top 8 and a win
    #   E4  Grixis, no finish    E5  a deck with no archetype, 2nd
    # Storm is at four of the six events (67%), with three top 8s and two wins.
    # Grixis is at one (17%). The deck with no archetype is one of the six events
    # and has no row.
    record = _played(
        ("E0", 1, "Storm"), ("E1", 8, "Storm"), ("E2", 9, "Storm"), ("E3", 12, "Storm"),
        ("E3", 1, "Storm"), ("E4", None, "Grixis"), ("E5", 2, None))

    card = _specialisation_card(record, _classed(record))

    assert re.findall(r"<th(?: [^>]*)?>(.*?)</th>", card) == [
        "Archetype", "Events", "Share", "Top 8s", "Wins"]
    rows = _spec_rows(card)
    assert [row["cells"] for row in rows] == [
        ["Storm", "4", "67%", "3", "2"], ["Grixis", "1", "17%", "0", "0"]]
    # A row under three events is set smaller.
    assert [row["thin"] for row in rows] == [False, True]
    # The same whichever of E3's two decks is read first.
    turned = record[:3] + [record[4], record[3]] + record[5:]
    assert _spec_rows(_specialisation_card(turned, _classed(turned))) == rows
    assert _spec_head(record)[0] == "[4 of 6] events on Storm."
    # A whole percent, a half going up: one event of eight is 12.5%.
    eight = _played(*((f"E{i}", 20, "Storm") for i in range(7)), ("E7", 20, "Zoo"))
    assert [row["cells"][2] for row in _spec_rows(
        _specialisation_card(eight, _classed(eight)))] == ["88%", "13%"]


def test_an_archetype_in_the_table_is_the_way_to_its_page_where_it_has_one():
    record = _played(("E0", 1, "Storm"), ("E1", 2, "Storm"), ("E2", 3, "Storm"),
                     ("E3", 4, "Soul Sisters"))
    pages = Pages(archetypes={"storm": "Storm"})

    card = _specialisation_card(record, _classed(record), pages)

    assert _opened(card) == [("archetype", "storm", "Storm")]
    assert "<span class='no-page'>Soul Sisters</span>" in card


def _spec_strip(card: str) -> list[dict]:
    """Each segment of a Specialisation card's strip, in the order drawn: what links
    it to the rows, its name, and what its style states (its events as its width,
    its fill and the ink of its name)."""
    return [
        {"spec": _attributes(opening)["data-spec"], "name": html.unescape(name),
         **_stated(opening)}
        for opening, name in re.findall(
            r"(<span class='spec-seg'[^>]*>)<b></b><span>(.*?)</span></span>", card)
    ]


# Seven archetypes over 3 + 2 + 2 + 1 + 1 + 1 + 1 events, oldest first.
_SEVEN_ARCHETYPES = ["Storm", "Grixis", "Lands", "Storm", "Grixis", "Lands", "Storm",
                     "Oracle", "Jund", "Zoo", "Walks"]


def _playing(names: list[str]) -> list[PilotDeck]:
    """A record of one deck an event on each of ``names``, handed over newest first."""
    return [
        _deck(event=f"E{i}", deck_id=f"d{i}", archetype=name,
              date=datetime(2024, 1, 1) + timedelta(weeks=i))
        for i, name in enumerate(names)
    ][::-1]


def test_the_strip_is_the_record_cut_by_archetype_in_the_finishes_charts_own_hues():
    from graph7ph import palette, theme

    # The five most played take the chart's five hues in the chart's order, names
    # deciding between archetypes level on events, and the other two share one grey
    # segment as wide as their two events.
    record = _playing(_SEVEN_ARCHETYPES)
    hue = dict(zip(["Storm", "Grixis", "Lands", "Jund", "Oracle"], palette.CATEGORICAL))
    neutral = "var(--text-mute)"

    card = _specialisation_card(record, _classed(record))

    strip = _spec_strip(card)
    assert [(seg["spec"], seg["name"], seg["--w"], seg["--c"]) for seg in strip] == [
        ("0", "Storm", "3", hue["Storm"]), ("1", "Grixis", "2", hue["Grixis"]),
        ("2", "Lands", "2", hue["Lands"]), ("3", "Jund", "1", hue["Jund"]),
        ("4", "Oracle", "1", hue["Oracle"]), ("tail", "2 others", "2", neutral)]
    # A row is in its segment's place and colour, and a row past the fifth is grey.
    rows = _spec_rows(card)
    assert [(row["spec"], row["cells"][0], row["swatch"]) for row in rows] == [
        ("0", "Storm", hue["Storm"]), ("1", "Grixis", hue["Grixis"]),
        ("2", "Lands", hue["Lands"]), ("3", "Jund", hue["Jund"]),
        ("4", "Oracle", hue["Oracle"]), ("5", "Walks", neutral), ("6", "Zoo", neutral)]
    # One archetype past the fifth is "1 other".
    six = _playing(_SEVEN_ARCHETYPES[:-1])
    assert _spec_strip(_specialisation_card(six, _classed(six)))[-1]["name"] == "1 other"
    # A pilot with one archetype has no strip: it would be one block.
    one = _playing(["Storm"] * 4)
    assert "spec-strip" not in _specialisation_card(one, _classed(one))


def test_where_the_specialisation_card_is_on_the_page_the_finishes_chart_answers_it():
    from graph7ph import theme

    # A dot is the colour of its archetype's segment and says which row it answers
    # to. The chart's key names the five hues and the rest, and counts nothing,
    # since the table under it counts. The chip for the major events keeps its count.
    record = _playing(_SEVEN_ARCHETYPES)
    card = _specialisation_card(record, _classed(record))
    chart = _finishes_card(record, majors=frozenset({"E0", "E4"}))

    colour = {row["cells"][0]: row["swatch"] for row in _spec_rows(card)}
    spec = {row["cells"][0]: row["spec"] for row in _spec_rows(card)}
    marked = [(tag["data-arch"], _stated(raw)["--c"])
              for raw in re.findall(r"<button[^>]*class='fin-dot[^>]*>", chart)
              for tag in [_attributes(raw)]]
    assert marked == [(spec[name], colour[name]) for name in _SEVEN_ARCHETYPES]
    key = re.findall(
        r"<span class='key-chip'><span class='key-dot' style='background:([^']*)'></span>"
        r"(.*?)</span>", chart)
    assert key == [(colour[name], name) for name in ["Storm", "Grixis", "Lands", "Jund",
                                                     "Oracle"]] + [
        ("var(--text-mute)", "2 other archetypes")]
    assert re.findall(r"<span class='key-dot major'></span>(.*?)</span>", chart) == [
        "Major event (2)"]
    # A deck with no archetype answers to no row.
    with_none = _playing(["Storm", "Storm", "Storm", None])
    assert [_attributes(raw).get("data-arch") for raw in re.findall(
        r"<button[^>]*class='fin-dot[^>]*>", _finishes_card(with_none))] == [
        "0", "0", "0", None]
    # Where the card is not on the page the chart is as it was: no dot marked.
    without = _finishes_card(_playing(["Storm", "Grixis", "Storm", "Grixis"]))
    assert "data-arch" not in without and "Grixis (2)" in without


def _class_box(card: str) -> dict:
    """The broad classes of a Specialisation card: the box's sentence with its lit
    figure in brackets, each bar (the class, its fill, the share it is as long as,
    and what is written beside it), and each slice and name of the pie."""
    box = card.split("<aside class='spec-classes'>")[1].split("</aside>")[0]
    lit = re.sub(r"<span class='figure'>(.*?)</span>", r"[\1]", box)
    return {
        "eyebrow": re.search(r"<div class='panel-eyebrow'>(.*?)</div>", box)[1],
        "said": _said(re.search(r"<div class='caption'>(.*?)</div>", lit)[1]),
        "bars": [(name, fill, float(share), _said(beside)) for name, share, fill, beside
                 in re.findall(
                     r"<span>([^<]*)</span><span class='spec-bar' data-tip-at><i style="
                     r"'--w:([\d.]+);--c:([^']*)'></i></span><span>(.*?)</span></span>", box)],
        # What a bar's row says in the box, and what a slice does (#448).
        "tips": _tips(box.split("<svg")[0]),
        "slices": [(d, fill, (html.unescape(strong), html.unescape(more)))
                   for d, fill, strong, more in re.findall(
                       r"<path d='([^']*)' fill='([^']*)' data-tip='([^']*)' "
                       r"data-tip-more='([^']*)'></path>", box)],
        "names": re.findall(r"<text[^>]*>(.*?)</text>", box),
    }


# The three steps of violet the broad classes take, the largest class the fullest
# (the #395 pick), and the grey every class past the third shares.
_VIOLETS = [f"var(--class-{n})" for n in range(1, 4)]
_GREY = "var(--text-mute)"


def test_the_broad_classes_have_a_box_with_a_bar_for_each_and_a_pie_of_the_largest():
    # Worked by hand: ten events, five in combo decks, two tempo, and one each of
    # aggro, control and ramp. Every class has a bar with its count and its share.
    # The three largest (names deciding between the level ones) take the three
    # violets on their bars and their slices, and the other two are grey: two bars,
    # and one slice called "2 others".
    record = _playing(["Storm"] * 10)
    classes = _classed(record[::-1], *["combo"] * 5, "tempo", "tempo", "ramp", "control",
                       "aggro")

    box = _class_box(_specialisation_card(record, classes))

    assert box["eyebrow"] == "By broad class"
    assert box["said"] == "[5 of 10] events in combo decks."
    assert box["bars"] == [
        ("combo", _VIOLETS[0], 0.5, "5 (50%)"), ("tempo", _VIOLETS[1], 0.2, "2 (20%)"),
        ("aggro", _VIOLETS[2], 0.1, "1 (10%)"), ("control", _GREY, 0.1, "1 (10%)"),
        ("ramp", _GREY, 0.1, "1 (10%)")]
    assert [(fill, said) for _, fill, said in box["slices"]] == [
        (_VIOLETS[0], ("5 of 10 events", "combo")), (_VIOLETS[1], ("2 of 10 events", "tempo")),
        (_VIOLETS[2], ("1 of 10 events", "aggro")), (_GREY, ("2 of 10 events", "2 others"))]
    assert sorted(box["names"]) == ["2 others", "aggro", "combo", "tempo"]
    # The largest slice starts at twelve o'clock and, at half the events, ends at six.
    assert box["slices"][0][0] == "M0 0 L0.0000 -1.0000 A1 1 0 0 1 0.0000 1.0000 Z"
    # The next starts where it ended, and the last ends back at twelve.
    assert box["slices"][1][0].startswith("M0 0 L0.0000 1.0000 A1 1 0 0 1 ")
    assert box["slices"][-1][0].endswith(" 0.0000 -1.0000 Z")


def test_a_slice_over_half_the_pie_is_drawn_the_long_way_round():
    # 97 events in one class and one in each of three: the large slice's arc takes
    # the long way, and a pie of four classes has no grey slice to share.
    record = _playing(["Storm"] * 100)
    classes = _classed(record, "tempo", "ramp", "aggro", "combo")

    box = _class_box(_specialisation_card(record, classes))

    assert box["said"] == "[97 of 100] events in combo decks."
    assert box["slices"][0][0].startswith("M0 0 L0.0000 -1.0000 A1 1 0 1 1 ")
    assert [fill for _, fill, _ in box["slices"]] == _VIOLETS + [_GREY]
    assert sorted(box["names"]) == ["1 other", "aggro", "combo", "ramp"]


def test_one_broad_class_has_its_bar_and_no_pie_and_a_class_is_the_decks_own():
    # One class would be a disc: the sentence and the bar, and no pie.
    record = _playing(["Storm"] * 4)
    card = _specialisation_card(record, _classed(record))
    box = _class_box(card)
    assert (box["said"], box["bars"]) == (
        "[4 of 4] events in combo decks.", [("combo", _VIOLETS[0], 1.0, "4 (100%)")])
    assert "spec-pie" not in card and not box["slices"]

    # The class is the deck's: Storm entered as combo three times and as tempo once
    # is one archetype in two classes, each counted by its own decks. Two classes
    # are two slices and no grey one.
    split = _class_box(_specialisation_card(record, _classed(record, "tempo", "combo")))
    assert split["bars"] == [("combo", _VIOLETS[0], 0.75, "3 (75%)"),
                             ("tempo", _VIOLETS[1], 0.25, "1 (25%)")]
    assert [fill for _, fill, _ in split["slices"]] == _VIOLETS[:2]
    assert _spec_head(record, "tempo", "combo")[1] == "1 archetype in 2 broad classes."


def test_every_class_the_specialisation_card_emits_is_one_the_stylesheet_draws():
    from graph7ph import theme

    # A record with every part: a strip with a grey segment, a row set smaller, a
    # name with no page, four classes and so a pie with a grey slice. And the
    # chart over it, whose dots the card dims.
    record = _playing(_SEVEN_ARCHETYPES)
    markup = _specialisation_card(
        record, _classed(record, "tempo", "ramp", "aggro", "combo"),
        Pages(archetypes={"storm": "Storm"}))
    css = theme.build_css()

    # The card's own words for the level over an archetype: never "Macro".
    assert "By broad class" in _said(markup) and "broad classes." in _said(markup)
    assert "macro" not in markup.lower()
    classes = {name for group in re.findall(r"class='([^']+)'", markup)
               for name in group.split()}
    assert {"specialisation", "spec-breadth", "spec-split", "spec-strip", "spec-seg",
            "spec-table", "spec-name", "thin", "no-page", "spec-classes", "spec-bars",
            "spec-bar", "spec-pie"} <= classes
    for name in classes:
        assert f".{name}" in css, name
    # What the card's script sets: a lit row or segment, the rest of the strip, and
    # a dot of another archetype.
    for state in (".spec-seg.off", ".spec-table tr.on", ".fin-dot.dim"):
        assert state in css, state
    script = theme.specialisation_js(5)
    assert all(f"'{state}'" in script for state in ("on", "off", "dim"))


def test_every_specialisation_card_states_the_real_record(live_graph):
    # Every pilot on the record: who gets the card, and for each who does, every
    # row and every class against a reading of its own off the graph's raw rows,
    # never off the record query. Then the three sums issue #419 asks for: the Top
    # 8s column is the head's "Top 8s" box, the Wins column the times "1st" in
    # "Best finish", and the Events column the pilot's events less those whose deck
    # has no archetype.
    from collections import Counter, defaultdict
    from decimal import ROUND_HALF_UP, Decimal

    conn = live_graph
    raw: dict[str, list[tuple]] = defaultdict(list)
    for pilot, event, place, archetype, klass in rows(conn.execute(
        """MATCH (p:Pilot)<-[:PILOTED_BY]-(d:Deck)-[:PLAYED_AT]->(e:Event)
           OPTIONAL MATCH (d)-[:HAS_ARCHETYPE {isPrimary: true}]->(a:Archetype)
           OPTIONAL MATCH (d)-[:HAS_MACRO]->(m:`Macro`)
           RETURN p.pilot, e.event, d.placement, a.name, m.name"""
    )):
        raw[pilot].append((event, place, archetype, klass))
    ((on_record,),) = rows(conn.execute("MATCH (e:Event) RETURN count(e)"))

    def percent(part: int, whole: int) -> str:
        return f"{(Decimal(100 * part) / whole).quantize(Decimal(1), ROUND_HALF_UP)}%"

    seen = Counter()
    for pilot in _every_pilot(conn):
        decks = raw[pilot]
        record = pilot_record(conn, pilot)
        card = _specialisation_card(record, pilot_classes(conn, pilot))
        events = {event for event, *_ in decks}
        with_it: dict[str, set] = defaultdict(set)
        for event, _, archetype, _ in decks:
            if archetype:
                with_it[archetype].add(event)
        if max(map(len, with_it.values()), default=0) < 3:
            assert card == "", pilot
            continue
        seen["carded"] += 1
        n = len(events)
        expected = sorted(
            ([name, f"{len(at):,}", percent(len(at), n),
              f"{len({e for e, place, a, _ in decks if a == name and place and place <= 8}):,}",
              f"{len({e for e, place, a, _ in decks if a == name and place == 1}):,}"]
             for name, at in with_it.items()),
            key=lambda row: (-int(row[1]), row[0]))
        stated = _spec_rows(card)
        assert [row["cells"] for row in stated] == expected, pilot

        played, top8s, best = _pilot_tiles(record, on_record)
        column = lambda at: sum(int(row["cells"][at]) for row in stated)  # noqa: E731
        unnamed = {event for event, _, archetype, _ in decks if not archetype}
        seen["with a deck of no archetype"] += bool(unnamed)
        assert column(1) == n - len(unnamed), pilot
        assert f"{column(3):,}" == top8s.value.split(" (")[0], pilot
        won = best.value.rstrip(numfmt.IMPUTED_MARK) == "1st"
        times = 1 if best.note == "once" else int(best.note.split()[0])
        assert column(4) == (times if won else 0), pilot
        seen["with a win"] += won

        # Every class with its count and share, adding up to the pilot's events.
        in_class = Counter(klass for _, _, _, klass in decks)
        box = _class_box(card)
        assert sorted((name, said) for name, _, _, said in box["bars"]) == sorted(
            (name, f"{count:,} ({percent(count, n)})") for name, count in in_class.items()), pilot
        assert sum(in_class.values()) == n, pilot
        assert bool(box["slices"]) == (len(in_class) > 1) and len(box["slices"]) <= 4, pilot
        seen["one class"] += len(in_class) == 1
        seen["a grey slice"] += len(in_class) > 3
        strip = _spec_strip(card)
        assert bool(strip) == (len(with_it) > 1) and len(strip) <= 6, pilot
        seen["a grey segment"] += len(with_it) > 5

    # Each case is well represented, or the claims above graded nothing.
    assert seen["carded"] > 300 and seen["with a win"] > 50
    assert seen["one class"] > 20 and seen["a grey slice"] > 50
    assert seen["a grey segment"] > 50 and seen["with a deck of no archetype"] >= 1


# --- An archetype's page (issue #332) ---


def _shares(*rows: tuple[str, int, int, int]) -> Series:
    """A meta-share matrix from ``(tag, year, decks, decks that year)`` rows."""
    return Series(cells=[
        SeriesCell(tag=tag, archetype=tag.title(), year=year, n=n, share=n / total,
                   year_total=total)
        for tag, year, n, total in rows
    ])


def _landscape(year: int, total: int, *rows: tuple) -> Series:
    """One year's landscape from ``(tag, decks, mean norm, scored decks, events,
    better end, worse end)`` rows, the two ends being the mean's 90% interval."""
    return Series(cells=[
        LandscapeCell(tag=tag, archetype=tag.title(), year=year, n=n, share=n / total,
                      year_total=total, year_events=9, mean_norm=mean, scored=scored,
                      events=events, mean_low=low, mean_high=high)
        for tag, n, mean, scored, events, low, high in rows
    ])


_SHARES = (
    ("grixis", 2023, 5, 50), ("storm", 2023, 0, 50), ("lands", 2023, 0, 50),
    ("zoo", 2023, 0, 50), ("jund", 2023, 9, 50),
    ("grixis", 2024, 12, 200), ("storm", 2024, 30, 200), ("lands", 2024, 12, 200),
    ("zoo", 2024, 3, 200), ("jund", 2024, 0, 200),
)


def test_an_archetypes_tiles_are_its_latest_years_rank_finish_and_events():
    # Worked by hand. In 2024, the record's latest year, Grixis is 12 of 200 decks.
    # Its share is no tile since #445: Share over time prints every year's under its
    # quarters. Storm has more (30) and Lands as many (12), so Grixis is 2nd of the
    # four archetypes played, level with one other. Its four scored decks, at two
    # events, average 0.3 from the top: a finish of 0.70. The landscape puts that
    # mean's 90% interval at 0.2 to 0.45, which flipped is 0.55 to 0.80, and no mean
    # is stated without it (ADR 0013). Grixis was played at three of the year's nine
    # events, one more than it was placed at (a bracket that cut no Grixis deck):
    # 33.33% of the season (issue #340).
    landscape = _landscape(
        2024, 200,
        ("grixis", 12, 0.3, 4, 2, 0.2, 0.45), ("storm", 30, 0.5, 20, 6, 0.4, 0.6),
        ("lands", 12, 0.6, 9, 4, 0.5, 0.7), ("zoo", 3, None, 0, 0, None, None),
    )

    assert _facts(_archetype_tiles("grixis", _shares(*_SHARES), landscape, 3, 9)) == [
        ("Rank in 2024", "2nd", "of 4 archetypes by share, level with 1 other"),
        ("Mean finish in 2024", "0.70", "90% range 0.55 to 0.80, 1 = first"),
        ("Events played in 2024", "3 (33%)", "of 9 events"),
    ]
    # Played that year and scored nowhere: a rank and the events it was at, and no
    # finish.
    assert _facts(_archetype_tiles("zoo", _shares(*_SHARES), landscape, 1, 9)) == [
        ("Rank in 2024", "4th", "of 4 archetypes by share"),
        ("Mean finish in 2024", "n/a", "No scored deck in 2024"),
        ("Events played in 2024", "1 (11%)", "of 9 events"),
    ]


def test_an_archetype_that_sat_the_latest_year_out_says_so_in_every_tile():
    # 6 of the 137 archetypes the picker offers have no deck in the record's latest
    # year, so the landscape holds no cell for them. There is no rank or finish to
    # state.
    landscape = _landscape(2024, 200, ("grixis", 12, 0.3, 4, 2, 0.2, 0.45))
    sat_out = [
        ("Rank in 2024", "n/a", "No deck in 2024"),
        ("Mean finish in 2024", "n/a", "No scored deck in 2024"),
        ("Events played in 2024", "0 (0%)", "of 9 events"),
    ]

    assert _facts(_archetype_tiles("jund", _shares(*_SHARES), landscape, 0, 9)) == sat_out
    # A year too thin to place on a landscape at all has no finish to state either.
    assert _facts(_archetype_tiles("jund", _shares(*_SHARES), None, 0, 9)) == sat_out


def test_the_archetypes_to_try_are_the_most_played_the_picker_offers_five_at_most():
    # Issue #340. In 2024, the record's latest year, Storm has 30 decks and Grixis
    # and Lands 12 each, listed in that order as Metagame lists them (level
    # archetypes by tag). Zoo's 3 of 200 is over the 1% Metagame lists from, but
    # the picker does not offer it here, and a chip is a pick: it is no example.
    # Jund has no deck that year. Read off the shares, so a year that reorders the
    # meta reorders the chips.
    labels = {"grixis": "Grixis", "storm": "Storm", "lands": "Lands", "jund": "Jund"}

    assert _example_archetypes(_shares(*_SHARES), labels) == [
        ("Storm", "storm"), ("Grixis", "grixis"), ("Lands", "lands")]
    assert _example_archetypes(
        _shares(*_SHARES, ("jund", 2025, 40, 60), ("storm", 2025, 20, 60)),
        labels) == [("Jund", "jund"), ("Storm", "storm")]
    # Five at most, of however many are played.
    many = _shares(*[(f"deck{i}", 2024, 20 - i, 100) for i in range(8)])
    assert [tag for _, tag in _example_archetypes(
        many, {f"deck{i}": f"Deck {i}" for i in range(8)})] == [
        "deck0", "deck1", "deck2", "deck3", "deck4"]
    assert _example_archetypes(_shares(), labels) == []


def _meetings(*rows: tuple) -> Series:
    """A pair's timeline from ``(mean a, mean b)`` rows, one event each, a ``None``
    being a side the event did not score."""
    return Series(cells=[
        ArchetypeTimelinePoint(event=f"E{at}", date=datetime(2024, 1, 1 + at),
                               mean_norm_a=a, decks_a=int(a is not None),
                               mean_norm_b=b, decks_b=int(b is not None))
        for at, (a, b) in enumerate(rows)
    ])


_PAIR_LANDSCAPE = (
    ("grixis", 12, 0.3, 4, 2, 0.2, 0.45), ("storm", 30, 0.5, 20, 6, 0.4, 0.6),
    ("lands", 12, 0.6, 9, 4, 0.5, 0.7), ("zoo", 3, None, 0, 0, None, None),
)


def test_two_archetypes_tiles_keep_both_sides_of_each_figure_and_count_the_meetings():
    # Worked by hand (issue #340). In 2024, the record's latest year, Grixis's four
    # scored decks at two events average 0.3 from the top, a finish of 0.70 with a 90% interval of 0.55 to
    # 0.80; Storm's twenty at six events average 0.5, a finish of 0.50 between 0.40
    # and 0.60. Grixis was played at three events and Storm at seven. Every value
    # reads Grixis first, the order the two were given in, and says only what it is
    # (the maintainer's ruling, 2026-11-18): no deck counts, no intervals. Who
    # finished better is the running count's headline since #442, not a tile, and
    # the two shares are printed by Share over time since #445.
    landscape = _landscape(2024, 200, *_PAIR_LANDSCAPE)
    played = {"grixis": 3, "storm": 7}

    tiles = _archetype_pair_tiles([("grixis", "Grixis"), ("storm", "Storm")],
                                  _shares(*_SHARES), landscape, played)

    assert _facts(tiles) == [
        ("Mean finish in 2024", "0.70 vs 0.50", "First place = 1"),
        ("Events played in 2024", "3 vs 7", None),
    ]
    # The other way round is the same comparison read from the other side.
    swapped = _archetype_pair_tiles(
        [("storm", "Storm"), ("grixis", "Grixis")], _shares(*_SHARES), landscape, played)
    assert [tile.value for tile in swapped] == ["0.50 vs 0.70", "7 vs 3"]


def test_two_archetypes_tiles_say_what_one_side_or_the_pair_has_no_figure_for():
    # Zoo was played in 2024, at one event, and scored nowhere: it has events, and
    # no finish to set beside Grixis's. Jund sat the year out, so it has no events
    # and nothing else.
    landscape = _landscape(2024, 200, *_PAIR_LANDSCAPE)
    shares = _shares(*_SHARES)
    played = {"grixis": 3, "storm": 7, "zoo": 1}

    with_zoo = _archetype_pair_tiles([("grixis", "Grixis"), ("zoo", "Zoo")],
                                     shares, landscape, played)
    assert _facts(with_zoo) == [
        ("Mean finish in 2024", "0.70 vs n/a", "First place = 1"),
        ("Events played in 2024", "3 vs 1", None),
    ]
    neither = _archetype_pair_tiles([("zoo", "Zoo"), ("jund", "Jund")],
                                    shares, landscape, played)
    assert _facts(neither) == [
        ("Mean finish in 2024", "n/a vs n/a", "No scored deck in 2024"),
        ("Events played in 2024", "1 vs 0", None),
    ]
    # A year too thin to place on a landscape has no finish for either side.
    assert _facts(_archetype_pair_tiles(
        [("grixis", "Grixis"), ("storm", "Storm")], shares, None, played)) == [
        ("Mean finish in 2024", "n/a vs n/a", "No scored deck in 2024"),
        ("Events played in 2024", "3 vs 7", None),
    ]


# --- An archetype's share over time, a column a quarter (issue #445) ---


def _quarters(*rows: tuple[str, int, int, int, int]) -> dict[str, list[QuarterCell]]:
    """Quarters by tag from ``(tag, year, quarter, decks, decks that quarter)`` rows."""
    by_tag: dict[str, list[QuarterCell]] = {}
    for tag, year, quarter, n, total in rows:
        by_tag.setdefault(tag, []).append(QuarterCell(tag, year, quarter, n, total))
    return by_tag


def _archetype_share(sides, shares, quarters) -> str:
    """An archetype's Share over time, as its page draws it."""
    return _share_card("Share over time", _archetype_runs(sides, shares, quarters))


def _share_drawn(card: str) -> dict:
    """What a Share over time card states: its scale, its key, each year's lines,
    and each quarter slot as ``(year Qn, what is drawn, the figures over it)``, a
    slot being ``none`` (no event), or a column a side: ``zero``, ``full``,
    ``hollow`` or ``hollow cut``."""
    years = [[_text(part) for part in re.findall(
                 r"<b>(.*?)</b>|<span class='share-side'>((?:<span[^>]*>[^<]*</span>|[^<])*)"
                 r"</span>|<span class='share-of'>((?:<span[^>]*>[^<]*</span>|[^<])*)</span>",
                 name) for part in part if part]
             for name in re.findall(r"<div class='share-yname[^']*'>(.*?)</div>", card)]
    slots = []
    for at, (classes, body) in enumerate(re.findall(
            r"<div class='share-q([^']*)'[^>]*>(.*?)<span class='share-qn'>", card)):
        label = f"{years[at // 4][0].split()[0]} Q{at % 4 + 1}"
        if "none" in classes.split():
            slots.append((label, "none", _text(body)))
            continue
        drawn = []
        for col, figure in re.findall(r"<span class='share-col([^']*)'[^>]*><em>(.*?)</em>", body):
            col = col.split()
            kind = ("zero" if "zero" in col else "full" if "thin" not in classes.split()
                    else "hollow cut" if "cut" in col else "hollow")
            drawn.append((kind, figure))
        slots.append((label, *drawn))
    return {
        "scale": re.findall(r"<i class='share-tick'[^>]*>(.*?)</i>", card),
        "key": re.findall(r"<span class='share-who'>(?:<span[^>]*></span>)?([^<]*)</span>", card),
        "years": years,
        "slots": slots,
    }


# One archetype over two years, by hand. 2023 is 0 of 50 decks: 10 in Q1 and 40 in
# Q3, no event in Q2 or Q4. 2024 is 12 of 200 (6%), the record's newest year: 5 of
# 100 in Q1 (5%), 4 of 60 in Q2 (6.67%), 3 of 30 in Q3 (10%) and none of 10 in Q4.
_GRIXIS_SHARES = (("grixis", 2023, 0, 50), ("grixis", 2024, 12, 200))
_GRIXIS_QUARTERS = (
    ("grixis", 2023, 1, 0, 10), ("grixis", 2023, 3, 0, 40),
    ("grixis", 2024, 1, 5, 100), ("grixis", 2024, 2, 4, 60),
    ("grixis", 2024, 3, 3, 30), ("grixis", 2024, 4, 0, 10),
)


def test_an_archetypes_share_is_a_column_a_quarter_under_each_years_figure():
    # Issue #445. The scale is set by the quarters of 50 decks or more: the tallest
    # is 2024 Q2's 6.67%, and the smallest round share at or over it is 8%, so the
    # scale reads 8%, half of it, and 0%. 2024 Q3 is 30 decks, under 50, so it is
    # drawn hollow, and its 10% is past the top: cut, and still printed. A quarter
    # of none is a stub with no figure; a quarter with no event draws nothing and
    # says so. Under each year its share and decks from the year's figures, with
    # "so far" on the newest alone.
    drawn = _share_drawn(_archetype_share([("grixis", "Grixis")], _shares(*_GRIXIS_SHARES),
                                     _quarters(*_GRIXIS_QUARTERS)))

    assert drawn == {
        "scale": ["8%", "4%", "0%"],
        "key": ["A quarter of fewer than 50 decks"],
        "years": [["2023", "0%", "0 / 50 decks"], ["2024 so far", "6%", "12 / 200 decks"]],
        "slots": [
            ("2023 Q1", ("zero", "")), ("2023 Q2", "none", "No event"),
            ("2023 Q3", ("zero", "")), ("2023 Q4", "none", "No event"),
            ("2024 Q1", ("full", "5%")), ("2024 Q2", ("full", "7%")),
            ("2024 Q3", ("hollow cut", "10%")), ("2024 Q4", ("zero", "")),
        ],
    }


def test_a_hollow_column_is_drawn_only_for_a_thin_quarter_with_a_deck_in_it():
    # Issue #445. With 2 of 2024 Q3's 30 decks (6.67%) the hollow column fits under
    # the 8% scale and is not cut. With none, Q3 is a stub like any quarter of none:
    # no hollow column is drawn, so the key has no line for one. 2023 Q1 is as thin
    # (10 decks) and never drew one, holding no deck of the archetype.
    def slots(q3: int) -> dict:
        rows = [row if row[1:3] != (2024, 3) else ("grixis", 2024, 3, q3, 30)
                for row in _GRIXIS_QUARTERS]
        return _share_drawn(_archetype_share([("grixis", "Grixis")], _shares(*_GRIXIS_SHARES),
                                        _quarters(*rows)))

    fits, none = slots(2), slots(0)
    assert (fits["key"], fits["slots"][6]) == (
        ["A quarter of fewer than 50 decks"], ("2024 Q3", ("hollow", "7%")))
    assert (none["key"], none["slots"][6]) == ([], ("2024 Q3", ("zero", "")))
    assert fits["scale"] == none["scale"] == ["8%", "4%", "0%"]


def test_the_scale_is_set_by_the_hollow_quarters_where_no_full_one_has_a_deck():
    # Issue #445. An archetype whose every deck is in a thin quarter: 1 of 2023 Q1's
    # 7 decks is 14.29%, so its scale tops at 15% and the column fits under it.
    drawn = _share_drawn(_archetype_share(
        [("zoo", "Zoo")], _shares(("zoo", 2023, 1, 107)),
        _quarters(("zoo", 2023, 1, 1, 7), ("zoo", 2023, 3, 0, 100))))

    assert drawn["scale"] == ["15%", "7.5%", "0%"]
    assert drawn["slots"][0] == ("2023 Q1", ("hollow", "14%"))


def test_a_pair_draws_two_columns_a_quarter_in_the_running_counts_hues():
    # Issue #445. Grixis as above, and Storm, by hand: 2 of 2023 Q1's 10 decks and 8
    # of Q3's 40 (10 of 50 for the year), then 10 of 2024 Q1's 100 and 6 of Q2's 60
    # (16 of 200). Both 2023 quarters are under 50 decks, so the tallest full
    # quarter of either side is Storm's 10% in 2024 Q1 and Q2: the scale tops at
    # 10%, Grixis's hollow 10% fits, and Storm's hollow 20%s are cut. Each slot
    # holds the page's archetype first, in the palette's first hue, and the second
    # in its second: the running count's. Under each year each side's share and
    # decks, then the year's decks.
    storm = (("storm", 2023, 1, 2, 10), ("storm", 2023, 3, 8, 40),
             ("storm", 2024, 1, 10, 100), ("storm", 2024, 2, 6, 60),
             ("storm", 2024, 3, 0, 30), ("storm", 2024, 4, 0, 10))
    card = _archetype_share([("grixis", "Grixis"), ("storm", "Storm")],
                       _shares(*_GRIXIS_SHARES, ("storm", 2023, 10, 50),
                               ("storm", 2024, 16, 200)),
                       _quarters(*_GRIXIS_QUARTERS, *storm))
    drawn = _share_drawn(card)

    assert drawn["scale"] == ["10%", "5%", "0%"]
    assert drawn["key"] == ["Grixis", "Storm", "A quarter of fewer than 50 decks"]
    assert drawn["years"] == [["2023", "0% 0", "20% 10", "of 50 decks"],
                              ["2024 so far", "6% 12", "8% 16", "of 200 decks"]]
    assert drawn["slots"][:3] == [
        ("2023 Q1", ("zero", ""), ("hollow cut", "20%")), ("2023 Q2", "none", "No event"),
        ("2023 Q3", ("zero", ""), ("hollow cut", "20%"))]
    assert drawn["slots"][6] == ("2024 Q3", ("hollow", "10%"), ("zero", ""))
    hues = re.findall(r"<span class='share-col[^']*' style='[^']*--hue:(var\(--[\w-]+\))", card)
    assert hues == list(palette.CATEGORICAL[:2]) * 6
    # The key and each year's line carry the same two hues, in the same order.
    swatches = re.findall(r"class='key-dot' style='background:(var\(--[\w-]+\))'", card)
    assert swatches == list(palette.CATEGORICAL[:2]) * 3


def test_every_class_an_archetypes_share_card_emits_is_one_the_stylesheet_draws():
    # A pair with a hollow column, a cut one, a zero and a slot with no event, so
    # every part the card can draw is drawn.
    from graph7ph import theme

    css = theme.build_css()
    markup = _archetype_share(
        [("grixis", "Grixis"), ("storm", "Storm")],
        _shares(*_GRIXIS_SHARES, ("storm", 2023, 10, 50), ("storm", 2024, 16, 200)),
        _quarters(*_GRIXIS_QUARTERS, ("storm", 2023, 1, 2, 10), ("storm", 2023, 3, 8, 40),
                  ("storm", 2024, 1, 10, 100), ("storm", 2024, 2, 6, 60),
                  ("storm", 2024, 3, 0, 30), ("storm", 2024, 4, 0, 10)))
    classes = {name for group in re.findall(r"class='([^']+)'", markup)
               for name in group.split()}
    assert {"share-col", "cut", "zero", "thin", "none", "key-hollow", "paired"} <= classes
    for name in classes:
        assert f".{name}" in css, name


# --- A card's adoption over time, a column a quarter (issue #447) ---


def _card_run(name: str, years, quarters) -> _ShareRun:
    """A card's series from ``(year, decks, decks that year)`` and ``(year, quarter,
    decks, decks that quarter)`` rows."""
    return _ShareRun(name, list(years),
                     [QuarterCell(name, *row) for row in quarters])


# One card by hand, on the frame of Grixis above: 2023 is 0 of 50, 2024 is 12 of 200,
# the newest year, as 5 of 100, 4 of 60, 3 of 30 and none of 10.
_CARD_YEARS = ((2023, 0, 50), (2024, 12, 200))
_CARD_QUARTERS = ((2023, 1, 0, 10), (2023, 3, 0, 40), (2024, 1, 5, 100),
                  (2024, 2, 4, 60), (2024, 3, 3, 30), (2024, 4, 0, 10))


def _tips(card: str) -> list[tuple[str, str]]:
    """What each mark says under the pointer, in the page's order: its strong line
    and the line under it."""
    return [(html.unescape(strong), html.unescape(more)) for strong, more in re.findall(
        r"data-tip='([^']*)' data-tip-more='([^']*)'", card)]


def test_a_cards_adoption_is_the_share_chart_titled_as_adoption_and_saying_each_value():
    # Issue #447: a card's Adoption over time is #445's chart, nothing drawn
    # differently: the same scale, stubs, hollow cut column and year lines as
    # Grixis's above, under its own title and its FAQ entry. Each column says its
    # share over its decks and quarter, a stub its 0%, and a slot with no event says
    # so with its quarter. No mark carries a title, so no second box follows.
    card = _share_card("Adoption over time", [_card_run("Thoughtseize", _CARD_YEARS,
                                                        _CARD_QUARTERS)])
    drawn = _share_drawn(card)

    assert "href='#faq-adoption'>How this is measured" in card
    assert drawn == {
        "scale": ["8%", "4%", "0%"],
        "key": ["A quarter of fewer than 50 decks"],
        "years": [["2023", "0%", "0 / 50 decks"], ["2024 so far", "6%", "12 / 200 decks"]],
        "slots": [
            ("2023 Q1", ("zero", "")), ("2023 Q2", "none", "No event"),
            ("2023 Q3", ("zero", "")), ("2023 Q4", "none", "No event"),
            ("2024 Q1", ("full", "5%")), ("2024 Q2", ("full", "7%")),
            ("2024 Q3", ("hollow cut", "10%")), ("2024 Q4", ("zero", "")),
        ],
    }
    assert _tips(card) == [
        ("0%", "0 / 10 decks · 2023 Q1"), ("No event", "2023 Q2"),
        ("0%", "0 / 40 decks · 2023 Q3"), ("No event", "2023 Q4"),
        ("5%", "5 / 100 decks · 2024 Q1"), ("7%", "4 / 60 decks · 2024 Q2"),
        ("10%", "3 / 30 decks · 2024 Q3"), ("0%", "0 / 10 decks · 2024 Q4"),
    ]
    assert " title=" not in card


def test_a_pair_of_cards_draws_three_columns_a_quarter_and_no_figure_over_them():
    # Issue #447: the first card, the second, then "Together", the decks running
    # both, in the palette's first three hues, named in the key in that order. By
    # hand: Daze is 2 of 2023 Q1's 10 and 8 of Q3's 40 (10 of 50), then 10 of 2024
    # Q1's 100 and 6 of Q2's 60 (16 of 200); together they are 1 of 2024 Q1's 100
    # and 2 of Q2's 60 (3 of 200). Three columns a slot leave no room for a figure
    # over each, so none carries one, and each says its series' name before its
    # share. Under each year each series' share and decks, then the year's.
    daze = _card_run("Daze", ((2023, 10, 50), (2024, 16, 200)),
                     ((2023, 1, 2, 10), (2023, 3, 8, 40), (2024, 1, 10, 100),
                      (2024, 2, 6, 60), (2024, 3, 0, 30), (2024, 4, 0, 10)))
    together = _card_run("Together", ((2023, 0, 50), (2024, 3, 200)),
                         ((2023, 1, 0, 10), (2023, 3, 0, 40), (2024, 1, 1, 100),
                          (2024, 2, 2, 60), (2024, 3, 0, 30), (2024, 4, 0, 10)))
    card = _share_card("Adoption over time",
                       [_card_run("Bolt", _CARD_YEARS, _CARD_QUARTERS), daze, together])
    drawn = _share_drawn(card)

    assert drawn["scale"] == ["10%", "5%", "0%"]
    assert drawn["key"] == ["Bolt", "Daze", "Together", "A quarter of fewer than 50 decks"]
    assert drawn["years"] == [["2023", "0% 0", "20% 10", "0% 0", "of 50 decks"],
                              ["2024 so far", "6% 12", "8% 16", "2% 3", "of 200 decks"]]
    assert drawn["slots"][4] == ("2024 Q1", ("full", ""), ("full", ""), ("full", ""))
    assert drawn["slots"][2] == ("2023 Q3", ("zero", ""), ("hollow cut", ""), ("zero", ""))
    hues = re.findall(r"<span class='share-col[^']*' style='[^']*--hue:(var\(--[\w-]+\))", card)
    assert hues == list(palette.CATEGORICAL[:3]) * 6
    swatches = re.findall(r"class='key-dot' style='background:(var\(--[\w-]+\))'", card)
    assert swatches == list(palette.CATEGORICAL[:3]) * 3
    # Three tips a slot with an event and one a slot without: 2024 Q1 is the ninth on.
    assert _tips(card)[8:14] == [
        ("Bolt 5%", "5 / 100 decks · 2024 Q1"), ("Daze 10%", "10 / 100 decks · 2024 Q1"),
        ("Together 1%", "1 / 100 decks · 2024 Q1"), ("Bolt 7%", "4 / 60 decks · 2024 Q2"),
        ("Daze 10%", "6 / 60 decks · 2024 Q2"), ("Together 3%", "2 / 60 decks · 2024 Q2")]
    assert _tips(card)[3] == ("No event", "2023 Q2")
    assert "share-chart paired three" in card
    from graph7ph import theme

    css = theme.build_css()
    for name in {name for group in re.findall(r"class='([^']+)'", card)
                 for name in group.split()}:
        assert f".{name}" in css, name


# --- An archetype's running count (issue #442) ---


def _corners(card: str) -> list[tuple[str, str, str]]:
    """Each corner of a running count: its side, its text, and its swatch's hue."""
    return [(side, _text(body), re.search(r"background:(var\(--[\w-]+\))", body)[1])
            for side, body in re.findall(r"<div class='count-who (\w+)'>(.*?)</div>", card)]


def test_a_pairs_running_count_names_both_counts_in_its_corners():
    # Worked by hand, oldest first: Grixis better (up), Storm better (down), level
    # (flat), Grixis better twice (up, up). Grixis was ahead at 3, Storm at 1: each
    # corner names a side and its count, never the gap alone (ruled 2026-11-17).
    card = _archetype_count_card("Grixis", "Storm", _meetings(
        (0.1, 0.4), (0.5, 0.2), (0.3, 0.3), (0.2, 0.6), (0.25, 0.9)))

    assert "<div class='t-result-title'>Running count</div>" in card
    assert "href='#faq-archetype-timeline'>How this is measured</a>" in card
    # Today's headline, word for word. No range of a fair coin's under the line and
    # no key for one (the owner's ruling of 2026-12-15), and no key at all with no ▽.
    assert ("Grixis finished better at 3 of 5 shared events, a split a coin could "
            "produce. Counted over every year in the data.") in _text(card)
    assert "coin's range" not in _text(card) and "count-coin" not in card
    assert "▽" not in card and "count-key" not in card
    assert _corners(card) == [
        ("first", "Grixis ahead at 3", palette.CATEGORICAL[0]),
        ("second", "Storm ahead at 1", palette.CATEGORICAL[1]),
    ]
    assert "<div class='fin-ytitle'>Events ahead</div>" in card
    assert "<div class='fin-xtitle'>Shared events, oldest to newest</div>" in card
    plot = _attributes(re.search(r"<svg[^>]*>", card)[0])
    assert plot["aria-label"] == "Running count over 5 shared events: Grixis 2 ahead"
    # The count runs 1, 0, 0, 1, 2: the scale reaches the furthest the line goes from
    # level, 2, so the plot is 4 high, level at 2, and holds the two grounds and no
    # other shape.
    assert _scale(card) == ["+2", "Level", "+2"]
    assert plot["viewBox"] == "0 0 5 4"
    assert card.count("<polygon") == 2


def test_an_archetype_alone_counts_against_the_middle_in_the_hues_above_and_below_it():
    # Better than the middle (up), worse (down), exactly the middle (flat), better (up),
    # and an event with no scored deck, which is no step.
    card = _archetype_count_card("Grixis", None, _meetings(
        (0.2, None), (0.8, None), (0.5, None), (0.1, None), (None, None)))

    assert "Grixis beat the middle of the field at 2 of 4 events" in _text(card)
    assert _corners(card) == [
        ("first", "Above the middle at 2", palette.CATEGORICAL[2]),
        ("second", "Below the middle at 1", palette.CATEGORICAL[7]),
    ]
    assert "<div class='fin-xtitle'>Events, oldest to newest</div>" in card
    plot = _attributes(re.search(r"<svg[^>]*>", card)[0])
    assert plot["aria-label"] == "Running count over 4 events: 1 above the middle"
    # The count runs 1, 0, 0, 1, never further than 1 from level.
    assert _scale(card) == ["+1", "Level", "+1"]


def _steps(card: str) -> list[tuple[str, str, str]]:
    """Each step's lane of a running count, oldest first: its place and what it
    says under the pointer (issue #448)."""
    return [(at, html.unescape(strong), html.unescape(more)) for at, strong, more in re.findall(
        r"<span class='count-step' style='--at:(\d+)[^']*' "
        r"data-tip='([^']*)' data-tip-more='([^']*)'", card)]


def test_each_step_of_a_head_to_heads_running_count_says_its_event_who_and_the_count():
    # Issue #448, worked by hand. A week apart from 1 January 2024: Ann 1st and Bob
    # 2nd (Ann ahead, count 1), both 3rd (level, still 1), Bob with no finish (no
    # move), then Bob 1st and Ann 4th (Bob ahead, back to level).
    card = _running_count_card(_shared_events(_met((1, 2), (3, 3), (2, None), (4, 1))),
                               ("Ann Q", "Bob R"))

    assert _steps(card) == [
        ("0", "Ann Q 1 ahead", "E0 · 1 Jan 2024\nAnn Q finished ahead"),
        ("1", "Ann Q 1 ahead", "E1 · 8 Jan 2024\nLevel finish"),
        ("2", "Ann Q 1 ahead", "E2 · 15 Jan 2024\nBob R has no finish"),
        ("3", "Level", "E3 · 22 Jan 2024\nBob R finished ahead"),
    ]
    assert " title=" not in card and "<title>" not in card


def test_each_step_of_an_archetypes_running_count_says_its_event_who_and_the_count():
    # Alone: above the middle (1), below (level), at the middle (level), above (1);
    # the event with no scored deck is no step. A pair: Grixis ahead, Storm ahead,
    # level to within the level gap.
    alone = _archetype_count_card("Grixis", None, _meetings(
        (0.2, None), (0.8, None), (0.5, None), (0.1, None), (None, None)))
    pair = _archetype_count_card("Grixis", "Storm", _meetings(
        (0.1, 0.4), (0.5, 0.2), (0.3, 0.3)))

    assert _steps(alone) == [
        ("0", "1 above the middle", "E0 · 1 Jan 2024\nFinished above the middle"),
        ("1", "Level", "E1 · 2 Jan 2024\nFinished below the middle"),
        ("2", "Level", "E2 · 3 Jan 2024\nFinished at the middle"),
        ("3", "1 above the middle", "E3 · 4 Jan 2024\nFinished above the middle"),
    ]
    assert _steps(pair) == [
        ("0", "Grixis 1 ahead", "E0 · 1 Jan 2024\nGrixis finished ahead"),
        ("1", "Level", "E1 · 2 Jan 2024\nStorm finished ahead"),
        ("2", "Level", "E2 · 3 Jan 2024\nLevel finish"),
    ]


def test_a_bounded_meeting_carries_a_triangle_on_its_step_and_its_key_line_only_then():
    # ADR 0024: at the second event Grixis has no finish, bounded at 0.7, and Storm's
    # 0.3 took it. The triangle sits on that step: the middle of the second of three
    # columns, at the count after it, 0, which is level, the middle of the plot.
    bounded = Series(cells=[
        ArchetypeTimelinePoint(event="E0", date=datetime(2024, 1, 1), mean_norm_a=0.1,
                               decks_a=1, mean_norm_b=0.4, decks_b=1),
        ArchetypeTimelinePoint(event="E1", date=datetime(2024, 1, 2), mean_norm_a=None,
                               decks_a=0, mean_norm_b=0.3, decks_b=1, bound_a=0.7),
        ArchetypeTimelinePoint(event="E2", date=datetime(2024, 1, 3), mean_norm_a=0.2,
                               decks_a=1, mean_norm_b=0.6, decks_b=1),
    ])
    card = _archetype_count_card("Grixis", "Storm", bounded)

    marks = re.findall(r"<span class='count-bound' style='([^']+)'>▽</span>", card)
    assert marks == ["left:50.000%;top:50.000%"]
    assert "▽ Drawn at the best it could have been" in _text(card)
    # The headline counts it to Storm as before: Grixis 2, Storm 1.
    assert _corners(card)[1][1] == "Storm ahead at 1"

    # A bound with no scored side to stand against is no step, so no triangle and no
    # key line.
    unsettled = Series(cells=[bounded.cells[0], bounded.cells[2], ArchetypeTimelinePoint(
        event="E3", date=datetime(2024, 1, 4), mean_norm_a=None, decks_a=0,
        mean_norm_b=None, decks_b=0, bound_a=0.7, bound_b=0.7)])
    plain = _archetype_count_card("Grixis", "Storm", unsettled)
    assert "▽" not in plain and "count-bound" not in plain


@pytest.mark.parametrize("met, said", [
    (1, "Grixis and Storm were both placed at only 1 event, so there is no run to "
        "compare."),
    (0, "Grixis and Storm were never both placed at the same event, so there is no "
        "run to compare."),
])
def test_a_pair_placed_together_at_under_two_events_is_said_and_not_drawn(met, said):
    card = _archetype_count_card("Grixis", "Storm", None, met=met)

    assert "<div class='t-result-title'>Running count</div>" in card
    assert said in _text(card)
    assert "<svg" not in card and "count-chart" not in card


def test_every_class_an_archetypes_running_count_emits_is_one_the_stylesheet_draws():
    from graph7ph import theme

    css = theme.build_css()
    markup = _archetype_count_card("Grixis", "Storm", Series(cells=[
        ArchetypeTimelinePoint(event="E0", date=datetime(2024, 1, 1), mean_norm_a=None,
                               decks_a=0, mean_norm_b=0.3, decks_b=1, bound_a=0.7),
        ArchetypeTimelinePoint(event="E1", date=datetime(2024, 1, 2), mean_norm_a=0.2,
                               decks_a=1, mean_norm_b=0.6, decks_b=1),
    ]))
    classes = {name for group in re.findall(r"class='([^']+)'", markup)
               for name in group.split()}
    assert {"count-chart", "count-bound", "count-key"} <= classes
    for name in classes:
        assert f".{name}" in css, name


def test_two_archetypes_tiles_agree_with_each_ones_own(live_graph):
    # Issue #340, over the real record's ten most played archetypes, every pair of
    # them in both orders: each tile is each side's own tile's figure, the two side
    # by side. (Who finished better is the running count's since #442, and the two
    # shares are Share over time's since #445.)
    shares = meta_share_over_time(live_graph)
    landscape = archetype_landscape(live_graph, latest_deck_year(shares))
    played, year_events = archetype_events_played(live_graph, latest_deck_year(shares))
    names = {tag: name for name, tag, _ in archetypes_with_history(live_graph)}
    top = [tag for tag in most_played(shares) if tag in names][:10]
    own = {tag: _archetype_tiles(tag, shares, landscape, played.get(tag, 0), year_events)
           for tag in top}

    assert len(top) == 10
    for a in top:
        for b in top:
            if a == b:
                continue
            finish, events = _archetype_pair_tiles(
                [(a, names[a]), (b, names[b])], shares, landscape, played)
            assert finish.value == f"{own[a][1].value} vs {own[b][1].value}", (a, b)
            assert finish.note == "First place = 1", (a, b)
            assert events.value == " vs ".join(
                own[side][2].value.split()[0] for side in (a, b)), (a, b)
            assert events.note is None, (a, b)


def test_the_running_count_draws_the_issues_four_cases_on_the_real_record(live_graph):
    # Issue #442's four cases: events, up, down, level, and where the line ends,
    # counted by hand off the timeline's finishes, apart from the steps. Alone, each
    # event's mean against the middle of the field; a pair, the two finishes as
    # drawn, wherever both stand. The issue's table quotes these off the 2026-12
    # record, as its prototype measured them, and this count gives that table to
    # the figure on that record. The record in hand is counted instead, since a
    # refresh moves it.
    names = {tag: name for name, tag, _ in archetypes_with_history(live_graph)}
    for a, b in [("grixis", None), ("wheels", None), ("grixis", "walks"),
                 ("grixis", "aluren")]:
        series = archetype_timeline(live_graph, a, b)
        if b is None:
            finishes = [(c.mean_norm_a, 0.5) for c in series.cells
                        if c.mean_norm_a is not None]
        else:
            finishes = [(first, second)
                        for (first, _), (second, _) in (c.drawn() for c in series.cells)
                        if first is not None and second is not None]
        # A finish is from the top, so the lower one is the better.
        events = len(finishes)
        up = sum(first < second for first, second in finishes)
        down = sum(first > second for first, second in finishes)
        # Each case counts some event one way or the other: none would agree with
        # a card of nothing.
        assert up + down, (a, b)
        steps = _archetype_steps(series, paired=b is not None)
        moves = [step.move for step in steps]
        assert (len(moves), moves.count(1), moves.count(-1), moves.count(0),
                sum(moves)) == (events, up, down, events - up - down, up - down), (a, b)
        corners = re.findall(r"<div class='count-who \w+'>(.*?)</div>",
                             _archetype_count_card(names[a], names.get(b), series))
        assert [_text(corner).rsplit(" at ", 1)[1] for corner in corners] == [
            str(up), str(down)], (a, b)


def test_every_archetypes_tiles_agree_with_metagames_table_and_its_timeline(live_graph):
    # AC (#332, #441): each tile agrees with Metagame's table and the timeline for
    # the same archetype and year. Three readings of the record's latest year, each
    # by a query of its own, for every archetype the picker offers. The tiles state
    # the landscape's cell. The timeline is the second reading of the finish: that
    # year's points, the events counted and the mean weighted by the decks each
    # rests on. And where the table lists the archetype, the tiles are what its
    # row states: the rank, the share and its decks, the mean and both ends of its
    # range, and the row's events are the timeline's points.
    shares = meta_share_over_time(live_graph)
    year = latest_deck_year(shares)
    landscape = archetype_landscape(live_graph, year)
    cells = {cell.tag: cell for cell in landscape.cells}
    by_decks = sorted((cell.n for cell in cells.values()), reverse=True)
    offered = archetypes_with_history(live_graph)
    tabled = {
        re.search(r"data-key='(.*?)'", row["Archetype"])[1]: row
        for row in _field_rows(_field_card(
            landscape, shares, Pages(archetypes={tag: name for name, tag, _ in offered})))
        if "data-key" in row["Archetype"]}
    # The events played, read a second way (issue #340): every deck of the year
    # with its primary archetype and its event, grouped here rather than counted
    # by the query, over the year's events counted off the Event nodes.
    played, year_events = archetype_events_played(live_graph, year)
    regrouped: dict[str, set] = {}
    for tag, event in rows(live_graph.execute(
        "MATCH (d:Deck)-[r:HAS_ARCHETYPE]->(a:Archetype), "
        "(d)-[:PLAYED_AT]->(e:Event)-[:IN_YEAR]->(y:Year) "
        "WHERE r.isPrimary AND y.year = $year RETURN a.tag, e.event", {"year": year},
    )):
        regrouped.setdefault(tag, set()).add(event)
    ((held,),) = rows(live_graph.execute(
        "MATCH (e:Event)-[:IN_YEAR]->(:Year {year: $year}) RETURN count(e)", {"year": year}))
    assert year_events == held

    absent = 0
    for _, tag, _ in offered:
        rank, finish, events = _archetype_tiles(
            tag, shares, landscape, played.get(tag, 0), year_events)
        points = [point for point in archetype_timeline(live_graph, tag).cells
                  if point.date.year == year and point.mean_norm_a is not None]
        scored = sum(point.decks_a for point in points)
        at = len(regrouped.get(tag, ()))
        assert events.value == f"{at:,} ({numfmt.share(at / held)})", tag
        assert events.note == f"of {held:,} events", tag
        # Every event a finish is read from is one it was played at.
        assert len(points) <= at, tag
        if tag not in cells:
            # No deck that year, so the landscape holds no cell and the timeline no
            # point: there is nothing to agree with but the zero.
            absent += 1
            assert not points, tag
            assert [rank.value, finish.value] == ["n/a", "n/a"], tag
            continue
        cell = cells[tag]
        # Its place in the year's deck counts, most first: the first archetype on as
        # many decks takes the rank for all of them.
        assert rank.value.rstrip("stndrh") == str(by_decks.index(cell.n) + 1), tag
        assert rank.note.startswith(f"of {len(cells)} archetypes by share"), tag
        mean = sum(point.mean_norm_a * point.decks_a for point in points) / scored
        assert finish.value == f"{1 - mean:.2f}", tag
        if tag in tabled:
            row = tabled[tag]

            def said(heading: str) -> str:
                return row["text"](row[heading])

            assert rank.value.rstrip("stndrh") == said("#"), tag
            mean, between = re.findall(r"class='(?:finish[ a-z]*|sub)'>(.*?)<", row[_MEAN])
            assert finish.value == mean.lstrip("\u25b2\u25bc "), tag
            assert finish.note == f"90% range {between}, 1 = first", tag
            assert said("Events") == str(len(points)), tag

    # Every branch graded: some archetypes sat the year out, every offered archetype
    # with a deck that year was scored there, and all but a few rows of the table
    # are an archetype the picker offers. The picker offers 96 once families are
    # served and ruled (issues #381, #382): the 135 the frozen main of #380 offered,
    # less the 40 of them now filed under a family (the 41st, Ketramose, played too
    # few events to be offered), plus Ascendancy, which only its versions' decks put
    # on the record.
    assert len(offered) > 90 and absent
    assert len(tabled) > 20


# --- The pages as the app draws them: each tab's own callback, over the fixture ---


@pytest.fixture
def demo(tmp_path, snapshot_dir):
    artifact = tmp_path / "graph"
    build_graph(load_snapshot(snapshot_dir), artifact)
    return build_app(artifact)


def _drawn(demo, name: str, *picked) -> list[str]:
    """What the callback called ``name`` hands the page for ``picked``: each output's
    markup, and ``""`` for an output that is not markup (a plot, a visibility)."""
    draw = next(dep.fn for dep in demo.fns.values()
                if getattr(dep.fn, "__name__", "") == name)
    return [out.get("value") if isinstance(out.get("value"), str) else ""
            for out in draw(*picked)]


def _tile_labels(markup: str) -> list[str]:
    return [html.unescape(label)
            for label in re.findall(r"<div class='tile-label'>(.*?)</div>", markup)]


def test_a_drawn_pilot_page_is_its_head_then_its_finishes_and_no_graph(demo):
    # Issue #411: one card answers what the pilot played and how they finished, and
    # the four things that each answered a piece of it are gone. Issue #419: so is
    # the Archetype affinity graph. A pick draws the head and that card, and for
    # the fixture's pilot, with two events, nothing else: the Specialisation card
    # is for a pilot with an archetype at three.
    drawn = _drawn(demo, "draw_pilots", "pilot_overview", "Jordan C")
    head, _, finishes, _, specialisation = drawn

    # The name and the descriptor, then the leaderboard's box (issue #412). The
    # fixture holds no major event, and its pilot two events: the box alone.
    assert (head.index("page-name") < head.index("Jordan C")
            < head.index("Player, on record in 2025.") < head.index("Player leaderboard")
            < head.index("Not ranked yet") < head.index("0 of 5 major events"))
    assert _tile_labels(head) == ["Player leaderboard"]
    # The fixture's two events, so no chart: their facts, newest first.
    assert "<div class='t-result-title'>Finishes</div>" in finishes
    assert "<div class='caption'>2 events.</div>" in finishes
    assert finishes.index("CFWAT25") < finishes.index("PogNov25")
    assert "5 / 19" in finishes and "12 / 31" in finishes and "fin-dot" not in finishes
    assert specialisation == ""
    for gone in ("Neighbourhood", "Latest decks", "Performance over time", "Record",
                 "Archetype affinity", "<iframe"):
        assert not any(gone in part for part in drawn), gone


def test_a_drawn_card_page_opens_with_its_head_and_lists_its_archetypes(demo):
    outputs = _drawn(demo, "draw_cards", "card_overview", "daze", "Main", None, 15, False)
    head, usage, adoption = outputs[0], outputs[2], outputs[3]

    assert (head.index("page-name") < head.index("Daze")
            < head.index("Card, counted on the main board.") < head.index("tile-label"))
    # The board is said once, in the head: the adoption card under it has its title
    # and no caption (#425).
    assert "Adoption over time" in adoption and "caption" not in adoption
    assert _tile_labels(head) == ["Decks", "Archetypes running it"]
    # Each count against the record's whole (#340): of its two archetypes, Grixis.
    assert "of 2 on record, in 1 broad class" in head
    # Daze is in both Grixis decks, which are the fixture's whole tempo class. The
    # Usage card is a table beside a box, and no graph (#432).
    # Last, the deck example (#430), empty: the fixture's events published no field.
    assert _usage_table(usage)["rows"] == [["Grixis", "Tempo", "2", "2", "100%", ""]]
    assert _class_box(usage)["said"] == "[2 of 2] decks running it are tempo."
    assert "<iframe" not in usage and "Archetypes by share" not in "".join(outputs)
    # And the tiles are the same reading, under the same board: Daze is in the main
    # board of 2 of the 3 decks of 2025, both of the one archetype in the table,
    # which is 1 of the record's 2 archetypes.
    assert re.findall(r"<div class='tile-value'>(.*?)</div>", head) == ["2 (67%)", "1 (50%)"]
    # The chart prints the share the first tile stated until #447: 2 of 2025's 3.
    assert "<span class='share-side'>67%</span><span class='share-of'>2 / 3" in adoption


def test_a_cards_co_occurrence_view_is_its_head_and_a_table_of_what_it_is_played_with(demo):
    outputs = _drawn(demo, "draw_cards", "card_cooccurrence", "daze", "", None, 5, False)
    head, played = outputs[4], outputs[6]

    # The view draws no usage graph and has no board control, so its head is the
    # card over either board: the tiles Card overview shows on "Main or side".
    either = _drawn(demo, "draw_cards", "card_overview", "daze", "", None, 15, False)[0]
    tiles = r"<div class='tiles'[^>]*>.*</div>"
    assert "Daze" in head
    assert re.search(tiles, head).group() == re.search(tiles, either).group()
    # The Played with card is a table, and no graph (issue #436): after the adoption
    # chart the view has only the two cards' year by year card (#351), which one
    # card does not draw.
    assert "<iframe" not in played and "graph-panel" not in played
    assert "Adoption over time" in outputs[7]
    assert len(outputs) == 10 and outputs[8:] == ["", ""]
    rows = _played_table(played)["rows"]
    # Five asked for, five listed, each in both of Daze's two decks at most, and read
    # against the fixture's one deck without Daze.
    assert len(rows) == 5
    assert all(row[1] in {"2", "1"} and row[3] in {"0", "1"} for row in rows)
    assert "of the 2 decks with Daze, and in" in _said(played)
    assert "of the 1 decks without it." in _said(played)


def _tile_values(markup: str) -> list[str]:
    return re.findall(r"<div class='tile-value'>(.*?)</div>", markup)


def _tile_notes(markup: str) -> list[str]:
    return re.findall(r"<div class='tile-note'>(.*?)</div>", markup)


def test_two_cards_get_a_head_about_the_pair_not_about_the_first_card(demo):
    # After the maintainer's look (#329): with a second card the view is about the
    # two together, and its head described the first card alone. It names both, says
    # how much of the latest year's decks run both and how that moved, and then the
    # co-occurrence itself, once from each side: how much of each card's decks also
    # run the other. Off the fixture: Brainstorm is in all three decks of 2025 and
    # Daze in the two Grixis ones, so both are in two.
    outputs = _drawn(demo, "draw_cards", "card_cooccurrence", "brainstorm", "", "daze", 5, False)
    head, graph = outputs[4], outputs[6]

    assert (head.index("page-name") < head.index("Brainstorm and Daze")
            < head.index("Two cards, and what the decks running both also run.")
            < head.index("tile-label"))
    assert _tile_labels(head) == ["Of Brainstorm's decks", "Of Daze's decks"]
    assert _tile_values(head) == ["67%", "100%"]
    # Each note then says how much of the rest of the record runs the other card:
    # Brainstorm is in the one deck without Daze. Every deck runs Brainstorm, so there
    # are no decks without it for its note to say anything of.
    assert _tile_notes(head) == ["2 / 3 run both",
                                      "2 / 2 run both. 100% of the other decks run Brainstorm."]
    # The decks running both are the base the Played with table's shares are of.
    assert "of the 2 decks with Brainstorm and Daze" in _said(graph)


def _adoption_key(demo, *picked) -> list[str]:
    """The lines of the key the co-occurrence view's adoption card draws."""
    card = _drawn(demo, "draw_cards", "card_cooccurrence", *picked)[7]
    return _share_drawn(card)["key"]


def test_two_cards_adoption_chart_draws_them_together_as_a_third_series(demo):
    # After the maintainer's look (#329): the chart drew only each card's own line,
    # so the decks running both had no picture. They are a series of their own, last:
    # since #447 a third column a quarter, its year's share printed under it.
    card = _drawn(demo, "draw_cards", "card_cooccurrence", "brainstorm", "", "daze", 5, False)[7]

    # The fixture's one quarter is its three decks, under 50: its columns are hollow.
    assert _share_drawn(card)["key"] == ["Brainstorm", "Daze", "Together",
                                         "A quarter of fewer than 50 decks"]
    # Two of the three decks of 2025 run both: Brainstorm is in all three, Daze two.
    assert _share_drawn(card)["years"] == [["2025 so far", "100% 3", "67% 2", "67% 2",
                                            "of 3 decks"]]
    # One card has nothing to be together with, and no names in its key.
    assert _adoption_key(demo, "brainstorm", "", None, 5, False) == [
        "A quarter of fewer than 50 decks"]


def test_one_card_or_the_same_card_twice_keeps_the_cards_own_head(demo):
    alone = _drawn(demo, "draw_cards", "card_cooccurrence", "brainstorm", "", None, 5, False)[4]
    twice = _drawn(demo, "draw_cards", "card_cooccurrence", "brainstorm", "", "brainstorm", 5, False)[4]

    assert _tile_labels(alone)[0] == "Decks" and "Brainstorm and" not in alone
    assert twice == alone


def test_two_cards_no_deck_runs_together_say_so_in_every_tile(demo):
    head = _drawn(demo, "draw_cards", "card_cooccurrence", "dark ritual", "", "daze", 5, False)[4]

    assert "Dark Ritual and Daze" in head
    assert _tile_values(head) == ["0%", "0%"]
    # Of the 2 decks without Dark Ritual both run Daze, and the 1 without Daze runs
    # Dark Ritual.
    assert _tile_notes(head) == [
        "0 / 1 run both. 100% of the other decks run Daze.",
        "0 / 2 run both. 100% of the other decks run Dark Ritual."]
    played = _drawn(demo, "draw_cards", "card_cooccurrence", "dark ritual", "", "daze", 5,
                    False)[6]
    assert _said(played) == "Played with How this is measured No deck runs both."


def _table_headers(markup: str) -> list[str]:
    head = markup.split("<thead>")[1].split("</thead>")[0]
    return [html.unescape(header) for header in re.findall(r"<th[^>]*>(.*?)</th>", head)]


def test_two_cards_get_their_co_occurrence_year_by_year_under_the_chart(demo):
    # Issue #351: the one figure the page stated by year was the decks running both
    # as a share of all decks, which falls when either card is played less whatever
    # the two have to do with each other. The co-occurrence itself, each card's share
    # of its own decks that also run the other, was stated for the whole record only.
    # It is a row per year, last on the page. Off the fixture: Brainstorm is in all
    # three decks of 2025, the record's only year, and Daze in two of them.
    outputs = _drawn(demo, "draw_cards", "card_cooccurrence", "brainstorm", "", "daze", 5, False)
    by_year = outputs[-1]

    assert len(outputs) == 10
    assert "<div class='t-result-title'>Co-occurrence by year</div>" in by_year
    # The caption says what a figure is and names no direction: nothing here tests
    # a trend (ADR 0013), and the counts beside each share carry the evidence.
    assert re.findall(r"<div class='caption'>(.*?)</div>", by_year) == [
        "Each figure is the share of that card's decks in the year that also run the other."]
    assert _table_headers(by_year) == ["Year", "Of Brainstorm's decks", "Of Daze's decks"]
    assert _table_rows(by_year) == [[
        "2025",
        "67% <span class='base'>(2 / 3)</span>",
        "100% <span class='base'>(2 / 2)</span>",
    ]]


def test_one_card_has_no_pair_so_the_year_by_year_card_is_taken_down(demo):
    # The card is hidden itself, not left standing empty: one card, or the same card
    # picked twice, has no second card for a share to be of.
    draw = next(dep.fn for dep in demo.fns.values()
                if getattr(dep.fn, "__name__", "") == "draw_cards")

    def year_card(*picked):
        return draw("card_cooccurrence", *picked)[-2]["visible"]

    assert year_card("brainstorm", "", "daze", 5, False) is True
    assert year_card("brainstorm", "", None, 5, False) is False
    assert year_card("brainstorm", "", "brainstorm", 5, False) is False
    assert year_card("", "", None, 5, False) is False


def test_a_year_a_card_has_no_deck_in_states_no_share_and_says_so():
    # Issue #351: a share of a count is stated whatever its size (ADR 0013), so the
    # one deck of a thin year is a row like any other. Only a year the card has no
    # deck in has nothing to be a share of. The newer card here was not played in
    # 2023, and the older one's 40 decks that year ran none of it.
    together = _adoption((2023, 0, 192), (2024, 48, 941), (2026, 146, 3368))
    older = _adoption((2023, 40, 192), (2024, 248, 941), (2026, 207, 3368))
    newer = _adoption((2023, 0, 192), (2024, 58, 941), (2026, 357, 3368))

    table = _pair_years_card(together, [("Reanimate", older), ("Bitter Triumph", newer)])

    assert _table_rows(table) == [
        ["2023", "0% <span class='base'>(0 / 40)</span>", "No decks"],
        ["2024", "19% <span class='base'>(48 / 248)</span>",
         "83% <span class='base'>(48 / 58)</span>"],
        ["2026", "71% <span class='base'>(146 / 207)</span>",
         "41% <span class='base'>(146 / 357)</span>"],
    ]


def test_each_of_a_pairs_cards_says_how_much_of_the_rest_of_the_record_runs_the_other():
    # Worked by hand. 6,805 decks: 483 run Snapcaster Mage, 3,497 Lightning Bolt, 336
    # both. Of the 6,322 decks without Snapcaster Mage, 3,161 run Bolt (50%). Of the
    # 3,308 without Bolt, 147 run Snapcaster Mage (4.44%, written 4%).
    tiles = _pair_tiles(_adoption((2026, 336, 6805)),
                        [("Snapcaster Mage", _adoption((2026, 483, 6805))),
                         ("Lightning Bolt", _adoption((2026, 3497, 6805)))])

    assert _facts(tiles) == [
        ("Of Snapcaster Mage's decks", "70%",
         "336 / 483 run both. 50% of the other decks run Lightning Bolt."),
        ("Of Lightning Bolt's decks", "10%",
         "336 / 3,497 run both. 4% of the other decks run Snapcaster Mage."),
    ]


def _real_pairs(conn) -> list[tuple[str, str]]:
    """Pairs of the real record's cards: each of the twelve in the most decks with
    the next, then a staple against a spread of the rest."""
    run = _real_cards(conn)
    return list(zip(run[:12], run[1:13])) + [(run[0], other) for other in run[30::10]]


def test_a_pairs_tiles_agree_with_the_raw_deck_lists_on_the_real_record(live_graph):
    # The two-card head against readings it is not built from: each card's share of
    # the pair is its tile's figure, and the other card's share of the decks without
    # this one is its note's second sentence, off the two cards' own deck sets
    # counted off raw rows.
    conn = live_graph
    deck_total = next(rows(conn.execute("MATCH (d:Deck) RETURN count(d)")))[0]

    def decks_running(canon: str) -> set[str]:
        return {deck for (deck,) in rows(conn.execute(
            "MATCH (d:Deck)-[:CONTAINS]->(:Card {canon: $canon}) RETURN DISTINCT d.deckId",
            {"canon": canon}))}

    pairs = _real_pairs(conn)
    assert len(pairs) > 20
    for a, b in pairs:
        cards = [(canon, card_adoption_over_time(conn, canon)) for canon in (a, b)]
        tiles = _pair_tiles(pair_adoption_over_time(conn, a, b), cards)
        both = decks_running(a) & decks_running(b)
        for canon, other, tile in zip((a, b), (b, a), tiles, strict=True):
            own = decks_running(canon)
            rest = len(decks_running(other) - own) / (deck_total - len(own))
            assert tile.value == numfmt.share(len(both) / len(own)), (a, b)
            assert tile.note == (f"{numfmt.count_of(len(both), len(own))} run both. "
                                 f"{numfmt.share(rest)} of the other decks run {other}."), (a, b)


def _year_by_year(conn, a: str, b: str) -> tuple[list[list[str]], list]:
    """A pair's year-by-year rows and its head's tiles, off one reading of the three
    series, as the page builds both."""
    cards = [(canon, card_adoption_over_time(conn, canon)) for canon in (a, b)]
    together = pair_adoption_over_time(conn, a, b)
    return _table_rows(_pair_years_card(together, cards)), _pair_tiles(together, cards)


def test_a_pairs_year_by_year_shares_agree_with_the_raw_deck_lists_on_the_real_record(
    live_graph
):
    # Issue #351: every cell against a reading it is not built from. Each card's
    # decks off the raw rows, split by the year each deck's event falls in, and the
    # two sets intersected here.
    conn = live_graph
    year_of = dict(rows(conn.execute(
        "MATCH (d:Deck)-[:PLAYED_AT]->(:Event)-[:IN_YEAR]->(y:Year) RETURN d.deckId, y.year")))
    years = sorted(set(year_of.values()))

    def decks_running(canon: str) -> set[str]:
        return {deck for (deck,) in rows(conn.execute(
            "MATCH (d:Deck)-[:CONTAINS]->(:Card {canon: $canon}) RETURN DISTINCT d.deckId",
            {"canon": canon}))}

    def in_year(decks: set[str], year: int) -> int:
        return sum(year_of[deck] == year for deck in decks)

    pairs = _real_pairs(conn)
    assert len(pairs) > 20 and len(years) >= 4
    stated = unstated = 0
    for a, b in pairs:
        table, _ = _year_by_year(conn, a, b)
        running = {canon: decks_running(canon) for canon in (a, b)}
        both = running[a] & running[b]
        assert [row[0] for row in table] == [str(year) for year in years], (a, b)
        for row, year in zip(table, years):
            for cell, canon in zip(row[1:], (a, b)):
                own, shared = in_year(running[canon], year), in_year(both, year)
                if own:
                    stated += 1
                    assert cell == (f"{numfmt.share(shared / own)} <span class='base'>"
                                    f"({shared:,} / {own:,})</span>"), (a, b, year)
                else:
                    unstated += 1
                    assert cell == "No decks", (a, b, year)
    # Both kinds of cell were graded: a share, and a year a card sat out.
    assert stated > 100 and unstated > 0


def test_a_cards_year_by_year_counts_sum_to_its_tile_on_the_real_record(live_graph):
    # Issue #351: the table is the head's last two tiles split by year, so a card's
    # rows add up to its tile, both the decks running both and the decks running it.
    conn = live_graph
    for a, b in _real_pairs(conn):
        table, tiles = _year_by_year(conn, a, b)
        for column, tile in zip((1, 2), tiles, strict=True):
            counts = [re.search(r"\(([\d,]+) / ([\d,]+)\)", row[column]) for row in table]
            shared, own = (
                sum(int(found.group(part).replace(",", "")) for found in counts if found)
                for part in (1, 2))
            assert tile.note.startswith(f"{numfmt.count_of(shared, own)} run both"), (a, b)


def _captions(markup: str) -> list[str]:
    return re.findall(r"<div class='caption'>(.*?)</div>", markup)


def test_every_caption_on_the_pilot_and_card_pages_follows_the_caption_rule(demo):
    # The caption rule (#329): a sentence in the text colour, at most one highlighted
    # figure, no node count, no fragments strung on middle dots. Every caption the two
    # tabs' own callbacks hand the page, over both views of each.
    pages = "".join(
        _drawn(demo, "draw_pilots", "pilot_overview", "Jordan C")
        + _drawn(demo, "draw_head_to_head_view", "Jordan C", "AmberTealViper")
        + _drawn(demo, "draw_cards", "card_overview", "brainstorm", "", None, 15, False)
        + _drawn(demo, "draw_cards", "card_cooccurrence", "brainstorm", "", "daze", 5, True)
        + _drawn(demo, "draw_cards", "card_cooccurrence", "brainstorm", "", None, 5, False)
    )

    captions = _captions(pages)
    # The five draws hold six. #422 took the pair graph off the head-to-head,
    # whose card has one caption, and #432 the usage graph off a card's overview,
    # which states one, the sentence of its box of broad classes, where the graph,
    # its list and the table under the plots stated three. #436 took the
    # co-occurrence graph off: its Played with card states one, the sentence reading
    # its first row, where the graph and its list stated two, and a pair's year by
    # year card one more.
    assert len(captions) == 6
    for caption in captions:
        said = re.sub(r"<[^>]+>", "", caption)
        assert caption.count("class='figure'") <= 1, said
        assert "·" not in said and not re.search(r"\bnodes?\b", said), said
        assert said.endswith("."), said
    # And none is left in the role a card set in the accent.
    assert "t-caption" not in pages


# --- A name opens its page (issue #333) ---


def _opened(markup: str) -> list[tuple[str, str, str]]:
    """Every name in ``markup`` that opens a page: its kind, its key and the name."""
    return [(kind, html.unescape(key), html.unescape(name)) for kind, key, name in re.findall(
        r"<a href='#' data-opens='([^']*)' data-key='([^']*)'>([^<]*)</a>", markup)]


def test_a_finishes_archetype_is_the_way_to_its_page_where_it_has_one():
    # A pilot's Finishes card names an archetype per event, by its display name. The
    # name is a link where an archetype of that name has a page, and the text it was
    # where none does: six archetypes of the real record have no finishes line to
    # draw, so the picker does not offer them and a link would open nothing.
    record = [_deck(archetype="Grixis"), _deck(archetype="Soul Sisters", deck_id="d2"),
              _deck(archetype=None, deck_id="d3")]
    pages = Pages(archetypes={"grixis": "Grixis"})

    card = _finishes_card(record, pages)

    assert _opened(card) == [("archetype", "grixis", "Grixis")]
    # The one with no page is set in the muted ink, told apart from a link (#340);
    # a deck with no archetype says so in the app's one word for nothing to state.
    named = {facts["deck"]: dict(facts["rows"])["Archetype"] for facts in _event_facts(card)}
    assert (named["d2"], named["d3"]) == ("<span class='no-page'>Soul Sisters</span>", "None")
    # The same in the facts of one or two events, which are no chart.
    assert _opened(_finishes_card(record[:2], pages)) == [
        ("archetype", "grixis", "Grixis")]


def test_the_built_page_answers_a_clicked_name_on_the_controls_that_draw_its_page(demo):
    # One hidden block answers every name. Its click sets six controls, in the order
    # its answer is written in: the pilot and the Pilots view, the card and the Cards
    # view, the archetype and the one it is compared with. The suite's snapshot can
    # only click a card in a browser, so the other two kinds are held here.
    import gradio as gr

    answer = next(dep for dep in demo.fns.values()
                  if getattr(dep.fn, "__name__", "") == "open_page")

    def control(block) -> str:
        return block.elem_id or block.choices[0][1]

    assert [control(block) for block in answer.outputs] == [
        "pilot-search", "pilot_overview", "card-search", "card_overview",
        "timeline-archetype", "timeline-second-archetype",
    ]
    (source,) = [block for block in demo.blocks.values()
                 if isinstance(block, gr.HTML) and "data-opens" in (block.js_on_load or "")]
    assert source.visible == "hidden" and answer.targets == [(source._id, "click")]

    same = gr.update()
    assert answer.fn(gr.EventData(source, {"kind": "pilot", "key": "Jordan C"})) == [
        "Jordan C", "pilot_overview", same, same, same, same]
    assert answer.fn(gr.EventData(source, {"kind": "card", "key": "brainstorm"})) == [
        same, same, "brainstorm", "card_overview", same, same]
    # Neither archetype of the snapshot has a page, so a click naming one sets nothing.
    assert answer.fn(gr.EventData(source, {"kind": "archetype", "key": "grixis"})) == [same] * 6


# --- Metagame's one card: the field in a year (issue #441) ---


def _trend_years(trend: str) -> list[tuple[str, str, str]]:
    """Each year's bar of a row's trend: its classes, and what its lane says in the
    box, the share and then its decks and year (#448)."""
    return [(classes, html.unescape(strong), html.unescape(more))
            for strong, more, classes in re.findall(
                r"<span class='share-lane' data-tip='([^']*)' data-tip-more='([^']*)'>"
                r"<span class='(share-year(?: now)?)'", trend)]


def _field_rows(markup: str) -> list[dict]:
    """Each row of the field's table as what it states, by its column's heading,
    read off its markup. A heading is its words, the note in it included."""
    def text(cell: str) -> str:
        return html.unescape(re.sub(r"<[^>]+>", "", cell)).strip()

    head, body = markup.split("<thead>")[1].split("</thead>")
    headings = [text(heading) for heading in re.findall(r"<th[^>]*>(.*?)</th>", head)]
    listed = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", body.split("<tbody>")[1]):
        cells = re.findall(r"<td([^>]*)>(.*?)</td>", row)
        assert len(cells) == len(headings)
        listed.append(
            {heading: shown for heading, (_, shown) in zip(headings, cells)}
            | {"text": text,
               # What each cell sorts by, and the classes it is set in.
               "v": {heading: (re.search(r"data-v='(.*?)'", attrs) or [None, None])[1]
                     for heading, (attrs, _) in zip(headings, cells)},
               "set": {heading: (re.search(r"class='(.*?)'", attrs) or ["", ""])[1]
                       for heading, (attrs, _) in zip(headings, cells)}})
    return listed


# Two years on record. 2023 held 50 decks: Grixis 5 (10%) and Jund 9, and none of
# the others. 2024 held 200: Storm 30 (15%), Grixis and Lands 12 each (6%), Zoo 3
# (1.5%, written 2%) and Elves 1 (0.5%).
_FIELD_SHARES = (
    ("grixis", 2023, 5, 50), ("storm", 2023, 0, 50), ("lands", 2023, 0, 50),
    ("zoo", 2023, 0, 50), ("elves", 2023, 0, 50), ("jund", 2023, 9, 50),
    ("grixis", 2024, 12, 200), ("storm", 2024, 30, 200), ("lands", 2024, 12, 200),
    ("zoo", 2024, 3, 200), ("elves", 2024, 1, 200), ("jund", 2024, 0, 200),
)
# 2024's landscape, a row an archetype played that year: its decks, its mean
# finish from the top, the scored decks and the events behind it, and the better
# and worse ends of the mean's 90% interval.
_FIELD_2024 = (
    ("storm", 30, 0.40, 20, 6, 0.30, 0.48), ("grixis", 12, 0.30, 4, 2, 0.20, 0.45),
    ("lands", 12, 0.60, 9, 4, 0.52, 0.70), ("zoo", 3, 0.45, 3, 3, 0.35, 0.55),
    ("elves", 1, 0.10, 1, 1, 0.02, 0.30),
)


def _field(year=2024, total=200, rows=_FIELD_2024, shares=_FIELD_SHARES, **more) -> str:
    return _field_card(_landscape(year, total, *rows), _shares(*shares),
                       more.pop("pages", Pages()), **more)


def test_a_row_is_an_archetypes_rank_share_decks_change_and_trend_that_year():
    # Worked by hand off the rows above. Storm leads 2024 on 30 of 200 decks, up 15
    # from nothing. Grixis and Lands are level on 12, so both are 2nd, in tag order,
    # and Zoo after them is 4th: the rank an archetype's own page states (#332).
    # Grixis is down 4 from the 10% it held in 2023. Elves, on half a percent, has
    # no row, and nor has Jund, which had no deck in 2024 whatever it had before.
    markup = _field(pages=Pages(archetypes={"grixis": "Grixis"}))
    listed = _field_rows(markup)

    assert [tuple(row["text"](row[heading]) for heading in
                  ("#", "Archetype", "Decks", "Change from 2023"))
            for row in listed] == [
        ("1", "Storm", "30", "+15%"),
        ("2", "Grixis", "12", "\u22124%"),
        ("2", "Lands", "12", "+6%"),
        ("4", "Zoo", "3", "+2%"),
    ]
    # The share is a bar on the leader's scale and a number, with the decks under
    # it for a narrow screen, where their own column is left out.
    assert [re.findall(r"class='(?:share-now|sub)'>(.*?)<", row["Share of decks"])
            for row in listed] == [["15%", "30 decks"], ["6%", "12 decks"],
                                   ["6%", "12 decks"], ["2%", "3 decks"]]
    assert "--leader:0.15000" in markup
    assert [re.search(r"--share:([\d.]+)", row["Share of decks"])[1]
            for row in listed] == ["0.15000", "0.06000", "0.06000", "0.01500"]
    # The trend is a bar a year on record, each with the decks it rests on, the
    # picked year's lit, and every row's on the scale of the tallest: Storm's 15%.
    trend = listed[1]["Share trend 2023 to 2024"]
    assert _trend_years(trend) == [
        ("share-year", "10%", "5 / 50 decks · 2023"),
        ("share-year now", "6%", "12 / 200 decks · 2024")]
    assert "--tallest:0.15000" in markup
    # A name is the way to its page where the archetype has one (#333).
    assert [re.findall(r"data-key='(.*?)'", row["Archetype"]) for row in listed] == [
        [], ["grixis"], [], []]


_MEAN, _RANGE = "Mean finish 1 = first", "last90% rangefirst"
# The mark before a mean, by its state.
_MARKS = {"above": "\u25b2 ", "below": "\u25bc ", "": ""}


def test_a_row_states_its_mean_finish_its_range_and_the_events_behind_them():
    # Worked by hand off 2024's landscape above. A finish is flipped, so 1 is
    # first: Storm's 0.40 from the top is 0.60, and its interval of 0.30 to 0.48
    # is a range of 0.52 to 0.70, the worse end first. Grixis is 0.70 over 0.55
    # to 0.80, Lands 0.40 over 0.30 to 0.48, and Zoo 0.55 over 0.45 to 0.65.
    listed = _field_rows(_field())

    assert [(row["text"](row["Archetype"]), row["text"](row[_MEAN]),
             row["text"](row["Events"])) for row in listed] == [
        ("Storm", "\u25b2 0.600.52 to 0.70", "6"),
        ("Grixis", "\u25b2 0.700.55 to 0.80", "2"),
        ("Lands", "\u25bc 0.400.30 to 0.48", "4"),
        ("Zoo", "0.550.45 to 0.65", "3"),
    ]
    # The range under the mean is for a narrow screen, where the drawn one is
    # left out.
    assert "<span class='sub'>0.52 to 0.70</span>" in listed[0][_MEAN]
    # Drawn on a track from last (0) to first (1): the range as a bar between its
    # two ends and the mean as a dot, and said in words for a reader who cannot
    # see it.
    assert re.search(r"--lo:([\d.]+);--hi:([\d.]+)", listed[0][_RANGE]).groups() == (
        "0.5200", "0.7000")
    assert "--at:0.6000" in listed[0][_RANGE]
    assert "aria-label='Mean finish 0.60, 90% range 0.52 to 0.70'" in listed[0][_RANGE]
    assert "wide-only" in listed[0]["set"][_RANGE]


def _states(*rows: tuple) -> list[tuple]:
    """Each row's name, the state its mean is set in and the state its range is
    drawn in, for a year of these landscape rows."""
    total = sum(row[1] for row in rows)
    shares = tuple((row[0], 2024, row[1], total) for row in rows)

    def state(markup: str, part: str) -> str:
        return re.search(rf"class='{part}( above| below)?'", markup)[1] or ""

    return [(row["text"](row["Archetype"]), state(row[_MEAN], "finish"),
             state(row[_RANGE], "finish-range"))
            for row in _field_rows(_field(2024, total, rows, shares))]


def test_a_finish_is_above_or_below_the_middle_only_when_its_whole_range_is():
    # Three states, read from the range and never from the mean alone. Above the
    # middle of the field when the whole range is above 0.50, below when the whole
    # range is below, otherwise neither. Written from the top, as the landscape
    # holds them: a worse end of 0.48 is a range that starts at 0.52.
    assert _states(
        ("above", 10, 0.40, 9, 5, 0.30, 0.48),      # 0.52 to 0.70
        ("below", 10, 0.60, 9, 5, 0.52, 0.70),      # 0.30 to 0.48
        ("crosses", 10, 0.45, 9, 5, 0.35, 0.55),    # 0.45 to 0.65
        # An end on the middle exactly has not cleared it.
        ("ends on it", 10, 0.40, 9, 5, 0.30, 0.50),    # 0.50 to 0.70
        ("starts on it", 10, 0.60, 9, 5, 0.50, 0.70),  # 0.30 to 0.50
        # Clear of the middle by less than the two decimals a range is written
        # to: it reads "0.50 to 0.62", and it is above (Grixis in 2026).
        ("just above", 10, 0.44, 9, 5, 0.38, 0.4988),
    ) == [
        ("Above", " above", " above"),
        ("Below", " below", " below"),
        ("Crosses", "", ""),
        ("Ends On It", "", ""),
        ("Just Above", " above", " above"),
        ("Starts On It", "", ""),
    ]


def test_a_mean_with_no_range_is_a_dot_alone_and_one_with_no_finish_reads_na():
    # A year with nothing to fit a spread over states a mean and no range: a dot
    # on the track, no bar, and neither above nor below however high it sits. An
    # archetype scored nowhere that year has no finish to state and draws nothing.
    listed = _field_rows(_field(2024, 20, (
        ("bare", 10, 0.20, 3, 1, None, None), ("unscored", 10, None, 0, 0, None, None),
    ), (("bare", 2024, 10, 20), ("unscored", 2024, 10, 20))))

    bare, unscored = listed
    assert bare["text"](bare[_MEAN]) == "0.80"
    assert "class='finish'" in bare[_MEAN] and "\u25b2" not in bare[_MEAN]
    assert "--at:0.8000" in bare[_RANGE] and "--lo" not in bare[_RANGE]
    assert "aria-label='Mean finish 0.80'" in bare[_RANGE]
    assert (unscored["text"](unscored[_MEAN]), unscored[_RANGE]) == ("n/a", "")
    assert unscored["text"](unscored["Events"]) == "0"


def test_a_mean_sorts_unrounded_and_a_change_as_written():
    # Two means that print alike, 0.60, sort by what they are: 0.5988 and 0.5951.
    # A change sorts by the number it reads, so two rows that print alike are level.
    listed = _field_rows(_field(2024, 100, (
        ("first", 60, 0.4012, 9, 5, 0.30, 0.45), ("second", 40, 0.4049, 9, 5, 0.30, 0.45),
    ), (("first", 2023, 30, 100), ("second", 2023, 55, 100),
        ("first", 2024, 60, 100), ("second", 2024, 40, 100))))

    assert [row["text"](row[_MEAN])[:6] for row in listed] == ["\u25b2 0.60"] * 2
    assert [float(row["v"][_MEAN]) for row in listed] == [
        pytest.approx(0.5988), pytest.approx(0.5951)]
    assert [(row["text"](row["Change from 2023"]), float(row["v"]["Change from 2023"]))
            for row in listed] == [("+30%", 30.0), ("\u221215%", -15.0)]


def test_the_card_is_titled_by_its_year_and_captioned_with_both_counts_and_the_cut():
    # Worked by hand off 2024's landscape above. Four archetypes are listed, and
    # three of them finished above the middle: Storm (0.60), Grixis (0.70) and Zoo
    # (0.55), where Lands is on 0.40. Two are clear of it by their whole range,
    # Storm and Grixis: Zoo's runs from 0.45. The year held five archetypes, Elves
    # under the cut, over 9 events and 200 decks.
    markup = _field()

    assert ("<div class='titled'><div class='t-result-title'>The field in 2024</div>"
            "<a class='measured' href='#faq-meta'>How this is measured</a></div>") in markup
    assert _captions(markup) == [
        "3 of the 4 most played archetypes finished above the middle of the field, "
        "<span class='figure'>2</span> by more than their 90% range.",
        "The archetypes with at least 1% of the year's decks, of 5 played. "
        "2024: 9 events, 200 decks.",
    ]
    # The latest year on record is still filling, and says so. No other year does.
    assert _captions(_field(in_progress=True))[1].endswith(
        "of 5 played. 2024 so far: 9 events, 200 decks.")


def test_the_caption_says_none_when_no_range_clears_the_middle():
    # Both sit above the middle and neither by its whole range, the common case
    # in a thin year: "none", where a bare 0 reads as a number that went missing.
    # The first count is of the listed archetypes with a finish, so an archetype
    # scored nowhere that year is in neither of its numbers. And a mean on the
    # middle exactly, Lands's, is not above it.
    markup = _field(2024, 40, (
        ("grixis", 10, 0.45, 9, 5, 0.35, 0.55), ("storm", 10, 0.40, 9, 5, 0.30, 0.50),
        ("zoo", 10, None, 0, 0, None, None), ("lands", 10, 0.50, 9, 5, 0.40, 0.60),
    ), (("grixis", 2024, 10, 40), ("storm", 2024, 10, 40), ("zoo", 2024, 10, 40),
        ("lands", 2024, 10, 40)))

    assert _captions(markup)[0] == (
        "2 of the 3 most played archetypes finished above the middle of the field, "
        "<span class='figure'>none</span> by more than their 90% range.")


def _lit(row: dict, trend: str) -> list[str]:
    """The years of a row's trend whose bar is lit."""
    return [more[-4:] for classes, _, more in _trend_years(row[trend]) if "now" in classes]


def test_the_first_year_on_record_has_no_change_column_and_lights_its_own_bar():
    # 2023 is the first year the record holds: Jund on 9 of its 50 decks and Grixis
    # on 5. There is no year before it to move from, so the column is left out,
    # where a dash in every row would be a column of nothing. The trend still
    # spans the record, and the bar it lights is 2023's.
    markup = _field(2023, 50, (
        ("jund", 9, 0.45, 5, 3, 0.30, 0.60), ("grixis", 5, 0.50, 4, 2, 0.35, 0.65)))
    listed = _field_rows(markup)

    assert "Change" not in markup
    assert [(row["text"](row["#"]), row["text"](row["Archetype"]),
             re.search(r"class='share-now'>(.*?)<", row["Share of decks"])[1])
            for row in listed] == [("1", "Jund", "18%"), ("2", "Grixis", "10%")]
    assert [_lit(row, "Share trend 2023 to 2024") for row in listed] == [["2023"]] * 2
    assert "The field in 2023" in markup


def test_the_change_is_against_the_year_before_the_picked_one():
    # Three years: 40%, then 10%, then 25%. Picked, 2023 is down 30 from 2022 and
    # lights its own bar, the middle one; 2024 is up 15 from 2023, not down 15
    # from the first year on record.
    shares = (("grixis", 2022, 40, 100), ("grixis", 2023, 10, 100),
              ("grixis", 2024, 25, 100))

    (middle,) = _field_rows(_field(2023, 100, (("grixis", 10, 0.4, 5, 3, 0.3, 0.5),), shares))
    latest = _field(2024, 100, (("grixis", 25, 0.4, 5, 3, 0.3, 0.5),), shares)
    (last,) = _field_rows(latest)

    trend = "Share trend 2022 to 2024"
    assert (middle["text"](middle["Change from 2022"]), _lit(middle, trend)) == (
        "\u221230%", ["2023"])
    assert (last["text"](last["Change from 2023"]), _lit(last, trend)) == ("+15%", ["2024"])
    # The two scales are apart: a share's bar is on the leader's share that year,
    # 25%, and a year's bar on the largest share of any year, 2022's 40%.
    assert "--leader:0.25000;--tallest:0.40000" in latest


def test_a_row_links_its_archetypes_deck_example_whatever_year_is_picked():
    # #430: the last column, "Deck example", links the archetype's best recent
    # deck on Moxfield and reads its event's month and year, which is how old the
    # link is. It is the archetype's, not the year's: 2024's row links a deck of
    # 2026. An archetype with no deck to offer is left empty. The column is left
    # out on a narrow screen, where the archetype's page, one tap away through its
    # name, carries the link.
    listed = _field_rows(_field(examples={
        "grixis": DeckExample("grixis-deck", datetime(2026, 11, 20, 8, 0)),
        "storm": DeckExample("storm-deck", datetime(2025, 2, 1)),
    }))

    def example(row: dict) -> tuple:
        href = re.search(r"href='(.*?)'", row["Deck example"])
        return (row["text"](row["Archetype"]), row["text"](row["Deck example"]),
                href[1] if href else None)

    assert [example(row) for row in listed] == [
        ("Storm", "Feb 2025 \u2197", "https://moxfield.com/decks/storm-deck"),
        ("Grixis", "Nov 2026 \u2197", "https://moxfield.com/decks/grixis-deck"),
        ("Lands", "", None),
        ("Zoo", "", None),
    ]
    assert {row["set"]["Deck example"] for row in listed} == {"wide-only"}


def test_a_heading_sorts_its_column_and_the_drawn_ones_do_not():
    # The table opens most played first, which its share's heading says. A first
    # click on a heading puts the end a reader is after first: the lowest rank,
    # the first name, and the highest of every other figure. The trend, the range
    # and the deck example are not figures to sort by.
    head = _field().split("<thead>")[1].split("</thead>")[0]
    headings = {
        html.unescape(re.sub(r"<[^>]+>", "", label)): (
            re.findall(r"data-sort='(\w+)' data-first='(\w+)'", attrs),
            "aria-sort='descending'" in attrs, "<button" in label)
        for attrs, label in re.findall(r"<th([^>]*)>(.*?)</th>", head)}

    assert headings == {
        "#": ([("num", "low")], False, True),
        "Archetype": ([("text", "low")], False, True),
        "Share of decks": ([("num", "high")], True, True),
        "Decks": ([("num", "high")], False, True),
        "Change from 2023": ([("num", "high")], False, True),
        "Share trend 2023 to 2024": ([], False, False),
        _MEAN: ([("num", "high")], False, True),
        _RANGE: ([], False, False),
        "Events": ([("num", "high")], False, True),
        "Deck example": ([], False, False),
    }


def _field_read_apart(conn, year: int) -> dict:
    """A year's field read straight off the graph, sharing nothing with the card
    or with :func:`trends.archetype_landscape` but the list of events that
    published only a bracket: every deck of the year with its primary archetype,
    its event and its finish, grouped and averaged here.

    ``played`` is each archetype's name and decks, and ``norms`` the finishes of
    its scored decks at events that published a field. ``finish`` is, for each with a
    finish, the mean from the top over its scored decks at events that published
    a field, the distinct events among them, and the two ends of the mean's 90%
    range, flipped so 1 is first: the mean give or take 1.645 standard errors,
    the error being the year's spread of a deck about its own archetype's mean,
    pooled over every archetype with two scored decks, over the root of the
    events.
    """
    from graph7ph.trends import _cut_only_events

    brackets = set(_cut_only_events(conn))
    ((decks, events),) = rows(conn.execute(
        "MATCH (d:Deck)-[:PLAYED_AT]->(e:Event)-[:IN_YEAR]->(:Year {year: $year}) "
        "RETURN count(DISTINCT d), count(DISTINCT e)", {"year": year}))
    played: dict[str, list] = {}
    norms: dict[str, list[float]] = {}
    at: dict[str, set] = {}
    for tag, name, deck, event, norm in rows(conn.execute(
        "MATCH (d:Deck)-[r:HAS_ARCHETYPE]->(a:Archetype), "
        "(d)-[:PLAYED_AT]->(e:Event)-[:IN_YEAR]->(y:Year) "
        "WHERE r.isPrimary AND y.year = $year "
        "RETURN a.tag, a.name, d.deckId, e.event, d.placementNorm", {"year": year},
    )):
        played.setdefault(tag, [name, set()])[1].add(deck)
        if norm is not None and event not in brackets:
            norms.setdefault(tag, []).append(norm)
            at.setdefault(tag, set()).add(event)
    squares = sum(statistics.variance(sorted(own)) * (len(own) - 1)
                  for own in norms.values() if len(own) > 1)
    spread = math.sqrt(squares / sum(len(own) - 1 for own in norms.values()))
    finish = {}
    for tag, own in norms.items():
        mean = statistics.fmean(sorted(own))
        half = 1.645 * spread / math.sqrt(len(at[tag]))
        finish[tag] = (mean, len(at[tag]),
                       1 - min(1.0, mean + half), 1 - max(0.0, mean - half))
    return {"decks": decks, "events": events, "finish": finish, "norms": norms,
            "played": {tag: (name, len(own)) for tag, (name, own) in played.items()}}


def test_every_years_table_and_captions_are_the_record_read_a_second_way(live_graph):
    # AC (#441): the rows and the counts of every year on record, held to a
    # reading of the graph that shares nothing with the card. On the 2026-12
    # record, 6,805 decks, that reading gives what the issue states:
    #
    #   year  events  decks  played  listed  above  clear above           clear below
    #   2023       8    192      47      31     16  1 (Walks)             2 (Elves, Legends)
    #   2024      16    941      77      28     15  1 (Rakdos)            0
    #   2025      51  2,096      86      24     14  1 (Storm)             0
    #   2026      95  3,576      95      28     16  3 (Grixis, Oracle,    1 (Rogue)
    #                                                  Cradlehoof)
    #
    # and the rows Grixis 2026 (262 decks, 0.56, 0.50 to 0.62, 69 events, above),
    # Lands 2026 (222, 0.51, 0.44 to 0.57, 54, neither), Rogue 2026 (44, 0.39, 0.29
    # to 0.48, 27, below) and Walks 2023 (4 of 192, 0.91, 0.56 to 1.00, 2, above).
    shares = meta_share_over_time(live_graph)
    years = sorted({cell.year for cell in shares.cells})
    rows_read, states = 0, Counter()

    for year in years:
        apart = _field_read_apart(live_graph, year)
        markup = _field_card(archetype_landscape(live_graph, year), shares, Pages(),
                             in_progress=year == years[-1])
        # The cut in whole numbers, so 1% exactly is listed. Most decks first,
        # level ones by tag.
        cut = sorted((tag for tag, (_, n) in apart["played"].items()
                      if n * 100 >= apart["decks"]),
                     key=lambda tag: (-apart["played"][tag][1], tag))
        listed = _field_rows(markup)
        by_decks = sorted((apart["played"][tag][1] for tag in cut), reverse=True)
        above = clear = 0
        for tag, row in zip(cut, listed, strict=True):
            name, n = apart["played"][tag]
            mean, events, low, high = apart["finish"][tag]
            state = "above" if low > 0.5 else "below" if high < 0.5 else ""
            above += mean < 0.5
            clear += state == "above"
            states[state] += 1
            assert (row["text"](row["Archetype"]), row["text"](row["Decks"]),
                    row["text"](row["Events"])) == (name, f"{n:,}", f"{events:,}"), tag
            assert row["text"](row["#"]) == str(by_decks.index(n) + 1), tag
            assert re.search(r"class='share-now'>(.*?)<", row["Share of decks"])[1] == (
                numfmt.share(n / apart["decks"])), tag
            # The mean sorts by what it is and reads as that to two places, under
            # the mark of its state; the range is set in the same state.
            assert float(row["v"][_MEAN]) == pytest.approx(1 - mean, abs=1e-9), tag
            written, between = re.fullmatch(
                r"<span class='finish(?: \w+)?'>(.*?)</span><span class='sub'>(.*?)</span>",
                row[_MEAN]).groups()
            assert written == _MARKS[state] + f"{1 - mean:.2f}", tag
            assert f"class='finish-range{' ' + state if state else ''}'" in row[_RANGE], tag
            said_low, said_high = map(float, between.split(" to "))
            assert said_low == pytest.approx(low, abs=0.005 + 1e-9), tag
            assert said_high == pytest.approx(high, abs=0.005 + 1e-9), tag
        rows_read += len(listed)

        reading, sample = (html.unescape(re.sub(r"<[^>]+>", "", caption))
                           for caption in _captions(markup))
        assert reading == (
            f"{above} of the {len(cut)} most played archetypes finished above the "
            f"middle of the field, {clear or 'none'} by more than their 90% range."), year
        assert sample == (
            f"The archetypes with at least 1% of the year's decks, of "
            f"{len(apart['played'])} played. {year}{' so far' if year == years[-1] else ''}: "
            f"{apart['events']:,} events, {apart['decks']:,} decks."), year

    # Every branch graded: each year lists a field and not a handful, and the
    # record holds all three states.
    assert rows_read > 20 * len(years) and len(years) > 1
    assert states["above"] and states["below"] and states[""] > states["above"]


def test_the_latest_years_rows_are_the_most_played_in_their_order(live_graph):
    # AC (#441): for the record's latest year the table lists what
    # `trends.most_played` names, in its order, which is the cut the Archetypes
    # tab's examples and the picker's ordering read too.
    shares = meta_share_over_time(live_graph)
    names = {cell.tag: cell.archetype for cell in shares.cells}
    listed = _field_rows(_field_card(
        archetype_landscape(live_graph, latest_deck_year(shares)), shares, Pages()))

    assert len(listed) > 20
    assert [row["text"](row["Archetype"]) for row in listed] == [
        names[tag] for tag in most_played(shares)]


def test_an_archetype_under_one_percent_of_the_year_is_not_listed():
    # 1 of 200 decks is half a percent; 2 of 200 is 1% exactly, and is listed.
    rows = (("grixis", 197, 0.4, 9, 3, 0.3, 0.5), ("zoo", 2, 0.4, 2, 2, 0.3, 0.5),
            ("jund", 1, 0.4, 1, 1, 0.3, 0.5))
    shares = tuple((tag, 2024, decks, 200) for tag, decks, *_ in rows)

    listed = _field_rows(_field(2024, 200, rows, shares))

    assert [row["text"](row["Archetype"]) for row in listed] == ["Grixis", "Zoo"]


def test_every_share_and_change_of_the_table_is_the_one_the_share_chart_draws(live_graph):
    # AC (#334): every share and change in the table agrees with the yearly shares
    # the share chart draws. The second reading is the chart on each archetype's own
    # page, year by year: what it prints under a year's quarters (#445) is what the
    # trend's bar for that year states, the picked year's is the row's share, and
    # the change is the gap between it and the year before as written (design doc,
    # section 4). Held for every year on record (#441). And in the latest year a
    # row's rank is the one the rank tile of that archetype's page states.
    shares = meta_share_over_time(live_graph)
    quarters = meta_share_by_quarter(live_graph)
    years = sorted({cell.year for cell in shares.cells})
    trend = f"Share trend {years[0]} to {years[-1]}"
    names = {cell.tag: cell.archetype for cell in shares.cells}
    graded = 0

    for at, year in enumerate(years):
        landscape = archetype_landscape(live_graph, year)
        listed = _field_rows(_field_card(landscape, shares, Pages(archetypes=names)))
        assert len(listed) > 20
        for row in listed:
            tag = re.search(r"data-key='(.*?)'", row["Archetype"])[1]
            drawn = _share_drawn(_archetype_share([(tag, names[tag])], shares, quarters))
            printed = [(share, f"{decks} · {named.split()[0]}")
                       for named, share, decks in drawn["years"]]
            assert [said[1:] for said in _trend_years(row[trend])] == printed, (year, tag)
            now = drawn["years"][at][1]
            assert re.search(r"class='share-now'>(.*?)<", row["Share of decks"])[1] == now
            if year == years[-1]:
                rank, _, _ = _archetype_tiles(tag, shares, None, 0, 1)
                assert re.match(r"\d+", rank.value).group() == row["text"](row["#"]), tag
            if not at:
                assert not [heading for heading in row if heading.startswith("Change")]
                continue
            before = drawn["years"][at - 1][1]
            moved = round(float(now.rstrip("%")) - float(before.rstrip("%")), 2)
            sign = "+" if moved > 0 else "\u2212" if moved < 0 else ""
            assert row["text"](row[f"Change from {years[at - 1]}"]) == (
                f"{sign}{abs(moved):.2f}".rstrip("0").rstrip(".") + "%"), (year, tag)
            graded += 1

    assert graded > 60


def test_the_listed_archetypes_finish_better_than_those_the_cut_leaves_out(live_graph):
    # The FAQ's claim (`faq-landscape-certainty`), held to the record in hand: in
    # every year, the scored decks of the archetypes the table lists finish better
    # than the scored decks of those its cut leaves out, and the whole field's
    # average is within a hundredth of the middle, so the tilt of the table above
    # the middle is the cut's and not the source's. A finish here is raw, from the
    # top, so lower is better. On the 2026-12 record: 0.485 / 0.475 / 0.478 / 0.475
    # listed against 0.557 / 0.576 / 0.547 / 0.542 left out, and 0.491 overall.
    shares = meta_share_over_time(live_graph)
    field: list[float] = []

    for year in sorted({cell.year for cell in shares.cells}):
        apart = _field_read_apart(live_graph, year)
        listed = {tag for tag, (_, decks) in apart["played"].items()
                  if decks * 100 >= apart["decks"]}
        inside = [norm for tag in listed for norm in apart["norms"].get(tag, ())]
        outside = [norm for tag, own in apart["norms"].items() if tag not in listed
                   for norm in own]
        assert len(inside) > 100 and len(outside) > 10, year
        assert statistics.fmean(inside) < statistics.fmean(outside), year
        field += inside + outside

    assert abs(statistics.fmean(field) - 0.5) < 0.01
