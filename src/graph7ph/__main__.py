"""CLI: ``graph7ph mirror | fetch | build | curation-report | app | baseline``.

Wires the fetch, build, and app seams into the three commands issue 2 asks for.
Paths default under the repo's ``data/`` directory and are overridable by flag.
"""

import argparse
import json
from collections import Counter
from pathlib import Path

from huggingface_hub import HfApi

from graph7ph.baseline import BASELINE_PATH, MalformedBaseline, capture, check, code_digest
from graph7ph.build import RegistrationSpread, TwoWinners, YearStraddle, reconciliation_path
from graph7ph.curation import CURATION_PATH, CurationError, load_curation
from graph7ph.curation_report import curation_report, latest_snapshot, unreportable
from graph7ph.db import (
    NotABundle,
    UnopenableGraph,
    artifact_path,
    database_path,
    open_for_reading,
)
from graph7ph.fetch import fetch_snapshot
from graph7ph.ingest import SchemaError, ingest, ingest_report_path, previous_reconciliation
from graph7ph.mirror import MirrorRefused, mirror_snapshots
from graph7ph.pilots import SETTLING_TRIGGERS
from graph7ph.provenance import staleness
from graph7ph.repairs import REPAIRS_PATH, RepairError

# Build outputs live under data/, not the repo root: the graph and its sidecar
# reports are derived artifacts, kept out of the working tree's top level.
SNAPSHOTS_ROOT = Path("snapshots")
DB_PATH = artifact_path()

# How many settled holds the build banner spells out before deferring to the
# brief. Enough to act on a normal round without the block growing past the
# screen the banner above it has to stay on.
BANNER_HOLDS = 5


def _mirror(args: argparse.Namespace) -> None:
    # The round's first step (issue #267): every snapshot the build would read gets
    # a copy in the owner's private dataset before anything else runs. The client
    # reads the same Hub login the deploy uses; a refusal is a sentence naming the
    # remedy, as the build's aborts are.
    try:
        sent = mirror_snapshots(args.snapshots, args.dataset, HfApi())
    except MirrorRefused as exc:
        raise SystemExit(str(exc))
    for name in sent:
        print(f"Mirrored {name} to {args.dataset}")
    if not sent:
        print(f"Nothing to mirror: every snapshot is already in {args.dataset}")


def _fetch(args: argparse.Namespace) -> None:
    snap = fetch_snapshot(args.snapshots)
    print(f"Fetched snapshot: {snap}")


