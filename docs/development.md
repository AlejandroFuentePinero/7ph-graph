# Development

## Refreshing the data

A round opens by proving the code on the bundle it already has, then mirroring
the snapshots, `fetch`, mirror again, `build`, and recapturing the oracle:

```sh
uv run graph7ph baseline --capture   # gate green first: records the code the oracle is proven under
uv run graph7ph mirror Alejandrofupi/7ph-graph-snapshots   # copy what is not yet there
uv run graph7ph fetch   # download 7phstats data into snapshots/<timestamp>/
uv run graph7ph mirror Alejandrofupi/7ph-graph-snapshots   # cover the new snapshot too
uv run graph7ph build   # load the latest snapshot into data/graph
uv run graph7ph baseline --capture --force   # the data moved and the code did not: recapture, read nothing
```

The order carries a judgement a person used to make by reading the recaptured
oracle's diff. The gate is green before the fetch, so what moves between that
proof and the recapture is data alone, and the recapture is accepted on that
record rather than on a reading; it is refused when the code moved unproven
(issue #272, and the gate section below).

After `build`, read the line naming each archetype code that changed family since
the previous build: a code that switches family more than once, as Flood Moon did
three times in its first nine refreshes, gets an `[[archetype_family]]` ruling
(issue #381).

The snapshots under `snapshots/` are the project's only primary data: gitignored,
append-only, and on one machine, so a disk loss would lose the ability to rebuild
any graph. The mirror copies every snapshot directory the build would read into a
private Hugging Face dataset the owner created once by hand, and sends only the
directories the dataset does not yet hold by name. Snapshots are append-only, so
an upload is never an overwrite; it deletes nothing, locally or remotely, and a
second run sends nothing and says so. It refuses a dataset that does not exist
(or that the login cannot see) and one that has gone public, in a sentence
naming the remedy, before sending anything. It uses the Hub login the deploy
uses (`uvx --from huggingface_hub hf auth login`, once). Run it again straight
after the fetch so the snapshot just downloaded is covered. The dataset holds
each snapshot as it stood on disk the first time it was sent: for the rounds
before the repairs file existed (below), that is the hand-edited copy of the
time, not upstream's bytes. That includes the 2026-11-04 snapshot, sent the
night before its edits moved into the file, so the dataset's copy of it is
the edited one while the local directory is upstream's bytes.

A snapshot is upstream's bytes and is never edited (the rounds before the
repairs file, to 2026-10-17, resolved their rulings by editing snapshot files,
and those edits remain in the files they were made in because upstream's bytes
for them were not kept). A ruling about the source's own records goes in
`curation/repairs.toml`, which the build applies to every
snapshot as it loads it, before the gate or any guard reads it (issue #268): a
`[[hold_out]]` keeps a deck out of the graph, a `[[refile]]` moves decks to an
event the source does not have (stating its type and, where known, its field,
which then reads as the project's rule rather than the source's count), and an
`[[adopt]]` carries a value upstream rewrote into every snapshot holding the
deck. Each entry carries a one-line reason and the snapshot it was written
against. The build lists every repair it applied in the reconciliation report,
with the snapshots each matched, and names any entry whose decks no snapshot
holds as dead. Dead catches a mistyped or reissued id, not a correction
upstream has since made: the sequence is append-only and a deck keeps its id,
so an entry that was ever live stays live and keeps applying. Upstream
overtaking a ruling (naming the refiled event itself, rewriting an adopted fact
again, dropping or refiling the held-out deck) is invisible to the gate, which compares
repaired snapshots, so the report's `source_repairs.moved` lists it instead
(issue #278): one row per repaired deck whose source filing changed between two
snapshots from the one the ruling was written against, naming both snapshots and
what the source held on each. The build counts those decks on the terminal
beside the repairs line; it promotes regardless, because the answer (retire
the entry, rename the event, carry upstream's field) is a ruling. A file that contradicts itself aborts the build,
as a bad dictionary does.

Each fetch is kept as an append-only snapshot, and the build folds the whole
sequence: each snapshot is gated against the accumulated union of every snapshot
before it, not just the previous one, so a rewrite buried in an interior snapshot
is caught rather than collapsed into the prior union (ADR 0008). The new artifact
is promoted only if it validates, with the previous one retained at
`data/graph.backup` for an instant rollback (ADR 0003). A build that flags dropped
ids or changed historical facts says so and writes the detail to
`data/graph/ingest.json`; a flagged immutable fact is held at its pre-change value
until a human resolves it, so the flag is an action to take, not a notice. The
resolution is an entry in `curation/repairs.toml`: an `[[adopt]]` where
upstream's rewrite is right, a `[[hold_out]]` or `[[refile]]` where the record
itself is wrong. A guard that aborts the build (two winners, a year straddle,
registrations spread wider than one running) is resolved the same way.

One fault takes a banner and has no resolution in the repo: a newest snapshot
that ships no card above 0 points where an earlier one did, as the 2026-12-12
fetch did (issue #420). Points are volatile, so the gate flags nothing; the
build promotes, prints `POINTS MISSING` with both snapshots and both counts,
writes the same to `data/graph/ingest.json` as `points_lost`, and repeats it on
every build until a fetch ships points again. The snapshot stays as fetched.
While the banner stands, `query.deck_points` reads a graph with no points, and
`scripts/points_agreement.py` grades 0 against the source's own 0, so its
agreement figure says nothing.

The build also derives every corpus figure the FAQ quotes into
`data/graph/figures.json` beside the graph (issue #264), by the chart functions'
own definitions, and the app renders the answers from that file when it starts
(issue #265), so there is nothing to copy into the prose after a round: the
2026-09-01 round found four figures stale after a routine refresh missed them,
which is the failure the file retires. The Community page is filled from the same
file (its `community` block, issue #346), so the landing page's numbers and
charts follow a round with nothing to copy either. The derivation is the slow half of a
build (the archetype-pair sweep and, until #412, the per-pilot rank gap): measured on
2026-11-05 over the 2026-11-04 bundle (159 events, 6,065 decks), the build took
3 min 0 s against about a minute before; the derivation alone, run standalone
before it joined the build, took 1 min 54 s.

What the round did to pilot identity is printed on demand by the curation brief
(issue #227), a pure read of the promoted bundle:

```sh
uv run graph7ph curation-report
```

No issue is filed for a round (owner's ruling, 2026-11-18, ADR 0028): identity
is decided by the rules at build and by upstream's own corrections, not by
hand, and nothing reads a filed copy. A hold the data has settled and a
dictionary entry the build refused are banners in the build's own output, so
neither depends on the brief being read.

The brief ranks on what changed since the previous round: holds the data has
now settled (decide each and retire its `[[hold]]`), then every candidate pair
whose derived state changed this round, in three blocks (merged by rule,
separated by a shared event, watching; issue #273), the rules the dictionary
overrode and the entries the build refused (both listed every round), the
multi-name ids this ingestion introduced, the ones carried over unexamined from
the previous round, the unchanged holds and the counts. Nothing in it is a queue
to work: a watching pair is two nodes, the graph's default, and the dictionary
holds only overrides (a `[[merge]]`, `[[reject]]` or `[[split]]` where a human
disagrees with a rule). The previous round's state is read off the snapshot
sequence, never off a filed issue: the command re-resolves every snapshot
older than the newest through the build's own path, so a pair whose state that
sequence already derived is not listed again and an id it already raised is
carried rather than new (issue #271). An id recurring across several pairs is
one row listing its partners and each partner's overlap. A round with nothing
settled, changed, overridden, refused, new or carried says so in one line, and
the brief opens with `Curation review` only when one of those has something in
it. The command refuses to report on a bundle that is
missing, built from other sources, or older than the newest snapshot, so a brief
always describes the corpus it names.

A round is not done at the build. One more thing reads the
corpus and goes stale silently:

- **The measured constants.** ADR 0024's sign-test premise is corpus-bound: a
  second partially published event that clears `MIN_FIELD_COVERAGE` reopens it,
  so check `_tail_bounds` still names one event. The premise is held by a test
  that grades the live bundle
  (`test_app.py::test_the_bounded_event_the_answers_describe_is_still_the_only_one`),
  so `uv run pytest` after the build is its loud form. (The hidden gem sweep was
  the other such constant until the feature was removed, ADR 0032.)

Restart any `graph7ph app` that was already running: it keeps serving the old
data, silently. Promotion renames the live directory, so the running app's open
files still point at the previous artifact, and the dropdown catalogues are read
once at startup, so new pilots and cards would be missing from them regardless.
The deploy path handles this on its own, since the Space restarts on upload.

The round closes with the deploy, `scripts/deploy_space.sh Alejandrofupi/7ph-graph`
(see `docs/deploy.md`), which grades the bundle against the oracle as a
preflight. Until it runs, the site serves the previous graph.

Fetch and build are the only steps that talk to 7phstats; the mirror and the
deploy talk to the Hub, with the login `hf auth login` stores. Any credential
these need belongs to this pipeline environment (the Hub login's own cache, a
local `.env`, which is gitignored, or the CI secret store later): it is never
read by the app and never deployed with it.

### Reading the usage record

The Space records its own visits into a private bucket
([deploy.md](deploy.md#the-usage-record)). A round reads it, since nothing else
does and nothing in the app shows it:

```sh
uvx --from huggingface_hub hf buckets sync hf://buckets/Alejandrofupi/7ph-graph-usage data/usage
uv run graph7ph usage data/usage             # by week; --by day for the days around an event
```

The first line copies the bucket down and sends nothing up. `data/usage/` is
gitignored: the record is for the maintainer, and this repository is public.

Read the Space's Analytics panel on the Hub beside the report (all time, last
month, last week). It is the only other count of the same visits and has no API,
so it is read by eye. The two will not agree to the visit, because the Hub does
not publish what it counts, but they should move together. The panel sits near
the report's Pages, not its Visits: on 2026-11-22 its last week read 312 against
353 pages and 140 visits over the six days recorded (#356). A record that falls
away while the panel does not is a recorder that has stopped: look for
`USAGE RECORD` in the Space's run log.

The report's own counts are deliberately plain. "Pages" is every time the page
was served, scanners and link previews included. "Visits" is the page loads whose
script then ran, which a fetcher that runs no script never does. It was chosen
over counting the loads a browser asked for as a page, which misses browsers that
do not say so and counts pages fetched ahead of a click (#356).

## Tests

```sh
uv run pytest
uv run playwright install chromium   # once, for the browser suite below
```

Rebuild before running the suite after any ingest, build, schema, curation,
repairs, query or trends edit. Seventeen tests grade the real bundle through the
`live_graph` fixture, and it
*skips* rather than fails on a bundle that is missing or built from other sources
(issue #55), so on a stale bundle they pass green having graded nothing. The
identity-queue invariant, that every entry nobody has read reaches the curation
brief under "New this ingestion" (issues #227, #270), is held by
`test_curation_report.py::test_the_live_brief_states_exactly_what_the_live_report_holds`,
which skips on the same terms: it can only grade on the machine that ran the
ingestion, and only if the suite runs after the rebuild. CI never builds, so it
always skips there. Whether the queue is empty is not graded, and since no
round files an issue (owner's ruling, 2026-11-18, ADR 0028) nothing tracks it.

A test that grades the real record reads what it expects off the record in hand,
by raw rows or a count taken by hand apart from the code under test, and never
from a table quoted at a date: the record moves at every round. Seven tests
written against tables of the 2026-12 record went red at the first refresh after
them, and two more would have at the next event of an archetype they name (the
2026-12-26 round). Where an issue quotes a table, check once that the rows
reproduce it on the bundle it was quoted from, say so beside the helper, and
assert that each series counts something, so a derivation that finds nothing
cannot agree with a page that draws nothing.

`tests/test_explorer_page.py` loads the explorer on a real Chromium and measures what
it paints (it took the place of `tests/test_graph_desktop.py`, which held the three
regressions ADR 0018 names until #436 removed the last graph).
`playwright` is an ordinary dev dependency, but the browser it drives is a download
rather than a wheel, so `uv sync` cannot bring it. Until that install has run, the
suite skips itself and says so; CI runs the same install before `pytest`, so the
gate holds there whether or not a given checkout has one (issue #197).

## No-regression gate

`baseline/subgraphs.json` records what every query entry point answers, plus the
18 table counts and the dropdown catalogues, captured from the built graph. It is
the oracle the Ladybug migration is graded against (issue #45):

```sh
uv run graph7ph baseline                    # grade the built graph, non-zero on any difference
uv run graph7ph baseline --capture          # green: record the code it is proven under; red: refuse
uv run graph7ph baseline --capture --force  # rewrite it: the data moved and the code did not
```

`--capture` grades against the existing baseline first. Green, it rewrites only
the oracle's `code_digest`: the digest of the code its answers were just proven
under, which is the build stamp's module list plus the modules the gate reads
live (the gate module itself, the query layer and its number formatting), and
without the two
curation files, since a ruling there is
made in the round about the data that just arrived, listed by the build, and
accepted on the same terms as the data move. That is a one-line diff, so the
proof rides in the same commit as the change it proves. Red, it refuses, because the oracle goes red *wholesale*
the moment a `fetch` moves the data and its diff is too large to read (issue
#67): when the recorded digest is the working tree's it tells you to pass
`--force`, which recaptures, since nothing but data moved since the oracle was
last proven, and prints the count it overrode and nothing of the difference.
When the code moved since the proof, `--force` or not, it refuses with the order
to follow: gate green on the previous bundle first, then recapture (issue #272).
After a
render-side change the previous bundle is `data/graph.backup` and can be graded
as it stands; a build-input change makes that bundle stale too, so move the
newest snapshot aside, build and prove, then put it back and build again. Set
aside the round's own new rulings too, since they move the old answers on
purpose: `build --snapshots` and `baseline --db` take paths, so the proof can
run from a scratch folder holding links to the older snapshots and the
committed `curation/` files, with nothing in the checkout moved (the
2026-11-18 round, issue #372). With
no baseline on disk, `--capture` just writes. A baseline that exists but cannot
be graded (a corrupt oracle) is a refusal too, not a clean slate: pass `--force`
to replace it.

An intended answer change (an ADR that moves what a query says, as 0020, 0023,
0026 and 0027 did) cannot be proven, by definition: the gate is red on every
bundle and the code moved, so `--force` is refused. Read the differences the
plain gate prints on the previous bundle, which is the record the ADR has to
make anyway, then remove the oracle and `--capture` it fresh, in its own commit:
the first capture of the new answers. That, and a corrupt oracle forced over,
are the two captures that record a digest nothing graded.

The suite catches either step left out, the fresh capture and the proof
commit, on the machine that built the bundle:
`test_the_live_bundle_reproduces_the_checked_in_oracle` grades the oracle
against the live bundle through the gate's own compare and fails with its
difference lines, and `test_the_oracle_is_proven_under_the_working_tree` fails
when a gate input moved without the proof commit. Both skip on a missing or
stale bundle on the `live_graph` fixture's terms, so CI, which never builds,
sees neither; PR #285 merged with the suite green and the oracle red before
they existed (issue #290).

Both forms refuse outright on an artifact the working tree has moved past. The
gate re-runs the queries live, but ingest, build, schema, curation and repairs
changes live *inside* the artifact, and since issue #264 so do trends changes,
because the build runs that layer to derive the figures file it seals into the
bundle: change one, skip the rebuild, and a gate that graded anyway would report
"no regression" about code it never ran (issue #55). A query change needs no
rebuild since #437: the build ran the query layer only for the hidden gem
figures, and the gate reads it live. Each build stamps
`data/graph/provenance.json` with a digest of the sources it was built from, and
the gate compares that against the sources standing here. Rebuild to clear it.

Rows are compared under each query's own rule: order-exact where the query sorts
before emitting, order-insensitive for the one that does not. Every value is
compared exactly. A float riding on a node had a tolerance until #437: the gem
view's odds were the last such value, and the tolerance left with them (ADR
0032). A query that puts a mean on a node again needs it back, because
aggregation order changes the last bits of a mean between engines.

A case's *parameters* are part of the oracle, so a query whose signature changes
invalidates its cases rather than regrading them: `compare` says "spec changed"
and a case the new signature cannot express reads as "in the baseline but not in
the cases being run". The gem query, since removed, lost its archetype parameter
at #184, which turned its two cases into one and was recaptured as an intended
change (above); expect the same whenever a query's spec changes shape.

A `--force` recapture over a red gate rewrites the file wholesale (a green gate
never rewrites the answers), in the engine's row order and with the last bits of
every float redrawn, so its diff is churn and is not read:
what makes it safe is the proof before it, not a reading after it. Recapture in
its own commit with nothing else in the diff, so the churn never sits beside a
code change (issues #67, #165, #272).

A change that only *adds a field* to some nodes needs neither form. Splice it
instead: take a live capture, assert every existing value, node set, edge list,
count and catalogue equal and that the only
difference anywhere is the new key, then write that key in, in the field order
`dataclasses.asdict` emits, so a later `--force` moves nothing. Those assertions
are the safeguard; without them a splice is a blind edit to the oracle. What comes
out is a diff of exactly the rows that gained the field, no reordering and no
float churn, which is why a splice can ride in the same commit as the change that
adds the field where a `--force` recapture cannot: the reviewer can read every
line of it. First used for the two gem node fields at issue #176 (ADR 0019). A case
removed with its query is spliced out the same way: delete its key, then run
`baseline --capture`, which must report no difference before it records the new
digest (the `gems` case and the `gem_archetypes` catalogue at #437).
