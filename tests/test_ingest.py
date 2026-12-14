"""Seam B: the ingestion gate (ADR 0003, issue #5).

Crafted snapshots exercise the union and the superset gate directly. The gate is
a pure function over parsed Snapshots, so these build Snapshot objects from the
domain models rather than going through the graph store.
"""

import functools
import json

import pytest

from graph7ph.ingest import (
    Flag,
    PointsLost,
    SchemaError,
    gate,
    gate_sequence,
    ingest,
    ingest_report_path,
    load_checked,
    previous_reconciliation,
    promote,
    union_snapshots,
)
from graph7ph.build import reconciliation_path
from graph7ph.curation import Curation
from graph7ph.db import DB_FILENAME, NotABundle, database_path, open_for_reading, rows
from graph7ph.models import Card, Containment, Deck, Snapshot
from graph7ph.repairs import load_repairs


def deck(deck_id, *, pilot="pilot", event="E", placement=1, **over) -> Deck:
    fields = dict(
        deck_id=deck_id, name=f"{deck_id} deck", deck_name="deck", pilot=pilot, event=event,
        event_type="Tournament", placement=placement, placement_norm=0.0,
        created_at="2025-06-01T00:00:00+00:00",
        colour="colour:U", macro="macro:tempo", engine_tags=[],
        engine_tag_labels={}, primary_tag="", primary_tag_weights={},
    )
    fields.update(over)
    return Deck(**fields)


def card(canon, *, name=None, type="Lands", points=0, points_companion=0, **over) -> Card:
    fields = dict(
        canon=canon, name=name or canon.title(), type=type, mana_value=0.0,
        reserved=False, points=points, points_companion=points_companion,
    )
    fields.update(over)
    return Card(**fields)


def snap(*, decks=(), cards=(), conts=()) -> Snapshot:
    return Snapshot(cards=list(cards), decks=list(decks), containments=list(conts))


def one(items, key):
    """The single item whose deck_id/canon equals ``key``."""
    return next(i for i in items if getattr(i, "deck_id", None) == key
               or getattr(i, "canon", None) == key)


def test_union_retains_a_record_dropped_by_a_later_snapshot():
    s0 = snap(decks=[deck("d1"), deck("d2")])
    s1 = snap(decks=[deck("d1")])  # d2 has left the newest fetch

    u = union_snapshots([s0, s1])

    assert {d.deck_id for d in u.decks} == {"d1", "d2"}  # d2 is not lost


def test_clean_superset_promotes_with_no_flags():
    prior = snap(decks=[deck("d1")], cards=[card("island")])
    incoming = snap(decks=[deck("d1"), deck("d2")], cards=[card("island")])  # adds d2

    result = gate(prior, incoming)

    assert result.status == "promote"
    assert result.report.flags == []
    # The union is everything held plus the new deck.
    assert {d.deck_id for d in result.snapshot.decks} == {"d1", "d2"}


def test_dropped_id_flags_and_still_unions():
    prior = snap(decks=[deck("d1"), deck("d2")])
    incoming = snap(decks=[deck("d1")])  # d2 gone from the newest fetch

    result = gate(prior, incoming)

    assert result.status == "flag"
    assert result.report.flags == [Flag("dropped", "deck", "d2")]
    # Flagged, but not lost: the union still holds d2.
    assert {d.deck_id for d in result.snapshot.decks} == {"d1", "d2"}


def test_changed_immutable_fact_flags():
    prior = snap(decks=[deck("d1", pilot="alice", placement=3)])
    incoming = snap(decks=[deck("d1", pilot="bob", placement=3)])  # pilot rewritten

    result = gate(prior, incoming)

    assert result.status == "flag"
    assert result.report.flags == [Flag("changed", "deck", "d1")]


def test_changed_decklist_flags_a_deck():
    prior = snap(
        decks=[deck("d1")],
        conts=[Containment(deck_id="d1", canon="island", board="Main")],
    )
    incoming = snap(
        decks=[deck("d1")],
        conts=[Containment(deck_id="d1", canon="swamp", board="Main")],  # card swapped
    )

    result = gate(prior, incoming)

    assert result.report.flags == [Flag("changed", "deck", "d1")]


def test_gate_sequence_flags_an_interior_immutable_fact_rewrite():
    # F2: the alice->bob pilot rewrite happens in an interior transition. A gate
    # that only compared union(s0,s1)=bob against s2=bob would call this a clean
    # promote and silently absorb the rewrite. The fold over adjacent transitions
    # must catch it.
    s0 = snap(decks=[deck("d1", pilot="alice")])
    s1 = snap(decks=[deck("d1", pilot="bob")])  # rewrite here, interior
    s2 = snap(decks=[deck("d1", pilot="bob")])

    result = gate_sequence([s0, s1, s2])

    assert result.status == "flag"
    assert result.report.flags == [Flag("changed", "deck", "d1")]


