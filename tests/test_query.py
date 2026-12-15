import calendar
import math
import json
from collections import Counter, defaultdict


from graph7ph import numfmt
from graph7ph.build import build_graph
from graph7ph.db import open_for_writing, rows
from graph7ph.models import load_snapshot
from graph7ph.query import (
    CardCooccurrence,
    PilotNeighbourhood,
    card_classes,
    card_cooccurrence_subgraph,
    card_deck_counts,
    card_usage_subgraph,
    coverage,
    deck_examples,
    deck_points,
    land_cards,
    pilot_affinity_subgraph,
    pilot_classes,
    pilot_record,
    pilot_subgraph,
    run_query,
)

# Every hand-authored fixture declares a field size no cohort it builds can
# contradict, so the build's field-size correction (issue #140) leaves it alone
# and the placementNorms these tests craft stand as written.
_FIELD_SIZE = 500

# The fixture's three decks, by pilot display name and archetype (see conftest).
JORDAN_DECKS = {"BsegXnsDsEWxh-vNbUrn0w", "pkUbzmgN3UeqaWdYQYRgRg"}  # Jordan C, Grixis


def _decks_by_card(snapshot_dir):
    """Independent oracle: for each canon, the set of deck ids running it."""
    index = json.loads((snapshot_dir / "cards_index.json").read_text())
    canon = [c["canon"] for c in index["cards"]]
    decks = defaultdict(set)
    for deck_id, boards in index["decks"].items():
        for board in ("m", "s"):
            for i in boards[board]:
                decks[canon[i]].add(deck_id)
    return decks


def _same_board_cooccurrence(snapshot_dir, seed):
    """Independent oracle: for each other canon, the count of decks where it sits
    in the same board (Main or Side) as ``seed``. Cross-board pairs don't count."""
    index = json.loads((snapshot_dir / "cards_index.json").read_text())
    canon = [c["canon"] for c in index["cards"]]
    counts = Counter()
    for boards in index["decks"].values():
        partners = set()
        for key in ("m", "s"):
            cards = {canon[i] for i in boards[key]}
            if seed in cards:
                partners |= cards - {seed}
        for other in partners:
            counts[other] += 1
    return counts


def _archetype_fields(tag):
    """The four source fields carrying a deck's archetype.

    A ``tag`` of ``None`` writes a deck the classifier gave no engine tag, which
    is what an unclassified deck looks like upstream: it still has a macro, so it
    reaches the affinity query's archetype hop with nothing to bind there.

    A ``tag`` may also be a list, for a deck the classifier gave several engine
    tags at once. That is the modal shape upstream (2332 of 4591 real decks carry
    more than one), so a fixture of single-tag decks alone leaves the common case
    untested. The first tag is the primary and the weights split evenly, which is
    all any query under test reads them for.
    """
    if tag is None:
        return {
            "engineTags": [], "engineTagLabels": {},
            "primaryTag": "", "primaryTagWeights": {},
        }
    tags = [tag] if isinstance(tag, str) else list(tag)
    return {
        "engineTags": [f"engine:{t}" for t in tags],
        "engineTagLabels": {f"engine:{t}": t.title() for t in tags},
        "primaryTag": f"engine:{tags[0]}",
        "primaryTagWeights": {f"engine:{t}": 100 // len(tags) for t in tags},
    }


def _write_snapshot(tmp_path, decks, canons, lands=frozenset(), points=None):
    """Write a minimal hand-authored snapshot for a focused test.

    ``decks`` is a list of dicts: ``id``, ``tag`` (archetype, ``None`` for a deck
    the classifier left unclassified), ``norm``
    (placementNorm), and ``m`` / ``s`` (main / side canon lists). Optional
    ``macro`` and ``event`` keys override the defaults (``control`` / ``E``), and
    an optional ``name`` overrides the deck title, which is how a test plants a
    placement only the title records (the recovery is anchored to the title's start,
    so the default "<pilot> - <id>" shape can never carry one).
    ``canons`` is the card catalogue by name; ``lands`` names those typed as
    ``Lands`` (the rest default to ``Instants``). ``points`` prices the cards that
    cost anything, as ``{canon: (deck cost, companion cost)}``; everything else is
    free in both contexts, as most of the format is.
    """
    points = points or {}
    idx = {c: i for i, c in enumerate(canons)}
    (tmp_path / "decks.json").write_text(json.dumps([
        {
            # Title reads "<pilot> - <deck>" so the recovered display name is the
            # deck's ``pilot`` key, keeping hand-authored pilots distinct.
            "deckId": d["id"], "name": d.get("name", f"{d.get('pilot', 'p')} - {d['id']}"),
            "deckName": d["id"],
            "pilot": d.get("pilot", "p"), "event": d.get("event", "E"),
            "eventId": f"evt_{d['id']}", "eventType": "Tournament",
            # A ``norm`` of ``None`` is a deck the source scored nothing for, so it
            # carries no placement either: the build mints a norm from any placement
            # it can see, so a placement beside a null norm is no longer an unranked
            # deck anywhere in the record (issue #162).
            "placement": 1 if d["norm"] is not None else None,
            "eventSize": _FIELD_SIZE,
            "placementNorm": d["norm"], "createdAt": "2025-06-01T00:00:00+00:00",
            "colour": "colour:U",
            "macro": f"macro:{d.get('macro', 'control')}",
            **_archetype_fields(d["tag"]),
        }
        for d in decks
    ]))
    (tmp_path / "cards_index.json").write_text(json.dumps({
        "v": 2,
        "cards": [
            {"canon": c, "name": c.title(),
             "type": "Lands" if c in lands else "Instants", "manaCost": "{U}",
             "manaValue": 1.0, "reserved": False,
             "points": points.get(c, (0, 0))[0],
             "pointsCompanion": points.get(c, (0, 0))[1]}
            for c in canons
        ],
        "decks": {
            d["id"]: {"m": [idx[c] for c in d.get("m", [])],
                      "s": [idx[c] for c in d.get("s", [])]}
            for d in decks
        },
    }))


def test_pilot_subgraph_chains_events_decks_and_placements_not_cards(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)

    sub = pilot_subgraph(conn, "Jordan C")

    kinds = {n.kind: [] for n in sub.nodes}
    for n in sub.nodes:
        kinds[n.kind].append(n)

    # pilot -> event -> deck -> placement, no cards. The deck reads as its own
    # name ("Grixis"), free of the placement and pilot in the full title.
    assert [n.label for n in kinds["Pilot"]] == ["Jordan C"]
    assert {n.label for n in kinds["Event"]} == {"CFWAT25", "PogNov25"}
    assert [n.label for n in kinds["Deck"]] == ["Grixis", "Grixis"]
    assert {n.label for n in kinds["Placement"]} == {"5th", "12th"}
    assert "Card" not in kinds


def test_pilot_subgraph_edges_form_the_pilot_event_deck_placement_chain(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)

    sub = pilot_subgraph(conn, "Jordan C")

    by_label = {lbl: [e for e in sub.edges if e.label == lbl]
                for lbl in ("PLAYED_AT", "ENTERED", "PLACED")}
    kind = {n.id: n.kind for n in sub.nodes}

    # One link at each hop of the chain per deck, and each hop joins the right kinds.
    assert len(by_label["PLAYED_AT"]) == 2  # pilot -> event
    assert len(by_label["ENTERED"]) == 2    # event -> deck
    assert len(by_label["PLACED"]) == 2     # deck -> placement
    for e in by_label["PLAYED_AT"]:
        assert kind[e.source] == "Pilot" and kind[e.target] == "Event"
    for e in by_label["ENTERED"]:
        assert kind[e.source] == "Event" and kind[e.target] == "Deck"
    for e in by_label["PLACED"]:
        assert kind[e.source] == "Deck" and kind[e.target] == "Placement"
    assert not any(e.label.startswith("CONTAINS") for e in sub.edges)


def test_pilot_subgraph_labels_the_pilot_by_display_name(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)

    # Keyed on the upstream id (AmberTealViper), the pilot node reads as the
    # recovered display name (Tom S), never the pseudonym.
    sub = pilot_subgraph(conn, "AmberTealViper")

    assert [n.label for n in sub.nodes if n.kind == "Pilot"] == ["Tom S"]
    assert [n.id for n in sub.nodes if n.kind == "Pilot"] == ["pilot:AmberTealViper"]


def test_a_placement_the_project_decided_is_marked_apart_from_one_it_was_given(
    tmp_path, built_graph
):
    # Issue #199: the neighbourhood printed every rank the same way, so a placement
    # read off a deck title looked exactly like one the source counted. d1 is scored
    # by the source; d2 is not, and its title is the only witness to 3rd, which is
    # the `title-single` recovery. Only the decided one takes the mark.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "x", "norm": 0.5, "pilot": "p", "m": ["a"]},
            # A second event, since two decks of one pilot at one event is the
            # collision that mints a second career (ADR 0010) and would split "p".
            {"id": "d2", "tag": "x", "norm": None, "pilot": "p", "event": "F",
             "m": ["a"], "name": "3rd p - Grixis - F"},
        ],
        ["a"],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = pilot_subgraph(conn, "p")

    placements = {n.label for n in sub.nodes if n.kind == "Placement"}
    assert placements == {"1st", f"3rd{numfmt.IMPUTED_MARK}"}


def test_unknown_pilot_yields_empty_subgraph(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)

    sub = pilot_subgraph(conn, "Nobody At All")

    assert sub.nodes == []
    assert sub.edges == []


