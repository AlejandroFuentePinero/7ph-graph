"""Seam B: robust ingestion, the superset gate (ADR 0003, issue #5).

Our store is the system of record, not a mirror of the source. Each fetch is an
append-only snapshot; the build unions all of them by stable id so a record that
leaves the newest fetch is never lost from the graph. A gate hashes each entity's
immutable projection (its historical facts) and flags a dropped id or a changed
fact for review, while volatile fields silently take the latest value. A corrupt
or shape-shifted snapshot hard-fails before the live graph is touched.
"""

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

from pydantic import ValidationError

from graph7ph.build import BuildCounts, build_graph, reconcile, reconciliation_path
from graph7ph.curation import Curation
from graph7ph.db import remove_artifact
from graph7ph.models import Card, Containment, Deck, Snapshot, load_snapshot
from graph7ph.repairs import apply_repairs, load_repairs, repairs_report

# The gate's closed vocabularies, following the repo idiom (models.py `Board`).
FlagKind = Literal["dropped", "changed"]
Entity = Literal["deck", "card"]
GateStatus = Literal["promote", "flag"]


class SchemaError(Exception):
    """A snapshot is not valid 7phstats data: not JSON, HTML, or shape-shifted."""


def load_checked(path: Path) -> Snapshot:
    """Parse and schema-validate a snapshot directory (ADR 0003).

    A non-JSON body (e.g. an HTML error page), a missing file or key, or a
    shape-shifted record raises :class:`SchemaError` so the build hard-fails
    before the live graph is touched, rather than absorbing corruption.
    """
    try:
        return load_snapshot(path)
    except (OSError, json.JSONDecodeError, KeyError, ValidationError, ValueError) as exc:
        raise SchemaError(f"snapshot {Path(path)} failed validation: {exc}") from exc


@dataclass
class Flag:
    """One entity the newest fetch dropped or whose historical facts changed."""

    kind: FlagKind
    entity: Entity
    id: str


@dataclass
class PointsLost:
    """The newest snapshot ships no pointed card, and an earlier one did.

    Not a flag: no record is pinned and nothing checked in resolves it, so it
    sits beside the flags in the report and takes a banner of its own.
    """

    snapshot: str  # the newest snapshot's directory name
    cards: int  # how many cards it ships, every one at 0 points
    last_pointed: str  # the newest snapshot before it to ship a pointed card
    pointed: int  # how many cards that one ships above 0 points


@dataclass
class GateReport:
    status: GateStatus  # promote = clean superset; flag = needs review
    flags: list[Flag] = field(default_factory=list)
    points_lost: PointsLost | None = None


@dataclass
class GateResult:
    status: GateStatus
    snapshot: Snapshot  # the unioned superset, safe to build
    report: GateReport


def _conts_by_deck(snapshot: Snapshot) -> dict[str, list[Containment]]:
    by_deck: dict[str, list[Containment]] = {}
    for c in snapshot.containments:
        by_deck.setdefault(c.deck_id, []).append(c)
    return by_deck


def union_snapshots(snapshots: list[Snapshot]) -> Snapshot:
    """Union snapshots by stable id, oldest to newest.

    The newest snapshot to carry an id wins (so volatile fields take the latest
    value), and an id no record in a later snapshot carries is retained from the
    last snapshot that held it. A deck's containments travel with the deck.
    """
    decks = {}
    conts: dict[str, list[Containment]] = {}
    cards = {}
    for snap in snapshots:  # oldest -> newest; later writes overwrite earlier
        by_deck = _conts_by_deck(snap)
        for d in snap.decks:
            decks[d.deck_id] = d
            conts[d.deck_id] = by_deck.get(d.deck_id, [])
        for c in snap.cards:
            cards[c.canon] = c
    return Snapshot(
        cards=list(cards.values()),
        decks=list(decks.values()),
        containments=[c for cs in conts.values() for c in cs],
    )


