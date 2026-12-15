"""The query spine: a library of parameterized queries over the built graph.

Each query function turns its parameters into Cypher and returns a Subgraph the
renderer can draw. The derived relationships ADR 0002 keeps out of the stored
model (card usage and co-occurrence, pilot affinity) live here as
query functions instead. A ``QuerySpec`` names one query
and its parameters, and ``run_query`` is the single seam that maps a spec to its
function, so v1's controls and v2's RAG agent drive the same layer.

Node ids are namespaced by kind (``pilot:``/``deck:``/``card:``/``arch:``/
``macro:``/``event:``/``placement:``, plus ``both:`` for the two-card
co-occurrence intersection hub) so nodes of different kinds can never collide on
a shared string.
"""

from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from datetime import datetime
from typing import Literal

import ladybug

from graph7ph import numfmt
from graph7ph.db import rows
from graph7ph.trends import _cut_only_events, _event_dates, _months_before

Kind = Literal[
    "Pilot", "Deck", "Card", "Archetype", "Macro", "Event", "Placement", "Intersection"
]


@dataclass(frozen=True)
class Node:
    id: str
    label: str
    kind: Kind
    # An optional analytic weight: the events a pilot entered an archetype or a
    # broad class at (:func:`pilot_affinity_subgraph`). No drawing reads it since
    # issue #419.
    weight: int | None = None
    # An optional grouping the renderer colours by instead of kind, used to tint
    # a head-to-head by player. ``None`` falls back to the kind colour.
    group: str | None = None
    # An optional vis.js node shape override. ``None`` is the default dot (label
    # beside it); ``"circle"`` draws the label inside the node.
    shape: str | None = None
    # An optional fixed ``(x, y)`` position. ``None`` lets the physics layout place
    # the node; set, it pins the node there (physics off) for a deterministic
    # layout, used to separate the two co-occurrence seeds and centre their
    # shared cards.
    pin: tuple[float, float] | None = None
    # The analytic values behind the node, kept as numbers rather than folded
    # into the label: how many decks it counts (an intersection's
    # size, a card's play-rate), and the base that count is a share of where it is
    # one. The renderer ignores them; a label is for display, these are for a consumer
    # that wants the value, so v2's tool layer need not re-derive what was computed
    # here (issue #12).
    decks: int | None = None
    total_decks: int | None = None


@dataclass(frozen=True)
class Edge:
    source: str
    target: str
    label: str
    # By default the label is a hover tooltip; ``True`` draws it on the edge, used
    # where the edge carries the readable name (the node itself shows a number).
    visible: bool = False
    # The analytic values behind the edge, kept as numbers rather than folded
    # into the label: how many decks it counts (shared by two cards, or running
    # a card at this tier), the base that count is a share of, and a pilot's
    # event count. Named as on ``Node``, so ``decks`` is the count and
    # ``total_decks`` the base wherever it appears. A label like ``"75%"`` is a
    # rounded rendering of the first pair; a consumer that wants the value reads
    # it here rather than parsing display text (issue #12). ``events`` is set by
    # :func:`pilot_affinity_subgraph` alone, which no page draws since issue #419.
    decks: int | None = None
    total_decks: int | None = None
    events: int | None = None


@dataclass
class Subgraph:
    nodes: list[Node]
    edges: list[Edge]


# The query spec: a serialisable description of one query and its parameters.
# v1's controls emit these; v2's RAG agent will emit the same, and both reach
# the graph through the single ``run_query`` seam below (ADR 0002, issue #1).


@dataclass(frozen=True)
class PilotNeighbourhood:
    pilot: str
    # An optional second pilot turns the view into a head-to-head; empty or unset
    # leaves it the single pilot's neighbourhood.
    pilot2: str | None = None


@dataclass(frozen=True)
class CardUsage:
    canon: str
    # Which board a deck must run the card in to count: ``None`` counts it in
    # either, ``"Main"`` or ``"Side"`` restricts to that board.
    board: str | None = None


@dataclass(frozen=True)
class CardCooccurrence:
    canon: str
    # An optional second seed card; empty or unset leaves the single card's
    # neighbourhood, set turns it into a two-card shared-package view.
    canon2: str | None = None
    # How many partners to keep per seed: the top ``top_n`` cards by co-occurrence
    # rate, so a popular seed refines to its strongest packages instead of flooding.
    top_n: int = 15
    # Exclude land cards, which co-occur with nearly everything and read as noise.
    drop_lands: bool = False


@dataclass(frozen=True)
class PilotAffinity:
    pilot: str


QuerySpec = (
    PilotNeighbourhood
    | CardUsage
    | CardCooccurrence
    | PilotAffinity
)


def _ordinal(placement: int) -> str:
    """A placement as a human ordinal: ``1`` -> ``1st``, ``12`` -> ``12th``."""
    suffix = "th" if 10 <= placement % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(
        placement % 10, "th"
    )
    return f"{placement}{suffix}"