def test_gate_sequence_flags_a_change_across_a_drop_and_reappear():
    # A deck vanishes from an interim fetch, then returns with a rewritten pilot.
    # Comparing only raw adjacent snapshots sees s0->s1 as a plain drop and s1->s2
    # as a fresh addition, missing the alice->bob rewrite. Gating against the
    # accumulated union (which retains the dropped deck) catches it as a changed
    # fact and retain-old pins the pre-change pilot.
    s0 = snap(decks=[deck("d1", pilot="alice")])
    s1 = snap(decks=[])  # d1 absent from this fetch
    s2 = snap(decks=[deck("d1", pilot="bob")])  # returns, rewritten

    result = gate_sequence([s0, s1, s2])

    assert result.status == "flag"
    assert Flag("changed", "deck", "d1") in result.report.flags
    assert one(result.snapshot.decks, "d1").pilot == "alice"  # old value retained


def test_gate_sequence_retains_the_old_value_of_a_flagged_immutable_fact():
    # F9: a flagged immutable-fact rewrite must not silently reach the live graph.
    # The contract is retain-old: the union pins the flagged deck to its first-seen
    # (pre-change) pilot until a human resolves it, rather than taking the rewrite.
    s0 = snap(decks=[deck("d1", pilot="alice")])
    s1 = snap(decks=[deck("d1", pilot="bob")])

    result = gate_sequence([s0, s1])

    assert result.status == "flag"
    assert one(result.snapshot.decks, "d1").pilot == "alice"  # old value retained


def test_gate_sequence_retains_the_old_decklist_of_a_flagged_deck():
    s0 = snap(
        decks=[deck("d1")],
        conts=[Containment(deck_id="d1", canon="island", board="Main")],
    )
    s1 = snap(
        decks=[deck("d1")],
        conts=[Containment(deck_id="d1", canon="swamp", board="Main")],  # swapped
    )

    result = gate_sequence([s0, s1])

    cards = {c.canon for c in result.snapshot.containments if c.deck_id == "d1"}
    assert cards == {"island"}  # the pre-change decklist is retained


def test_gate_sequence_takes_latest_volatile_value_without_flagging():
    # A volatile change (points) is not flagged, so retain-old never fires: the
    # union still takes the latest value.
    s0 = snap(cards=[card("island", points=0)])
    s1 = snap(cards=[card("island", points=4)])

    result = gate_sequence([s0, s1])

    assert result.status == "promote"
    assert one(result.snapshot.cards, "island").points == 4


def test_gate_sequence_over_a_clean_sequence_promotes():
    s0 = snap(decks=[deck("d1")], cards=[card("island")])
    s1 = snap(decks=[deck("d1"), deck("d2")], cards=[card("island")])  # pure addition

    result = gate_sequence([s0, s1])

    assert result.status == "promote"
    assert result.report.flags == []
    assert {d.deck_id for d in result.snapshot.decks} == {"d1", "d2"}


def test_a_restamped_created_at_flags_and_pins_the_first_seen_date():
    # The 2026-08 S&CWADJune merge restamped 8 decks' createdAt a month forward
    # in one fetch, and the gate waved it through because the date was classed
    # volatile. A registration date is a historical fact (it years, orders and
    # plots everything downstream), so a restamp flags and the union keeps the
    # date we first fetched until a human resolves it.
    s0 = snap(decks=[deck("d1", created_at="2026-06-27T00:00:00+00:00")])
    s1 = snap(decks=[deck("d1", created_at="2026-07-25T00:00:00+00:00")])

    result = gate_sequence([s0, s1])

    assert result.status == "flag"
    assert result.report.flags == [Flag("changed", "deck", "d1")]
    pinned = one(result.snapshot.decks, "d1")
    assert pinned.created_at.isoformat() == "2026-06-27T00:00:00+00:00"


def test_changed_volatile_field_is_silent_and_takes_the_latest_value():
    # Points move between points versions: volatile, not a historical fact.
    prior = snap(cards=[card("island", points=0)])
    incoming = snap(cards=[card("island", points=4)])

    result = gate(prior, incoming)

    assert result.status == "promote"  # no flag
    assert result.report.flags == []
    assert one(result.snapshot.cards, "island").points == 4  # latest wins


def _write_snapshot_dir(path, *, decks, cards_index):
    path.mkdir(parents=True, exist_ok=True)
    (path / "decks.json").write_text(decks)
    (path / "cards_index.json").write_text(cards_index)


_VALID_DECKS = json.dumps([{
    "deckId": "d1", "name": "n", "deckName": "n", "pilot": "p", "event": "E",
    "eventType": "Tournament", "placement": 1, "placementNorm": 0.0,
    "createdAt": "2025-06-01T00:00:00+00:00",
    "colour": "colour:U", "macro": "macro:tempo", "engineTags": [],
    "engineTagLabels": {}, "primaryTag": "", "primaryTagWeights": {},
}])
_VALID_INDEX = json.dumps({
    "v": 2,
    "cards": [{"canon": "island", "name": "Island", "type": "Lands",
               "manaValue": 0.0, "reserved": False, "points": 0,
               "pointsCompanion": 0}],
    "decks": {"d1": {"m": [0], "s": []}},
})