def _build(args: argparse.Namespace) -> None:
    # The build folds the snapshot sequence, gating each snapshot against the
    # accumulated union of every one before it, not just the newest transition
    # (ADR 0008), then promotes atomically with a retained backup (ADR 0003). A
    # flagged immutable fact is held at its pre-change value until a human
    # resolves it, so the flag is a required action rather than a notice.
    try:
        report, counts = ingest(args.snapshots, args.db)
    except (SchemaError, YearStraddle, TwoWinners, RegistrationSpread, NotABundle,
            CurationError, RepairError) as exc:
        raise SystemExit(f"Build aborted, live graph untouched: {exc}")

    print(f"Built {args.db} ({report.status}):")
    print(f"  nodes: pilots={counts.pilots} decks={counts.decks} cards={counts.cards} "
          f"events={counts.events} archetypes={counts.archetypes} "
          f"macros={counts.macros} colours={counts.colours} "
          f"cardTypes={counts.card_types} years={counts.years}")
    print(f"  edges: piloted_by={counts.piloted_by} contains={counts.contains} "
          f"played_at={counts.played_at} has_archetype={counts.has_archetype} "
          f"has_macro={counts.has_macro} deck_colour={counts.deck_colour} "
          f"card_colour={counts.card_colour} has_type={counts.has_type} "
          f"in_year={counts.in_year}")
    if report.flags:
        # A flag is a pinned historical fact awaiting a human, not a notice, so
        # it gets a banner a scrolling build log cannot bury.
        bar = "!" * 74
        print(f"  {bar}\n"
              f"  !! REVIEW REQUIRED: {len(report.flags)} record(s) flagged "
              f"(dropped ids or changed facts).\n"
              f"  !! Each is pinned at its first-seen value until resolved: "
              f"{ingest_report_path(args.db)}\n"
              f"  {bar}")
    if lost := report.points_lost:
        # Points are a field the source may restate, so a fetch that ships every
        # card at 0 passes the gate as an ordinary restatement, and no page reads
        # points to show it (issue #420). Nothing checked in can repair it, so the
        # build promotes, under a banner rather than a line a build log buries,
        # and keeps printing it until a fetch ships points again.
        bar = "!" * 74
        print(f"  {bar}\n"
              f"  !! POINTS MISSING: {lost.snapshot} ships {lost.cards} card(s), "
              f"none above 0 points,\n"
              f"  !! where {lost.last_pointed} shipped {lost.pointed} above 0.\n"
              f"  !! No deck's point total in this graph can be trusted until a fetch "
              f"brings them back.\n"
              f"  {bar}")

    recon = json.loads(reconciliation_path(args.db).read_text())
    dupes, joined, curated, multi, splits, unexplained, held_names = (
        len(recon["dropped_duplicates"]), len(recon["joined_names"]),
        recon["curated"],
        len(recon.get("multi_name_ids", [])),
        len(recon.get("name_splits", [])),
        len(recon.get("unexplained_names", [])),
        len(recon.get("held_names", [])),
    )
    states = Counter(pair["state"] for pair in recon["ruled_pairs"])
    # Grouped by property and printed off the report's generated section, so a rule
    # this code has never heard of is still announced the build it first fires
    # (issue #162). "none" among them is a value nothing could recover, which is
    # what a reader most needs to see.
    decided: dict[str, list[str]] = {}
    for value in recon.get("imputed_values", []):
        decided.setdefault(value["property"], []).append(
            f"{value['rule']}={value['count']}")
    if decided:
        print("  values this build decided rather than accepted "
              "(listed in the report):")
        for prop, rules in decided.items():
            print(f"    {prop}: {', '.join(rules)}")
    # The rulings about the source's records this build applied, and any that
    # matched nothing (issue #268). A dead ruling is a maintenance item rather
    # than an alarm, so it is a counted line and the report holds the detail.
    # A ruling upstream has moved under is the one thing the file hides from
    # the gate (issue #278), so it is counted here and never only in the report.
    repaired = recon["source_repairs"]
    if repaired["applied"] or repaired["dead"]:
        print(f"  {len(repaired['applied'])} deck(s) repaired by {REPAIRS_PATH}"
              + (f", {len(repaired['dead'])} id(s) in it matching no deck "
                 f"(listed in the report)" if repaired["dead"] else ""))
    if repaired["moved"]:
        print(f"  {len({r['deck'] for r in repaired['moved']})} of them upstream has moved "
              f"under since the ruling (read source_repairs.moved in the report)")
    # An archetype ruling upstream has moved under steps aside and its decks go
    # back to upstream's tagging (issues #374, #381): counted for the same reason.
    aside = [d for d in recon["dead_entries"]
             if d["kind"] in ("archetype_alias", "deck_archetype", "archetype_family")]
    if aside:
        print(f"  {len(aside)} archetype ruling(s) in {CURATION_PATH} applied to nothing: "
              f"upstream has moved under them (read dead_entries in the report)")
    # The archetype families the rule and the rulings grouped (issue #381). The
    # report lists each; the codes left alone with two parents wait on a ruling,
    # so they are named, and so is every code that moved since the previous build,
    # with its decks: upstream re-filing the same decks back and forth (Flood Moon
    # in and out of Dimir three times in nine refreshes) must read as a line, not
    # a count to read past.
    families = recon["archetype_families"]
    print(f"  archetype families: {len(families['families'])} grouping "
          f"{sum(len(f['members']) for f in families['families'])} other code(s) "
          f"(listed in the report)")
    if families["two_parents"]:
        print(f"  {len(families['two_parents'])} code(s) with two parents stand alone "
              f"until ruled: {', '.join(c['label'] for c in families['two_parents'])}")
    if changed := families.get("changed"):
        print(f"  {len(changed)} code(s) changed archetype family since the previous build:")
        for c in changed:
            was, now = ("its own" if side["code"] == c["code"] else side["label"]
                        for side in (c["was"], c["now"]))
            print(f"    {c['label']}: {was} -> {now} ({c['decks']} decks)")
    if dupes:
        print(f"  {dupes} duplicate registration(s) dropped (logged in the report)")
    if joined:
        print(f"  {joined} id group(s) joined on an identical display name")
    if splits:
        print(f"  {splits} display name(s) split into separate people by curation")
    if unexplained:
        print(f"  {unexplained} id(s) discarded a name spelling nothing relates to the "
              "winner (review the report)")
    # The three states the rules derive for every candidate pair (issue #273):
    # merged by rule and separated are decisions the build made, watching is two
    # nodes, the graph's default, and none of the three is work. The brief lists
    # what changed since the previous round; the dictionary's own decisions are
    # counted apart as curated.
    print(f"  pilot identity: {states['merged']} merged by rule, "
          f"{states['separated']} separated, {states['watching']} watching, "
          f"{curated} already curated")
    # The second identity queue, printed in the same three states and for the same
    # reason (issue #232): one id whose decks recovered several surnames is one id
    # that may be several people, and an id a human has read is not an open
    # question. It carries no "curated" figure, a decision here being a deck
    # reassignment that takes the id off the queue by changing what it holds.
    if multi or held_names:
        print(f"  names under one id: {held_names} held, {multi} unexamined")
    # A hold the data has settled is an available decision sitting unmade, not a
    # notice, so it gets the same banner a flagged record does rather than a line
    # a scrolling build log buries (issue #230).
    settled = [f for f in recon.get("fired_holds", []) if f["trigger"] in SETTLING_TRIGGERS]
    if settled:
        bar = "!" * 74
        # Capped, because a line per settled hold is how this banner becomes the
        # thing it guards against: a fetch that lands several collisions settles
        # them together, which would push the flagged-record banner above off
        # the top of the terminal. The count is exact, the first few carry the
        # fact that fired them, and the whole list is what `curation-report` is
        # for (issue #233).
        shown, rest = settled[:BANNER_HOLDS], settled[BANNER_HOLDS:]
        print(f"  {bar}\n"
              f"  !! DECISION AVAILABLE: {len(settled)} hold(s) settled by the "
              f"data.\n"
              f"  !! Decide each and retire its [[hold]] from "
              f"{CURATION_PATH}:")
        for f in shown:
            print(f"  !!   {' + '.join(f['pilots'])}: {f['detail']}")
        if rest:
            print(f"  !!   ... and {len(rest)} more: read them all with "
                  f"`graph7ph curation-report`")
        print(f"  {bar}")
    # An entry whose id upstream handed to someone else was applied to nothing
    # (issue #283). That is a recorded decision that has stopped applying, and
    # nothing else reports it, since the id is still live: a banner, with both
    # names, so a maintainer retires or re-keys the entry rather than reading
    # the graph as curated.
    refused = recon.get("refused_entries", [])
    if refused:
        bar = "!" * 74
        print(f"  {bar}\n"
              f"  !! ENTRY REFUSED: {len(refused)} id(s) in {CURATION_PATH} no longer "
              f"recover the name the entry was written against.\n"
              f"  !! Each entry was applied to nothing; retire or re-key it:")
        for r in refused:
            print(f"  !!   {r['kind']} {r['key']}: written against {r['written']!r}, "
                  f"now recovers {r['recovered']!r}")
        print(f"  {bar}")
    print(f"  reconciliation report: {reconciliation_path(args.db)}")
    # The promotion renamed the directory an already-running app opened, and its
    # catalogues were read at startup, so it will serve the old graph in silence.
    print("  restart any running `graph7ph app`: it still serves the old graph")