def pilot_subgraph(
    conn: ladybug.Connection, pilot: str, pilot2: str | None = None
) -> Subgraph:
    """One pilot's record, or two pilots' head-to-head, as event-rooted chains.

    Each pilot is a hub; every event they played branches off, and off each event
    hangs the deck they ran there and, off the deck, where it placed. The deck is
    labelled by its own name (e.g. "Grixis"), free of the placement and pilot that
    clutter the full deck title. One deck per pilot per event (ADR 0004) keeps
    every branch a clean line. Cards are left out on purpose: a pilot's whole card
    pool floods the view without telling this story. A pilot is keyed on the
    upstream id but labelled by display name; a placement is a leaf per deck so
    shared ranks never collapse decks together, and one this project decided rather
    than the source counting it carries the imputed mark.

    With ``pilot2`` the view narrows to the head-to-head: only events both pilots
    played are kept, each a neutral node the two reach, with each pilot's own deck
    under it (no deck is ever shared, ADR 0004). The two chains are tinted by
    player so it reads at a glance which pilot ran which deck. Events only one of
    them played are dropped, as they are not a head-to-head. An empty ``pilot2``
    (or the same pilot twice) falls back to the first pilot's full record alone.
    """
    head_to_head = bool(pilot2) and pilot2 != pilot
    keys = [pilot, pilot2] if head_to_head else [pilot]
    res = conn.execute(
        """MATCH (p:Pilot)<-[:PILOTED_BY]-(d:Deck)-[:PLAYED_AT]->(e:Event)
           WHERE p.pilot IN $keys
           RETURN p.pilot, p.displayName, e.event, d.deckId, d.deckName,
                  d.placement, d.placementImputed""",
        {"keys": keys},
    )
    records = list(rows(res))

    # Which pilots played each event, so the head-to-head can keep only the ones
    # both did and tint each kept chain by its player.
    event_pilots: dict[str, set[str]] = {}
    for pilot_key, _, event, *_ in records:
        event_pilots.setdefault(f"event:{event}", set()).add(f"pilot:{pilot_key}")

    def owner(pid: str) -> str | None:
        return pid if head_to_head else None

    nodes: dict[str, Node] = {}
    edges: list[Edge] = []
    played: set[tuple[str, str]] = set()  # (pilot, event), so a shared event

    for (pilot_key, pilot_name, event, deck_id, deck_name, placement,
         placement_rule) in records:
        pid = f"pilot:{pilot_key}"
        eid = f"event:{event}"
        did = f"deck:{deck_id}"
        if head_to_head and len(event_pilots[eid]) < 2:
            continue  # only events both pilots played are a head-to-head
        nodes.setdefault(pid, Node(pid, pilot_name, "Pilot", group=owner(pid)))
        nodes.setdefault(eid, Node(eid, event, "Event"))  # neutral: both played it
        if (pid, eid) not in played:  # keeps both pilots' edges to a shared event
            played.add((pid, eid))
            edges.append(Edge(pid, eid, "PLAYED_AT"))
        nodes.setdefault(did, Node(did, deck_name, "Deck", group=owner(pid)))
        edges.append(Edge(eid, did, "ENTERED"))
        if placement is not None:
            plid = f"placement:{deck_id}"
            # A rank this project decided rather than one the source counted takes the
            # app's one imputed mark (issue #199), the same glyph and the same
            # predicate the head-to-head hover uses (issue #166): a non-null rule
            # means the value is ours, whether a title carried it or the cohort did.
            # The rule itself stays queryable rather than drawn, since the reader is
            # being told the rank is ours, not which pass minted it. ``none`` never
            # reaches here, as a rule that recovered nothing leaves the placement null
            # and draws no node at all.
            mark = numfmt.IMPUTED_MARK if placement_rule is not None else ""
            nodes.setdefault(
                plid,
                Node(plid, _ordinal(placement) + mark, "Placement", group=owner(pid)),
            )
            edges.append(Edge(did, plid, "PLACED"))

    return Subgraph(nodes=list(nodes.values()), edges=edges)