def test_valid_snapshot_dir_loads_to_a_snapshot(tmp_path):
    _write_snapshot_dir(tmp_path, decks=_VALID_DECKS, cards_index=_VALID_INDEX)

    snapshot = load_checked(tmp_path)

    assert [d.deck_id for d in snapshot.decks] == ["d1"]


def test_html_body_hard_fails(tmp_path):
    # An error page served instead of JSON must not reach the graph.
    _write_snapshot_dir(
        tmp_path, decks="<!DOCTYPE html><html>502 Bad Gateway</html>",
        cards_index=_VALID_INDEX,
    )

    with pytest.raises(SchemaError):
        load_checked(tmp_path)


def _snapshot_files(deck_ids, pilot=None):
    # Each deck gets its own pilot and its own recovered name (from the title) so
    # two decks in one snapshot stay distinct registrations: same-named decks
    # join on identity (ADR 0007) and a card-identical pair then collapses. Pass
    # ``pilot`` to give every deck the same pilot (for immutable-fact tests).
    decks = json.dumps([{
        "deckId": did, "name": did, "deckName": "n", "pilot": pilot or f"p_{did}", "event": "E",
        "eventId": "evt_1", "eventType": "Tournament",
        "placement": 1, "placementNorm": 0.0,
        "createdAt": "2025-06-01T00:00:00+00:00",
        "colour": "colour:U", "macro": "macro:tempo", "engineTags": [],
        "engineTagLabels": {}, "primaryTag": "", "primaryTagWeights": {},
    } for did in deck_ids])
    index = json.dumps({
        "v": 2,
        "cards": [{"canon": "island", "name": "Island", "type": "Lands",
                   "manaValue": 0.0, "reserved": False,
                   "points": 0, "pointsCompanion": 0}],
        "decks": {did: {"m": [0], "s": []} for did in deck_ids},
    })
    return decks, index


def _deck_ids(db):
    conn = open_for_reading(db)
    return {deck_id for deck_id, in rows(conn.execute("MATCH (d:Deck) RETURN d.deckId"))}


def test_ingest_unions_all_snapshots_and_promotes_with_a_backup(tmp_path):
    root = tmp_path / "snapshots"
    db = tmp_path / "graph"
    d0, i0 = _snapshot_files(["d1", "d2"])
    _write_snapshot_dir(root / "20260101T000000Z", decks=d0, cards_index=i0)

    # First build: two decks, clean, no backup yet.
    report, _ = ingest(root, db)
    assert report.status == "promote"
    assert _deck_ids(db) == {"d1", "d2"}
    assert not (tmp_path / "graph.backup").exists()

    # A later fetch drops d2. The build unions every snapshot, so d2 survives,
    # the drop is flagged, and the prior graph is retained as a backup.
    d1, i1 = _snapshot_files(["d1"])
    _write_snapshot_dir(root / "20260201T000000Z", decks=d1, cards_index=i1)

    report, _ = ingest(root, db)

    assert _deck_ids(db) == {"d1", "d2"}  # union across all snapshots
    assert report.status == "flag"
    assert Flag("dropped", "deck", "d2") in report.flags
    assert (tmp_path / "graph.backup").exists()
    assert json.loads(ingest_report_path(db).read_text())["status"] == "flag"

    # Rollback is self-consistent: the backup keeps its own matching reports,
    # not the newer build's. The backup is the first build, which promoted clean.
    backup = tmp_path / "graph.backup"
    assert json.loads(ingest_report_path(backup).read_text())["status"] == "promote"
    assert reconciliation_path(backup).exists()


def _grixis_files(versions):
    """One Grixis deck and ``versions`` Bus Stop Grixis decks that carry Grixis at 5."""
    labels = {"engine:grixis": "Grixis", "engine:bus_stop_grixis": "Bus Stop Grixis"}
    version = {"engine:bus_stop_grixis": 95, "engine:grixis": 5}
    tags = [{"engine:grixis": 100}] + [version] * versions
    ids = [f"d{n}" for n in range(len(tags))]
    decks = json.loads(_snapshot_files(ids)[0])
    for d, weights in zip(decks, tags):
        d |= {"engineTags": list(weights), "primaryTagWeights": weights,
              "primaryTag": max(weights, key=weights.get),
              "engineTagLabels": {c: labels[c] for c in weights}}
    return json.dumps(decks), _snapshot_files(ids)[1]