def _hash(projection: object) -> str:
    return hashlib.sha256(
        json.dumps(projection, sort_keys=True).encode()
    ).hexdigest()


def _deck_hash(deck: Deck, conts: list[Containment]) -> str:
    """Hash a deck's immutable projection: its historical facts (ADR 0003).

    Pilot, event, placement, createdAt and decklist are historical, so a rewrite
    of any of them is flagged. Everything else the model carries takes the latest
    value in silence, and the list is worth spelling out rather than closing with
    an "everything else": name, deckName, eventId, eventType, eventSize,
    placementNorm, colour, macro, engineTags, engineTagLabels, primaryTag and
    primaryTagWeights. (deckId is the key the two sides are
    compared across, so it cannot move without reading as a drop plus an
    addition.) That silence is
    what ADR 0003 asks for on fields the source is entitled to restate: between
    the two fetches held here, 723 of the 4553 shared decks were rewritten in a
    field this model carries, and every one of those rewrites was volatile.

    ``eventSize`` and ``eventType`` sit on that side knowingly too, and are the
    two the field-size correction reads (issue #140, ADR 0015): a restated
    ``eventSize`` can move an event in or out of correction and re-rank its
    norms, and a restated ``eventType`` can move it in or out of the whitelist,
    with this gate quiet either way. Both are volatile because the source is
    entitled to restate them; the correction re-derives every build, so a fixed
    source stops the rules firing rather than freezing what they once decided.

    ``createdAt`` sat on the volatile side until 2026-08, with an earlier
    version of this docstring recording as an open question whether a corrected
    registration date is a fact to accept or a change to review. The question
    got answered: the source merged a second event into S&CWADJune, restamping
    all 8 original decks' createdAt a month forward in one fetch, and this gate
    waved it through, because every rewritten field was volatile. createdAt is
    the sole input to the Year dimension (ADR 0006), the sole x-coordinate of
    the head-to-head timeline (ADR 0013), and the sole ordering anchor of career
    threading in :mod:`graph7ph.pilots`, and :class:`build.YearStraddle` guards
    it only against a lone deck restamped across a New Year, not a whole event
    restamped together or any move inside one year. So it is an immutable fact
    now: a restamp flags, and :func:`_retain_old` pins the deck at the date we
    first knew. The cost is that a genuinely corrected date also flags and waits
    for a human, which history prices at zero: across every snapshot pair held,
    the only createdAt rewrites ever fetched are those 8.
    """
    return _hash({
        "pilot": deck.pilot,
        "event": deck.event,
        "placement": deck.placement,
        "createdAt": deck.created_at.isoformat(),
        "decklist": sorted((c.canon, c.board) for c in conts),
    })


def _card_hash(card: Card) -> str:
    """Hash a card's immutable projection. Points (both contexts) and price are
    volatile: a points revision restates them by design."""
    return _hash({"name": card.name, "type": card.type})


def gate(prior: Snapshot, incoming: Snapshot) -> GateResult:
    """Compare what we hold against the newest fetch and union the two.

    Both snapshots are already schema-valid (see :func:`load_checked`). An id in
    ``prior`` that ``incoming`` drops, or one whose immutable projection changed,
    is flagged for review; the union still retains it, so the built graph is
    always a superset. A clean superset promotes with no flags.
    """
    flags: list[Flag] = []

    inc_decks = {d.deck_id: d for d in incoming.decks}
    inc_conts = _conts_by_deck(incoming)
    prior_conts = _conts_by_deck(prior)
    for d in prior.decks:
        if d.deck_id not in inc_decks:
            flags.append(Flag("dropped", "deck", d.deck_id))
        elif _deck_hash(d, prior_conts.get(d.deck_id, [])) != _deck_hash(
            inc_decks[d.deck_id], inc_conts.get(d.deck_id, [])
        ):
            flags.append(Flag("changed", "deck", d.deck_id))

    inc_cards = {c.canon: c for c in incoming.cards}
    for c in prior.cards:
        if c.canon not in inc_cards:
            flags.append(Flag("dropped", "card", c.canon))
        elif _card_hash(c) != _card_hash(inc_cards[c.canon]):
            flags.append(Flag("changed", "card", c.canon))

    status = "flag" if flags else "promote"
    return GateResult(status, union_snapshots([prior, incoming]), GateReport(status, flags))


