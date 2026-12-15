# Hidden gems are removed: the list could not show that a card helps

The owner ruled on 2026-12-15 that the feature goes whole (issue #403, built by #437):
"i want to drop the hidden gem feature all toghether from the system. I feel it is
adding very little, and it is mostly biased to a few players lifting a card."

This supersedes ADRs 0012, 0019, 0020, 0026 and 0027, which stay as the record of what
was tried. The tab, the rule in `query.py`, its figures in the bundle, its four FAQ
entries, its Community doorway and `scripts/gem_sweep.py` are deleted. Nothing about
gems moves onto another page.

## What was measured before the removal

On the 2026-12 record: 6,780 scored decks carrying a primary tag, 97 archetypes, 1,426
pilots. The scripts were read-only and throwaway, so the method is stated here.

**The list was two cards, and about one of them was luck.** Urza's Bauble in Lands (11
decks, 7 in the top 20%, 4 pilots, odds 0.83%) and Fiery Impulse in Blue Moon (8
decks, 5 in the top 20%, 6 pilots, odds 0.96%). The build's own count was 1.1 of the 2
expected by luck.

**No other setting of the rule worked.** The sweep on this record: 320 cells, 1
qualifying, the shipped one, at 0.9 genuine finds. It qualified only under the 60%
luck allowance of ADR 0031. Under ADR 0020's own half-luck bar no cell qualified.

**Neither card cleared its bar without one pilot.** Setting aside the pilot with most
of the card's top decks and scoring the rest by the same rule:

| Card | Top decks a pilot | Without the heaviest pilot | Odds it is luck |
|---|---|---|---|
| Urza's Bauble in Lands | 3, 3, 1 | 4 of 7 in the top 20% | 11.3%, against a bar of 1% |
| Fiery Impulse in Blue Moon | 3, 1, 1 | 2 of 5 in the top 20% | 1.5%, against a bar of 1% |

At looser cells the same test left 6 of 20 flagged cards (ceiling 10%, floor 5, bar
0.05) and 7 of 51 (ceiling 15%). The pilots behind each card also split on whether
they did better with it: Urza's Bauble's finished at a mean of 0.301 with it and 0.455
without (10 decks, 0 best), Fiery Impulse's at 0.258 with it and 0.180 without (12
decks).

**A flagged card did not keep landing in the top fifth.** This is the test no gem ADR
had. Cards were flagged on the decks before a date, by the app's own null (asked
inside each event, charged for repeat pilots), and the same card in the same archetype
was read on the decks after it, against the count its events predict. Three split
dates: 2026-01-27, 2026-04-26 and 2026-08-15. The shipped cell flagged no card on any
of the three earlier slices, so two looser cells stood in for it.

| Flagged before the date | Decks after it | In the top fifth, against chance |
|---|---|---|
| Cards, ceiling 15%, floor 5, bar 0.05 | 112 to 160 | 0.61x to 0.95x |
| Cards, same cell, bar 0.20 | 779 to 915 | 1.01x to 1.08x |
| The same cards, played by pilots who had not run them before | 86 to 757 | 0.40x to 1.01x |
| Rare cards the rule did not flag | 9,098 to 12,414 | 0.95x to 0.97x |
| Control: pilots flagged the same way (5 decks or more) | 117 to 325 | 1.42x to 1.69x |

The control is what makes the flat reading count. The same test pointed at pilots sees
them stay strong, so it can see a signal where there is one. Pointed at cards it sees
none.

**Most of the format could not be asked.** 10 of 97 archetypes held the 200 scored
decks the rule needed, 44% of scored decks between them, and 353 cards were screened.

**The rule was not blind to pilots.** A flagged card was less concentrated on one
pilot than a rare card the rule passed over (the heaviest pilot held about 48% of its
top decks, against 72%), because the rule already charged for repeat pilots. Once
pilots are charged for, almost no card signal is left. ADR 0020 had measured as much:
"Rarity in this corpus marks brewing and inexperience more than hidden tech".

Not measured: how many readers opened the tab. The usage record (ADR 0030) cannot see
a tab being opened.

## Why removed and not retuned

Three times a refresh retired the shipped cell and the sweep named another (ADRs
0026, 0027 and 0031). The list went from 36 cards under the first rule (ADR 0016) to
2, while the bar for luck rose from a half to 60%.
Issue #403 asked for three prototypes of a better view of the list. They were not
built, because the fault is in what the list can hold, not in how it is drawn: the
record has no card signal that survives its pilots, at any setting.

## Consequences

- Seven tabs: Community, Pilots, Player leaderboard, Metagame, Archetypes, Cards, FAQ.
  The Community page has five doorways.
- The co-occurrence graph is the last graph the app draws. No graph draws a deck or an
  archetype any more, so a clicked node is a card or a pair's intersection, and the
  panel beside a graph states no deck's event, finish or list.
- ADR 0031's 60% luck allowance was written as a general acceptance of uncertainty and
  governed this one list. It has no list left to govern and no constant in the code.
  Its paragraph on gems inside a family has nothing left to apply to.
- ADRs 0021 and 0022 each say hidden gems keep the events that published only their
  cut. That sentence has no subject now. The FAQ's entry on finishes names the two
  charts that still keep those events: a pilot's Finishes chart and the head-to-head.
- The oracle (`baseline/subgraphs.json`) loses its `gems` case and its
  `gem_archetypes` catalogue, and every other answer is proven unchanged. A gem's
  odds were the last float a node carried, so the comparison is exact now and the
  tolerance left `baseline.py`. `scripts/compare_bundles.py` keeps a tolerance of
  its own for the floats in a figures file.
- A refresh no longer re-runs a sweep, and the bundle's figures file no longer carries
  `gems_listed` or `gems_expected_by_luck`.
- The build no longer runs the query layer. The gem figures were the only ones it
  derived from `query.py`, so `query.py` and `numfmt.py` leave the build's inputs
  (`provenance.BUILD_INPUTS`) and join the modules the gate reads live
  (`baseline.GATE_INPUTS`). A query change needs the gate proven and no rebuild; a
  trends change still needs both.
- `docs/research-log.md` said in July 2026 that hidden gems was the last view to tune
  and not to reopen view tuning on a hunch. This was not a retune. The reason is the
  holdout above.

## What would reopen it

A card-level signal that holds out of sample: cards flagged on earlier decks landing
in the top fifth more often than chance on later decks, for pilots who had not played
them before. At the record's present size no setting shows it.