def test_the_report_lists_family_membership_that_changed_since_the_previous_build(tmp_path):
    # A fetch can move a code into a family or out of one, as can a ruling, and
    # the build is where the owner reads it (issue #381). Graded against the
    # bundle the build replaces; a first build has none and says nothing. Each
    # change carries the decks that move with the code, and both families by
    # name, since the one it left may hold nothing in this build to name it by.
    root = tmp_path / "snapshots"
    db = tmp_path / "graph"
    decks, index = _grixis_files(4)  # four Bus Stop Grixis decks: under the floor
    _write_snapshot_dir(root / "20260101T000000Z", decks=decks, cards_index=index)
    ingest(root, db)
    assert "changed" not in json.loads(reconciliation_path(db).read_text())["archetype_families"]

    decks, index = _grixis_files(5)  # the fifth brings it to the floor
    _write_snapshot_dir(root / "20260201T000000Z", decks=decks, cards_index=index)
    ingest(root, db)

    assert json.loads(reconciliation_path(db).read_text())["archetype_families"]["changed"] == [
        {"code": "engine:bus_stop_grixis", "label": "Bus Stop Grixis", "decks": 5,
         "was": {"code": "engine:bus_stop_grixis", "label": "Bus Stop Grixis"},
         "now": {"code": "engine:grixis", "label": "Grixis"}},
    ]


def test_promote_moves_the_graph_and_its_reports_as_one_bundle(tmp_path):
    # F13: the reports live inside the graph directory, so the single directory
    # rename promotes graph + both reports together. A promote can never leave a
    # new graph paired with stale reports, because there is no separate report
    # rename that could be interrupted between them.
    db = tmp_path / "graph"
    backup = tmp_path / "graph.backup"
    assert db == ingest_report_path(db).parent == reconciliation_path(db).parent

    live = _db(db, "old graph")
    ingest_report_path(live).write_text('{"gen": "old"}')
    reconciliation_path(live).write_text('{"gen": "old"}')
    incoming = _db(tmp_path / "graph.incoming", "new graph")
    ingest_report_path(incoming).write_text('{"gen": "new"}')
    reconciliation_path(incoming).write_text('{"gen": "new"}')

    promote(incoming, db, backup)

    # The live graph and both its reports are the new generation, together.
    assert (db / DB_FILENAME).read_text() == "new graph"
    assert json.loads(ingest_report_path(db).read_text())["gen"] == "new"
    assert json.loads(reconciliation_path(db).read_text())["gen"] == "new"
    # The backup keeps its own matching (old) reports for a consistent rollback.
    assert (backup / DB_FILENAME).read_text() == "old graph"
    assert json.loads(ingest_report_path(backup).read_text())["gen"] == "old"
    # No report was promoted on its own: none left orphaned beside the graph dirs.
    assert not (tmp_path / "graph.ingest.json").exists()
    assert not (tmp_path / "graph.reconciliation.json").exists()


def test_the_promoted_artifact_is_a_bundle_holding_the_database_and_both_reports(
    tmp_path,
):
    # Issue #47: the artifact is a directory containing the database rather than a
    # directory that is the database, so the reports can keep living inside it once
    # the database becomes a single file. Promotion stays one rename of one path.
    root = tmp_path / "snapshots"
    artifact = tmp_path / "graph"
    d0, i0 = _snapshot_files(["d1"])
    _write_snapshot_dir(root / "20260101T000000Z", decks=d0, cards_index=i0)

    ingest(root, artifact)

    assert database_path(artifact).exists()
    assert ingest_report_path(artifact).exists()
    assert reconciliation_path(artifact).exists()
    # The build's scratch bundle is gone, and nothing leaked out beside the
    # artifact: whatever is not inside it would not survive the rename.
    assert sorted(p.name for p in tmp_path.iterdir()) == ["graph", "snapshots"]


def test_interior_rewrite_in_a_three_snapshot_build_flags_and_retains_old(tmp_path):
    # End to end (F2 + F9): three snapshots where the interior one rewrites deck
    # d1's pilot from Alice to Bob. The build must flag the change and keep the
    # pre-change pilot, not silently absorb the rewrite the old single-transition
    # gate would have missed.
    root = tmp_path / "snapshots"
    db = tmp_path / "graph"

    for name, pilot in [("20260101T000000Z", "Alice"),
                        ("20260201T000000Z", "Bob"),   # interior rewrite
                        ("20260301T000000Z", "Bob")]:
        d, i = _snapshot_files(["d1"], pilot=pilot)
        _write_snapshot_dir(root / name, decks=d, cards_index=i)

    report, _ = ingest(root, db)

    assert report.status == "flag"
    assert Flag("changed", "deck", "d1") in report.flags
    conn = open_for_reading(db)
    pilots = {p for p, in rows(conn.execute("MATCH (p:Pilot) RETURN p.pilot"))}
    assert pilots == {"Alice"}  # pre-change pilot retained, not the Bob rewrite


