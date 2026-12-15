# A deck example is the best recent finish against its field

> Amended by issue #441 (2026-12-15): the "Meta share table" named below is Metagame's one table, "The field in" a year. The deck example is its last column, the archetype's and not the year's, whatever year is picked.

Ruled with the owner on 2026-12-15 (issue #430, its grilling comment, and one ruling in
the session that built it). Written after the owner's look at the running app, as the
issue's done bar asked.

A **deck example** links one real deck on Moxfield, in three places and nowhere else:
the Meta share table (a "Deck example" column), an archetype's page head ("Grixis (Deck
example ↗)", one beside each name of a pair), and a card's Usage table (a column, the
best recent deck of that archetype running the card on the board picked).

## The rule

One function, `query.deck_examples(conn, canon=None, board=None)`, picks for every
archetype at once, and all three places call it.

1. **Rank by place over field size**: the share of the field at or above the deck. 5th
   of 311 (1.6%) beats 1st of 24 (4.2%). A good result at a major already wins this way,
   so majors need no rule of their own.
2. **Only events that published their field.** Top-8 brackets are left out by ADR 0022's
   skip list (`trends._cut_only_events`): at half of them the field is the build's floor
   of 24, not a count, and the field is half the score.
3. **The last 3 months first, then 6, then 12, then everything**, in calendar months
   (`trends._months_before`) back from the newest event on record, an event dated by its
   first deck registration (ADR 0013).
4. **Ties go to the newer event, then the lower deck id.**
5. A deck counts under its primary archetype only (ADR 0023), served as its family (ADR
   0031). With a card, only decks running it on the board picked count.

The link's text is the event's month ("Nov 2026 ↗"), so every link states its age and no
cutoff is needed. It never names a person. An archetype with no eligible deck shows an
empty cell.

## Rejected, with the measurement on the 2026-12 record

- **The usual normalised finish**, (place - 1) / (field - 1): every win scores 0, so 1st
  of 24 beats 5th of 311.
- **Majors whenever the archetype has one**: it linked 192nd of 205 for Tinker and 204th
  of 217 for Omnath. In 35 archetypes it picked a major deck that a smaller event in the
  same window beat.
- **A major top 8 first, then the ranking**: never picks from the bottom half, but it
  needs a second rule to explain, for a difference in 7 archetypes.

## Nothing is stored

The pick is read from the graph when the page draws: at startup for the Meta share table
and the archetype pages, as the rest of those pages are, and on each draw for a card's
page. No link is kept or curated. A refresh moves every link with no edit, since the
windows count back from the newest event on record.

## On a narrow screen

The Meta share column is left out on a phone: the archetype's page is one tap away. On a
card's Usage table the grilling kept the column on a phone, but at 390px the table is
332px, its name column needs 100px and the heading about 101px, so it cannot fit. The
owner ruled in the session (2026-12-15) that where there is no room, the column goes and
the link is a line under the archetype's name ("Deck example, Nov 2026 ↗"). That is under
776px, and from 900px to 1,119px, where the box of broad classes sits beside the table.

## How it is held

- Fixture tests, expectations derived by hand: one case each for the field ratio, a
  bracket left out, each window, both tie-breaks, and the card and board filter.
- A real-record test grades every archetype's pick and every card on record under each
  board (79,481 picks on the 2026-12 record) against an oracle computed apart from the
  pick function. It runs after every rebuild, as the refresh runbook already says.
- Mutants of each rule are killed: the card filter, the board, brackets back in, the
  windows reordered or dropped, the ratio put before the window, and each tie-break.
- An app test builds twice, the second time with a newer and better Grixis deck, and
  holds all three places to the new deck and its month.
- Browser tests for the three places, looped 10 times, and the layout widths above.