def test_pilot_head_to_head_shares_the_event_both_played(tmp_path, built_graph):
    # Two pilots met at one event (E): each ran their own deck there. The event
    # is the head-to-head hinge, one shared node both pilots reach, with each
    # pilot's own deck hanging under it.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "x", "norm": 0.0, "pilot": "p1", "event": "E", "m": ["a"]},
            {"id": "d2", "tag": "y", "norm": 0.0, "pilot": "p2", "event": "E", "m": ["a"]},
        ],
        ["a"],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = pilot_subgraph(conn, "p1", "p2")

    events = [n for n in sub.nodes if n.kind == "Event"]
    assert [n.id for n in events] == ["event:E"]  # one shared event, not two
    # Both pilots reach it, and both their decks hang off it.
    assert ("pilot:p1", "event:E", "PLAYED_AT") in [
        (e.source, e.target, e.label) for e in sub.edges
    ]
    assert ("pilot:p2", "event:E", "PLAYED_AT") in [
        (e.source, e.target, e.label) for e in sub.edges
    ]
    assert {n.id for n in sub.nodes if n.kind == "Deck"} == {"deck:d1", "deck:d2"}
    assert ("event:E", "deck:d1", "ENTERED") in [
        (e.source, e.target, e.label) for e in sub.edges
    ]
    assert ("event:E", "deck:d2", "ENTERED") in [
        (e.source, e.target, e.label) for e in sub.edges
    ]


def test_pilot_head_to_head_tags_each_node_with_its_player(tmp_path, built_graph):
    # So the render can colour each player's chain: every node a player owns
    # carries that player's id as its group, and the shared event they both
    # played stays ungrouped (neutral).
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "x", "norm": 0.0, "pilot": "p1", "event": "E", "m": ["a"]},
            {"id": "d2", "tag": "y", "norm": 0.0, "pilot": "p2", "event": "E", "m": ["a"]},
        ],
        ["a"],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = pilot_subgraph(conn, "p1", "p2")

    group = {n.id: n.group for n in sub.nodes}
    assert group["pilot:p1"] == "pilot:p1"
    assert group["pilot:p2"] == "pilot:p2"
    assert group["deck:d1"] == "pilot:p1"
    assert group["deck:d2"] == "pilot:p2"
    assert group["placement:d1"] == "pilot:p1"
    assert group["event:E"] is None  # both played it, so it belongs to neither


def test_pilot_single_neighbourhood_has_no_player_groups(tmp_path, snapshot_dir, built_graph):
    # One pilot has no second player to contrast, so every node stays ungrouped
    # (coloured by kind, not by player).
    conn = built_graph(tmp_path, snapshot_dir)

    sub = pilot_subgraph(conn, "Jordan C")

    assert all(n.group is None for n in sub.nodes)


def test_pilot_head_to_head_drops_events_only_one_pilot_played(tmp_path, built_graph):
    # The head-to-head is the overlap: an event only one pilot played is not a
    # meeting, so it and its deck are dropped. Only the shared event survives.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "x", "norm": 0.0, "pilot": "p1", "event": "solo1", "m": ["a"]},
            {"id": "d2", "tag": "x", "norm": 0.0, "pilot": "p1", "event": "shared", "m": ["a"]},
            {"id": "d3", "tag": "y", "norm": 0.0, "pilot": "p2", "event": "solo2", "m": ["a"]},
            {"id": "d4", "tag": "y", "norm": 0.0, "pilot": "p2", "event": "shared", "m": ["a"]},
        ],
        ["a"],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = pilot_subgraph(conn, "p1", "p2")

    assert {n.id for n in sub.nodes if n.kind == "Event"} == {"event:shared"}
    decks = {n.id for n in sub.nodes if n.kind == "Deck"}
    assert decks == {"deck:d2", "deck:d4"}  # the solo-event decks are gone
    # Both pilots still reach the one shared event.
    played = {(e.source, e.target) for e in sub.edges if e.label == "PLAYED_AT"}
    assert played == {("pilot:p1", "event:shared"), ("pilot:p2", "event:shared")}


def test_pilot_head_to_head_falls_back_to_one_pilot_when_second_is_empty(tmp_path, snapshot_dir, built_graph):
    # An empty second pilot is the ordinary neighbourhood: the two-arg call with
    # no second pilot matches the plain single-pilot call exactly.
    conn = built_graph(tmp_path, snapshot_dir)

    assert pilot_subgraph(conn, "Jordan C", "") == pilot_subgraph(conn, "Jordan C")


def test_card_usage_reads_adoption_rate_at_each_tier(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)
    decks_by_card = _decks_by_card(snapshot_dir)
    # A card in all three decks: it is 100% adopted everywhere it can be, so every
    # tier reads 100% and the card headlines 100% of the meta.
    canon = next(c for c, ds in decks_by_card.items() if len(ds) == 3)

    sub = card_usage_subgraph(conn, canon)

    # Each tier is a named node; the adoption percent rides the edge that reaches
    # it (card -%-> macro -%-> archetype).
    card = next(n for n in sub.nodes if n.kind == "Card")
    assert card.label.endswith("(100% of meta)")
    assert {n.label for n in sub.nodes if n.kind in ("Macro", "Archetype")} == {"tempo", "combo", "Grixis", "Storm"}
    # Everything here is 100% adopted, so every edge reads "100%".
    assert {e.label for e in sub.edges} == {"100%"}
    assert all(e.visible for e in sub.edges)
    # Every node is a default dot: a uniform size with its name beside it, never a
    # circle sized to fit the text.
    assert all(n.shape is None for n in sub.nodes)
    node_ids = {n.id for n in sub.nodes}
    for e in sub.edges:
        assert e.source in node_ids and e.target in node_ids


def test_card_usage_carries_each_tier_adoption_as_numbers(tmp_path, built_graph):
    # A percent is a rounded display of a ratio, and the ratio's base is what
    # says whether to trust it: 1 of 1 and 1 of 3 are both real, and only the
    # counts tell them apart. Every tier here has its own base, so a swapped
    # numerator and denominator, or one tier borrowing another's base, fails.
    #
    # `x` runs in 1 of Rakdos's 3 decks and Boros's only deck. Both archetypes
    # are aggro, so aggro is 2 of 4; the meta is 10 decks, so the card is 2 of 10.
    _write_snapshot(
        tmp_path,
        [
            {"id": "r1", "tag": "rakdos", "norm": 0.0, "macro": "aggro", "m": ["x"]},
            {"id": "r2", "tag": "rakdos", "norm": 0.0, "macro": "aggro", "m": ["pad1"]},
            {"id": "r3", "tag": "rakdos", "norm": 0.0, "macro": "aggro", "m": ["pad2"]},
            # Its own pilot: a distinct registration that also runs x, not a
            # duplicate of r1 (same card list) the build would collapse.
            {"id": "b1", "tag": "boros", "norm": 0.0, "macro": "aggro", "pilot": "p2", "m": ["x"]},
        ]
        + [
            {"id": f"c{i}", "tag": "azorius", "norm": 0.0, "macro": "control", "m": [f"pad{i}"]}
            for i in range(3, 9)
        ],
        ["x", "pad1", "pad2", *(f"pad{i}" for i in range(3, 9))],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = card_usage_subgraph(conn, "x")

    # The card's meta play-rate: 2 of the 10 decks, no longer only readable out
    # of the "(20% of meta)" label it is welded into.
    card = next(n for n in sub.nodes if n.kind == "Card")
    assert (card.decks, card.total_decks) == (2, 10)
    assert card.label == "X (20% of meta)"

    counts = {(e.source, e.target): (e.decks, e.total_decks) for e in sub.edges}
    labels = {(e.source, e.target): e.label for e in sub.edges}
    # Aggro: 2 of its 4 decks run the card. Each archetype keeps its own base.
    assert counts[("card:x", "macro:aggro")] == (2, 4)
    assert counts[("macro:aggro", "arch:rakdos")] == (1, 3)
    assert counts[("macro:aggro", "arch:boros")] == (1, 1)
    # The labels are untouched, and 33% is a rounding the counts survive.
    assert labels[("card:x", "macro:aggro")] == "50%"
    assert labels[("macro:aggro", "arch:rakdos")] == "33%"
    assert labels[("macro:aggro", "arch:boros")] == "100%"


def test_card_usage_writes_its_rates_as_every_share_is_written(tmp_path, built_graph):
    # Issue #399: the graph's labels follow the one share rule in numfmt, so a card
    # in 1 of 170 decks reads its real 0.59%, not a whole "1%" (nor the "<1%" the
    # labels once wrote under half a percent) that a tile beside it contradicts.
    _write_snapshot(
        tmp_path,
        [{"id": "d0", "tag": "rakdos", "norm": 0.0, "macro": "aggro", "pilot": "p0", "m": ["x"]}]
        + [
            {"id": f"d{i}", "tag": "rakdos", "norm": 0.0, "macro": "aggro",
             "pilot": f"p{i}", "m": [f"pad{i}"]}
            for i in range(1, 170)
        ],
        ["x", *(f"pad{i}" for i in range(1, 170))],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = card_usage_subgraph(conn, "x")

    card = next(n for n in sub.nodes if n.kind == "Card")
    assert card.label == "X (0.59% of meta)"
    assert {e.label for e in sub.edges} == {"0.59%"}


def test_card_usage_orders_its_archetypes_at_the_resolution_its_labels_are_written(
        tmp_path, built_graph):
    # Issue #399: a label under 1% keeps two decimals, so the order keys on the
    # share as written. 2 of Small's 250 decks (0.8%) is drawn ahead of 7 of Big's
    # 1,000 (0.7%), where a whole-percent key ties them at 1 and the larger Big
    # goes first under a label that reads lower.
    decks = [{"id": f"s{i}", "tag": "small", "norm": 0.0, "macro": "aggro",
              "pilot": f"ps{i}", "m": ["x" if i < 2 else f"pads{i}"]} for i in range(250)]
    decks += [{"id": f"b{i}", "tag": "big", "norm": 0.0, "macro": "aggro",
               "pilot": f"pb{i}", "m": ["x" if i < 7 else f"padb{i}"]} for i in range(1000)]
    _write_snapshot(tmp_path, decks, ["x", *(c for d in decks for c in d["m"] if c != "x")])
    conn = built_graph(tmp_path, tmp_path)

    sub = card_usage_subgraph(conn, "x")

    drawn = [(e.target, e.label) for e in sub.edges if e.source == "macro:aggro"]
    assert drawn == [("arch:small", "0.8%"), ("arch:big", "0.7%")]


def test_card_usage_counts_only_the_decks_an_archetype_is_primary_of(tmp_path, built_graph):
    # An adoption rate names one archetype, so both its terms count that
    # archetype's own decks and not the decks that merely carry its tag beside a
    # stronger one (ADR 0023). Both terms are wrong under the wider reading, and
    # in opposite directions, so a fixture that moved only one of them would let
    # the other stay wide.
    #
    # Storm is the primary of `d1` alone. `d2` and `d3` are Grixis decks carrying
    # Storm as a secondary at weight 50, well inside the real tail. Storm is
    # therefore 1 of 1 decks, not 2 of 3: `d2` inflates the numerator by running
    # the card, `d3` inflates only the denominator by not.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "storm", "norm": 0.0, "m": ["x"]},
            {"id": "d2", "tag": ["grixis", "storm"], "norm": 0.0, "m": ["x", "pad1"]},
            {"id": "d3", "tag": ["grixis", "storm"], "norm": 0.0, "m": ["pad2"]},
            {"id": "d4", "tag": "grixis", "norm": 0.0, "m": ["pad3"]},
        ],
        ["x", "pad1", "pad2", "pad3"],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = card_usage_subgraph(conn, "x")

    counts = {(e.source, e.target): (e.decks, e.total_decks) for e in sub.edges}
    labels = {(e.source, e.target): e.label for e in sub.edges}
    # Storm's own single deck runs the card: 1 of 1, not 2 of 3.
    assert counts[("macro:control", "arch:storm")] == (1, 1)
    assert labels[("macro:control", "arch:storm")] == "100%"
    # Grixis is the control: it is the primary of three decks either way, so a
    # rate that was already reading its own decks does not move.
    assert counts[("macro:control", "arch:grixis")] == (1, 3)
    # The macro and meta tiers count decks rather than tags, so neither moves.
    card = next(n for n in sub.nodes if n.kind == "Card")
    assert (card.decks, card.total_decks) == (2, 4)
    assert counts[("card:x", "macro:control")] == (2, 4)


def test_card_usage_hangs_an_archetype_under_the_macro_of_its_own_decks(tmp_path, built_graph):
    # The grouping macro is chosen from the archetype's card-running decks, so it
    # has to read the same decks the rate above it does (ADR 0023). Leaving this
    # one query wide while the two rates narrow splits the population inside a
    # single function, which is the defect rather than a smaller version of it.
    #
    # Storm is the primary of `d1` alone, under control. `d2` and `d3` are aggro
    # Grixis decks carrying Storm as a secondary, and both run the card, so the
    # wider reading outvotes `d1` two to one and hangs Storm under aggro: a
    # grouping decided entirely by decks whose engine is Grixis.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "storm", "norm": 0.0, "macro": "control", "m": ["x"]},
            {"id": "d2", "tag": ["grixis", "storm"], "norm": 0.0, "macro": "aggro", "m": ["x", "pad1"]},
            {"id": "d3", "tag": ["grixis", "storm"], "norm": 0.0, "macro": "aggro", "m": ["x", "pad2"]},
        ],
        ["x", "pad1", "pad2"],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = card_usage_subgraph(conn, "x")

    parents = {e.target: e.source for e in sub.edges if e.target.startswith("arch:")}
    assert parents == {"arch:storm": "macro:control", "arch:grixis": "macro:aggro"}
    # Both macros are therefore drawn. Under the wider reading control has no
    # archetype to hold and never reaches the graph at all.
    assert {n.id for n in sub.nodes if n.kind == "Macro"} == {"macro:control", "macro:aggro"}