def test_ingest_hard_fails_on_a_corrupt_snapshot_without_touching_the_graph(tmp_path):
    root = tmp_path / "snapshots"
    db = tmp_path / "graph"
    d0, i0 = _snapshot_files(["d1"])
    _write_snapshot_dir(root / "20260101T000000Z", decks=d0, cards_index=i0)
    ingest(root, db)  # a good graph exists

    # An HTML error page arrives as the newest snapshot.
    _write_snapshot_dir(
        root / "20260201T000000Z", decks="<html>502</html>", cards_index=i0,
    )

    with pytest.raises(SchemaError):
        ingest(root, db)

    # The live graph is untouched: still the good single-deck build.
    assert _deck_ids(db) == {"d1"}


def _db(path, marker):
    """A stand-in artifact bundle whose database is a known marker string.

    Promotion moves whole bundles by rename and never reads what is inside them,
    so a readable marker where the database goes is enough to tell which bundle
    ended up where. Named through ``DB_FILENAME`` rather than a literal, so the
    shape here stays the shape a real bundle has (ADR 0008).
    """
    path.mkdir()
    (path / DB_FILENAME).write_text(marker)
    return path


def test_promote_swaps_in_the_new_graph_and_retains_the_old_as_backup(tmp_path):
    live = _db(tmp_path / "graph", "old")
    incoming = _db(tmp_path / "graph.incoming", "new")
    backup = tmp_path / "graph.backup"

    promote(incoming, live, backup)

    assert (live / DB_FILENAME).read_text() == "new"   # live is now the rebuild
    assert (backup / DB_FILENAME).read_text() == "old"  # previous graph kept for rollback
    assert not incoming.exists()


def test_promote_on_first_build_leaves_no_backup(tmp_path):
    incoming = _db(tmp_path / "graph.incoming", "new")
    live = tmp_path / "graph"
    backup = tmp_path / "graph.backup"

    promote(incoming, live, backup)

    assert (live / DB_FILENAME).read_text() == "new"
    assert not backup.exists()


def test_promote_replaces_an_existing_backup(tmp_path):
    live = _db(tmp_path / "graph", "old")
    incoming = _db(tmp_path / "graph.incoming", "new")
    backup = _db(tmp_path / "graph.backup", "ancient")  # a prior backup lingers

    promote(incoming, live, backup)

    assert (backup / DB_FILENAME).read_text() == "old"  # backup is the just-replaced graph


def test_promote_refuses_a_file_sitting_where_the_backup_goes(tmp_path):
    # The third path a stray regular file can block, and the one that bites after
    # the build has already run: `promote` clears the backup and renames the live
    # bundle onto it, and renaming a directory onto a file is `NotADirectoryError`
    # (issue #52). Refused by name before the rename, so the live bundle is still
    # standing and the stray file is still there to be looked at.
    live = _db(tmp_path / "graph", "old")
    incoming = _db(tmp_path / "graph.incoming", "new")
    backup = tmp_path / "graph.backup"
    backup.write_text("stray")

    with pytest.raises(NotABundle, match=str(backup)):
        promote(incoming, live, backup)

    assert (live / DB_FILENAME).read_text() == "old"
    assert backup.read_text() == "stray"


def test_shape_shifted_response_hard_fails(tmp_path):
    # Valid JSON, wrong shape: the card index lost its 'cards' key.
    _write_snapshot_dir(
        tmp_path, decks=_VALID_DECKS,
        cards_index=json.dumps({"v": 2, "decks": {}}),
    )

    with pytest.raises(SchemaError):
        load_checked(tmp_path)


def _repairable_snapshot(path, decks, events=None, lists=None):
    """``decks`` as ``(deck_id, pilot)``, all at event E, so a pilot rewrite between
    two snapshots is the immutable-fact change the gate flags. ``events`` maps a
    deck id to the ``(event, eventId)`` the source files it at instead, and
    ``lists`` to the main board it carries instead of a lone Island."""
    events = events or {}
    lists = lists or {}
    path.mkdir(parents=True)

    def record(did, pilot):
        event, event_id = events.get(did, ("E", "evt_1"))
        return {
            "deckId": did, "name": f"{did} - n - {event}", "deckName": "n", "pilot": pilot,
            "event": event, "eventId": event_id, "eventType": "Tournament",
            "placement": 1, "placementNorm": 0.0, "eventSize": 32,
            "createdAt": "2025-06-01T00:00:00+00:00",
            "colour": "colour:U", "macro": "macro:tempo", "engineTags": [],
            "engineTagLabels": {}, "primaryTag": "", "primaryTagWeights": {},
        }
    (path / "decks.json").write_text(json.dumps([record(did, pilot) for did, pilot in decks]))
    canons = sorted({"island", *(c for main in lists.values() for c in main)})
    (path / "cards_index.json").write_text(json.dumps({
        "v": 2,
        "cards": [{"canon": c, "name": c.title(), "type": "Lands", "manaValue": 0.0,
                   "reserved": False, "points": 0, "pointsCompanion": 0} for c in canons],
        "decks": {did: {"m": [canons.index(c) for c in lists.get(did, ["island"])], "s": []}
                  for did, _ in decks},
    }))