def card_usage_subgraph(
    conn: ladybug.Connection, canon: str, board: str | None = None
) -> Subgraph:
    """The card's prevalence in the meta, as an adoption rate at each tier.

    Answers "how prevalent is this card, and where is it a staple" (user story 7)
    by measuring adoption, not raw reach: card -> macro -> archetype, where every
    node reads as one thing, "the percent of the decks at this level that run the
    card". The card node is its share of the whole meta (its play-rate); a macro
    node is the percent of that strategy's decks that run it; an archetype node is
    the percent of that archetype's decks that run it. Adoption normalises for
    slice size, so a card that is core to an archetype stands out from one merely
    carried by a big archetype (which raw counts cannot tell apart). This owns the
    prevalence dimension, distinct from co-occurrence (card packages).

    Because archetypes span several macros (Grixis decks are mostly tempo but also
    midrange, control, ...), each archetype hangs under the macro where its own
    card-running decks sit, so the macro above it always contains decks running the
    card and its tier percent never reads a contradictory zero above an adopted
    archetype; the archetype's shown adoption stays the honest archetype-wide
    figure. Counted by the **primary** tag alone, the rule ``CONTEXT.md`` fixes for
    every archetype figure (ADR 0023): a slice pooling every tag is a mixture of
    other engines rather than a larger sample of this one, so the denominator, the
    numerator and the grouping macro all read the decks this archetype is the
    engine of. Every archetype the card appears in is drawn, strongest adoption first
    at whole-percent resolution, then the larger archetype, so a staple that runs
    everywhere may exceed the render limit and refine rather than draw. Pilot and
    event are left out on purpose: this is a card-level view.

    ``board`` scopes the numerator: ``None`` counts a deck running the card in
    either board, ``"Main"`` or ``"Side"`` only the decks running it there. The
    denominator is always the slice's whole deck count. A deck running the card in
    both boards still counts once.
    """
    name_row = next(rows(conn.execute(
        "MATCH (c:Card {canon: $canon}) RETURN c.name", {"canon": canon}
    )), None)
    if name_row is None:
        return Subgraph(nodes=[], edges=[])  # no such card
    card_name = name_row[0]

    where = "WHERE cont.board = $board" if board else ""
    params = {"canon": canon, "board": board} if board else {"canon": canon}

    # Denominators: every macro's and archetype's own deck count. Numerators: the
    # decks of that slice running the card, scoped to the chosen board.
    macro_total = dict(rows(conn.execute(
        "MATCH (m:`Macro`)<-[:HAS_MACRO]-(d:Deck) RETURN m.name, count(DISTINCT d)"
    )))
    macro_run = card_classes(conn, canon, board)
    arch_total = {tag: (name, total) for tag, name, total in rows(conn.execute(
        "MATCH (a:Archetype)<-[:HAS_ARCHETYPE {isPrimary: true}]-(d:Deck) RETURN a.tag, a.name, count(DISTINCT d)"
    ))}
    arch_run = dict(rows(conn.execute(
        f"""MATCH (a:Archetype)<-[:HAS_ARCHETYPE {{isPrimary: true}}]-(d:Deck)-[cont:CONTAINS]->(:Card {{canon: $canon}})
            {where} RETURN a.tag, count(DISTINCT d)""", params
    )))
    # The macro where each archetype's card-running decks sit, so the grouping
    # macro always contains decks running the card. Ties resolve on macro name, so
    # the choice is stable regardless of the query's row order.
    dominant: dict[str, tuple[int, str]] = {}
    for tag, macro, n in rows(conn.execute(
        f"""MATCH (a:Archetype)<-[:HAS_ARCHETYPE {{isPrimary: true}}]-(d:Deck)-[cont:CONTAINS]->(:Card {{canon: $canon}})
            {where}
            MATCH (d)-[:HAS_MACRO]->(m:`Macro`)
            RETURN a.tag, m.name, count(DISTINCT d)""", params
    )):
        cur = dominant.get(tag)
        if cur is None or n > cur[0] or (n == cur[0] and macro < cur[1]):
            dominant[tag] = (n, macro)

    def pct(run: int, total: int) -> Decimal:
        return numfmt.percent(run / total) if total else Decimal(0)

    # Play-rate over decks directly, not summed per-macro, so it holds even if a
    # deck ever carried more than one macro.
    meta_total = next(rows(conn.execute("MATCH (d:Deck) RETURN count(d)")))[0]
    meta_run = next(rows(conn.execute(
        f"""MATCH (:Card {{canon: $canon}})<-[cont:CONTAINS]-(d:Deck)
            {where} RETURN count(DISTINCT d)""", params
    )))[0]

    card_id = f"card:{canon}"
    nodes: list[Node] = [
        Node(
            card_id, f"{card_name} ({_pct_label(meta_run, meta_total)} of meta)", "Card",
            decks=meta_run, total_decks=meta_total,
        )
    ]
    edges: list[Edge] = []

    # Every archetype the card appears in, strongest adoption first at the
    # resolution its label is written (numfmt.percent), then the larger archetype,
    # then name. Two rates that write the same fall through to the size and name
    # tie-break and the weaker one can be drawn first, which is invisible rather
    # than misleading: the two labels read alike, and no surface renders this order
    # as a rank. Sorting on the unrounded rate was costed at 16,703 archetype
    # positions moved across 2398 of 4995 cards for 0 changed labels, so it was not
    # taken (issue #399 moved the key to the label's own resolution, which a whole
    # percent no longer was under 1% and over 99%). An archetype without a grouping
    # macro (a card-running deck missing a macro) is skipped, so the edge target
    # below is always a macro node that exists.
    kept = sorted(
        (
            (pct(arch_run.get(tag, 0), total), total, tag, name)
            for tag, (name, total) in arch_total.items()
            if arch_run.get(tag, 0) and tag in dominant
        ),
        # Tag last, because two tags can share a display name: without it a tie on
        # adoption, size and name would fall back to the row order of a query with
        # no ORDER BY, so the view would move with the engine rather than the data.
        key=lambda k: (-k[0], -k[1], k[3], k[2]),
    )

    # Each tier reads as a named default dot (card -> macro -> archetype); the
    # adoption percent rides the edge that reaches it. Dots keep every node a
    # uniform size with its name beside it, where a circle would stretch to fit
    # the text and read as a bigger node for no analytic reason.
    # Strongest adoption first at the label's resolution, then name, as for the
    # archetypes below: this sort carries the same pct(), so two macros whose
    # adoption rates are written the same are separated only by the name
    # tie-break, and without it their order falls out of an unordered set, so the
    # same query on the same graph answers differently between runs.
    shown_macros = {dominant[tag][1] for _, _, tag, _ in kept}
    for macro in sorted(
        shown_macros, key=lambda m: (-pct(macro_run.get(m, 0), macro_total[m]), m)
    ):
        mid = f"macro:{macro}"
        nodes.append(Node(mid, macro, "Macro"))
        edges.append(
            _rate_edge(card_id, mid, macro_run.get(macro, 0), macro_total[macro], visible=True)
        )
    for _p, total, tag, name in kept:
        aid = f"arch:{tag}"
        nodes.append(Node(aid, name, "Archetype"))
        edges.append(
            _rate_edge(f"macro:{dominant[tag][1]}", aid, arch_run.get(tag, 0), total, visible=True)
        )

    return Subgraph(nodes=nodes, edges=edges)


def card_classes(
    conn: ladybug.Connection, canon: str, board: str | None = None
) -> dict[str, int]:
    """The decks running a card, counted by broad class (issue #432).

    What the box on a card's Usage card cuts the card's decks by. The class is the
    deck's own, not its archetype's, and every deck running the card is in it,
    whatever its archetype or with none. :func:`card_usage_subgraph` counts its
    classes with this and keeps only some of them: it sets an archetype under the
    one class most of its decks running the card sit in, and a class no archetype
    is set under is not in its result (for 1,394 of the 5,610 cards on the 2026-12
    record the classes it keeps hold fewer decks than run the card).

    ``board`` scopes it as it scopes the usage query: ``None`` counts a deck
    running the card in either board, once, and ``"Main"`` or ``"Side"`` only the
    decks running it there. An unknown card has none.
    """
    where = "WHERE cont.board = $board" if board else ""
    params = {"canon": canon, "board": board} if board else {"canon": canon}
    return dict(rows(conn.execute(
        f"""MATCH (m:`Macro`)<-[:HAS_MACRO]-(d:Deck)-[cont:CONTAINS]->(:Card {{canon: $canon}})
            {where} RETURN m.name, count(DISTINCT d)""", params
    )))


# Lands run in nearly every deck, so they co-occur with everything and mostly
# read as noise; the co-occurrence views can filter them out by card type.
_LAND_TYPE = "Lands"