def test_card_usage_adoption_falls_when_a_card_is_only_in_some_decks(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)
    # A card in both of Jordan's Grixis lists (tempo) but not Tom's Storm: 100%
    # adopted in Grixis, absent from Storm, so Storm/combo never appear.
    decks_by_card = _decks_by_card(snapshot_dir)
    canon = next(c for c, ds in decks_by_card.items() if ds == JORDAN_DECKS)

    sub = card_usage_subgraph(conn, canon)

    # Only Grixis/tempo appear; each is a named node, the percent rides its edge.
    assert {n.label for n in sub.nodes if n.kind in ("Macro", "Archetype")} == {"tempo", "Grixis"}
    assert {e.label for e in sub.edges} == {"100%"}


def test_card_usage_board_scopes_which_decks_count(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)
    # cori-steel cutter sits in the main of Jordan's two tempo Grixis decks and
    # the side of Tom's combo Storm deck, so the board selects which archetype
    # shows: main -> Grixis only, side -> Storm only, unset -> both.
    canon = "cori-steel cutter"

    def archetypes(board):
        sub = card_usage_subgraph(conn, canon, board)
        return {n.label for n in sub.nodes if n.kind == "Archetype"}

    # Adoption is 100% wherever it appears; the board decides where that is.
    assert archetypes(None) == {"Grixis", "Storm"}
    assert archetypes("Main") == {"Grixis"}
    assert archetypes("Side") == {"Storm"}


def test_card_usage_of_unknown_card_is_empty(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)

    sub = card_usage_subgraph(conn, "not a real card")

    assert sub.nodes == []
    assert sub.edges == []


def test_cooccurrence_counts_only_same_board_pairings(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)
    decks_by_card = _decks_by_card(snapshot_dir)
    # A card in Jordan's two (identical) Grixis lists and no storm list.
    canon = next(c for c, ds in decks_by_card.items() if ds == JORDAN_DECKS)

    sub = card_cooccurrence_subgraph(conn, canon, top_n=200)

    # Neighbours match the same-board oracle: every card in the seed's board
    # across a Jordan list, never a cross-board partner. Each edge is labelled
    # with the co-occurrence rate: the percent of the seed's decks that run it.
    oracle = _same_board_cooccurrence(snapshot_dir, canon)
    seed_decks = len(decks_by_card[canon])
    assert oracle  # the seed does have same-board partners in the fixture
    neighbours = {n.id for n in sub.nodes if n.kind == "Card"} - {f"card:{canon}"}
    assert neighbours == {f"card:{c}" for c in oracle}
    assert all(e.source == f"card:{canon}" for e in sub.edges)
    for e in sub.edges:
        shared = oracle[e.target.removeprefix("card:")]
        assert e.label == f"{round(100 * shared / seed_decks)}%"


def test_cooccurrence_ignores_main_versus_side_pairings(tmp_path, built_graph):
    # One deck: A and B in the main, C in the side. A pairs with B (same board)
    # but not C, whose only overlap with A is main-versus-side.
    _write_snapshot(
        tmp_path,
        [{"id": "d1", "tag": "x", "norm": 0.0, "m": ["a", "b"], "s": ["c"]}],
        ["a", "b", "c"],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = card_cooccurrence_subgraph(conn, "a")

    neighbours = {n.label for n in sub.nodes if n.kind == "Card"} - {"A"}
    assert neighbours == {"B"}


def test_cooccurrence_keeps_the_top_n_by_rate_and_labels_the_percent(tmp_path, built_graph):
    # Seed "a" runs in four decks; partners co-occur at descending rates.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "x", "norm": 0.0, "m": ["a", "b", "c", "d", "e"]},
            {"id": "d2", "tag": "x", "norm": 0.0, "m": ["a", "b", "c", "d"]},
            {"id": "d3", "tag": "x", "norm": 0.0, "m": ["a", "b", "c"]},
            {"id": "d4", "tag": "x", "norm": 0.0, "m": ["a", "b"]},
        ],
        ["a", "b", "c", "d", "e"],
    )
    conn = built_graph(tmp_path, tmp_path)

    # Top 2 by rate keeps only the two strongest partners (b at 100%, c at 75%),
    # each labelled with the percent of the seed's four decks that run it.
    sub = card_cooccurrence_subgraph(conn, "a", top_n=2)
    labels = {e.target.removeprefix("card:"): e.label for e in sub.edges}
    assert labels == {"b": "100%", "c": "75%"}

    # A wider limit keeps the rest, still labelled by rate; a present-but-tiny
    # partner reads its true low rate rather than being dropped.
    full = card_cooccurrence_subgraph(conn, "a", top_n=50)
    labels = {e.target.removeprefix("card:"): e.label for e in full.edges}
    assert labels == {"b": "100%", "c": "75%", "d": "50%", "e": "25%"}

    # The percent is a rounded display of a ratio, so both of its terms survive
    # as numbers: a consumer reads the count and the base it is a share of
    # rather than parsing "75%" back into an approximation of them.
    counts = {
        e.target.removeprefix("card:"): (e.decks, e.total_decks)
        for e in full.edges
    }
    assert counts == {"b": (4, 4), "c": (3, 4), "d": (2, 4), "e": (1, 4)}


def test_cooccurrence_two_seeds_carry_the_intersection_counts_as_numbers(tmp_path, built_graph):
    conn = _cooccur_fixture(tmp_path, built_graph)

    sub = card_cooccurrence_subgraph(conn, "a", "b", top_n=50)
    hub = next(n for n in sub.nodes if n.kind == "Intersection")
    counts = {(e.source, e.target): (e.decks, e.total_decks) for e in sub.edges}

    # The hub's deck count is the denominator every percent below it is read
    # against, so it is a number and not only the "Both · 1 decks" label.
    assert hub.decks == 1
    # Each seed's share of its own decks that fall in the intersection, and the
    # shared card's count out of the both-decks base.
    assert counts[("card:a", hub.id)] == (1, 2)
    assert counts[("card:b", hub.id)] == (1, 2)
    assert counts[(hub.id, "card:x")] == (1, 1)


def _cooccur_fixture(tmp_path, built_graph):
    # Only d1 runs both a and b, and x with them; y sits in an a-only deck, z in a
    # b-only deck, so neither is shared by both. Every card is in the main board.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "x", "norm": 0.0, "m": ["a", "b", "x"]},
            {"id": "d2", "tag": "x", "norm": 0.0, "m": ["a", "y"]},
            {"id": "d3", "tag": "x", "norm": 0.0, "m": ["b", "z"]},
        ],
        ["a", "b", "x", "y", "z"],
    )
    return built_graph(tmp_path, tmp_path)