def test_source_repairs_apply_to_every_snapshot_before_the_gate_and_are_reported(
    tmp_path, monkeypatch
):
    # The three rulings issue #268 moves out of hand-edited snapshot files: a
    # deck held out, decks refiled to an event the source does not have, and a
    # rewritten fact adopted. Applied as each snapshot is loaded, so the gate
    # sees one consistent sequence (no flag on the adopted rewrite, no dropped
    # id for the hold-out) and the guards see the refiled cohort. The report
    # names every repair applied, by the snapshots it touched, and the entry
    # that matched nothing.
    root = tmp_path / "snapshots"
    _repairable_snapshot(root / "20260101T000000Z", [("d1", "old"), ("d2", "p2")])
    _repairable_snapshot(root / "20260201T000000Z",
                         [("d1", "new"), ("d2", "p2"), ("d3", "p3"), ("d4", "p4")])
    repairs = tmp_path / "repairs.toml"
    repairs.write_text('''
[[hold_out]]
decks = ["d2", "d9"]
reason = "extra deck"
as_of = "20260201T000000Z"

[[refile]]
decks = ["d3", "d4"]
event = "E26"
event_type = "Tournament"
field = 49
reason = "folded"
as_of = "20260201T000000Z"

[[adopt]]
decks = ["d1"]
fact = "pilot"
value = "new"
reason = "re-keyed"
as_of = "20260201T000000Z"
''')
    monkeypatch.setattr("graph7ph.ingest.load_repairs",
                        functools.partial(load_repairs, repairs))
    db = tmp_path / "graph"

    report, counts = ingest(root, db)

    assert report.flags == []
    assert _deck_ids(db) == {"d1", "d3", "d4"}
    conn = open_for_reading(db)
    assert list(rows(conn.execute(
        "MATCH (d:Deck {deckId: 'd1'})-[:PILOTED_BY]->(p) RETURN p.pilot"))) == [["new"]]
    assert list(rows(conn.execute(
        "MATCH (e:Event {event: 'E26'}) RETURN e.fieldSize, e.fieldImputed"))) == [[49, "refiled"]]
    assert json.loads(reconciliation_path(db).read_text())["source_repairs"] == {
        "applied": [
            {"kind": "hold_out", "deck": "d2", "detail": "held out: extra deck",
             "snapshots": ["20260101T000000Z", "20260201T000000Z"]},
            {"kind": "refile", "deck": "d3", "detail": "refiled to E26: folded",
             "snapshots": ["20260201T000000Z"]},
            {"kind": "refile", "deck": "d4", "detail": "refiled to E26: folded",
             "snapshots": ["20260201T000000Z"]},
            {"kind": "adopt", "deck": "d1", "detail": "adopts pilot = 'new': re-keyed",
             "snapshots": ["20260101T000000Z", "20260201T000000Z"]},
        ],
        "dead": [{"kind": "hold_out", "deck": "d9", "detail": "held out: extra deck"}],
        "moved": [],
    }


def test_an_adopted_decklist_clears_the_rewrite_and_reaches_the_graph(tmp_path, monkeypatch):
    # The source's first list for d1 was another deck's and a later fetch fixed
    # it (issue #372). Without a ruling the gate flags the rewrite and pins the
    # first list; the adopt carries the fix into both snapshots, so the gate
    # reads one list and the graph holds it. d2 keeps every card in both card
    # indexes, as the corpus does, so no card drops out between the two.
    root = tmp_path / "snapshots"
    _repairable_snapshot(root / "20260101T000000Z", [("d1", "p1"), ("d2", "p2")],
                         lists={"d1": ["grief"], "d2": ["grief", "swamp"]})
    _repairable_snapshot(root / "20260201T000000Z", [("d1", "p1"), ("d2", "p2")],
                         lists={"d1": ["island", "swamp"], "d2": ["grief", "swamp"]})
    db = tmp_path / "graph"

    report, _ = ingest(root, db)
    assert [(f.kind, f.id) for f in report.flags] == [("changed", "d1")]

    repairs = tmp_path / "repairs.toml"
    repairs.write_text('''
[[adopt]]
decks = ["d1"]
fact = "decklist"
value = { Main = ["island", "swamp"], Side = [] }
reason = "the first list was another deck's"
as_of = "20260201T000000Z"
''')
    monkeypatch.setattr("graph7ph.ingest.load_repairs",
                        functools.partial(load_repairs, repairs))

    report, _ = ingest(root, db)

    assert report.flags == []
    assert sorted(canon for canon, in rows(open_for_reading(db).execute(
        "MATCH (:Deck {deckId: 'd1'})-[:CONTAINS]->(c:Card) RETURN c.canon"
    ))) == ["island", "swamp"]