def gate_sequence(snapshots: list[Snapshot]) -> GateResult:
    """Gate a whole ordered snapshot sequence, folding across every transition.

    ``gate`` alone only compares one prior against one incoming, so a rewrite
    buried in an interior snapshot is collapsed into the prior union and passes
    with a false clean promote (issue #38, F2). Gating each snapshot against the
    union of everything held before it, and accumulating flags, restores ADR
    0003's promise for multi-snapshot builds: an immutable-fact rewrite in *any*
    snapshot is flagged, not just one in the very last. The prior side is the
    accumulated union, not the raw previous snapshot, so a fact that changes while
    its id is briefly absent (dropped by one fetch, back in the next) is still
    caught, since the union retains the dropped id at its old value.
    """
    flags: list[Flag] = []
    seen: set[tuple[str, str, str]] = set()
    acc = union_snapshots(snapshots[:1])
    for incoming in snapshots[1:]:
        result = gate(acc, incoming)
        for f in result.report.flags:
            key = (f.kind, f.entity, f.id)
            if key not in seen:
                seen.add(key)
                flags.append(f)
        acc = result.snapshot  # the union so far; reused as the next prior

    union = _retain_old(acc, snapshots, flags)
    status: GateStatus = "flag" if flags else "promote"
    return GateResult(status, union, GateReport(status, flags))


def _retain_old(
    union: Snapshot, snapshots: list[Snapshot], flags: list[Flag]
) -> Snapshot:
    """Pin every ``changed``-flagged entity to its first-seen (pre-change) value.

    The flag contract (issue #38, F9; ADR 0003): a rewritten immutable fact must
    not silently reach the live graph. Rather than block the build or guess-merge,
    the union retains the record as we first knew it and leaves the flag for a
    human to resolve. Volatile fields ride along frozen on a contested record;
    unflagged entities keep the ordinary latest-value union. A ``dropped`` flag is
    the benign windowing case ADR 0003 already handles, so it is not pinned.
    """
    changed_decks = {f.id for f in flags if f.kind == "changed" and f.entity == "deck"}
    changed_cards = {f.id for f in flags if f.kind == "changed" and f.entity == "card"}
    if not changed_decks and not changed_cards:
        return union

    first_deck: dict[str, Deck] = {}
    first_conts: dict[str, list[Containment]] = {}
    first_card: dict[str, Card] = {}
    for snap in snapshots:  # oldest -> newest; keep the first occurrence
        by_deck = _conts_by_deck(snap)
        for d in snap.decks:
            if d.deck_id in changed_decks and d.deck_id not in first_deck:
                first_deck[d.deck_id] = d
                first_conts[d.deck_id] = by_deck.get(d.deck_id, [])
        for c in snap.cards:
            if c.canon in changed_cards and c.canon not in first_card:
                first_card[c.canon] = c

    union_conts = _conts_by_deck(union)
    decks = [first_deck.get(d.deck_id, d) for d in union.decks]
    conts = [
        c
        for d in decks
        for c in (first_conts[d.deck_id] if d.deck_id in changed_decks
                  else union_conts.get(d.deck_id, []))
    ]
    cards = [first_card.get(c.canon, c) for c in union.cards]
    return Snapshot(cards=cards, decks=decks, containments=conts)