def test_cooccurrence_two_seeds_hang_shared_cards_off_an_intersection_hub(tmp_path, built_graph):
    conn = _cooccur_fixture(tmp_path, built_graph)

    sub = card_cooccurrence_subgraph(conn, "a", "b", top_n=50)
    hub = next(n for n in sub.nodes if n.kind == "Intersection")
    edges = {(e.source, e.target): e.label for e in sub.edges}

    # Only x lives in a deck running both a and b, so only x is kept, hung off the
    # intersection hub with its double rate (100% of the one shared deck). Each
    # seed links to the hub with the fraction of its decks in the intersection
    # (50% of a's two decks, 50% of b's). y and z are dropped.
    assert edges == {
        ("card:a", hub.id): "50%",
        ("card:b", hub.id): "50%",
        (hub.id, "card:x"): "100%",
    }
    assert hub.label == "Both · 1 decks"


def test_cooccurrence_second_seed_is_a_target_not_a_partner_node(tmp_path, built_graph):
    conn = _cooccur_fixture(tmp_path, built_graph)

    sub = card_cooccurrence_subgraph(conn, "a", "b", top_n=50)
    groups = {n.id: n.group for n in sub.nodes}

    # The two seeds carry distinct colour groups; every shared card shares one
    # group, so targets and shared cards read apart. The hub is its own kind, not
    # a card. y and z are not shared by both seeds, so they are not drawn at all.
    assert groups["card:a"] != groups["card:b"]
    assert groups["card:a"] != "cooccur" and groups["card:b"] != "cooccur"
    assert groups["card:x"] == "cooccur"
    assert next(n for n in sub.nodes if n.kind == "Intersection").group is None
    assert "card:y" not in groups and "card:z" not in groups


def test_cooccurrence_two_seeds_line_up_shared_cards_right_of_the_hub(tmp_path, built_graph):
    conn = _cooccur_fixture(tmp_path, built_graph)

    sub = card_cooccurrence_subgraph(conn, "a", "b", top_n=50)
    pin = {n.id: n.pin for n in sub.nodes}
    hub = next(n for n in sub.nodes if n.kind == "Intersection")

    # Everything is pinned. The seeds sit left of the hub, which sits left of the
    # shared-card column, so the graph reads left-to-right into a lined-up list.
    assert all(p is not None for p in pin.values())
    assert pin["card:a"][0] == pin["card:b"][0] < pin[hub.id][0] < pin["card:x"][0]


def test_cooccurrence_drop_lands_excludes_land_cards_in_both_views(tmp_path, built_graph):
    # fetch is a land; bolt is not. Both share every both-deck with the seeds.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "x", "norm": 0.0, "m": ["a", "b", "fetch", "bolt"]},
            {"id": "d2", "tag": "x", "norm": 0.0, "m": ["a", "b", "fetch"]},
            {"id": "d3", "tag": "x", "norm": 0.0, "m": ["a", "b", "bolt"]},
        ],
        ["a", "b", "fetch", "bolt"],
        lands={"fetch"},
    )
    conn = built_graph(tmp_path, tmp_path)

    # Two-seed: the land is dropped, leaving the non-land package.
    kept = {n.id for n in card_cooccurrence_subgraph(conn, "a", "b", drop_lands=True).nodes
            if n.group == "cooccur"}
    assert kept == {"card:bolt"}
    # Unfiltered, the land is kept.
    unfiltered = {n.id for n in card_cooccurrence_subgraph(conn, "a", "b").nodes
                  if n.group == "cooccur"}
    assert unfiltered == {"card:bolt", "card:fetch"}
    # The single-seed path honours the filter too.
    solo = card_cooccurrence_subgraph(conn, "a", drop_lands=True)
    assert all(n.id != "card:fetch" for n in solo.nodes)


def test_cooccurrence_two_seeds_that_never_share_a_deck_show_no_hub(tmp_path, built_graph):
    # a and b never appear in the same deck, so the intersection is empty.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "x", "norm": 0.0, "m": ["a", "x"]},
            {"id": "d2", "tag": "x", "norm": 0.0, "m": ["b", "y"]},
        ],
        ["a", "b", "x", "y"],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = card_cooccurrence_subgraph(conn, "a", "b")

    # Two disconnected seeds, no empty "Both · 0 decks" hub and no edges.
    assert {n.id for n in sub.nodes} == {"card:a", "card:b"}
    assert not any(n.kind == "Intersection" for n in sub.nodes)
    assert sub.edges == []


def test_cooccurrence_single_seed_is_not_pinned(tmp_path, built_graph):
    conn = _cooccur_fixture(tmp_path, built_graph)

    # One seed keeps the physics layout (no fixed positions); pinning is only for
    # separating the two-seed hubs.
    sub = card_cooccurrence_subgraph(conn, "a", top_n=50)
    assert all(n.pin is None for n in sub.nodes)


def test_cooccurrence_two_seeds_rank_shared_cards_by_the_double_rate(tmp_path, built_graph):
    # Decks d1-d3 run both a and b; d4/d5 run only one. Among the both-decks, x
    # appears in two, y and z in one each; q and w never share a both-deck.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "x", "norm": 0.0, "m": ["a", "b", "x", "y"]},
            {"id": "d2", "tag": "x", "norm": 0.0, "m": ["a", "b", "x"]},
            {"id": "d3", "tag": "x", "norm": 0.0, "m": ["a", "b", "z"]},
            {"id": "d4", "tag": "x", "norm": 0.0, "m": ["a", "q"]},
            {"id": "d5", "tag": "x", "norm": 0.0, "m": ["b", "w"]},
        ],
        ["a", "b", "x", "y", "z", "q", "w"],
    )
    conn = built_graph(tmp_path, tmp_path)

    # Three decks run both seeds. Ranked by that double rate, x (2/3) leads, then
    # y and z tie (1/3, y first by name); top_n=2 keeps x and y. z is cut, and q
    # and w never appear (they share no both-deck).
    sub = card_cooccurrence_subgraph(conn, "a", "b", top_n=2)
    partners = {n.id for n in sub.nodes if n.group == "cooccur"}
    assert partners == {"card:x", "card:y"}

    hub = next(n for n in sub.nodes if n.kind == "Intersection")
    labels = {(e.source, e.target): e.label for e in sub.edges}
    assert labels[(hub.id, "card:x")] == "67%"  # 2 of the 3 both-decks
    assert labels[(hub.id, "card:y")] == "33%"  # 1 of the 3

    # The stronger card sits higher up the column (smaller y) than the weaker one.
    pin = {n.id: n.pin for n in sub.nodes}
    assert pin["card:x"][0] == pin["card:y"][0]
    assert pin["card:x"][1] < pin["card:y"][1]


def test_pilot_affinity_tiers_pilot_macro_archetype_by_event_count(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)

    # Jordan is a Grixis specialist: both decks are tempo/Grixis, played at two
    # different events (CFWAT25, PogNov25). The macro sits between the pilot and
    # the archetype, and both tiers count the same two events.
    sub = pilot_affinity_subgraph(conn, "Jordan C")

    assert [n.label for n in sub.nodes if n.kind == "Pilot"] == ["Jordan C"]
    assert [(n.label, n.weight) for n in sub.nodes if n.kind == "Macro"] == [("tempo", 2)]
    assert [(n.label, n.weight) for n in sub.nodes if n.kind == "Archetype"] == [("Grixis", 2)]
    # pilot -> macro -> archetype, every edge labelled by the event count.
    assert [(e.source, e.target, e.label) for e in sub.edges] == [
        ("pilot:Jordan C", "macro:tempo", "PLAYS:2"),
        ("macro:tempo", "arch:grixis", "PLAYS:2"),
    ]


def test_pilot_affinity_counts_distinct_events_not_decks(tmp_path, built_graph):
    # One pilot, three decks of one macro/archetype, all at the same event. The
    # affinity is one event, not three decks: it measures showing up, not how
    # many variants were entered on the day. Both tiers see one event.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "x", "norm": 0.0, "m": ["a"]},
            {"id": "d2", "tag": "x", "norm": 0.0, "m": ["a"]},
            {"id": "d3", "tag": "x", "norm": 0.0, "m": ["a"]},
        ],
        ["a"],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = pilot_affinity_subgraph(conn, "p")

    assert [n.weight for n in sub.nodes if n.kind == "Macro"] == [1]
    assert [n.weight for n in sub.nodes if n.kind == "Archetype"] == [1]
    assert [e.label for e in sub.edges] == ["PLAYS:1", "PLAYS:1"]


def test_pilot_affinity_shares_one_archetype_node_across_macros(tmp_path, built_graph):
    # A generalist: Rakdos played as both aggro (event E1) and midrange (E2),
    # plus a Boros aggro list (E3). The archetype an already-seen name reappears
    # under is one shared node with an edge from each macro, sized by its events
    # across both; each macro edge carries only that macro's events.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "rakdos", "norm": 0.0, "macro": "aggro", "event": "E1", "m": ["a"]},
            {"id": "d2", "tag": "rakdos", "norm": 0.0, "macro": "midrange", "event": "E2", "m": ["a"]},
            {"id": "d3", "tag": "boros", "norm": 0.0, "macro": "aggro", "event": "E3", "m": ["a"]},
        ],
        ["a"],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = pilot_affinity_subgraph(conn, "p")

    # Rakdos is one node (not one per macro), weighted by its two events.
    rakdos = [n for n in sub.nodes if n.kind == "Archetype" and n.label == "Rakdos"]
    assert len(rakdos) == 1 and rakdos[0].weight == 2
    macros = {n.label: n.weight for n in sub.nodes if n.kind == "Macro"}
    assert macros == {"aggro": 2, "midrange": 1}
    edges = {(e.source, e.target): e.label for e in sub.edges}
    assert edges[("macro:aggro", "arch:rakdos")] == "PLAYS:1"
    assert edges[("macro:midrange", "arch:rakdos")] == "PLAYS:1"
    assert edges[("macro:aggro", "arch:boros")] == "PLAYS:1"