def _curation_report(args: argparse.Namespace) -> None:
    # The review brief for the promoted bundle, on stdout (issue #233). A pure
    # read, kept out of the build, which produces artifacts and stays offline
    # and idempotent. Every refusal is a sentence naming the remedy rather than
    # a traceback.
    if not database_path(args.db).exists():
        raise SystemExit(f"No graph at {args.db}: run `uv run graph7ph build` first.")
    snapshot = latest_snapshot(args.snapshots)
    if snapshot is None:
        raise SystemExit(f"No snapshots in {args.snapshots}/: "
                         "run `uv run graph7ph fetch` first.")
    if (complaint := unreportable(args.db, snapshot)) is not None:
        raise SystemExit(f"Cannot report: {complaint}.")
    try:
        curation = load_curation()
    except CurationError as exc:
        raise SystemExit(f"Cannot report: {exc}")
    print(curation_report(
        json.loads(reconciliation_path(args.db).read_text()),
        curation.holds,
        snapshot,
        previous=previous_reconciliation(args.snapshots, snapshot, curation),
    ))


def _baseline(args: argparse.Namespace) -> None:
    # Every failure below is a user-facing abort rather than a traceback, as the
    # build is: later tickets run this as a gate, where a crash and a regression
    # must not look alike.
    # The artifact is a directory holding the database, so an existing directory is
    # not yet a graph: the database inside it is what can be graded.
    if not database_path(args.db).exists():
        raise SystemExit(f"No graph at {args.db}: run `uv run graph7ph build` first.")
    # An artifact built from other sources cannot be graded at all: the gate re-runs
    # the queries live, so a query change is graded honestly, but an ingest, build,
    # schema or curation change never runs, and grading would report "no regression"
    # about code the artifact predates (issue #55). Checked before --capture too,
    # since capturing from a stale graph writes the wrong answer into the oracle.
    if (complaint := staleness(args.db)) is not None:
        raise SystemExit(f"Cannot grade: {complaint}.")
    # Read-only, so the gate can grade an artifact the app is already serving.
    try:
        conn = open_for_reading(args.db)
    except UnopenableGraph as exc:
        # The bundle holds a file of the right name and the engine will not have
        # it. An abort like every failure above, which is what lets the deploy
        # preflight tell a bundle it cannot grade from a crash (issue #71). The
        # error already reads as a sentence about the bundle, so it is passed on
        # rather than dressed up again here.
        raise SystemExit(str(exc))
    if args.capture:
        _capture(conn, args)
        return

    try:
        diffs = check(conn, args.baseline)
    except FileNotFoundError:
        raise SystemExit(f"No baseline at {args.baseline}: capture one with --capture.")
    except MalformedBaseline as exc:
        raise SystemExit(f"The baseline at {args.baseline} cannot be graded against: {exc}")
    if diffs:
        print(f"{len(diffs)} difference(s) against {args.baseline}:")
        for line in diffs:
            print(f"  {line}")
        raise SystemExit(1)
    print(f"{args.db} reproduces {args.baseline}: no regression.")