def test_a_refiled_deck_upstream_moves_itself_is_reported_as_moved_under_the_repair(
    tmp_path, monkeypatch
):
    # The repair rewrites the deck's event on every snapshot before the gate
    # compares them, so upstream filing the deck at its own new event is
    # invisible to the gate (issue #278). The report says so instead, naming
    # the two snapshots and what the source filed on each.
    root = tmp_path / "snapshots"
    _repairable_snapshot(root / "20260101T000000Z", [("d1", "p1"), ("d3", "p3")])
    _repairable_snapshot(root / "20260201T000000Z", [("d1", "p1"), ("d3", "p3")],
                         events={"d3": ("E 2026", "evt_2")})
    repairs = tmp_path / "repairs.toml"
    repairs.write_text('''
[[refile]]
decks = ["d3"]
event = "E26"
event_type = "Tournament"
field = 49
reason = "folded"
as_of = "20260101T000000Z"
''')
    monkeypatch.setattr("graph7ph.ingest.load_repairs",
                        functools.partial(load_repairs, repairs))
    db = tmp_path / "graph"

    report, counts = ingest(root, db)

    assert report.flags == []
    section = json.loads(reconciliation_path(db).read_text())["source_repairs"]
    assert section["moved"] == [{
        "kind": "refile", "deck": "d3", "detail": "refiled to E26: folded",
        "from": {"snapshot": "20260101T000000Z", "event": "E", "eventId": "evt_1"},
        "to": {"snapshot": "20260201T000000Z", "event": "E 2026", "eventId": "evt_2"},
    }]


def test_an_adopted_fact_rewritten_again_and_a_held_out_deck_dropped_are_reported_as_moved(
    tmp_path, monkeypatch
):
    # Three fetches. d1's pilot is rewritten once (the adopt, written against
    # the second snapshot, accepts it) and then again; d2 is held out and the
    # source drops it in the third fetch. Neither reaches the gate.
    root = tmp_path / "snapshots"
    _repairable_snapshot(root / "20260101T000000Z", [("d1", "old"), ("d2", "p2")])
    _repairable_snapshot(root / "20260201T000000Z", [("d1", "new"), ("d2", "p2")])
    _repairable_snapshot(root / "20260301T000000Z", [("d1", "newer")])
    repairs = tmp_path / "repairs.toml"
    repairs.write_text('''
[[hold_out]]
decks = ["d2"]
reason = "extra deck"
as_of = "20260101T000000Z"

[[adopt]]
decks = ["d1"]
fact = "pilot"
value = "new"
reason = "re-keyed"
as_of = "20260201T000000Z"
''')
    monkeypatch.setattr("graph7ph.ingest.load_repairs",
                        functools.partial(load_repairs, repairs))
    db = tmp_path / "graph"

    report, counts = ingest(root, db)

    assert report.flags == []
    section = json.loads(reconciliation_path(db).read_text())["source_repairs"]
    assert section["moved"] == [
        {"kind": "hold_out", "deck": "d2", "detail": "held out: extra deck",
         "from": {"snapshot": "20260201T000000Z", "present": True,
                  "event": "E", "eventId": "evt_1"},
         "to": {"snapshot": "20260301T000000Z", "present": False}},
        {"kind": "adopt", "deck": "d1", "detail": "adopts pilot = 'new': re-keyed",
         "from": {"snapshot": "20260201T000000Z", "pilot": "new"},
         "to": {"snapshot": "20260301T000000Z", "pilot": "newer"}},
    ]


def _titled_snapshot_dir(path, decks):
    # Each deck names its pilot and a title a name is recovered from, which is
    # what puts two ids on the identity queue; the ingest's own fixtures recover
    # no name and never raise a candidate.
    path.mkdir(parents=True)
    (path / "decks.json").write_text(json.dumps([
        {"deckId": deck, "name": title, "deckName": "n", "pilot": pilot,
         "event": event, "eventId": f"evt_{event}", "eventType": "Tournament",
         "placement": 1, "placementNorm": 0.0, "eventSize": 1,
         "createdAt": "2026-01-01T00:00:00+00:00", "colour": "colour:U",
         "macro": "macro:control", "engineTags": [], "engineTagLabels": {},
         "primaryTag": "", "primaryTagWeights": {}}
        for deck, pilot, title, event in decks
    ]))
    (path / "cards_index.json").write_text(json.dumps({
        "v": 2,
        "cards": [{"canon": "island", "name": "Island", "type": "Lands",
                   "manaCost": None, "manaValue": 0.0, "reserved": False,
                   "points": 0, "pointsCompanion": 0}],
        "decks": {deck: {"m": [0], "s": []} for deck, *_ in decks},
    }))