def promote(incoming: Path, live: Path, backup: Path) -> None:
    """Atomically swap a rebuilt artifact into place, keeping the old one.

    The current live artifact (if any) is moved aside to ``backup`` for rollback,
    then the rebuilt one is renamed into the live path. Renames are atomic on the
    same filesystem, and the backup guarantees the previous artifact survives. A
    first build has no live artifact, so no backup is produced. The artifact is a
    directory holding the database and both reports, so this one rename promotes
    the whole bundle and a rollback to ``backup`` carries its own matching reports.
    """
    if live.exists():
        remove_artifact(backup)
        live.rename(backup)
    incoming.rename(live)


def ingest_report_path(artifact: Path) -> Path:
    """Where the gate's review report is written for the bundle at ``artifact``.

    Inside the artifact directory (not a sibling) so it promotes and rolls back
    atomically with the graph as one bundle (issue #38, F13).
    """
    return Path(artifact) / "ingest.json"


def _snapshot_dirs(root: Path) -> list[Path]:
    # Sorted oldest to newest by their timestamped name; hidden dirs (e.g. an
    # interrupted fetch's staging) are ignored.
    return sorted(
        p for p in Path(root).glob("*") if p.is_dir() and not p.name.startswith(".")
    )


def _deck_history(
    dirs: list[Path], snapshots: list[Snapshot]
) -> dict[str, frozenset[str]]:
    """The deck ids known as of each snapshot, by snapshot directory name.

    Cumulative rather than per-snapshot, because the union retains an id a later
    fetch drops (:func:`union_snapshots`): the question a ``[[hold]]``'s ``as_of``
    asks is what the corpus held when the reasoning was written, and a deck
    briefly absent from one fetch was still held then. So a hold does not read a
    windowed-out deck's return as newly gained evidence (issue #230).

    This is the whole of what the build is told about the snapshot sequence. A
    hold carries no evidence by design (issue #227), so the deck delta behind its
    trigger is derived here every build and can never be the stale copy a
    transcribed count would be.
    """
    known: set[str] = set()
    history: dict[str, frozenset[str]] = {}
    for path, snapshot in zip(dirs, snapshots):  # oldest -> newest
        known |= {d.deck_id for d in snapshot.decks}
        history[path.name] = frozenset(known)
    return history


def _pointed_cards(snapshot: Snapshot) -> int:
    return sum(card.points > 0 for card in snapshot.cards)


def points_lost(dirs: list[Path], snapshots: list[Snapshot]) -> PointsLost | None:
    """Whether the newest snapshot ships no pointed card where an earlier one did.

    Points are volatile (ADR 0003): a points revision restates them by design,
    so the gate hashes none of them and the union takes the newest value in
    silence. That silence also covered the 2026-12-12 fetch, which shipped all
    5,610 cards at 0 where each of the eleven fetches before it shipped between
    84 and 88 above 0, and left every deck total in the graph at 0 with nothing
    said (issue #420). A revision moves some cards; it never unpoints the
    format, so a snapshot with no pointed card at all is read as a fault in the
    source, not a restatement.

    Compared against the newest earlier snapshot that held points rather than
    the one directly before, so the finding repeats on every build while the
    fault lasts and ends on its own with the first fetch that ships points
    again: snapshots are never edited (issue #268), so the faulty one stays in
    the sequence for good.
    """
    if _pointed_cards(snapshots[-1]):
        return None
    for path, snapshot in zip(reversed(dirs[:-1]), reversed(snapshots[:-1])):
        if pointed := _pointed_cards(snapshot):
            return PointsLost(
                snapshot=dirs[-1].name, cards=len(snapshots[-1].cards),
                last_pointed=path.name, pointed=pointed,
            )
    return None