def _write_oracle(path: Path, answers: dict) -> None:
    """Write ``answers`` as the oracle at ``path``, under the working tree's digest.

    The digest first, so a reader sees what the file was proven under before the
    answers. One writer for a fresh capture and for a proof that moves only the
    digest, so the two agree byte for byte and the proof stays a one-line diff.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    answers = {key: value for key, value in answers.items() if key != "code_digest"}
    path.write_text(json.dumps({"code_digest": code_digest(), **answers}, indent=2) + "\n")


def _write_baseline(conn, args: argparse.Namespace) -> None:
    _write_oracle(args.baseline, capture(conn))
    print(f"Captured the baseline from {args.db} into {args.baseline}")


def _capture(conn, args: argparse.Namespace) -> None:
    # Recapturing overwrites the checked-in oracle wholesale, and the diff is too
    # large to read (issue #67). So at exactly the moment the data moves and the
    # gate goes red, a blind --capture would rubber-stamp any real regression along
    # with it. Grade against the existing baseline first, and refuse to overwrite a
    # differing or ungradeable one unless --force says so out loud.
    try:
        diffs = check(conn, args.baseline)
    except FileNotFoundError:
        # No oracle yet: the first capture has nothing to override.
        _write_baseline(conn, args)
        return
    except MalformedBaseline as exc:
        # A corrupt-but-nearly-good oracle is the worst thing to overwrite silently:
        # a refusal requiring --force, not a clean slate.
        if not args.force:
            raise SystemExit(
                f"The baseline at {args.baseline} cannot be graded against: {exc}. "
                f"Pass --force to overwrite it."
            )
        _write_baseline(conn, args)
        return
    held = json.loads(args.baseline.read_text())
    if not diffs:
        # Green: the answers stand, and the capture records only which code they
        # were just proven under. Rewriting the answers too would bury that one
        # line under a fresh capture's row-order and float churn (research-log
        # 2026-07-21), so the proof before a fetch is a one-line diff (#272).
        _write_oracle(args.baseline, held)
        print(f"0 difference(s) against {args.baseline}: recorded the code digest "
              f"it is proven under.")
        return
    # Red. The oracle records the code it was last proven under, so the judgement a
    # person used to make by reading the diff (data move or regression?) is read
    # off that instead. Code that moved since the proof is refused whether or not
    # --force was passed, because a red gate over moved code and moved data cannot
    # say which one moved the answers, and the refusal names the order rather than
    # sending the user to a --force that would refuse again (issue #272).
    proven = held.get("code_digest")
    if proven != code_digest():
        raise SystemExit(
            f"{len(diffs)} difference(s) against {args.baseline}, and the code moved "
            f"since the oracle was last proven"
            f"{'' if proven else ' (it records no proof)'}: run the gate on the "
            f"previous bundle first (`uv run graph7ph baseline --capture`, green, "
            f"before the fetch), then recapture with --force; docs/development.md "
            f"has the order. An answer an ADR moved on purpose is the other case: "
            f"read the differences, remove the oracle and --capture it fresh in "
            f"its own commit."
        )
    # Unchanged code means nothing but data moved, and a forced capture is accepted
    # without printing a line of the difference.
    if not args.force:
        raise SystemExit(
            f"{len(diffs)} difference(s) against {args.baseline}; recapturing would "
            f"overwrite the oracle. Pass --force to overwrite it anyway."
        )
    print(f"{len(diffs)} difference(s) against {args.baseline}: the code is unchanged "
          f"since the oracle was proven, so only the data moved.")
    _write_baseline(conn, args)


def _usage(args: argparse.Namespace) -> None:
    from graph7ph.usage import report

    print(report(args.folder, by=args.by), end="")


def _app(args: argparse.Namespace) -> None:
    from graph7ph.app import build_app, launch_kwargs

    build_app(args.db).launch(**launch_kwargs())


def main() -> None:
    parser = argparse.ArgumentParser(prog="graph7ph")
    sub = parser.add_subparsers(required=True)

    p_mirror = sub.add_parser(
        "mirror", help="Copy every snapshot missing from a private Hugging Face dataset"
    )
    p_mirror.add_argument("dataset", help="<user>/<dataset>, created once by hand")
    p_mirror.add_argument("--snapshots", type=Path, default=SNAPSHOTS_ROOT)
    p_mirror.set_defaults(func=_mirror)

    p_fetch = sub.add_parser("fetch", help="Download 7phstats data into a snapshot")
    p_fetch.add_argument("--snapshots", type=Path, default=SNAPSHOTS_ROOT)
    p_fetch.set_defaults(func=_fetch)

    p_build = sub.add_parser("build", help="Build the graph from a snapshot")
    p_build.add_argument("--snapshots", type=Path, default=SNAPSHOTS_ROOT)
    p_build.add_argument("--db", type=Path, default=DB_PATH)
    p_build.set_defaults(func=_build)

    p_report = sub.add_parser(
        "curation-report",
        help="Write the post-ingestion curation review brief to stdout",
    )
    p_report.add_argument("--snapshots", type=Path, default=SNAPSHOTS_ROOT)
    p_report.add_argument("--db", type=Path, default=DB_PATH)
    p_report.set_defaults(func=_curation_report)

    p_baseline = sub.add_parser(
        "baseline", help="Grade the graph against the checked-in golden subgraphs"
    )
    p_baseline.add_argument("--db", type=Path, default=DB_PATH)
    p_baseline.add_argument("--baseline", type=Path, default=BASELINE_PATH)
    p_baseline.add_argument(
        "--capture", action="store_true",
        help="Green: record the code the baseline is proven under. Red: refuse",
    )
    p_baseline.add_argument(
        "--force", action="store_true",
        help="With --capture, overwrite a baseline that differs under unchanged code, "
             "or one that cannot be graded",
    )
    p_baseline.set_defaults(func=_baseline)

    p_app = sub.add_parser("app", help="Launch the Gradio explorer")
    p_app.add_argument("--db", type=Path, default=DB_PATH)
    p_app.set_defaults(func=_app)

    p_usage = sub.add_parser(
        "usage", help="Report on a local copy of the folder the app records its visits in"
    )
    p_usage.add_argument("folder", type=Path)
    p_usage.add_argument("--by", choices=("day", "week"), default="week")
    p_usage.set_defaults(func=_usage)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
