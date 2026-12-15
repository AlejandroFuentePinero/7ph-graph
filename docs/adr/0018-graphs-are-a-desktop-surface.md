# The graph is a desktop surface, and phone fit is not forced onto it

Issue #161 found that at phone width the interactive graph drew bare coloured dots: vis.js drops a label once its size times the fitted zoom falls under about 4px, and a 67-node neighbourhood fitted into a 390 CSS px frame lands well under it. PR #174 fixed that head-on, solving the label size from the fitted zoom, stretching the layout onto the frame's shape, and stating a fallback where names could not fit. Every acceptance criterion was measured and met.

It was reverted anyway (commit 40505c8 is the fix; this ADR rides with the revert), because review in the running browser found the phone fit was paid for at the width where the graph is actually read:

- **Dead physics.** The stretch moves nodes directly, which physics would undo, so the settle froze physics after stabilisation. Dragging a node no longer pulled its neighbours, at every width.
- **Bowed edges.** The edges use vis.js dynamic smoothing, whose curve control points are solved by that same physics. Frozen mid-flight and then left behind by the stretch, they bent every edge.
- **Oversized quantities.** Edge labels (the percentages) were pinned to the same fixed 12 CSS px as node names instead of scaling with the zoom.

## The decision

A 67-node neighbourhood on a 390px screen is not a readable object, labelled or not, and making it one is not worth degrading the desktop rendering. The central claim of this system against the 7phstats site is better visualisation, and that claim is made on a desktop browser. So:

- Graph views target desktop width. Phone-width graph legibility is a non-goal and will not be forced; a phone reader's answers are the colour key, the details panel, and the charts, which do fit.
- No mechanism that serves phone fit may regress desktop interaction or rendering. #161's three regressions above are the concrete tests.
- This narrows the v1 PRD's (#85) phone-primary framing for the graph specifically. Criterion 11 still holds as it always did (the colour key names each kind, so colour is not the sole encoder); criterion 12 (fills its space from phone width up) is withdrawn for graph frames.

Desktop label legibility remains a real, open problem on its own terms: pre-#174 desktop labels drew around 5px effective, and the densest view may cross the 4px drop threshold. That is #178, which inherits #174's diagnosis and paint-measuring harness (`tests/test_graph_phone.py` at 40505c8) without its constraints.

A future pass that sees unlabelled dots on a phone should land here, not re-file #161.

## Amended 2026-11-16 (#331)

Two changes to the desktop graph touch what this decision guards. The three regression tests above pass unchanged.

- **Two nodes are heavier.** Where two subjects of a graph share a neighbour (the pilots of a head-to-head share every event), each is given a mass of 25 against the 1 of every other node, so the two rest apart instead of one over the other. This is a parameter the simulation runs with, not a freeze: physics stays on, no node is pinned, and none is moved after the layout. Starting positions were tried first and change nothing. _Amended 2026-12-14 (#422): the head-to-head draws no graph, so its two pilots are no longer an example of two weighted nodes. The weight is removed from the renderer with them. The only other graph it was set on, two cards' co-occurrence, is fully pinned with physics off (60 of 60 sampled), so it moved nothing there._
- **A quantity is read at rest and on focus differently.** At rest an edge's quantity keeps vis.js's own size, scaled by the zoom, as the third regression holds. While a node is hovered or selected, the edges it reaches state their quantities at the size of a name, and the others are not drawn.

The design doc has the measurements, under "The subject, and a node in focus (#331)".

## Amended 2026-12-14 (#432): a card's overview draws no graph

A card's usage graph is no longer drawn. #401 picked a table of archetypes beside a box of broad classes in its place and #432 built it, as #419 had done for a pilot's archetype affinity. So neither overview draws a graph, and on a phone both are read in full. With the pilots' head-to-head a chart since #422, the graphs that remain are a card's co-occurrence and the hidden gems, and this decision stands for them as written, but for one clause. Neither labels an edge, so the third regression (an edge's quantity solved up to the size of a name) and the #331 note on a quantity at rest and in focus apply to no graph, and the renderer no longer draws a quantity on an edge.

## Amended 2026-12-15 (#436): the Cards tab draws no graph

A card's co-occurrence is no longer drawn as a graph. #402 picked a table of the cards played with it, each stated as two shares (of the decks with the card, and of every other deck), and #436 built it. With the hidden gems gone since #437, no view in the app draws a graph, so this decision guards nothing that is drawn today. It stands as the ruling a future graph would start from: a graph view targets desktop width, and no mechanism that serves phone fit may regress desktop interaction. The renderer, its hosted library and the panel beside a graph were removed with the last graph.