def test_pilot_affinity_reads_a_multi_tag_deck_as_its_primary_only(tmp_path, built_graph):
    # One deck carrying two archetypes under one macro, the modal shape in the
    # real data (2332 of 4591 decks) and one no other affinity fixture has: every
    # other one gives a deck a single tag, so nothing else pins which of a deck's
    # tags the affinity view is willing to credit the pilot with.
    #
    # `d1` is Storm primary and Grixis secondary at E1, `d2` is Storm alone at E2.
    # Grixis is drawn nowhere: an archetype the pilot was partly committed to on
    # one deck is not an archetype they play (ADR 0023, ADR 0020). Storm is both
    # events, so the macro's children sum to the macro rather than over-covering
    # it, which is what one primary per deck buys.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": ["storm", "grixis"], "norm": 0.0, "event": "E1", "m": ["a"]},
            {"id": "d2", "tag": "storm", "norm": 0.0, "event": "E2", "m": ["a"]},
        ],
        ["a"],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = pilot_affinity_subgraph(conn, "p")

    macro = next(n for n in sub.nodes if n.kind == "Macro")
    assert (macro.id, macro.weight) == ("macro:control", 2)
    children = {
        e.target: e.events for e in sub.edges if e.source == "macro:control"
    }
    assert children == {"arch:storm": 2}
    # The secondary tag reaches neither the edges nor the nodes, so a reader
    # cannot find Grixis on this pilot at all.
    assert "arch:grixis" not in {n.id for n in sub.nodes}
    # The all-tag reading let a macro's children total 1.85x their parent over
    # 1144 of 1904 real rows (ADR 0014); with one primary per deck that is 0 of
    # 1907. Not a structural guarantee, since two decks a pilot entered at one
    # event under one macro can still carry different primaries, but nothing on
    # this artifact does. The tree drawing invites the reader to add the children
    # up, so the sum is asserted rather than left implicit.
    assert sum(children.values()) <= macro.weight


def test_pilot_affinity_uses_display_name_and_counts_one_deck(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)

    # Keyed on the upstream id, labelled by display name (Tom S).
    sub = pilot_affinity_subgraph(conn, "AmberTealViper")

    assert [n.label for n in sub.nodes if n.kind == "Pilot"] == ["Tom S"]
    assert [(e.source, e.target, e.label) for e in sub.edges] == [
        ("pilot:AmberTealViper", "macro:combo", "PLAYS:1"),
        ("macro:combo", "arch:storm", "PLAYS:1"),
    ]


def test_pilot_affinity_carries_its_event_counts_as_numbers(tmp_path, built_graph):
    # "PLAYS:1" is display text. The count behind it survives as a number, so
    # reading a pilot's affinity never means parsing a label. The generalist
    # fixture distinguishes the three tiers: aggro's 2 events, Rakdos's 2 across
    # both macros, and 1 on each macro->archetype edge.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "rakdos", "norm": 0.0, "macro": "aggro", "event": "E1", "m": ["a"]},
            {"id": "d2", "tag": "rakdos", "norm": 0.0, "macro": "midrange", "event": "E2", "m": ["a"]},
            {"id": "d3", "tag": "boros", "norm": 0.0, "macro": "aggro", "event": "E3", "m": ["a"]},
        ],
        ["a"],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = pilot_affinity_subgraph(conn, "p")

    events = {(e.source, e.target): e.events for e in sub.edges}
    assert events[("pilot:p", "macro:aggro")] == 2
    assert events[("pilot:p", "macro:midrange")] == 1
    assert events[("macro:aggro", "arch:rakdos")] == 1
    # The node weight is already a number, so the whole tier is readable without
    # touching a label.
    assert {n.label: n.weight for n in sub.nodes if n.kind == "Archetype"} == {
        "Rakdos": 2,
        "Boros": 1,
    }


def test_pilot_affinity_keeps_a_pilot_whose_decks_carry_no_archetype(tmp_path, built_graph):
    # The query chains OPTIONAL MATCHes, so a deck with a macro but no archetype
    # comes back as a bound pilot and macro with a null archetype column. That
    # null row must read as "this pilot plays control, unclassified" rather than
    # as no play at all: the macro tier is still an answer even where the
    # archetype tier is empty.
    _write_snapshot(
        tmp_path,
        [{"id": "d1", "tag": None, "norm": 0.0, "macro": "control", "event": "E1", "m": ["a"]}],
        ["a"],
    )
    conn = built_graph(tmp_path, tmp_path)

    sub = pilot_affinity_subgraph(conn, "p")

    assert [(n.id, n.kind, n.weight) for n in sub.nodes] == [
        ("pilot:p", "Pilot", None),
        ("macro:control", "Macro", 1),
    ]
    assert [(e.source, e.target, e.events) for e in sub.edges] == [
        ("pilot:p", "macro:control", 1),
    ]


def test_pilot_affinity_of_a_pilot_with_no_decks_is_the_pilot_alone(tmp_path, snapshot_dir):
    # The far end of the same chain: every OPTIONAL MATCH binds null, so only the
    # opening MATCH has anything. The pilot is known and answers with an empty
    # affinity, which is a different claim from the unknown pilot below (who
    # yields nothing at all) and must not collapse into it.
    #
    # The lone test that plants a node rather than building one, so it opens its
    # own writer instead of taking the read-only `built_graph`.
    artifact = tmp_path / "graph"
    build_graph(load_snapshot(snapshot_dir), artifact)

    with open_for_writing(artifact) as conn:
        conn.execute(
            "CREATE (:Pilot {pilot: 'ghost', displayName: 'Ghost', lowConfidence: false})"
        )

        sub = pilot_affinity_subgraph(conn, "ghost")

    assert [(n.id, n.label, n.kind) for n in sub.nodes] == [("pilot:ghost", "Ghost", "Pilot")]
    assert sub.edges == []


def test_pilot_affinity_draws_the_deck_rows_own_record_and_nests_parts_in_wholes(live_graph):
    # Two claims over every pilot on the live artifact, checked in one pass
    # because each needs the same 1086 subgraphs.
    #
    # First, the drawing is the record: the parent macros of every archetype node
    # equal the (pilot, primary archetype, macro) triples read straight off the
    # deck rows (ADR 0023), with no pilot_affinity_subgraph in the derivation.
    # The expectation comes from the rows rather than from a count pinned off a
    # previous run, because a pinned count has to be regraded whenever the
    # behaviour intentionally changes, and regrading it by running the changed
    # code turns the guard into a transcript of whatever the code now does. A
    # query that re-widened to every tag, or emptied, now disagrees with the
    # graph's own rows rather than with a number nobody can re-derive.
    #
    # Second, nesting: an archetype under a single macro is never drawn larger
    # than it. Both tiers count distinct events, and the archetype's events under
    # its only parent are a subset of that parent's, so a violation means one
    # tier changed unit. A later change that sized either tier by decks rather
    # than events would break it silently: an archetype counted by decks against
    # a macro counted by events inverts the moment a pilot enters two variants on
    # one day, and nothing would raise. On this artifact the nesting case is 2349
    # of the 2543 drawn archetype nodes; the rest sit under two or more macros
    # and are legitimately larger than any one of them.
    expected = defaultdict(set)
    for pilot, tag, macro in rows(live_graph.execute(
        """MATCH (p:Pilot)<-[:PILOTED_BY]-(d:Deck)-[:HAS_MACRO]->(m:`Macro`),
                 (d)-[:HAS_ARCHETYPE {isPrimary: true}]->(a:Archetype)
           RETURN p.pilot, a.tag, m.name"""
    )):
        expected[(pilot, tag)].add(macro)
    # The nesting case has to exist for the invariant to be checked over
    # anything: an expectation this derivation left empty would let both claims
    # pass vacuously.
    assert any(len(macros) == 1 for macros in expected.values())

    drawn = {}
    inversions = []
    for row in rows(live_graph.execute("MATCH (p:Pilot) RETURN p.pilot")):
        sub = pilot_affinity_subgraph(live_graph, row[0])
        weights = {n.id: n.weight for n in sub.nodes}
        parents = defaultdict(set)
        for edge in sub.edges:
            if edge.source.startswith("macro:"):
                parents[edge.target].add(edge.source)
        for archetype, macros in parents.items():
            drawn[(row[0], archetype.removeprefix("arch:"))] = {
                m.removeprefix("macro:") for m in macros
            }
            if len(macros) == 1:
                (macro,) = macros
                if weights[archetype] > weights[macro]:
                    inversions.append((row[0], archetype, macro))

    assert drawn == expected
    assert inversions == []


def test_pilot_affinity_of_unknown_pilot_is_empty(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)

    sub = pilot_affinity_subgraph(conn, "Nobody At All")

    assert sub.nodes == []
    assert sub.edges == []


def test_run_query_dispatches_a_spec_to_its_query(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)

    # The single spec -> subgraph seam routes to the right query function; the
    # oracle is the function called directly with the spec's parameters.
    assert run_query(conn, PilotNeighbourhood("Jordan C")) == pilot_subgraph(
        conn, "Jordan C"
    )
    # The optional second pilot rides the same spec through to the query.
    assert run_query(
        conn, PilotNeighbourhood("Jordan C", "AmberTealViper")
    ) == pilot_subgraph(conn, "Jordan C", "AmberTealViper")


def test_run_query_passes_spec_parameters_through(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)
    decks_by_card = _decks_by_card(snapshot_dir)
    canon = next(c for c, ds in decks_by_card.items() if ds == JORDAN_DECKS)

    assert run_query(conn, CardCooccurrence(canon, top_n=25)) == (
        card_cooccurrence_subgraph(conn, canon, top_n=25)
    )


# Five macros that adopt the seed card at exactly the same rate, so nothing but
# the tie-break decides their order. Named in alphabetical order.
_TIED_MACROS = ["aggro", "combo", "control", "midrange", "ramp"]