def previous_reconciliation(
    snapshots_root: Path, snapshot: str, curation: Curation
) -> dict | None:
    """The reconciliation the sequence before ``snapshot`` yields, or ``None``.

    What the review brief diffs a round against (issue #271): the report the
    build would have written from every snapshot older than ``snapshot``, the
    pilot half of what :func:`build.reconciliation_path` holds and in its
    shape, through the same load, repair, gate and resolution as :func:`ingest`,
    under the dictionary as it is now. Read off the sequence rather than off the issue the previous round
    filed, so the brief owes nothing to GitHub and a rebuilt round diffs the
    same. ``None`` where no snapshot precedes this one.
    """
    dirs = [d for d in _snapshot_dirs(snapshots_root) if d.name < snapshot]
    if not dirs:
        return None
    repairs = load_repairs()
    snapshots = [apply_repairs(load_checked(d), repairs)[0] for d in dirs]
    _, pilots, _ = reconcile(
        gate_sequence(snapshots).snapshot, curation, _deck_history(dirs, snapshots)
    )
    return asdict(pilots.report)


def ingest(snapshots_root: Path, artifact: Path) -> tuple[GateReport, BuildCounts]:
    """Build the live graph from every snapshot, gated and atomically promoted.

    All snapshots are schema-validated, repaired by the checked-in source-repairs
    file (:mod:`graph7ph.repairs`) and unioned by stable id; the gate folds
    across the sequence, gating each snapshot against the union held before it, so
    an immutable-fact rewrite in any snapshot is flagged and its old value
    retained (ADR 0008). A corrupt snapshot raises
    :class:`SchemaError` before anything is built, leaving the live graph
    untouched. Otherwise the union is built into a temporary bundle holding the
    database and both reports, and swapped in with a single directory rename,
    retaining the previous bundle as a self-consistent backup for rollback.
    """
    artifact = Path(artifact)
    dirs = _snapshot_dirs(snapshots_root)
    if not dirs:
        raise SchemaError(f"no snapshots in {Path(snapshots_root)}/")
    # The checked-in rulings about the source's own records are applied to each
    # snapshot as it is loaded, before the gate compares anything and before any
    # build guard runs (issue #268): the sequence the gate folds is the repaired
    # one, so a hold-out is not a dropped id, an adopted rewrite is not a changed
    # fact, and a refiled cohort is not a second winner. Which snapshots each
    # repair touched, and what the source held there under it, is kept for the
    # report, since only this loop can say (issue #278).
    repairs = load_repairs()
    snapshots = []
    applied: dict[str, list[tuple[str, dict]]] = {}
    for d in dirs:
        snapshot, source_held = apply_repairs(load_checked(d), repairs)
        snapshots.append(snapshot)
        for deck in sorted(source_held):
            applied.setdefault(deck, []).append((d.name, source_held[deck]))

    result = gate_sequence(snapshots)
    # The points guard names the snapshots it compares, so it is read here,
    # where each still stands beside its directory (issue #420).
    result.report.points_lost = points_lost(dirs, snapshots)

    # Build the database and both reports inside one incoming bundle, then promote
    # the whole bundle with a single rename. Because the reports live inside the
    # bundle beside the database, graph and reports promote (and roll back) as one
    # atomic unit: an interrupted promote can never pair a new graph with stale
    # reports, and the database staying a file inside the bundle keeps it that way.
    incoming = artifact.with_name(artifact.name + ".incoming")
    remove_artifact(incoming)
    # The families of the bundle this build replaces, which the report's
    # membership changes are graded against (issue #381). A bundle built before
    # families existed served every code apart, which is an empty section.
    live = reconciliation_path(artifact)
    previous_families = (json.loads(live.read_text()).get("archetype_families", {"families": []})
                         if live.exists() else None)
    counts = build_graph(  # writes reconciliation_path(incoming)
        result.snapshot, incoming, snapshot_decks=_deck_history(dirs, snapshots),
        source_repairs=repairs_report(repairs, applied, [d.name for d in dirs]),
        previous_families=previous_families,
    )
    ingest_report_path(incoming).write_text(json.dumps(asdict(result.report), indent=2))

    backup = artifact.with_name(artifact.name + ".backup")
    promote(incoming, artifact, backup)

    return result.report, counts
