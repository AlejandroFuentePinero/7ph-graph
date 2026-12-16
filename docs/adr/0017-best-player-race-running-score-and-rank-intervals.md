# The best-player race plots a running score, and every rank carries its interval

> **Renamed. The surface below ships as the "Player leaderboard" tab, and the tool as
> `player_leaderboard()`.** "Best" asserted exactly what the bootstrap in this ADR
> refused: 4.9 of the top 8 survive a resample and rank 7's honest interval runs 1 to
> 40, so a title claiming the board names the best pilots outran its own evidence.
> `CONTEXT.md`'s Pilot entry owns the live wording; the code keeps its race vocabulary
> (`RaceCell`, `RACE_*`, `_race_*`) for the running-score trajectory this ADR decides,
> which is why "the race" reads on below. Nothing here about the quantity, the interval
> or the populations changed.

> **Amended by [ADR 0021](0021-a-pilots-level-is-read-only-from-events-that-published-a-field.md).**
> Two of the 21 majors counted below published a top-8 bracket rather than standings, so
> the only finishes on record at them are good ones and attending could only help. The
> race now scores **19** majors over **137** contenders, not 21 over 139, and the drawn
> eight changes by one place. Every figure below that counts majors, contenders or the
> field average is therefore stated against the wider pool; the reasoning is unaffected,
> and the permutation and bootstrap findings were both re-run and hold (top-8 stability
> is still 4.9 of 8). The same ADR applies the rule to `pilot_performance_over_time`,
> where it moved 83 of 602 drawn points.