def _no_lands(alias: str, drop_lands: bool) -> str:
    """A Cypher fragment excluding land-typed cards bound to ``alias``, or ``''``
    to keep them."""
    return f" AND {alias}.type <> '{_LAND_TYPE}'" if drop_lands else ""


def _cooccurrence_partners(
    conn: ladybug.Connection, canon: str, top_n: int, drop_lands: bool = False
) -> list[tuple[str, str, int]]:
    """A card's top ``top_n`` same-board co-occurrence partners, strongest first:
    ``[(canon, name, shared), ...]``.

    ``shared`` is the count of decks where the partner sits in the same board as
    the seed. Only same-board pairings count: a card in the main and another in
    the side of the same deck are not a functional pairing. The seed's deck count
    is constant across partners, so ranking by ``shared`` ranks by co-occurrence
    rate; the cut is pushed into Cypher rather than sorting every partner in
    Python. ``drop_lands`` excludes land partners.
    """
    res = conn.execute(
        f"""MATCH (card:Card {{canon: $canon}})<-[a:CONTAINS]-(d:Deck)-[b:CONTAINS]->(other:Card)
           WHERE other.canon <> card.canon AND a.board = b.board{_no_lands("other", drop_lands)}
           WITH other, count(DISTINCT d) AS shared
           RETURN other.canon, other.name, shared
           ORDER BY shared DESC, other.name, other.canon
           LIMIT $topN""",
        {"canon": canon, "topN": top_n},
    )
    return [(o_canon, o_name, shared) for o_canon, o_name, shared in rows(res)]


def _card_and_deck_count(
    conn: ladybug.Connection, canon: str
) -> tuple[str, int] | None:
    """``(name, deck_count)`` for a card, or ``None`` when no such card exists."""
    return next(rows(conn.execute(
        """MATCH (card:Card {canon: $canon})
           OPTIONAL MATCH (card)<-[:CONTAINS]-(d:Deck)
           RETURN card.name, count(DISTINCT d)""",
        {"canon": canon},
    )), None)


def _pct_label(shared: int, total: int) -> str:
    """A co-occurrence rate as a label, written as every share is (issue #399)."""
    return numfmt.share(shared / total if total else 0)


def _rate_edge(
    source: str, target: str, decks: int, total: int, visible: bool = False
) -> Edge:
    """An edge showing a deck rate: the percent as its label, both its terms as
    numbers.

    Built in one place so the numbers a consumer reads and the percent the
    renderer draws can never disagree about which ratio they describe. Shared by
    the two rates the library draws, co-occurrence and adoption, which differ in
    what they count but not in how they read.
    """
    return Edge(
        source, target, _pct_label(decks, total),
        visible=visible, decks=decks, total_decks=total,
    )


def _plays_edge(source: str, target: str, events: int) -> Edge:
    """A pilot-affinity edge: the event count as its label, and as a number."""
    return Edge(source, target, f"PLAYS:{events}", events=events)


# The two-seed layout, in vis.js units. The two seeds and the intersection hub
# anchor on the left (the seeds stacked, the hub between them and the cards); the
# shared cards line up in a column on the right, ordered by double rate. Pinning
# everything and hanging each card off the single hub keeps the graph readable
# where a physics cloud overlaps into a ball. ``_SEED_X``/``_SEED_DY`` place the
# seeds, ``_HUB_X`` the hub, ``_CARD_X`` the column, ``_COL_GAP`` the row height.
_SEED_X, _SEED_DY = 800.0, 150.0
_HUB_X = 350.0
_CARD_X = 300.0
_COL_GAP = 80.0


def _shared_deck_cooccurrence(
    conn: ladybug.Connection, canon_a: str, canon_b: str, top_n: int, drop_lands: bool = False
) -> tuple[int, list[tuple[str, str, int]]]:
    """The double co-occurrence: decks that run both seeds, and the ``top_n`` cards
    those decks most often also run.

    Returns ``(both_decks, [(canon, name, shared), ...])`` where ``both_decks`` is
    the count of decks running both seeds (the denominator) and ``shared`` is the
    count of those decks that also run the card, strongest first. A deck runs a
    card when it appears in either board, so this is deck-level membership rather
    than the same-board pairing the single-seed view uses. ``drop_lands`` excludes
    lands (before the cut, so the cut keeps ``top_n`` non-lands), which co-occur
    with nearly everything and mostly read as noise.
    """
    both = next(rows(conn.execute(
        """MATCH (a:Card {canon: $a})<-[:CONTAINS]-(d:Deck)-[:CONTAINS]->(b:Card {canon: $b})
           RETURN count(DISTINCT d)""",
        {"a": canon_a, "b": canon_b},
    )))[0]
    if not both:
        return 0, []
    res = conn.execute(
        f"""MATCH (a:Card {{canon: $a}})<-[:CONTAINS]-(d:Deck)-[:CONTAINS]->(b:Card {{canon: $b}})
            MATCH (d)-[:CONTAINS]->(p:Card)
            WHERE p.canon <> $a AND p.canon <> $b{_no_lands("p", drop_lands)}
            WITH p, count(DISTINCT d) AS shared
            RETURN p.canon, p.name, shared
            ORDER BY shared DESC, p.name, p.canon
            LIMIT $topN""",
        {"a": canon_a, "b": canon_b, "topN": top_n},
    )
    return both, [(c, n, s) for c, n, s in rows(res)]