def _tied_macro_snapshot(path):
    """A snapshot where five macros each run the seed card in 1 of their 2 decks."""
    path.mkdir(parents=True)
    decks = []
    for macro in _TIED_MACROS:
        for i in (0, 1):
            decks.append({
                "deckId": f"{macro}{i}", "name": f"{macro}{i}", "deckName": "n",
                "pilot": f"p{macro}{i}", "event": "NYE", "eventId": "evt_1",
                "eventType": "Tournament", "eventSize": _FIELD_SIZE, "placement": 1, "placementNorm": 0.5,
                "createdAt": "2026-01-01T00:00:00+00:00", "colour": "colour:U",
                "macro": f"macro:{macro}", "engineTags": [f"engine:{macro}_arch"],
                "engineTagLabels": {f"engine:{macro}_arch": macro.title()},
                "primaryTag": f"engine:{macro}_arch",
                "primaryTagWeights": {f"engine:{macro}_arch": 1},
            })
    (path / "decks.json").write_text(json.dumps(decks))
    (path / "cards_index.json").write_text(json.dumps({
        "v": 2,
        "cards": [
            {"canon": "seed", "name": "Seed", "type": "Instants", "manaCost": None,
             "manaValue": 1.0, "reserved": False, "points": 0,
             "pointsCompanion": 0},
            {"canon": "filler", "name": "Filler", "type": "Lands", "manaCost": None,
             "manaValue": 0.0, "reserved": False, "points": 0,
             "pointsCompanion": 0},
        ],
        # Only the first deck of each macro runs the seed, so every macro adopts
        # it at 1 of 2 decks and all five percentages are identical.
        "decks": {
            f"{macro}{i}": {"m": [0, 1] if i == 0 else [1], "s": []}
            for macro in _TIED_MACROS
            for i in (0, 1)
        },
    }))


def _tied_archetype_snapshot(path):
    """Three archetype tags sharing one display name, one deck each running the seed.

    Registered in reverse tag order, so a sort that fails to break the tie keeps
    the order the rows arrived in rather than the order the tags demand.
    """
    path.mkdir(parents=True)
    tags = ["c_tag", "b_tag", "a_tag"]
    decks = []
    for tag in tags:
        for i in (0, 1):
            decks.append({
                "deckId": f"{tag}{i}", "name": f"{tag}{i}", "deckName": "n",
                "pilot": f"p{tag}{i}", "event": "NYE", "eventId": "evt_1",
                "eventType": "Tournament", "eventSize": _FIELD_SIZE, "placement": 1, "placementNorm": 0.5,
                "createdAt": "2026-01-01T00:00:00+00:00", "colour": "colour:U",
                "macro": "macro:aggro", "engineTags": [f"engine:{tag}"],
                # One shared display name, so the name tie-break cannot separate them.
                "engineTagLabels": {f"engine:{tag}": "Shared"},
                "primaryTag": f"engine:{tag}",
                "primaryTagWeights": {f"engine:{tag}": 1},
            })
    (path / "decks.json").write_text(json.dumps(decks))
    (path / "cards_index.json").write_text(json.dumps({
        "v": 2,
        "cards": [
            {"canon": "seed", "name": "Seed", "type": "Instants", "manaCost": None,
             "manaValue": 1.0, "reserved": False, "points": 0,
             "pointsCompanion": 0},
            {"canon": "filler", "name": "Filler", "type": "Lands", "manaCost": None,
             "manaValue": 0.0, "reserved": False, "points": 0,
             "pointsCompanion": 0},
        ],
        "decks": {
            f"{tag}{i}": {"m": [0, 1] if i == 0 else [1], "s": []}
            for tag in tags for i in (0, 1)
        },
    }))


def test_macros_tied_on_adoption_are_ordered_by_name(tmp_path, built_graph):
    # Two strategies can adopt a card at rates that round to the same percent, and
    # roughly a quarter of the real card catalogue has such a tie. Without a
    # tie-break the order falls out of an unordered set, so the same query on the
    # same graph answers differently between runs and the view reshuffles for no
    # reason. Ties resolve on name, as they already do for archetypes just below.
    _tied_macro_snapshot(tmp_path / "snap")
    conn = built_graph(tmp_path, tmp_path / "snap")

    subgraph = card_usage_subgraph(conn, "seed")

    macros = [n.label for n in subgraph.nodes if n.kind == "Macro"]
    assert macros == _TIED_MACROS


def test_archetypes_tied_on_adoption_and_name_are_ordered_by_tag(tmp_path, built_graph):
    # Two tags can carry the same display name (which is why the app suffixes
    # duplicate labels at all). Tied on adoption, size and name, only the tag is
    # left to separate them, and without it the order falls out of a Cypher query
    # with no ORDER BY, so it would move with the engine rather than the data.
    _tied_archetype_snapshot(tmp_path / "snap")
    conn = built_graph(tmp_path, tmp_path / "snap")

    subgraph = card_usage_subgraph(conn, "seed")

    archetypes = [n.id for n in subgraph.nodes if n.kind == "Archetype"]
    assert archetypes == ["arch:a_tag", "arch:b_tag", "arch:c_tag"]


def test_coverage_counts_the_graph_the_snapshot_built(tmp_path, snapshot_dir, built_graph):
    conn = built_graph(tmp_path, snapshot_dir)

    cov = coverage(conn)

    # Independent oracle: the counts read off the raw snapshot files, not the
    # graph the query walks. Pilots is the resolved count (two people across the
    # three registrations), which conftest documents for this fixture.
    decks = json.loads((snapshot_dir / "decks.json").read_text())
    index = json.loads((snapshot_dir / "cards_index.json").read_text())
    years = {int(d["createdAt"][:4]) for d in decks}
    assert cov.events == len({d["event"] for d in decks})  # 2
    assert cov.decks == len(decks)                          # 3
    assert cov.cards == len(index["cards"])                 # 121
    assert cov.pilots == 2
    assert (cov.first_year, cov.last_year) == (min(years), max(years))  # 2025, 2025


# The two companions and the source's own prices for them, plus an ordinary
# pointed card to show the surcharge is not a second price list (issue #143).
_COMPANION_POINTS = {
    "lurrus of the dream-den": (0, 3),
    "lutri, the spellchaser": (0, 3),
    "force of will": (1, 0),
    "sol ring": (3, 0),
}


def test_deck_points_charge_a_companion_by_the_board_it_sits_in(tmp_path, built_graph):
    # The 7PH cost of a card depends on where it is played: a companion in the main
    # board is an ordinary creature at its default 0, and the same card in the
    # sideboard is a companion at 3 (issue #143). Everything else costs what it
    # costs on either board, since sideboard cards count toward the total.
    _write_snapshot(
        tmp_path,
        [
            # Lurrus main-board: an ordinary creature, so only the Force of Will
            # is paid for.
            {"id": "maindeck", "tag": "a", "norm": 0.1,
             "m": ["lurrus of the dream-den", "force of will"], "s": []},
            # The same 75 with Lurrus moved to the sideboard: 1 + the 3 point
            # companion charge.
            {"id": "companion", "tag": "a", "norm": 0.1,
             "m": ["force of will"], "s": ["lurrus of the dream-den"]},
            # A pointed card in the sideboard is charged its deck cost, not the
            # companion cost every card carries a zero of.
            {"id": "sideboarded", "tag": "a", "norm": 0.1,
             "m": ["force of will"], "s": ["sol ring"]},
            # Nothing pointed at all: the format's ordinary deck.
            {"id": "free", "tag": "a", "norm": 0.1, "m": ["island"], "s": []},
        ],
        ["lurrus of the dream-den", "lutri, the spellchaser", "force of will",
         "sol ring", "island"],
        points=_COMPANION_POINTS,
    )
    conn = built_graph(tmp_path, tmp_path)

    assert deck_points(conn) == {
        "maindeck": 1, "companion": 4, "sideboarded": 4, "free": 0,
    }


def test_a_deck_holding_both_companions_is_charged_one_surcharge(tmp_path, built_graph):
    # A deck names one companion, so the charge is per deck and not per card. Two
    # decks in the record sideboard both cards, and the source charges 3 for one of
    # them and 0 for the other, never 6 (issue #143).
    _write_snapshot(
        tmp_path,
        [{"id": "both", "tag": "a", "norm": 0.1, "m": ["force of will"],
          "s": ["lurrus of the dream-den", "lutri, the spellchaser"]}],
        ["lurrus of the dream-den", "lutri, the spellchaser", "force of will"],
        points=_COMPANION_POINTS,
    )
    conn = built_graph(tmp_path, tmp_path)

    assert deck_points(conn) == {"both": 4}


def test_a_deck_with_no_cards_costs_nothing_rather_than_vanishing(tmp_path, built_graph):
    # The source's two files can disagree: a deck in `decks.json` that
    # `cards_index.json` lists no boards for reaches the graph with no CONTAINS
    # edges at all. It costs 0 and is still counted, because a reader taking the
    # share of decks over the points limit divides by this population, and a deck
    # missing from the mapping would quietly shrink the denominator.
    _write_snapshot(
        tmp_path,
        [{"id": "empty", "tag": "a", "norm": 0.1, "m": [], "s": []},
         {"id": "priced", "tag": "a", "norm": 0.1, "m": ["force of will"], "s": []}],
        ["force of will"],
        points=_COMPANION_POINTS,
    )
    conn = built_graph(tmp_path, tmp_path)

    assert deck_points(conn) == {"empty": 0, "priced": 1}
    # Ints, not the Decimals the engine sums to: these totals are reported and
    # serialised, and a Decimal compares equal to an int right up until it is
    # written to JSON.
    assert {type(v) for v in deck_points(conn).values()} == {int}


def test_a_sideboarded_companion_pays_the_companion_cost_not_both(tmp_path, built_graph):
    # `pointsCompanion` is what the card costs *as* a companion, so it replaces the
    # deck cost rather than stacking on it. No card is priced in both contexts today
    # (both companions are free in the deck, which is why the two readings agree on
    # every deck in the record and the 98.54% measurement cannot tell them apart),
    # so this fixes the reading a points revision would otherwise decide silently:
    # a companion priced at 1 in the deck pays 3 as a companion, not 4 (issue #143).
    _write_snapshot(
        tmp_path,
        [{"id": "companion", "tag": "a", "norm": 0.1, "m": ["force of will"],
          "s": ["lurrus of the dream-den"]},
         # The same card in the main board is an ordinary creature and pays the
         # deck cost the revision gave it.
         {"id": "maindeck", "tag": "a", "norm": 0.1,
          "m": ["force of will", "lurrus of the dream-den"], "s": []}],
        ["lurrus of the dream-den", "force of will"],
        points={"lurrus of the dream-den": (1, 3), "force of will": (1, 0)},
    )
    conn = built_graph(tmp_path, tmp_path)

    assert deck_points(conn) == {"companion": 4, "maindeck": 2}