def test_the_previous_reconciliation_is_what_the_sequence_before_a_snapshot_yields(tmp_path):
    # The review brief diffs a round against the one before it, and reads that
    # state from the snapshot sequence rather than from the issue it filed
    # (issue #271): the reconciliation the build would have written from every
    # snapshot older than the one named, through the same load, repair, gate
    # and resolution. Before the first snapshot there is no round to diff against.
    root = tmp_path / "snapshots"
    _titled_snapshot_dir(root / "20260101T000000Z", [
        ("d1", "P1", "01st Joe M - Grixis - E1", "E1"),
        ("d2", "P2", "01st Joel M - Grixis - E2", "E2"),
    ])
    _titled_snapshot_dir(root / "20260201T000000Z", [
        ("d3", "P3", "01st Ann K - Grixis - E3", "E3"),
        ("d4", "P4", "01st Anne K - Grixis - E4", "E4"),
    ])

    previous = previous_reconciliation(root, "20260201T000000Z", Curation.empty())

    assert [sorted(c["pilots"]) for c in previous["ruled_pairs"]] == [["P1", "P2"]]
    assert previous_reconciliation(root, "20260101T000000Z", Curation.empty()) is None


def _pointed_snapshot_dir(path, points):
    """One deck over three cards, the last two carrying ``points``."""
    lotus, walk = points
    decks, _ = _snapshot_files(["d1"])
    index = json.dumps({
        "v": 2,
        "cards": [
            {"canon": canon, "name": canon.title(), "type": "Lands", "manaValue": 0.0,
             "reserved": False, "points": value, "pointsCompanion": 0}
            for canon, value in (("island", 0), ("black lotus", lotus), ("time walk", walk))
        ],
        "decks": {"d1": {"m": [0, 1, 2], "s": []}},
    })
    _write_snapshot_dir(path, decks=decks, cards_index=index)


def test_a_snapshot_shipping_no_pointed_card_after_one_that_did_is_reported(tmp_path):
    # The 2026-12-12 fetch shipped every card at 0 points and the build took it
    # as an ordinary restatement, points being volatile (issue #420). The gate's
    # report names the snapshot, what it ships, and the last one that held points.
    root = tmp_path / "snapshots"
    db = tmp_path / "graph"
    _pointed_snapshot_dir(root / "20260101T000000Z", (4, 2))
    _pointed_snapshot_dir(root / "20260201T000000Z", (0, 0))

    report, _ = ingest(root, db)

    assert report.points_lost == PointsLost(
        snapshot="20260201T000000Z", cards=3,
        last_pointed="20260101T000000Z", pointed=2)
    assert json.loads(ingest_report_path(db).read_text())["points_lost"] == {
        "snapshot": "20260201T000000Z", "cards": 3,
        "last_pointed": "20260101T000000Z", "pointed": 2}


def test_points_still_missing_a_fetch_later_are_reported_against_the_last_that_held_them(
    tmp_path,
):
    # Had the source not restored its points by the next fetch, the newest
    # snapshot and the one before it would both ship none. Comparing only that
    # pair would go quiet on the second round, with the graph still unpointed.
    # The count named is the last one held, not the first: a revision between
    # the two earlier fetches took one card off the list.
    root = tmp_path / "snapshots"
    _pointed_snapshot_dir(root / "20260101T000000Z", (4, 2))
    _pointed_snapshot_dir(root / "20260201T000000Z", (4, 0))
    _pointed_snapshot_dir(root / "20260301T000000Z", (0, 0))
    _pointed_snapshot_dir(root / "20260401T000000Z", (0, 0))

    report, _ = ingest(root, tmp_path / "graph")

    assert report.points_lost == PointsLost(
        snapshot="20260401T000000Z", cards=3,
        last_pointed="20260201T000000Z", pointed=1)


def test_points_the_source_has_restored_are_no_longer_reported(tmp_path):
    # Snapshots are never edited (issue #268), so the faulty fetch stays in the
    # sequence for good. Once a later one ships points again the graph holds
    # them, cards taking their latest value, and there is nothing left to say.
    root = tmp_path / "snapshots"
    db = tmp_path / "graph"
    _pointed_snapshot_dir(root / "20260101T000000Z", (4, 2))
    _pointed_snapshot_dir(root / "20260201T000000Z", (0, 0))
    _pointed_snapshot_dir(root / "20260301T000000Z", (4, 2))

    report, _ = ingest(root, db)

    assert report.points_lost is None
    assert json.loads(ingest_report_path(db).read_text())["points_lost"] is None


def test_a_sequence_that_never_held_a_pointed_card_has_lost_none(tmp_path):
    root = tmp_path / "snapshots"
    _pointed_snapshot_dir(root / "20260101T000000Z", (0, 0))
    _pointed_snapshot_dir(root / "20260201T000000Z", (0, 0))

    report, _ = ingest(root, tmp_path / "graph")

    assert report.points_lost is None