def card_cooccurrence_subgraph(
    conn: ladybug.Connection,
    canon: str,
    canon2: str | None = None,
    top_n: int = 15,
    drop_lands: bool = False,
) -> Subgraph:
    """One card's top co-occurrence partners, or two cards' shared cards.

    Surfaces card packages (user story 15). With one seed the hub is the card and
    each edge is labelled with the co-occurrence rate, the percent of the seed's
    own decks where the partner sits in the *same board* as the seed. The two
    terms are scoped differently on purpose: the numerator counts same-board
    pairings (``_cooccurrence_partners``) while the denominator counts the seed's
    decks across both boards (``_card_and_deck_count``), so a deck running both
    cards in opposite boards still counts in the denominator but not in the
    numerator, and the rate reads below deck-level membership. That is the
    deliberate scoping ``_cooccurrence_partners`` argues for (a card in the main
    and another in the side are not a functional pairing) rather than a mismatch
    to repair: 2899 of the 6000 edges drawn over the 400 seeds the audit swept
    differ from the deck-level reading, 425 of them by 25 percentage points or
    more, and moving the numerator to deck level was measured at those same 2899
    relabelled edges plus a different top-15 node set for 391 of 400 seeds. The
    number therefore stands and this sentence is what moved. The top ``top_n``
    partners by that rate are kept, so a popular seed refines to its strongest
    packages rather than flooding the view with every card it ever shared a deck
    with.

    With a second seed the view answers "what do these two cards share": it keeps
    the top ``top_n`` cards by the *double* co-occurrence rate, the percent of the
    decks running both seeds that also run the card. An intersection hub node
    ("Both", labelled with that shared-deck count) anchors the graph: each seed
    links to the hub with the fraction of its decks in the intersection, and every
    shared card hangs off the hub with one edge (its double rate). That single hub
    keeps the edges informative instead of a redundant fan to both seeds, lines
    the shared cards up in a readable column, and generalises to the three-plus
    card intersections a future agent will drive. Each seed carries its own colour
    group and all shared cards share one, so they read apart at a glance.

    ``drop_lands`` excludes land cards from the results (both views): lands run in
    nearly every deck, so they co-occur with everything and mostly read as noise;
    dropping them surfaces the ``top_n`` non-land packages instead.
    """
    seed_a = _card_and_deck_count(conn, canon)
    if seed_a is None:
        return Subgraph(nodes=[], edges=[])
    name_a, decks_a = seed_a

    # A second seed only when a distinct, existing card is chosen; the same card
    # twice, or a missing one, collapses to the single-seed view.
    seed_b = _card_and_deck_count(conn, canon2) if canon2 and canon2 != canon else None

    cid_a = f"card:{canon}"
    if seed_b is None:
        nodes = {cid_a: Node(cid_a, name_a, "Card", group=f"seed:{canon}")}
        edges: list[Edge] = []
        for o_canon, o_name, shared in _cooccurrence_partners(conn, canon, top_n, drop_lands):
            oid = f"card:{o_canon}"
            nodes[oid] = Node(oid, o_name, "Card", group="cooccur")
            edges.append(_rate_edge(cid_a, oid, shared, decks_a))
        return Subgraph(nodes=list(nodes.values()), edges=edges)

    name_b, decks_b = seed_b
    cid_b = f"card:{canon2}"
    both, shared = _shared_deck_cooccurrence(conn, canon, canon2, top_n, drop_lands)

    # When the two cards never share a deck there is nothing to anchor: show them
    # as two disconnected seeds rather than an empty "Both · 0 decks" hub.
    if not both:
        return Subgraph(
            nodes=[
                Node(cid_a, name_a, "Card", group=f"seed:{canon}"),
                Node(cid_b, name_b, "Card", group=f"seed:{canon2}"),
            ],
            edges=[],
        )

    # The intersection hub is the "decks running both seeds" node that justifies a
    # graph: each seed links to it (the fraction of that seed's decks that fall in
    # the intersection) and every shared card hangs off it with one edge (its
    # double rate), so edges carry information instead of a redundant double fan.
    # The deck count on the hub is the denominator every hub-to-card edge is read
    # against, true of 9780 of 9780 measured hub edges. The two seed edges are the
    # exception: each is read against that seed's own deck count, which differs
    # from the hub count on 1299 of 1312 measured seed edges and is rendered on no
    # surface, so a reader applying the hub's number to a seed edge reads it wrong.
    # Deliberately a synthetic count node, not a real macro/archetype: the decks
    # running a given pair span many macros with no dominant one (e.g. Blood Moon +
    # Price of Progress split aggro 48% / tempo 26% / control 12% / ...), so a real
    # higher-level anchor misrepresents the mix. This was tried and reverted.
    hub_id = f"both:{canon}|{canon2}"
    nodes = {
        cid_a: Node(cid_a, name_a, "Card", group=f"seed:{canon}", pin=(-_SEED_X, _SEED_DY)),
        cid_b: Node(cid_b, name_b, "Card", group=f"seed:{canon2}", pin=(-_SEED_X, -_SEED_DY)),
        hub_id: Node(
            hub_id, f"Both · {both} decks", "Intersection",
            shape="circle", pin=(-_HUB_X, 0.0), decks=both,
        ),
    }
    edges = [
        _rate_edge(cid_a, hub_id, both, decks_a),
        _rate_edge(cid_b, hub_id, both, decks_b),
    ]
    # Shared cards in a centred column (strongest at the top) so they line up and
    # stay readable, each with a single edge from the hub.
    for i, (o_canon, o_name, cnt) in enumerate(shared):
        oid = f"card:{o_canon}"
        y = (i - (len(shared) - 1) / 2) * _COL_GAP
        nodes[oid] = Node(oid, o_name, "Card", group="cooccur", pin=(_CARD_X, y))
        edges.append(_rate_edge(hub_id, oid, cnt, both))

    return Subgraph(nodes=list(nodes.values()), edges=edges)