> **Amended 2026-12-14 (issue #396): the chart this ADR decides is no longer drawn.**
> The "Score over time" card was removed from the Player leaderboard tab; the
> standings and the interval on every rank stay, and so does everything measured
> below. The [note at the end](#amended-2026-12-14-396-the-chart-was-removed) says
> why. Read "the chart" below as the record of what was drawn and why.

Issue #135 built the race as a rolling window: five sample points, each the shrunk mean of a pilot's finishes at majors in the 18 months ending there, drawn as eight lines over a faded layer of every other contender. It was tested, reviewed, and waiting to land when the shape it draws was measured directly.

The movement was noise. The chart now plots a **running** score instead, and the leaderboard beside it states the interval on every rank rather than presenting an ordering the evidence does not support.

## The rolling window drew reshuffling, not form

The test is a permutation. Take each contender's own major finishes, shuffle them across their own event dates, and rebuild the windows. That destroys every trace of *when* a pilot played well while preserving how well they played overall and which events they attended, so whatever movement survives is the window machinery reacting to sampling rather than to form.

| | mean within-pilot swing across the five windows |
|---|---|
| observed | 0.0915 |
| shuffled (400 permutations) | 0.0885, 90% range 0.0823 to 0.0947 |

The observed value sits inside the shuffled range. Real movement beyond noise is +0.003, about three percent of what the chart drew. The lede promised "how they rose and fell" and the picture could not deliver it.

The cause is not the window length, it is the record. There are 21 majors in the graph. The median plotted point rested on 4 majors and the floor allowed 2, and a rolling mean over four observations of a quantity this noisy is mostly noise. Widening the window trades the claim away entirely; narrowing it was already measured and rejected during #135's grilling (disjoint 6-month buckets collapse to a split-half rho of 0.19).

A caption cannot rescue a chart whose central visual claim is false, so the y quantity changed instead.

## A point is now everything up to its date

Each sample date counts every major the pilot had played by then, scored with the same empirical-Bayes shrinkage. The series is the accumulation of evidence about a pilot, not a claim about their form, and every reading it offers is one the data supports:

- A line rising is a thin record thickening under a pilot who was always this good. Shrinkage holds a short record near the field average until there is enough of it to say otherwise, so early points are pulled toward 0.577 and separate as the evidence arrives. The caption and the FAQ both say this, because the opposite reading ("the pilot improved") is the natural one and is wrong.
- The last point of every line **is** that pilot's career score, by construction, because the newest sample date is the newest event in the graph. The right edge of the chart is the leaderboard, line for line.
- The faded layer behind the eight now carries a reading of its own. Contenders above the lowest drawn line run **36, 33, 10, 5, 0** across the five dates: the field starts undecided and closes on an answer, and at the right edge nothing crosses the drawn eight.

That last property also resolves a real defect in the rolling version. Because the eight were picked on career score while the y axis was an 18-month slice, contenders outside the eight routinely held the highest points on the chart, which read as a bug and was in fact the chart disagreeing with its own legend. Under the running score the two cannot disagree at the edge.

The cost is honest and worth naming, and it is larger than a caption change. Issue #135 is titled "a temporal ranking chart of the top pilots over time" and asked for "who was on top in each era, who climbed, who faded". **The chart that ships cannot answer that, and neither could any chart built on this record.** There are 21 majors in the graph, a median of 4 behind a window point, and the permutation test above puts the answerable signal at three percent of what was drawn. The delivered chart answers a smaller question honestly ("how fast did the record decide?") in place of a larger one that had no answer. The alternative was not shipping the tab, and that was weighed. A reader should not take the tab's presence as evidence that "who was best when" is a question this data holds.

## The eight are a group, and the leaderboard now says so

The rank column was the second overclaim. Scores at the top of this board are separated by thousandths against a median of 8 majors per contender. Bootstrapping the standings, redrawing every contender's finishes with replacement and rescoring the whole field 1000 times:

- Only **4.9 of the top 8** survive a resample. On average three of the eight places belong to somebody else.
- **15 contenders** hold a one-in-ten claim to a top-eight place, including Richard O at 25% from a shown rank of 18.
- Rank 2 is the only firm place, at 89%. The other seven run 50% to 69%, and rank 7's honest interval is 1 to 40.

So `RaceCell` carries `rank_low` and `rank_high`, the 90% interval over those resamples, and the leaderboard renders it as a "Rank could be" column beside the rank. A rank of 4 that could be 17 is a different claim from a rank of 4, and a reader has to see the two together to make it.

The resampling redraws the **whole field** each time and re-estimates the shrinkage inside the loop, because a rank is a statement about a pilot against the others: holding the others still would measure something else. It is seeded (`RACE_RESAMPLE_SEED`), so a rebuild of the same artifact draws the same bounds and a moved bound means moved evidence. It assumes a pilot's finishes are draws from one fixed level, so genuine improvement is booked as noise and the interval is conservative; not conservative enough to turn a coin flip into a certainty.

The interval lives on the cell rather than being derived by a caller because it depends on the whole field's records, which no consumer holds. It is deliberately cut-independent: a `P(top 8)` column would have put the app's eight-line display cut inside the tool, which ADR 0013 keeps out of it.

## What was measured and left alone

Three changes were considered against the same evidence and rejected, which is most of why the two above are the right ones.

**A win bonus.** The metric is nearly blind to winning: `placementNorm` is uniform ordinal, so at the 306-player major first beats second by 0.0033. Three of the top eight have never won a major, and three of the four multiple-major winners sit outside it, which reads as broken to anyone who follows the scene. But adding a win-rate term does not predict future results any better: split each pilot's career chronologically and predict the later half from the earlier, and the score moves from r = 0.375 to 0.383 against a standard error of 0.094. The complaint is real and the fix does not work, so the metric stands and the FAQ carries the caveat.

**Every candidate statistic ties.** Predicting the later half of a career from the earlier (n=116, pilots with 6+ majors): mean of best 2 scores 0.391, the mean 0.375, the median 0.375, best single finish 0.357, top-10% rate 0.331. One cluster inside the standard error. Inverted standard deviation scores −0.024, so consistency in the sense of *low variance* carries no signal at all; what predicts is level, and every way of measuring level works about equally well. The mean is kept because nothing beats it and it is the one that uses every observation. That is the defence of the metric, and it is an empirical one rather than a philosophical preference for consistency.

**A higher career gate.** Raising `MIN_CAREER_MAJORS` from 5 to 10 moves top-8 stability from 4.9/8 to only 5.8/8 while the contender pool collapses from 139 to 38. It buys less than it costs.

Also settled and not revisited: **majors only**. Non-major results predict later major results about as well as major results do (r = 0.401 against 0.410), and including all events would lift split-half reliability from 0.476 to 0.598. That is a real gain and it is declined, because the race is a question about the biggest events and mixing a mostly-locals record with a majors-only one ranks two different measurements as one (the reasoning `MAJOR_FIELD_SIZE` already records). The field-size distribution is bimodal with a clean gap, non-majors topping out at 64 and majors starting at 70, so the cut slices a real seam rather than a continuum.

## The finding is not local to this chart

The permutation test above is cheap and answers a question every trend surface in this repo makes an implicit claim about: is the movement I am drawing real? It was run against the two other surfaces that rest on the same quantity, and both fail in the same way.

**`pilot_performance_over_time` is worse than the race was.** A pilot's mean finish per year, permuted the same way over 115 pilots with three or more qualifying years: observed swing 0.2376, shuffled 0.2388, so real movement is **−0.0012**. Not small. Zero. A drawn point rests on a median of 3 events and 62% of points rest on 3 or fewer, with `MIN_PILOT_YEAR_EVENTS = 2` admitting a two-event mean. That chart has been shipping and draws pure noise. Filed as #175.

**The hidden gem band has the threshold form of the same problem.** Membership is a hard cut (`MAX_GEM_MEAN_NORM = 0.33`) applied to a noisy mean, so a card near the line is admitted on luck. Bootstrapping each candidate card's decks 1000 times, over the 51 archetype slices `gem_archetypes` offers (the only gem views the app can produce): of the 283 gems, only **57** hold the band in 90% of resamples and **137** hold it in under 70%, while **298** cards outside reach it in 30% or more. A card's mean is known to about half the entire between-card spread (typical standard error 0.0514 against a spread of 0.1038; split-half r = 0.410 over the 1,839 cards with 8+ decks), and a gem rests on a median of **6** decks. The band as a population is sound and ADR 0012's two-bound reasoning stands; what overclaims is presenting a threshold crossing as a fact. Filed as #176.

## The remedy is not portable, only the test is

The first drafts of #175 and #176 both proposed this ADR's running score, on the reasoning that a shared defect wants a shared fix. That was tested against the artifact for the pilot chart and **rejected**, and the correction is worth recording because it is the obvious mistake to make next time.

A running score works here because the race has a **field**. Its reading is relative: contenders above the lowest drawn line collapse 36, 33, 10, 5, 0 across the five dates, so the picture visibly starts undecided and closes on an answer. A single pilot has nothing to converge against, so none of that reading survives the move. Simulated over the 240 pilots the performance chart draws, with `_shrinkage` re-fitted to that population, the median running line moves **0.051** on a fixed 0-to-1 axis, 119 of 240 move less than 0.05 across the whole career, and **125 of 240 pilots have only two qualifying years**, so the median case is a two-point, nearly flat line. It would replace a chart that at least reports a real per-year mean with one that says almost nothing, and it would undo the first-year-to-last span #101 restored.

So the permutation test travels and the remedy does not. The rule stated below is deliberately "either the quantity changes or the claim does": for the race the quantity was the thing that could not be defended, and for the two surfaces above it is the claim.

Neither is changed here. What this ADR adds beyond the race is the **practice**: before a trend surface ships, permute the observations within each subject's own record and check that the drawn movement beats the shuffle. Where it does not, either the quantity changes or the claim does. It is a few lines of code, it needs no new data, and it would have caught all three of these before they were drawn.

## Consequences

`RaceCell` loses `window_start`; `window_end`, `window_score`, `window_majors`, `window_rank` and `window_contenders` become `as_of`, `as_of_score`, `as_of_majors`, `as_of_rank` and `as_of_contenders`. The old names described a span and the values are no longer spans. `RACE_WINDOW_MONTHS` is gone, `MIN_WINDOW_MAJORS` becomes `MIN_SCORED_MAJORS`, and `_race_windows` becomes `_race_sample_dates`.

The app's copy changes with the quantity: the lede, the chart caption, the hover, the x axis title, and the FAQ, plus a second FAQ entry on how settled the order is. The tool gains one dependency on `random`, seeded, and about 0.4 seconds of startup work for the bootstrap.

The oracle is unaffected: the race is a `Series`, and `graph7ph baseline` grades subgraphs.

## Amended 2026-11-16 (#336): the field is one band, and the interval is drawn

This ADR describes the chart as eight lines over a faded layer of every other contender. On the current record that layer was 176 dashed lines, which merged into a hatch that shimmered behind the eight. It is now **one shaded band**: at each sample date it runs from the lowest score among the other contenders to the highest. Nothing about the quantity, the eight, the interval or the populations changed, and no query did.

The band is the whole reach of the field and not its middle, because the reading this ADR gives the layer lives at its upper edge. On the current record the contenders above the lowest drawn line run **23, 5, 8, 1, 0** across the five dates (the 36, 33, 10, 5, 0 above was an earlier record), so the band's top sits among the drawn lines at the left and under all of them at the right. A band of the middle half would end at 0.614 at the newest date, 0.119 under the lowest drawn line, and would show none of that. What the band gives up is density: the lines showed where the crowd was thick, and the band shows only how far it reaches.

The interval this ADR puts on every rank is now drawn as well as written. Each standings row carries a bar from `rank_low` to `rank_high` on a track that is every place in the field, first to last, the same track in every row, with the two numbers still beside it. The column's header names the track's two ends and a tick on each track marks `rank`, so a row shows the rank and its interval together, which is what this ADR asks a reader to be able to see. The standings also come first on the tab and the chart second: the table is where the interval is, and it started a screen below the chart.

## Amended 2026-12-14 (#396): the chart was removed

The running-score chart ("Score over time") is no longer on the Player leaderboard tab. The owner approved the removal on 2026-12-13, as part of the audit tracked in #409. The tab is the standings card alone.

The reason is the one this ADR already gave, taken to its end. A reader opens a chart of scores over time to ask who is rising and who is falling, and this ADR measured that the record cannot say: the rolling window drew reshuffling, and the running score that replaced it draws a record filling in, which the FAQ had to tell the reader was not a pilot improving. "The delivered chart answers a smaller question honestly" was the defence above for shipping it. In use the smaller question, how fast the record decided, was not one a reader of the leaderboard brings, and the chart needed a paragraph of FAQ to stop it being read as the larger one. The alternative weighed above was not shipping the tab; the one taken now is the tab without the chart.

What the chart showed on the record it was removed on (the 2026-12-12 snapshot): it drew 8 of 169 contenders; the top-ranked line read 0.733, 0.726, 0.727, 0.756 and 0.787 over 4, 8, 10, 12 and 17 majors; and all eight lines ended overlapping between 0.74 and 0.79. Eight lines that close on one another inside five hundredths are the interval column's finding, drawn a second and less exact way.

What stays, unchanged:

- The standings, the score they rank on, and the 90% rank interval on every row, written and drawn. The interval was always where this ADR's second finding lived, and it is now the only thing on the tab that states how settled the order is.
- Every measurement above, and the practice: permute within each subject's own record before a trend surface ships.
- `RaceCell`'s `as_of`, `as_of_score`, `as_of_majors`, `as_of_rank` and `as_of_contenders`. `player_leaderboard` still returns the five sample dates per contender and nothing in the app reads them. `trends.py` is a build input, so taking them out is a rebuild and a new baseline, and the removal was done on the app side alone. They are dead weight in the series, not a surface. The same holds for `numfmt.score`'s `places` argument, which only the chart's hover passed, and for the docstrings in `trends.py` and `numfmt.py` that still describe the chart: both files are build inputs and were left as they stood.

What went with the chart, because each described it or leaned on it: the dot that marked a drawn pilot's row in their line's hue, the half of the tab's lede that read "and how long the record took to say so" (it reads "and how settled each rank is" now, which is the interval's claim), the last paragraph of the FAQ entry on how the leaderboard is scored, and the chart head's link to that entry.

#393 redesigns the standings and may give the tab a picture of its own. Whether it does is that issue's decision; this note records only that the running score is not it.

## Amended 2026-12-14 (#412): on a pilot's page the range is drawn beside the rank and not written

A pilot's page now states their place on the leaderboard in the first box of its head: the rank, of how many, and under it the standings' own track on the same scale, every place from first to last, with the bar from `rank_low` to `rank_high` and the tick at `rank`. #336's amendment says the interval is "drawn as well as written". On this page it is drawn and not written, by the owner's word of 2026-12-13 on the sentence the prototype set under it ("it is too much and not needed"). The two numbers and the major events they were read off are the track's accessible name and its hover text ("Could sit anywhere from 3rd to 24th, read off 19 major events"), so a screen reader and a pointer get them and a touch screen does not. _Since 2026-12-16 (#448) the hover is the app's one box, which a tap brings up too, so a touch screen gets them as well, and a row's track in the standings says the same of its row._ The rank is never shown without its bar, which is what this ADR asks for. On the current record the bar is wide for nearly everyone: its median reach is 76 of the 169 places, and 144 of the 169 bars cover more than a quarter of the track.

The box reads the leaderboard the app works out once at startup, the same cells the standings are drawn from, so a rank on a pilot's page cannot differ from its row on the tab, and no resampling runs when a pilot is drawn.

A pilot the leaderboard does not rank (1,262 of 1,431) is told what it asks and not where they would stand: five pips filled for the major events they hold, with "3 of 5 major events" beside them, or "1 of 2 in the last twelve months" for the 30 who hold five and are short of recent ones. `trends.majors_held` counts both, and `player_leaderboard` gates its contenders on the same counts.

## Amended 2026-12-14 (#417): the standings are a sortable table of the top 100, and anyone else is found by name

#396's note left the standings to #393. #393 picked a table and no picture, and #417 built it. The owner looked at it on 2026-12-14 and it stands as built.

What this ADR asks for is unchanged: no rank is shown without its interval. Every row still carries the bar from `rank_low` to `rank_high` and the tick at `rank`, on a track that is every place in the field, with the two numbers beside it. The column is headed "Could be" where it was "Rank CI", which named an interval to a reader who had to look the letters up.

What changed, and what each change means for the claim the board makes:

- **The table is the top 100 and never the field.** It was the top 50. The owner's ruling of 2026-12-14 on listing everyone: "I dont think i want all 169 players because then it can become toxic (people pointing to the last players)". A ranked player past the cut is found by name and shown alone, with their rank and range and nobody a place above or below them.
- **The score is written to two decimals**, as every other finish in the app is, where the standings alone wrote three. Adjacent rows now print the same score, and the range beside each says how little parts them, which is this ADR's finding stated by the table itself and not hidden by a third decimal.
- **A heading sorts its column.** The table opens in rank order, and the rank and its interval stay in every row whatever the order, so a sort by events or by top 8s is a count read off the record and not a second ranking. Rows level on a column keep their standing order.
- **Four columns say what a player did at the major events:** events, top 8s, best finish and most-played archetype. They are counted over the events the score counts and no others (ADR 0021), so "Events" is their base. Two fields over 64 published only their top cut and are not major events: counted, they would raise the top 8s in 8 of the 100 rows and change the best finish in 2, and a row could then show a finish that is not among the events counted beside it. A pilot's own page counts every event (#412), so the two surfaces can differ for one person, and the FAQ says so.
- **A pilot the leaderboard does not rank** is told what it asks and not where they would stand, in the words their own page uses (#412).

The leaderboard is still worked out once, when the app starts. A find and a sort draw from it, and nothing is resampled.

On the record it was built on (the 2026-12-12 snapshot): 169 ranked of 1,431 pilots, and 26 major events.
