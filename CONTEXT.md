# 7 Point Highlander Graph

A knowledge graph of the Australian 7 Point Highlander (7PH) Magic: The Gathering metagame. It links events, pilots, decks, and cards down to card attributes, for exploration and analytics.

## Language

### People and events

**Pilot**:
A player who registered a deck at an event. Keyed in the graph by a canonical upstream id, which may be a pseudonym or handle rather than a readable name.
_Avoid_: Player, user, competitor
_Exception_: the field-wide board says **player**. The "Player leaderboard" tab, its heading, and the FAQ entries about it are a public ranking of named people, read by the community those people are in, where "player" is the word they use for themselves and "pilot" is only the schema's; the plain-English rule that governs user-facing copy (issue #156) wins on that surface (issue #200). The line is the scope of the claim, not the surface: one deck or one entrant is a **pilot** ("every pilot here is measured on the same kind of event", "the standings rank 137 pilots"), while the field-wide board as a whole is a **player** leaderboard. One other surface takes the exception (issue #412): the leaderboard's box in the head of a pilot's page, which is the board speaking on that page, is labelled "Player leaderboard" and reads "94th of 169 ranked players". The rest of that page, and the FAQ entry about it, say **pilot**. On the tab itself the standings' name column is headed "Player" and its finder is "Find players" (issue #417), which is the board speaking. A count of people with a deck on record stays **pilots** there as everywhere: the finder searches "1,431 pilots", and the card says how many "other pilots are not ranked yet".

A second, narrower exception (issue #346): the Community page says an event's **players** for the people its Field Size counts ("sized by its players", "311 players"). A field counts everyone who entered, whether or not a deck of theirs is on record, so they are not all Pilots, and at a Teams event, where the field counts teams, the page counts the pilots on record and still calls them players so that every dot is in one unit. A count of people with a deck on record stays **pilots** there as everywhere ("pilots on record").

The surface was called the "Best player race" until it was renamed: **best** asserted precisely what ADR 0017 measured and refused, that the board identifies the best pilots (only 4.9 of the top 8 survive a resample, and rank 7's honest interval runs 1 to 40). The code keeps its race vocabulary (`RaceCell`, `RACE_*`, `_race_*`) as the internal name for the running-score trajectory the tab's chart drew until #396 removed it, and which the tool still returns; only `player_leaderboard`/`PlayerLeaderboard` took the new name, because those carried the word the rename was for.

**Display Name**:
The human-readable name for a Pilot, recovered from deck titles. The primary player identity (ADR 0007): ids that recover an identical name (case-insensitively) are the same person, joined automatically on every build, unless a curated `[[split]]` or `[[reject]]` keeps them apart (ADR 0009); a deck a `[[deck_pilot]]` moved off a real id also stays apart from that id (issue #378). Not the graph key: the node keeps a canonical upstream id.
_Avoid_: Real name, player name (as a key)

**Candidate pair**:
Two Pilots whose Display Names relate by shape (a nickname, a handle, a one-letter typo, a bare first name against a surnamed one) and so may be one person. Every build derives one of three states for each, writes nothing, and reports the pairs whose state changed (ADR 0028): **merged by rule** (their decks say one person: the closest lists on one primary archetype at different events clear the bar set for that name shape, judged raw and against the matched stranger pool), **separated** (both registered at one event, so two people), or **watching** (everything else, which is two nodes, the graph's default). The dictionary holds only overrides: a `[[reject]]` or `[[split]]` beats a rule merge, a `[[merge]]` beats the separator.
_Avoid_: Under-merge, queue, held pair (the pair watchlist retired with issue #273)

**Hub**:
A Pilot that may hold several people: a bare first name, or an id the event split numbers into a family because it entered one event more than once. A hub is never separated by rule, a numbered family merges by rule only when it shares no event with its partner, and a bare first name merges by rule only as a single deck (ADR 0028).

**Event**:
A 7PH tournament or teams competition at which pilots register decks. It happened at some point in time, but the source records no date for it, so the graph places it no more precisely than its Year.
_Avoid_: Meet, comp

**Record**:
Every Deck on file for one Pilot, one per Event they entered, newest first: what a pilot's Finishes card draws, a dot an event or, for one or two events, the facts of each (issue #411). Each is a Deck with its Event, its primary Archetype and its Placement over the Field Size. Ordered and dated by the event's first deck registration, the proxy ADR 0013 places an event by on a timeline, since the source records no date for an Event.
_Avoid_: Results, history, career

**Major**:
An Event with a Field Size over 64 that published its field and not just a top cut. The events the player leaderboard scores, and the ones the Community page draws solid and names in its largest-field figure (every event is named under the pointer on its own dot since issue #340). One function says which they are (`trends.major_events`), so the two pages count the same ones (issue #346).
_Avoid_: Big event, premier event (a size alone does not make one: a published bracket of 80 is not a major)

**On record**:
What the graph holds because a result naming it was reported: a pilot, an event, a deck, a card. The Community page (issue #346) counts only that and says so in these words ("pilots on record", "every event on record"). The record is what was reported, so a count is of decks on file and nothing more: no sentence there says the community grew, and a pilot absent from a year is in no count of it and is never said to have left. The page names its source once, word for word: "Built from results the community reports on Moxfield." The upstream stats site is not mentioned on it.
_Avoid_: Grew, growth, new players, joined, left, churn, retention, active (each claims something about people that a reported deck does not show)

**Year**:
The calendar year an Event took place, derived from the earliest deck creation among its decks. The graph's temporal dimension: the axis for slicing the metagame over time. A proxy, since the source carries no event date, and the finest granularity that proxy honestly supports (ADR 0006).
_Avoid_: Era (a rules period, not a calendar one), season, date

### Decks and cards

**Deck**:
One pilot's singleton entry at one event, with a placement result. The central hub of the graph.
_Avoid_: List, entry

**Deck example**:
An archetype's best recent deck, linked on Moxfield; on a card's page, the best recent one of the archetype running the card on the board picked. Read from the graph when the page draws, never stored (ADR 0033).
_Avoid_: Sample list, reference list, best deck

**Decklist**:
The cards composing a deck, split across boards.

**Board**:
The section of a decklist a card sits in: Main or Side.
_Avoid_: Maindeck, sideboard, mainboard

**Card**:
A distinct Magic card identified by its canonical name, carrying type, mana cost, mana value, colours, and point value.

**Canon**:
The canonical lowercase card name that identifies a Card and joins it to external card data.
_Avoid_: Slug, key

### Classification

**Archetype**:
A named strategy engine a deck embodies (for example Grixis, Storm, Lands). A deck may carry several, each weighted, with one primary. The weights are usually lopsided, so a deck normally belongs to one engine outright: median primary weight is 100 and median secondary 5. The tail is real, though, with about a fifth of secondary tags above 25 and 111 of 4590 primaries below 50. Key every archetype figure to the primary tag alone (ADR 0020, widened to every figure by ADR 0023), since counting every tag sums to roughly 160 percent of decks where figures sum, and pools a mixture of other engines rather than a larger sample of this one where they do not (Golgari carries 121 decks at any weight and 8 as a primary). The source tags archetypes off the title the pilot typed, and its tagging is taken as given with two curated exceptions, applied at build: a deck it filed under the wrong archetype is reclassified one deck at a time (`[[deck_archetype]]`), and a code it mints only for a second spelling of one deck is folded into the other (`[[archetype_alias]]`, GF Storm into Gluten Free Storm). Each steps aside once the source moves under it, since its later tagging is the long-term answer, and the build counts it so it can be retired; it applies again if the source moves back (issue #374). A version of a deck is not folded but grouped: every figure, finish, trend and pilot page serves the archetype's **Family**, and every surface still calls it the archetype (issue #381).
_Avoid_: Deck name, tag

**Family**:
An archetype with the versions of it the source tags as their own archetypes (Grixis with Bus Stop Grixis and Grixis Oko; Rakdos with Rakdos Aggro and Rakdos Eclipse), which is what the site serves wherever it says "archetype". No surface prints the word "family", as no surface prints "Macro". Derived at every build from the source's own tags: the source tags most versions with their parent as a second tag at low weight, so a code joins a parent when at least 95% of the decks it is primary on carry that parent, judged only where it is primary on 5 decks or more; a code with two such parents joins neither and is listed for a ruling. The rule reads the source's tags after the spelling aliases fold and before the per-deck overrides, and the grouping runs after pilot identity, whose rules must keep comparing decks on the source's codes (ADR 0028); an overridden deck is grouped with the code it was moved to. The owner rules only on exceptions (`[[archetype_family]]`, a code into a named family or, naming itself, kept out of any), by one test: a code belongs to the family whose engine its decks are built on, so a ruling can file a code against its own tags (Golgari Cradle under Cradlehoof, not Golgari), and it moves the code whole, never a single deck (ADR 0031). A ruling steps aside once the source stops carrying a code it names. Each build lists every family, the codes left with two parents and the membership that changed since the previous build, and none of these blocks a build (issue #381).
_Avoid_: Version merge, parent archetype, meta-archetype

**Macro**:
The broad strategic class of a deck: aggro, midrange, control, tempo, combo, prison, or ramp. No surface prints the word "Macro", so user-facing copy calls it a **broad class** and glosses it with the values ("aggro, control and the like"); the term itself would be jargon on a page written for any visitor, and "strategy" is the reading it must not drift back to (issue #142).
_Avoid_: Strategy

**Colour**:
One of the five Magic colours (W, U, B, R, G) associated with a card or deck. A card may be several colours.
_Avoid_: Colour identity (that is a combination)

**Colour Identity**:
The specific combination of colours a deck plays (for example UBR), derived from the deck's colours.
_Avoid_: Colours (the individual atoms)

### Format rules

**Points**:
The 7PH cost assigned to a powerful card. A legal deck spends at most 7 points, or 8 with the accessibility bonus. Most cards are 0 points. A card has two costs, not one, because the cost depends on the context it is played in: see Companion. A deck's total is derived (`query.deck_points`) and never stored, since it is a fact about a points list at a moment rather than about the deck.
_Avoid_: Cost (that is mana), price

**Companion**:
A card a deck names from its sideboard instead of playing in the deck, at a point cost the same card in the main board does not pay. Two cards in the format can be one, Lurrus of the Dream-Den and Lutri, the Spellchaser: free in the deck, 3 points as a companion. A deck names at most one, so a total charges the surcharge once (issue #143).
_Avoid_: Sideboard creature, partner

**Points Version**:
A dated revision of the points list. Card point values change over time as versions are released.
_Avoid_: Update

**Era**:
The period between two Points Versions, during which point values are fixed. Defines what was legal when a deck was built. Not a Year: an Era is bounded by points-list revisions, so its boundaries fall wherever a version lands, and one year may hold several Eras.
_Avoid_: Season, period, year

**Reserved**:
Whether a card is on Magic's Reserved List. A deck running none of them earns the accessibility bonus.

**8-Point Deck**:
A deck that runs no Reserved List cards and may therefore spend 8 points instead of 7.
_Avoid_: Accessibility deck

**Placement**:
A pilot's finishing rank at an event, and its normalised form for cross-event comparison. Every metric reads the normalised form, so a rank the project knows is always normalised, against the event's Field Size, whether the source scored it or the project recovered it (ADR 0016).
_Avoid_: Rank, position, result

**Field Size**:
The number of entrants a Placement is normalised against. The source ships one per Deck, and where a count contradicts it the build corrects it and re-ranks that event's norms, recording which rule decided (ADR 0015). Stored on the Event, and read from there rather than recovered by inverting a norm.
_Avoid_: Event size, tournament size, entrant count (the corrected field is not always an entrant count)

**Imputed**:
A value the project decided rather than the source supplying it. Recorded beside the value as the name of the rule that produced it: null where the source's own number stands, a rule name where a pass here produced it, and `none` where a rule was looked for and none fit. Every uncertain value carries one (`Deck.placementImputed`, `Deck.normImputed`, `Event.fieldImputed`), so "which of this thing's numbers did we decide, and under what rule?" is one query for every class of uncertainty (ADR 0016).
_Avoid_: Inferred, guessed, flag, derived (a derived value like Year is not an uncertain one)

**Repair**:
A ruling about one of the source's own records, applied to every snapshot as it is loaded and before the gate or any guard reads it: a deck held out of the graph, decks refiled to an Event the source does not have, or a value adopted for an immutable fact upstream rewrote. Checked in at `curation/repairs.toml`, keyed on deck ids, each with a one-line reason and the snapshot it was written against (issue #268). Not a curation decision, which is about identity or classification and applies at build, and not an edit to a snapshot, which is upstream's bytes and stays so. A field a refile states is Imputed under the rule `refiled`, since the source never counted it. The gate compares repaired snapshots, so upstream moving under a repair (refiling or dropping the deck, rewriting the adopted fact again) is reported, not flagged: the build keeps, per repaired deck per snapshot, what the source held there, and the reconciliation report's `source_repairs.moved` names each deck whose source filing changed from the ruling's snapshot on (issue #278).
_Avoid_: Fix, patch, snapshot edit, override

**Figure**:
A corpus number the FAQ quotes or the Community page shows (settled fields, teams events, the bracket-against-field finish averages, the numbered and paired names, the leaderboard size, multi-archetype decks, the Golgari example, the coin-close archetypes; and, as one `community` block, every number and all chart data of the Community page, issue #346). Derived by the build from the promoted graph, by the chart functions' own definitions, into `figures.json` beside the database, so the figures promote and roll back with the bundle and a deploy carries them (issue #264). The build is where they live because the slow one (the archetype-pair sweep) takes minutes. A figure is a measurement of the bundle it sits beside, never a number typed into prose. The FAQ answers are templates the app fills from the file when it starts (issue #265), so a figure reaches a reader only through it. The Community page is built from the same file the same way.
_Avoid_: Constant (a rule constant is design, not data), hand count, prose number

---

See `docs/research-log.md` for cross-session data insights and handoffs.