def pilot_affinity_subgraph(conn: ladybug.Connection, pilot: str) -> Subgraph:
    """A pilot's play grouped through macro strategy to archetype, by events.

    Shows whether a pilot is a specialist or a generalist (user story 16) with a
    macro tier between the pilot and the noisy archetype names: pilot -> macro
    (aggro, midrange, ...) -> archetype (Rakdos Eclipse, Grixis, ...). The macro
    is the deck's broad strategic class, so it collapses the unstandardised
    archetype names ("Rakdos", "Rakdos Aggro", "Rakdos Eclipse") under one
    readable class. Every node is weighted, and every edge labelled, by the number
    of distinct events the pilot registered it at: the macro by its own events,
    the archetype by its events across all macros, and the macro->archetype edge
    by the events the pilot played that archetype within that macro. Events
    rather than decks, so entering several variants on a single day counts once
    for showing up. An archetype that a pilot played under two macros is one
    shared node with an edge from each. Counted by the **primary** tag alone
    (ADR 0023): crediting a pilot with every tag their decks carried read half the
    specialists in the record as generalists, which is the one thing this view is
    for. The pilot is keyed on the upstream id but labelled by display name.

    No page draws this graph since issue #419: a pilot's Specialisation card counts
    the same events off the record (:func:`pilot_record`, :func:`pilot_classes`).
    It stays as a query the no-regression baseline holds two cases on and
    ``scripts/compare_bundles.py`` compares bundles through.
    """
    res = conn.execute(
        """MATCH (p:Pilot {pilot: $pilot})
           OPTIONAL MATCH (p)<-[:PILOTED_BY]-(d:Deck)-[:HAS_MACRO]->(m:`Macro`)
           OPTIONAL MATCH (d)-[:PLAYED_AT]->(e:Event)
           OPTIONAL MATCH (d)-[:HAS_ARCHETYPE {isPrimary: true}]->(a:Archetype)
           RETURN p.pilot, p.displayName, m.name, a.tag, a.name, e.event""",
        {"pilot": pilot},
    )

    pilot_id: str | None = None
    pilot_label = pilot
    macro_events: dict[str, set[str]] = {}
    arch_events: dict[str, set[str]] = {}
    macro_arch_events: dict[tuple[str, str], set[str]] = {}
    arch_names: dict[str, str] = {}

    for pilot_key, pilot_name, macro, a_tag, a_name, event in rows(res):
        pilot_id = f"pilot:{pilot_key}"
        pilot_label = pilot_name
        if macro is None:
            continue
        macro_events.setdefault(macro, set())
        if event is not None:
            macro_events[macro].add(event)
        if a_tag is None:
            continue
        arch_names[a_tag] = a_name
        arch_events.setdefault(a_tag, set())
        macro_arch_events.setdefault((macro, a_tag), set())
        if event is not None:
            arch_events[a_tag].add(event)
            macro_arch_events[(macro, a_tag)].add(event)

    if pilot_id is None:  # no such pilot; MATCH bound nothing
        return Subgraph(nodes=[], edges=[])

    nodes: list[Node] = [Node(pilot_id, pilot_label, "Pilot")]
    edges: list[Edge] = []

    # Macros first, then archetypes, each biggest affinity first for a stable
    # order the renderer can lay out consistently.
    for macro, events in sorted(macro_events.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        mid = f"macro:{macro}"
        nodes.append(Node(mid, macro, "Macro", weight=len(events)))
        edges.append(_plays_edge(pilot_id, mid, len(events)))
    for a_tag, events in sorted(arch_events.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        aid = f"arch:{a_tag}"
        nodes.append(Node(aid, arch_names[a_tag], "Archetype", weight=len(events)))
    for (macro, a_tag), events in sorted(
        macro_arch_events.items(), key=lambda kv: (kv[0][0], -len(kv[1]), kv[0][1])
    ):
        edges.append(_plays_edge(f"macro:{macro}", f"arch:{a_tag}", len(events)))

    return Subgraph(nodes=nodes, edges=edges)


@dataclass(frozen=True)
class PilotDeck:
    """One deck of a pilot's record, with the event it was entered at.

    ``date`` is the event's registration date, the earliest ``createdAt`` across its
    whole field: the proxy the timelines place an event by (ADR 0013), so a deck
    here and a point there are dated alike. ``archetype`` is the deck's primary
    archetype by name, the tag every archetype figure counts (ADR 0023), and is
    ``None`` for a deck the source gave none. ``placement`` is ``None`` where no
    finish is on record. ``field_size`` is the field the placement was ranked
    against, read off the Event. The two ``_imputed`` fields name the rule that
    decided the number beside them, ``None`` where the source's own stands.
    """

    event: str
    date: datetime
    archetype: str | None
    placement: int | None
    placement_imputed: str | None
    field_size: int
    field_imputed: str | None
    deck_id: str


def pilot_record(conn: ladybug.Connection, pilot: str) -> list[PilotDeck]:
    """Every deck on record for one pilot, newest first (issue #329).

    The pilot's page as a table rather than a picture: what `pilot_subgraph` draws
    as event, deck and placement nodes, one row each, with the two things the graph
    does not hold, the date and the archetype. A table, so rows and not a
    ``Subgraph``, and not a ``QuerySpec``. An unknown pilot has no rows.
    """
    decks = list(rows(conn.execute(
        """MATCH (:Pilot {pilot: $pilot})<-[:PILOTED_BY]-(d:Deck)-[:PLAYED_AT]->(e:Event)
           OPTIONAL MATCH (d)-[:HAS_ARCHETYPE {isPrimary: true}]->(a:Archetype)
           RETURN e.event, a.name, d.placement, d.placementImputed,
                  e.fieldSize, e.fieldImputed, d.deckId""",
        {"pilot": pilot},
    )))
    dates = _registered(conn, {event for event, *_ in decks})
    return sorted(
        (PilotDeck(event, dates[event], *rest) for event, *rest in decks),
        # Newest first, and by event then deck where two share a date, so the order
        # never rests on the row order of a query with no ORDER BY.
        key=lambda r: (r.date, r.event, r.deck_id), reverse=True,
    )


def pilot_classes(conn: ladybug.Connection, pilot: str) -> dict[str, str]:
    """The broad class of each deck on record for one pilot, by deck id (issue #419).

    What a pilot's Specialisation card counts its events by. The class is the
    deck's, not the archetype's: one archetype can be entered under two classes, so
    it is read deck by deck, beside :func:`pilot_record`. An unknown pilot has none.
    """
    return dict(rows(conn.execute(
        """MATCH (:Pilot {pilot: $pilot})<-[:PILOTED_BY]-(d:Deck)-[:HAS_MACRO]->(m:`Macro`)
           RETURN d.deckId, m.name""",
        {"pilot": pilot},
    )))


def _registered(conn: ladybug.Connection, events: set[str]) -> dict[str, datetime]:
    """Each event's registration date: the earliest ``createdAt`` across its field."""
    return dict(rows(conn.execute(
        """MATCH (f:Deck)-[:PLAYED_AT]->(e:Event)
           WHERE e.event IN $events
           RETURN e.event, min(f.createdAt)""",
        {"events": sorted(events)},
    )))


# The windows a deck example is looked for in (issue #430), in calendar months back
# from the newest event on record, nearest first; past the last, everything on record.
DECK_EXAMPLE_WINDOWS = (3, 6, 12)


@dataclass(frozen=True)
class DeckExample:
    """The deck an archetype's row links as its example (issue #430): its id, which
    is its Moxfield id, and its event's registration date (ADR 0013), the age the
    link states."""

    deck_id: str
    date: datetime


def deck_examples(
    conn: ladybug.Connection, canon: str | None = None, board: str | None = None
) -> dict[str, DeckExample]:
    """Each archetype's best performing recent deck, by archetype tag (issue #430).

    What a row of the Meta share table and an archetype's page link as its "Deck
    example" (no card), and a row of a card's Usage table (the card, on the board
    picked). One rule, ruled with the owner on 2026-12-15:

    - **The best** is the deck with the least of its field at or above it, place
      over field size: 5th of 311 (1.6%) beats 1st of 24 (4.2%). A good result at a
      major wins on that alone, so majors take no rule of their own.
    - **Only from an event that published its field.** A top-8 bracket is left out
      (:func:`graph7ph.trends._cut_only_events`, ADR 0022): its field is often the
      build's floor rather than a count, and the field is half the score.
    - **Recent first:** the last 3 months, then 6, then 12, then everything
      (:data:`DECK_EXAMPLE_WINDOWS`), in calendar months back from the newest event
      on record, an event dated by its first deck registration (ADR 0013).
    - **Ties** go to the newer event, then the lower deck id.

    A deck counts under its primary archetype only (ADR 0023), which the graph
    holds as its family (ADR 0031). ``canon`` keeps the decks running that card
    and ``board`` scopes it as the usage query does: ``None`` (or empty) either board,
    ``"Main"`` or ``"Side"`` that board alone. An archetype with no deck to offer
    is left out. Nothing is stored: a new bundle moves every pick with it.
    """
    decks = list(rows(conn.execute(
        """MATCH (a:Archetype)<-[:HAS_ARCHETYPE {isPrimary: true}]-(d:Deck)
                 -[:PLAYED_AT]->(e:Event)
           WHERE d.placement IS NOT NULL AND e.fieldSize IS NOT NULL
                 AND NOT e.event IN $skip
           RETURN a.tag, d.deckId, d.placement, e.fieldSize, e.event""",
        {"skip": _cut_only_events(conn)},
    )))
    if canon is not None:
        # Read apart and kept here: the engine takes the join above with the card
        # and its board in it at about one and a half times the cost (measured on
        # the 2026-12 record, 57 against 39 ms a card).
        running = {deck_id for deck_id, on in rows(conn.execute(
            "MATCH (:Card {canon: $canon})<-[cont:CONTAINS]-(d:Deck) "
            "RETURN d.deckId, cont.board", {"canon": canon},
        )) if not board or on == board}
        decks = [deck for deck in decks if deck[1] in running]
    if not decks:
        return {}
    dates = _event_dates(conn)
    newest = max(dates.values())
    # How far back each deck's event reaches: the first window holding it.
    reach = [_months_before(newest, months) for months in DECK_EXAMPLE_WINDOWS]

    def window(event: str) -> int:
        return next((i for i, start in enumerate(reach) if dates[event] >= start),
                    len(reach))

    # Each archetype's best so far, by its rank and with the event it was played at.
    best: dict[str, tuple[tuple[int, Fraction, float, str], str]] = {}
    for tag, deck_id, place, field, event in decks:
        rank = (window(event), Fraction(place, field), -dates[event].timestamp(), deck_id)
        if tag not in best or rank < best[tag][0]:
            best[tag] = (rank, event)
    return {tag: DeckExample(rank[-1], dates[event])
            for tag, (rank, event) in best.items()}


def pilot_catalogue(conn: ladybug.Connection) -> list[tuple[str, str]]:
    """``(displayName, pilot)`` for every pilot, in label order."""
    return [(name, key) for name, key in rows(conn.execute(
        "MATCH (p:Pilot) RETURN p.displayName, p.pilot ORDER BY p.displayName"
    ))]


def card_catalogue(conn: ladybug.Connection) -> list[tuple[str, str]]:
    """``(name, canon)`` for every card, in label order."""
    return [(name, canon) for name, canon in rows(conn.execute(
        "MATCH (c:Card) RETURN c.name, c.canon ORDER BY c.name"
    ))]


def card_deck_counts(conn: ladybug.Connection) -> dict[str, int]:
    """``canon -> decks`` for every card: the decks running it on either board, each
    deck once, and zero for a card no deck runs. What the Card picker lists its cards
    by, most run first (issue #326)."""
    return dict(rows(conn.execute(
        """MATCH (c:Card) OPTIONAL MATCH (d:Deck)-[:CONTAINS]->(c)
           RETURN c.canon, count(DISTINCT d)"""
    )))


def land_cards(conn: ladybug.Connection) -> set[str]:
    """The ``canon`` of every land in the catalogue. What the Cards tab's example
    chips leave out (issue #328): lands are in nearly every deck, so the cards in the
    most decks are lands, and one land's answer reads much like another's."""
    return {canon for (canon,) in rows(conn.execute(
        "MATCH (c:Card) WHERE c.type = $land RETURN c.canon", {"land": _LAND_TYPE}
    ))}


@dataclass(frozen=True)
class Coverage:
    """The scope of the graph a visitor is looking at: how many of each entity it
    holds and the span of years it covers (issue #115)."""

    events: int
    pilots: int
    decks: int
    cards: int
    first_year: int
    last_year: int


def coverage(conn: ladybug.Connection) -> Coverage:
    """Count the graph's headline entities and its year span, for the on-screen
    provenance surface (issue #115).

    One node count per entity and the Year bounds, all read from the built graph
    so the surface reports exactly what this artifact holds rather than a figure
    baked in at build time that a later graph would silently outdate.
    """
    def count(node: str) -> int:
        return next(rows(conn.execute(f"MATCH (n:{node}) RETURN count(n)")))[0]

    first, last = next(rows(conn.execute(
        "MATCH (y:Year) RETURN min(y.year), max(y.year)"
    )))
    return Coverage(
        events=count("Event"),
        pilots=count("Pilot"),
        decks=count("Deck"),
        cards=count("Card"),
        first_year=first,
        last_year=last,
    )


def archetypes_on_record(conn: ladybug.Connection) -> int:
    """How many archetypes are the primary tag of at least one deck: the whole a
    card's count of archetypes running it is a part of (issue #340), counted on the
    primary tag as :func:`card_usage_subgraph` counts that part."""
    return next(rows(conn.execute(
        """MATCH (a:Archetype)<-[:HAS_ARCHETYPE {isPrimary: true}]-(:Deck)
           RETURN count(DISTINCT a)"""
    )))[0]


def deck_points(conn: ladybug.Connection) -> dict[str, int]:
    """What each deck spends under the points list the graph was built from.

    The 7PH cost of a card depends on the context it is played in, and the source
    ships both: ``Card.points`` is what it costs in a deck and
    ``Card.pointsCompanion`` what it costs as a companion. They differ for the two
    cards that can be one, Lurrus of the Dream-Den and Lutri, the Spellchaser,
    free in the deck and 3 points as a companion. So a total is what every card in
    the deck costs across **both boards** (a sideboard card counts toward the
    limit), with one sideboarded companion charged its companion cost in place of
    its deck cost (issue #143).

    **Charged by the board, because the board is what the record says.** A
    companion in the main board is an ordinary creature and costs its 0; the same
    card in the sideboard is there to be companioned and costs 3. The source's
    two boards are all a decklist here says about the matter, so this reads them
    rather than a companion designation nothing in the snapshot carries.

    **One surcharge per deck, not one per card.** A deck names a single
    companion. Two decks in the record sideboard both cards, and the source
    charges 3 for one of them and nothing for the other, never 6.

    Derived here rather than stored on the Deck, because a total is a fact about a
    points list at a moment rather than about the deck: card values change with
    every points revision (the source ships ``pointsAtCreation`` beside
    ``pointsToday`` for exactly that reason), so a column would freeze whichever
    list the build happened to read (ADR 0002).

    Measured against the source's own ``pointsToday`` across the 4591 decks the
    graph holds, this agrees on 4524 of them (98.54%), against 91.00% for the
    plain all-board sum it replaces (``scripts/points_agreement.py`` re-measures
    both). The 67 that remain are characterised in
    ``docs/research/7phstats-insight-gap.md``; in every one it is the source's
    number that its own decklist cannot account for.
    """
    # OPTIONAL, and the null it sums to read as 0: the two source files can
    # disagree, so a deck the card index lists no boards for reaches the graph
    # with no CONTAINS edges. It costs nothing and is still one of the decks,
    # which a reader taking the share of the record over the limit divides by.
    # `sum` comes back as a Decimal, so both terms are cast to the ints these
    # values are.
    # DISTINCT because the sum is over cards and the match is over board
    # memberships: the format is singleton, so a card the source lists in both
    # boards of one deck (8 listings across 7 decks, all of them free) is one card
    # listed twice and pays once.
    points = {
        deck: int(total or 0)
        for deck, total in rows(conn.execute(
            """MATCH (d:Deck) OPTIONAL MATCH (d)-[:CONTAINS]->(c:Card)
               WITH DISTINCT d, c RETURN d.deckId, sum(c.points)"""))
    }
    # The companion cost replaces that card's deck cost rather than stacking on it,
    # which is what the difference charges: the sum above already counted the
    # sideboarded companion at its deck cost. Both companions are free in the deck
    # today, so replacing and stacking agree on every deck in the record and the
    # measurement below cannot tell them apart; replacing is what the source's field
    # says, and is what stops a revision that prices a companion in the deck from
    # silently charging it twice.
    for deck, surcharge in rows(conn.execute(
        """MATCH (d:Deck)-[cont:CONTAINS]->(c:Card)
           WHERE cont.board = 'Side' AND c.pointsCompanion > 0
           RETURN d.deckId, max(c.pointsCompanion - c.points)""")):
        points[deck] += int(surcharge)
    return points


def run_query(conn: ladybug.Connection, spec: QuerySpec) -> Subgraph:
    """Map a query spec to its query function and return the resulting subgraph.

    The single entry point over the query-function library: the v1 controls and
    the future v2 RAG agent both drive the graph through here. A new query means
    a function, a spec dataclass, its member in the ``QuerySpec`` union, and a
    case below.
    """
    match spec:
        case PilotNeighbourhood(pilot, pilot2):
            return pilot_subgraph(conn, pilot, pilot2)
        case CardUsage(canon, board):
            return card_usage_subgraph(conn, canon, board)
        case CardCooccurrence(canon, canon2, top_n, drop_lands):
            return card_cooccurrence_subgraph(conn, canon, canon2, top_n, drop_lands)
        case PilotAffinity(pilot):
            return pilot_affinity_subgraph(conn, pilot)
        case _:
            raise TypeError(f"unknown query spec: {spec!r}")