def test_a_card_listed_on_both_boards_is_charged_once(tmp_path, built_graph):
    # The format is singleton, so a card the source lists in both the main board and
    # the sideboard is one card listed twice, not two copies. 8 such listings sit
    # across 7 decks in the record (`forest`, `island`, `get out`, `dismember`,
    # `brazen borrower // petty theft`), all of them free, so a per-edge sum reads
    # right today and would read a pointed one 1 to 5 points high (issue #143).
    _write_snapshot(
        tmp_path,
        [{"id": "listed twice", "tag": "a", "norm": 0.1, "m": ["sol ring"],
          "s": ["sol ring"]}],
        ["sol ring"],
        points=_COMPANION_POINTS,
    )
    conn = built_graph(tmp_path, tmp_path)

    assert deck_points(conn) == {"listed twice": 3}


def test_every_card_is_counted_by_the_decks_running_it(tmp_path, snapshot_dir, built_graph):
    # What the Card picker is ordered by (#326): the decks running the card on either
    # board, each deck once. Read against the snapshot's own lists, not the graph.
    conn = built_graph(tmp_path, snapshot_dir)

    running = {canon: len(decks) for canon, decks in _decks_by_card(snapshot_dir).items()}
    # The fixture's cards are in one, two or all three of its decks, so no single
    # count answers for all of them.
    assert set(running.values()) == {1, 2, 3}
    assert card_deck_counts(conn) == running


def test_a_card_on_both_boards_is_one_deck_and_a_card_nobody_runs_is_none(
    tmp_path, built_graph
):
    # The source lists a singleton on both boards of a deck now and then (8 listings
    # in the record, issue #143), and that is still one deck running the card. A card
    # the catalogue holds and no deck runs is counted, at zero, rather than left out.
    _write_snapshot(
        tmp_path,
        [{"id": "listed twice", "tag": "a", "norm": 0.1, "m": ["sol ring"], "s": ["sol ring"]},
         {"id": "once", "tag": "a", "norm": 0.2, "m": ["sol ring"], "s": []}],
        ["sol ring", "unplayed"],
    )
    conn = built_graph(tmp_path, tmp_path)

    assert card_deck_counts(conn) == {"sol ring": 2, "unplayed": 0}


def test_the_lands_are_named_whether_or_not_a_deck_runs_them(tmp_path, built_graph):
    # What keeps the Cards tab's example chips off the lands (#328): the eight cards
    # in the most decks of the record are all fetch lands, and three of those would
    # be one example three times. Read off the catalogue's own typing.
    _write_snapshot(
        tmp_path,
        [{"id": "one", "tag": "a", "norm": 0.1, "m": ["island", "ponder"], "s": []}],
        ["island", "ponder", "unplayed land", "unplayed spell"],
        lands={"island", "unplayed land"},
    )
    conn = built_graph(tmp_path, tmp_path)

    assert land_cards(conn) == {"island", "unplayed land"}


def test_a_pilots_record_is_every_result_newest_first(tmp_path, snapshot_dir, built_graph):
    # Issue #329: the record's rows. Each is one deck at one event, with what a
    # reader asks of a result: where, when, on what, how it finished and in what
    # field, and which list. Read off the fixture's own decks.json.
    conn = built_graph(tmp_path, snapshot_dir)

    record = pilot_record(conn, "Jordan C")

    assert [(r.event, r.archetype, r.placement, r.field_size, r.deck_id) for r in record] == [
        ("CFWAT25", "Grixis", 5, 19, "BsegXnsDsEWxh-vNbUrn0w"),
        ("PogNov25", "Grixis", 12, 31, "pkUbzmgN3UeqaWdYQYRgRg"),
    ]
    assert [r.date.date().isoformat() for r in record] == ["2025-12-06", "2025-12-01"]
    # The source counted both finishes and both fields, so neither is marked as ours.
    assert all(r.placement_imputed is None and r.field_imputed is None for r in record)


def test_a_result_is_dated_by_its_events_first_registration(tmp_path, snapshot_dir, built_graph):
    # One date per event, the earliest registration across its whole field (ADR 0013),
    # so two pilots at one event are dated alike and the table agrees with the
    # head-to-head's axis. Tom S registered at 05:41, eight minutes after Jordan C.
    conn = built_graph(tmp_path, snapshot_dir)

    (tom,) = pilot_record(conn, "AmberTealViper")
    jordan = next(r for r in pilot_record(conn, "Jordan C") if r.event == "PogNov25")

    assert tom.date == jordan.date
    assert (tom.date.hour, tom.date.minute) == (5, 33)


def test_an_unknown_pilot_has_no_record(tmp_path, snapshot_dir, built_graph):
    assert pilot_record(built_graph(tmp_path, snapshot_dir), "nobody") == []


def test_a_pilots_decks_are_each_read_with_their_own_broad_class(tmp_path, built_graph):
    # Issue #419: the Specialisation card counts a pilot's events by broad class, and
    # a class is the deck's and not the archetype's. Rakdos entered as aggro at one
    # event and as midrange at another is one archetype under two classes, so the
    # read is by deck. Another pilot's deck is not in it.
    _write_snapshot(
        tmp_path,
        [
            {"id": "d1", "tag": "rakdos", "norm": 0.0, "macro": "aggro", "event": "E1", "m": ["a"]},
            {"id": "d2", "tag": "rakdos", "norm": 0.0, "macro": "midrange", "event": "E2", "m": ["a"]},
            {"id": "d3", "tag": None, "norm": 0.0, "macro": "aggro", "event": "E3", "m": ["a"]},
            {"id": "d4", "tag": "boros", "norm": 0.0, "macro": "combo", "event": "E3", "m": ["a"],
             "pilot": "q"},
        ],
        ["a"],
    )
    conn = built_graph(tmp_path, tmp_path)

    assert pilot_classes(conn, "p") == {"d1": "aggro", "d2": "midrange", "d3": "aggro"}
    assert pilot_classes(conn, "nobody") == {}


def test_the_decks_running_a_card_are_counted_each_under_its_own_broad_class(
    tmp_path, built_graph
):
    # Issue #432: the box on a card's Usage card cuts the decks running the card by
    # broad class, and a class is the deck's and not the archetype's. Five decks run
    # X here, written by hand:
    #   Rakdos   two as aggro and one as midrange, in the main
    #   Boros    one as combo, in the main and in the side: one deck, on either
    #   no tag   one as control, in the side
    # The usage graph draws an archetype under the one class most of its decks
    # running the card sit in, so it has no midrange and no control to count.
    _write_snapshot(
        tmp_path,
        [
            {"id": "r1", "tag": "rakdos", "norm": 0.0, "macro": "aggro", "pilot": "p1", "m": ["x"]},
            {"id": "r2", "tag": "rakdos", "norm": 0.0, "macro": "aggro", "pilot": "p2", "m": ["x"]},
            {"id": "r3", "tag": "rakdos", "norm": 0.0, "macro": "midrange", "pilot": "p3",
             "m": ["x"]},
            {"id": "r4", "tag": "rakdos", "norm": 0.0, "macro": "midrange", "pilot": "p4",
             "m": ["pad"]},
            {"id": "b1", "tag": "boros", "norm": 0.0, "macro": "combo", "pilot": "p5",
             "m": ["x"], "s": ["x"]},
            {"id": "u1", "tag": None, "norm": 0.0, "macro": "control", "pilot": "p6",
             "m": ["pad"], "s": ["x"]},
            {"id": "c1", "tag": "azorius", "norm": 0.0, "macro": "control", "pilot": "p7",
             "m": ["pad"]},
        ],
        ["x", "pad"],
    )
    conn = built_graph(tmp_path, tmp_path)

    assert card_classes(conn, "x") == {"aggro": 2, "midrange": 1, "combo": 1, "control": 1}
    assert card_classes(conn, "x", "Main") == {"aggro": 2, "midrange": 1, "combo": 1}
    assert card_classes(conn, "x", "Side") == {"combo": 1, "control": 1}
    assert card_classes(conn, "not a real card") == {}
    # And the usage graph's own classes, which hold three of the five decks.
    drawn = card_usage_subgraph(conn, "x")
    assert {node.label for node in drawn.nodes if node.kind == "Macro"} == {"aggro", "combo"}


# --- A deck example (issue #430) ---


def _example_snapshot(tmp_path, events, decks, canons=("x",)):
    """A snapshot for the deck-example pick: events with a field and a date, and
    decks with a place at one.

    ``events`` maps an event to ``(field, "YYYY-MM-DD")``, the date every deck of it
    registered on, which is what dates the event (ADR 0013). An event whose field is
    written ``("bracket", field)`` published only its top: no filler is added, so
    its decks alone are on record and the event falls under the coverage line
    (``trends.MIN_FIELD_COVERAGE``). Every other event is filled to 60% of its field
    with unprimaried decks at the shared first place, which count as on record and
    join no archetype. ``decks`` are ``(id, tag, event, place, main, side)``, each
    pilot its own.
    """
    records, boards = [], {}
    for deck_id, tag, event, place, main, side in decks:
        field, date = events[event]
        field = field[1] if isinstance(field, tuple) else field
        records.append({
            "deckId": deck_id, "name": f"{place}th {deck_id} - Deck - {event}",
            "deckName": deck_id, "pilot": deck_id, "event": event,
            "eventId": f"evt_{event}", "eventType": "Tournament", "eventSize": field,
            "placement": place, "placementNorm": (place - 1) / (field - 1),
            "createdAt": f"{date}T00:00:00+00:00", "colour": "colour:U",
            "macro": "macro:control", **_archetype_fields(tag),
        })
        boards[deck_id] = (main, side)
    for event, (field, date) in events.items():
        if isinstance(field, tuple):
            continue
        held = sum(1 for r in records if r["event"] == event)
        for i in range(math.ceil(field * 0.6) - held):
            filler = f"filler-{event}-{i}"
            records.append({
                "deckId": filler, "name": f"1st/{field}th {filler} - Deck - {event}",
                "deckName": filler, "pilot": filler, "event": event,
                "eventId": f"evt_{event}", "eventType": "Tournament", "eventSize": field,
                "placement": 1, "placementNorm": 0.0,
                "createdAt": f"{date}T00:00:00+00:00", "colour": "colour:U",
                "macro": "macro:control", **_archetype_fields(None),
            })
            boards[filler] = ((), ())
    idx = {c: i for i, c in enumerate(canons)}
    (tmp_path / "decks.json").write_text(json.dumps(records))
    (tmp_path / "cards_index.json").write_text(json.dumps({
        "v": 2,
        "cards": [{"canon": c, "name": c.title(), "type": "Instants", "manaCost": "{U}",
                   "manaValue": 1.0, "reserved": False, "points": 0,
                   "pointsCompanion": 0} for c in canons],
        "decks": {d: {"m": [idx[c] for c in m], "s": [idx[c] for c in s]}
                  for d, (m, s) in boards.items()},
    }))


def _picked(conn, canon=None, board=None):
    return {tag: pick.deck_id for tag, pick in deck_examples(conn, canon, board).items()}


def test_a_deck_example_is_the_one_with_the_least_of_its_field_at_or_above_it(
    tmp_path, built_graph
):
    # Ruling 1 of #430: place over field. 2nd of 60 has 3.3% of its field at or
    # above it and 1st of 24 has 4.2%, so the 2nd place is the better result. The
    # usual normalised finish scores every win 0 and would pick the 1st of 24.
    _example_snapshot(
        tmp_path,
        {"Small": (24, "2026-11-01"), "Big": (60, "2026-11-01")},
        [("won small", "a", "Small", 1, ["x"], []),
         ("second big", "a", "Big", 2, ["x"], [])],
    )
    conn = built_graph(tmp_path, tmp_path)

    assert _picked(conn) == {"a": "second big"}


def test_a_deck_example_is_never_taken_from_an_event_that_published_only_its_top(
    tmp_path, built_graph
):
    # Ruling 2 of #430: a bracket's field is half the score and often the build's
    # floor rather than a count (ADR 0022), so its winner, 1st of 24 with nobody
    # else on record, is passed over for 5th of 60 at an event that published its
    # field.
    _example_snapshot(
        tmp_path,
        {"Top8": (("bracket", 24), "2026-11-01"), "Open": (60, "2026-11-01")},
        [("bracket winner", "a", "Top8", 1, ["x"], []),
         ("fifth open", "a", "Open", 5, ["x"], [])],
    )
    conn = built_graph(tmp_path, tmp_path)

    assert _picked(conn) == {"a": "fifth open"}


def test_a_deck_example_comes_from_the_most_recent_window_holding_one(
    tmp_path, built_graph
):
    # Ruling 3 of #430: the last 3 months first, then 6, then 12, then everything,
    # counted back in calendar months from the newest event on record (7 Dec 2026).
    # In each archetype a better finish sits one window further back, and loses to
    # the worse one in the nearer window: 10th of 60 against 1st of 60. "d" has
    # nothing nearer than everything.
    _example_snapshot(
        tmp_path,
        {"Now": (60, "2026-12-07"),     # inside 3 months
         "Jul": (60, "2026-07-10"),     # 5 months back: inside 6
         "Feb": (60, "2026-02-10"),     # 10 months back: inside 12
         "Old": (60, "2025-04-10")},    # 20 months back: only in everything
        [("a now", "a", "Now", 10, ["x"], []), ("a jul", "a", "Jul", 1, ["x"], []),
         ("b jul", "b", "Jul", 10, ["x"], []), ("b feb", "b", "Feb", 1, ["x"], []),
         ("c feb", "c", "Feb", 10, ["x"], []), ("c old", "c", "Old", 1, ["x"], []),
         ("d old", "d", "Old", 3, ["x"], [])],
    )
    conn = built_graph(tmp_path, tmp_path)

    assert _picked(conn) == {"a": "a now", "b": "b jul", "c": "c feb", "d": "d old"}
    assert deck_examples(conn)["b"].date.date().isoformat() == "2026-07-10"


def test_a_tied_deck_example_goes_to_the_newer_event_then_the_lower_deck_id(
    tmp_path, built_graph
):
    # Rule 4 of #430's grilling. In "a" two decks are 1st of 30 a month apart, and
    # the newer wins though its id sorts last. In "b" two decks are 5th of 30 at one
    # event, and the lower id wins: "b-B", a capital sorting before any small letter,
    # as a Moxfield id's do. "c" is the same pair listed the other way round, so a
    # pick that kept whichever row the graph happened to return first gets one of
    # the two wrong.
    _example_snapshot(
        tmp_path,
        {"Oct": (30, "2026-10-20"), "Nov": (30, "2026-11-20")},
        [("a-1 older", "a", "Oct", 1, ["x"], []), ("a-9 newer", "a", "Nov", 1, ["x"], []),
         ("b-a", "b", "Nov", 5, ["x"], []), ("b-B", "b", "Nov", 5, ["x"], []),
         ("c-B", "c", "Nov", 6, ["x"], []), ("c-a", "c", "Nov", 6, ["x"], [])],
    )
    conn = built_graph(tmp_path, tmp_path)

    assert _picked(conn) == {"a": "a-9 newer", "b": "b-B", "c": "c-B"}


def test_a_cards_deck_example_runs_the_card_on_the_board_picked(tmp_path, built_graph):
    # #430's two picks must not be mixed up. "a"'s best deck, 1st of 60, runs no x,
    # so the card's page links another deck while the archetype's page keeps it.
    # Its 2nd of 60 runs x only in the side board: picked under either board and
    # under Side, never under Main, where the 3rd of 60 running it main is. "b"
    # runs no x at all and has no example on the card's page.
    _example_snapshot(
        tmp_path,
        {"Open": (60, "2026-11-01")},
        [("a best", "a", "Open", 1, ["y"], []),
         ("a side", "a", "Open", 2, ["y"], ["x"]),
         ("a main", "a", "Open", 3, ["x"], []),
         ("b only", "b", "Open", 4, ["y"], [])],
        canons=("x", "y"),
    )
    conn = built_graph(tmp_path, tmp_path)

    assert _picked(conn) == {"a": "a best", "b": "b only"}
    assert _picked(conn, "x") == {"a": "a side"}
    assert _picked(conn, "x", "Side") == {"a": "a side"}
    assert _picked(conn, "x", "Main") == {"a": "a main"}


def _example_oracle(live_graph):
    """Every deck a deck example may be, with what decides between them, read in bulk
    and ranked here rather than by :func:`deck_examples`: by tag, ``(window, place
    over field, newer first, deck id)`` per deck id, and the boards each deck runs
    each card on."""
    from graph7ph.trends import _cut_only_events

    # The brackets are ADR 0022's own list: the ruling names that list as the rule.
    brackets = set(_cut_only_events(live_graph))
    dates = dict(rows(live_graph.execute(
        "MATCH (d:Deck)-[:PLAYED_AT]->(e:Event) RETURN e.event, min(d.createdAt)")))
    newest = max(dates.values())

    def back(months):
        # Whole calendar months back, the day clamped to the month's last.
        year, month = divmod(newest.year * 12 + newest.month - 1 - months, 12)
        last = calendar.monthrange(year, month + 1)[1]
        return newest.replace(year=year, month=month + 1, day=min(newest.day, last))

    starts = [back(months) for months in (3, 6, 12)]
    ranked: dict[str, dict[str, tuple]] = defaultdict(dict)
    for tag, deck_id, place, field, event in rows(live_graph.execute(
        """MATCH (a:Archetype)<-[:HAS_ARCHETYPE {isPrimary: true}]-(d:Deck)
                 -[:PLAYED_AT]->(e:Event)
           RETURN a.tag, d.deckId, d.placement, e.fieldSize, e.event""")):
        if place is None or field is None or event in brackets:
            continue
        window = sum(1 for start in starts if dates[event] < start)
        ranked[tag][deck_id] = (window, place / field, -dates[event].timestamp(), deck_id)
    boards: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    for canon, deck_id, board in rows(live_graph.execute(
        "MATCH (c:Card)<-[cont:CONTAINS]-(d:Deck) RETURN c.canon, d.deckId, cont.board")):
        boards[canon][deck_id].add(board)
    return ranked, boards


def test_every_deck_example_on_the_record_is_the_best_its_window_holds(live_graph):
    # #430's done bar, over the real record: the archetype's pick, and on every card
    # on record its pick under each board. Each is of its archetype, runs the card
    # on that board, comes from an event that published its field, and no deck of
    # the archetype in its window or a nearer one beats it. Where the archetype's
    # own pick runs the card, the card's pick is that deck.
    ranked, boards = _example_oracle(live_graph)
    overall = deck_examples(live_graph)
    assert {tag: pick.deck_id for tag, pick in overall.items()} == {
        tag: min(decks.values())[3] for tag, decks in ranked.items()}

    counts = card_deck_counts(live_graph)
    graded = 0
    for canon in counts:
        for board in (None, "Main", "Side"):
            def runs(deck_id):
                on = boards[canon].get(deck_id, set())
                return bool(on) if board is None else board in on
            picks = deck_examples(live_graph, canon, board)
            expected = {}
            for tag, decks in ranked.items():
                eligible = [key for deck_id, key in decks.items() if runs(deck_id)]
                if eligible:
                    expected[tag] = min(eligible)[3]
            assert {tag: p.deck_id for tag, p in picks.items()} == expected, (canon, board)
            for tag, pick in picks.items():
                if runs(overall[tag].deck_id):
                    assert pick.deck_id == overall[tag].deck_id, (canon, board, tag)
            graded += len(picks)
    # Every card's picks, not an empty loop: 79,481 on the 2026-12 record.
    assert graded > 75_000
