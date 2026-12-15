"""Gradio explorer: controls emit a query spec, the spine returns a subgraph, and
the result is either drawn or refined.

Thin glue over the tested query, decision, and render seams. The controls pick an
entity and filters and build a ``QuerySpec`` (:mod:`graph7ph.query`); the spec
drives the shared spine via ``run_query``; the returned subgraph passes through
``assess`` (:mod:`graph7ph.explore`), which either clears it to render or, when it
would flood the view, refines instead of truncating. The app's own pure seams are
tested in ``tests/test_app.py`` (the captions, the states, and the tab tree a built
``Blocks`` holds); only the live wiring is verified by running it.
"""

import html
import json
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import groupby
from pathlib import Path

import gradio as gr
import ladybug
import pandas  # noqa: F401  (imported for its side effect; see below)
import plotly.colors as pc
import plotly.graph_objects as pgo

# Imported here, unused, to warm it at import time before any request thread runs.
# Nothing in this app imports pandas at startup, but plotly reaches for it lazily
# while building a figure (`is_homogeneous_array` does `isinstance(v, pd.Series)`
# via `sys.modules.get("pandas")`), and Gradio's queue imports it lazily on a
# worker thread for its per-event analytics. On the first import, Python leaves a
# half-initialised `pandas` in `sys.modules`, and a figure-building thread hitting
# `pd.Series` in that window raised `partially initialized module 'pandas' has no
# attribute 'Series'` as a red error box, gone on reload once the process was warm.
# Importing it fully at module load closes that window before launch, so the Trends
# charts cannot lose the race on a cold start.

from graph7ph import community, numfmt, palette, parts, theme
from graph7ph.db import open_database
from graph7ph.explore import RenderPlan, assess, dominant_kind
from graph7ph.figures import figures_path
from graph7ph.query import (
    DECK_EXAMPLE_WINDOWS,
    GEM_TOP_CUT,
    MAX_GEM_LUCK,
    MAX_GEM_SHARE,
    MIN_GEM_DECKS,
    MIN_GEM_SLICE,
    CardCooccurrence,
    CardUsage,
    Coverage,
    HiddenGems,
    DeckExample,
    DeckRecord,
    Node,
    PilotDeck,
    QuerySpec,
    Subgraph,
    _ordinal,
    archetypes_on_record,
    card_catalogue,
    card_classes,
    card_deck_counts,
    coverage,
    deck_examples,
    deck_records,
    land_cards,
    pilot_catalogue,
    pilot_classes,
    pilot_record,
    run_query,
)
from graph7ph.provenance import built_at
from graph7ph.render import (
    colour_key,
    moxfield_url,
    node_colours,
    render_subgraph,
)
from graph7ph.serve import APP_KWARGS
from graph7ph.usage import recording
from graph7ph.trends import (
    ArchetypeLandscape,
    ArchetypeTimeline,
    CardAdoptionOverTime,
    LandscapeCell,
    MetaShareOverTime,
    NotEnoughHistory,
    PairAdoptionOverTime,
    MAJOR_FIELD_SIZE,
    MIN_ARCHETYPE_EVENTS,
    MIN_CAREER_MAJORS,
    MIN_LISTED_SHARE,
    MIN_RECENT_MAJORS,
    PlayerLeaderboard,
    RACE_RECENCY_MONTHS,
    RaceCell,
    Series,
    SeriesCell,
    archetype_events_played,
    archetypes_with_history,
    beats_a_coin,
    comparable_points,
    latest_deck_year,
    major_events,
    majors_held,
    most_played,
    run_series,
)

class Pages:
    """Every pilot, card and archetype with a page of its own, so that one named in
    a table, a list or a node's details can be the way to its page (issue #333).

    Each kind is its picker's own catalogue, key to label, so a name is a link
    exactly when the picker could draw it: every pilot and every card, and the
    archetypes with a finishes line to draw (``archetypes_with_history``). Anything
    else stays the plain text it was. Empty, as every builder's default is, nothing
    is a link.
    """

    def __init__(self, pilots: dict[str, str] | None = None,
                 cards: dict[str, str] | None = None,
                 archetypes: dict[str, str] | None = None):
        self._labels = {"pilot": pilots or {}, "card": cards or {},
                        "archetype": archetypes or {}}
        # A picker's labels are distinct (`_distinguish`), so a label is one key's.
        self._keys = {kind: {label: key for key, label in labels.items()}
                      for kind, labels in self._labels.items()}

    def has(self, kind: str, key: str) -> bool:
        """Whether ``key`` is one of ``kind``'s pages."""
        return key in self._labels.get(kind, {})

    def link(self, kind: str, key: str, text: str) -> parts.Markup:
        """``text`` as the link to the page ``key`` has, or as the text it is where
        it has none. Markup either way, escaped here.

        Where its kind has pages and this one has none of its own (a thin archetype),
        the text is set apart in the muted ink, so it reads as a name with no page
        rather than as a heading or a link (#340)."""
        if self.has(kind, key):
            return parts.opens(kind, key, text)
        labels = self._labels.get(kind)
        if text and labels and key not in labels:
            return parts.Markup(f"<span class='no-page'>{html.escape(text)}</span>")
        return parts.Markup(html.escape(text))

    def named(self, kind: str, name: str) -> parts.Markup:
        """``name`` as the link to the page of the ``kind`` it names: for a surface
        that holds a subject's display name and not its key, as a deck's row of the
        record does."""
        return self.link(kind, self._keys[kind].get(name), name)


_NO_PAGES = Pages()
# No deck examples: what a table that is handed none links (#430).
_NO_EXAMPLES: Mapping[str, DeckExample] = {}


def _keyed(node_id: str) -> str:
    """The key a node's id carries after its kind: a card's canon, an archetype's
    tag. What the subject's picker knows it by."""
    return node_id.partition(":")[2]


def _page_of(view: str, node: Node) -> tuple[str, str] | None:
    """The kind and key of the page a drawn node could open, or ``None`` for a node
    that is no subject (a deck, a pair's intersection). A gem's id holds the
    archetype it was found in ahead of its card's canon, since one card can be a
    gem in two archetypes."""
    match node.kind:
        case "Archetype":
            return "archetype", _keyed(node.id)
        case "Card":
            return "card", (node.id.split(":", 2)[2] if view == "meta_gems"
                            else _keyed(node.id))
    return None


# The tab each kind of subject has its page on.
_PAGE_TABS = {"pilot": "Pilots", "card": "Cards", "archetype": "Archetypes"}

# What a click on a link to another part of the app does (issue #333), as the
# script of one block at the foot of the page. A tab is not something an address
# can open, and nothing in this app is reached by one, so the click opens the tab
# here, and the address is left alone and nothing is loaded. One listener on the
# document answers every such link, wherever it is drawn, a table redrawn after a
# pick included.
#
# A name is a link carrying its subject's kind and key (`parts.opens`). The click
# raises the block's own click with that kind and key, which the app answers by
# setting the subject's picker, and the picker's change draws the page as a typed
# pick does. A jump to another tab starts at the top of it. One on the tab already
# open leaves the window where it is, and the draw brings its result into view as
# any pick's does.
#
# A doorway on the Community page names a tab by its label (`community.DOORS`,
# issue #346). The click opens that tab at its top, and sets nothing.
#
# A link to an FAQ entry names the entry's box by its id (`#faq-...`): a chart's
# "How this is measured", the privacy line's "How to ask", and each question in the
# FAQ's own list (#338). The click opens the FAQ and brings that box into view. The
# button back to that list is one more, naming the list's block. The frame lets the tab be shown before the box
# is looked up and scrolled to: a tab's content is put in the page when the tab is
# first shown, so before that there is no box to find.
_JUMPS_JS = f"""
const tabs = {json.dumps(_PAGE_TABS)};
const show = (label) => {{
  const tab = [...document.querySelectorAll('[role=tablist] [role=tab]')]
    .find((tab) => tab.textContent.trim() === label);
  const already = tab.getAttribute('aria-selected') === 'true';
  tab.click();
  return !already;
}};
document.addEventListener('click', (event) => {{
  const link = event.target.closest('a[data-opens], a[data-tab], a[href^="#faq-"]');
  if (!link) return;
  event.preventDefault();
  if (link.dataset.opens) {{
    trigger('click', {{kind: link.dataset.opens, key: link.dataset.key}});
    if (show(tabs[link.dataset.opens])) window.scrollTo(0, 0);
  }} else if (link.dataset.tab) {{
    if (show(link.dataset.tab)) window.scrollTo(0, 0);
  }} else {{
    show('FAQ');
    const entry = link.getAttribute('href').slice(1);
    requestAnimationFrame(() => document.getElementById(entry).scrollIntoView());
  }}
}});
"""


def _open_page(pages: Pages, kind: str, key: str) -> list:
    """What a clicked name sets, for the six controls that draw a subject's page:
    the pilot and the Pilots view, the card and the Cards view, the archetype and
    the second archetype.

    A subject's page is its tab's first view with nothing compared: a pilot's
    overview, a card's overview, an archetype alone. The other tabs are left as
    they are. So is everything, for a key that names no page: the click's kind and
    key arrive from the browser, and a picker set to a value it does not hold would
    fail in whatever draws from it.
    """
    same = gr.update()
    if not pages.has(kind, key):
        return [same] * 6
    return {
        "pilot": [key, next(iter(_PILOTS_TAB)), same, same, same, same],
        "card": [same, same, key, next(iter(_CARDS_TAB)), same, same],
        "archetype": [same, same, same, same, key, None],
    }[kind]


def _state_message(text: str) -> str:
    """The one on-theme treatment every state with nothing (or not yet) to draw shares
    (#114): the message set in the app's own body type role (§3) on the tokens, in place
    of the retired hand-styled inline divs (``style='padding:1rem;font-family:sans-serif'``)
    that overrode the theme font with a system sans. The nothing-picked prompt, the empty
    result, and the too-large refine alert all speak through
    this, so the app has one voice when it has nothing to draw, reading the same as the
    Markdown refusal notes (the same ``.t-body`` type role as ``.prose p``). One short line
    in the interface's voice; the message is free text, so it is escaped into the markup."""
    return f"<div class='t-state t-body'>{html.escape(text)}</div>"


# The run_graph fallback for a spec that cannot be built (a subject not yet chosen).
# With the results stack hidden until a subject is picked, this is unreachable in
# normal flow; kept as a defensive value so a stray call renders something, not None.
_PROMPT = _state_message("Nothing picked yet.")

# The subject dropdowns carry no help text at all (§14, issue #156). They used to hold
# a "pick a pilot, then Draw" line each, which said what the label above and the Draw
# button beside them already say; help text that does not change the reader's choice is
# deleted rather than shortened.

# The app is organised by subject, not by render modality (issue #119, v1 §11).
# Since #126 each of Pilots and Cards collapses to two views, and one pick per view
# fans out to all of that view's plots (a subgraph query and a series query stay two
# seams under the hood, ADR 0013; only the presentation combines). Each multi-view
# tab is an ordered map of view id to the label the picker shows, held as data so
# the tests can assert the two-view shape. Meta and Hidden gems are single-view
# (since #125 promoted gems to its own top-level tab), so they carry no picker and
# are built inline; the gems query id `meta_gems` is kept (a navigation move, not a
# query change).
_PILOTS_TAB: dict[str, str] = {
    "pilot_overview": "Pilot overview",
    "pilot_head_to_head": "Head-to-head",
}
_CARDS_TAB: dict[str, str] = {
    "card_overview": "Card overview",
    "card_cooccurrence": "Co-occurrence",
}

# The picker choices for each tab, as (label, view id) pairs.
def _picker(tab: dict[str, str]) -> list[tuple[str, str]]:
    return [(label, view_id) for view_id, label in tab.items()]


# The button's label is the word, not the glyph it wears. A Gradio button's text *is*
# its accessible name and the component takes no `aria-label`, so a bare "×" reaches a
# screen reader as "multiplication sign, button", which names neither the action nor the
# field it acts on. The word is the name; the stylesheet collapses it and draws the ×
# (`theme`, `.clear-btn::before`), so the control reads as "Clear" and looks like ×.
CLEAR_LABEL = "Clear"


# Gradio serialises a dropdown's choices three more times as API schema (`api_info`,
# `api_info_as_input`, `api_info_as_output`), so the card list's 4,995 values travel
# four times per control: 316 KB of the Card dropdown's 537 KB, and 0.79 MB of the
# 1.73 MB config once both card and both pilot controls are counted. The app retires
# the "Use via API" footer (`theme`), so nothing reads that schema. `skip_api` drops
# those keys and only those: `props.choices` still ships, so the control renders,
# clears, and fires its handlers exactly as before. The cost is that these controls
# stop appearing in `view_api`, which nothing here calls.
#
# The flag is a read-only property on `Component`, and subclassing to override it would
# make Gradio's metaclass write a `.pyi` beside this module on every import (the Space
# included), so it is rebound once here to read a per-instance opt-in instead.
gr.Dropdown.skip_api = property(lambda self: getattr(self, "_skip_api", False))


def _clearable(*, visible: bool = True, **kwargs) -> tuple[gr.Dropdown, gr.Row]:
    """A subject or filter dropdown with a clear (×) glyph on its right edge.

    Gradio's dropdown has no way back to "nothing picked": once a card, archetype,
    or pilot is chosen, the reader can swap it but not unset it, so a comparison
    (a second archetype, a head-to-head opponent) is a one-way door. The glyph
    puts the empty state back within reach. Only the controls that name *data* get
    one; the option controls (year, view, board, top-N) always hold a value, so
    clearing them would mean nothing.

    ``equal_height=False`` matters: a Gradio row stretches its children to the
    tallest, which turns a small button into a full-height slab beside the field.
    The glyph is then sized and quieted in CSS (``theme``, ``.clearable``), and the
    button carries no ``scale``/``min_width`` because those render as inline styles
    that stylesheet rules cannot reach.

    Clearing writes the value through the backend, so it fires the same ``change``
    handlers a manual pick does, and the view redraws or resets exactly as if the
    reader had emptied the field themselves.

    Returns the dropdown and the row holding the pair. ``visible`` applies to the
    row, and a caller that shows or hides the control (the view pickers do) must
    toggle that row: hiding the dropdown alone would strand its glyph.

    These are the controls that name *data*, so they are also the ones carrying the
    long choice lists, and they opt out of the API schema the config would otherwise
    repeat three times over each list (see ``skip_api`` above).
    """
    with gr.Row(elem_classes="clearable", equal_height=False, visible=visible) as row:
        dropdown = gr.Dropdown(**kwargs)
        dropdown._skip_api = True
        clear = gr.Button(CLEAR_LABEL, elem_classes="clear-btn")
    clear.click(lambda: gr.update(value=None), outputs=dropdown)
    return dropdown, row


def _search_placeholder(count: int, noun: str) -> str:
    """What an empty search field says: what it searches, and how many (#328).

    A count and a noun and nothing else. It never offers a name to try, because on
    the pilot searches that name would be a person's (§14)."""
    return f"Search {count:,} {noun}"


# How many cards the Cards tab offers as examples before a first pick (#328).
_EXAMPLE_CARDS = 3
# And how many archetypes the Archetypes tab does (#340).
_EXAMPLE_ARCHETYPES = 5


# The reader-language name of each graph plot, keyed by its query id. A view now
# holds several plots (#126), so a drawn subgraph is titled by the plot it draws
# (co-occurrence, gems), not by the view it sits in.
# The trend plots title themselves through `_chart_heading`. These ids double as the
# query keys `_spec` and `_graph_captions` dispatch on, so every query the two-view shape
# reaches keeps a heading here.
_PLOT_LABELS: dict[str, str] = {
    "card_cooccurrence": "Co-occurrence",
    "meta_gems": "Hidden gems",
}


# What the app's one imputed mark means, wherever a surface draws one: the
# record's finishes and fields, a pilot's and a pair's. One wording for one mark
# (§14). It says the number is ours and not which rule produced it, which only the
# record can hold (issue #166).
_IMPUTED_LEGEND = (
    f"{numfmt.IMPUTED_MARK} marks a number this project worked out, "
    "not one the source recorded"
)


def _seeds(cooccurrence: Subgraph) -> list:
    """The one or two cards a co-occurrence graph was asked about, the subject first."""
    return [n for n in cooccurrence.nodes if (n.group or "").startswith("seed:")]


def _subjects(view: str, subgraph: Subgraph) -> list[str]:
    """The nodes a graph was asked about, by id, which it draws to stand out (#331):
    the one or two cards a co-occurrence graph starts from. The gem view is about
    the whole format and has none."""
    match view:
        case "card_cooccurrence":
            return [node.id for node in _seeds(subgraph)]
    return []


def _graph_captions(view: str, values: dict, subgraph: Subgraph) -> list[str]:
    """A drawn graph's captions: what the picture holds, in a sentence (issue #329).

    Read off the subgraph being drawn, so the caption counts what is on screen: the
    cards beside a card. A filter is said in the sentence (a second card, lands left
    out) and never as a fragment of its own. The gem view has no caption here; its
    own line follows its title.
    """
    def count(kind: str) -> int:
        return sum(node.kind == kind for node in subgraph.nodes)

    match view:
        case "card_cooccurrence":
            beside = sum(node.group == "cooccur" for node in subgraph.nodes)
            cards = "{} card" + ("" if beside == 1 else "s")
            lands = ", lands left out" if values["cooccur_drop_lands"] else ""
            seeds = _seeds(subgraph)
            if len(seeds) == 2 and not beside:
                return [parts.caption(f"No deck runs it with {seeds[1].label}.")]
            if len(seeds) == 2:
                return [parts.caption(
                    f"The {cards} most often in the decks that run it with "
                    f"{seeds[1].label}{lands}.", f"{beside:,}")]
            if not beside:
                return [parts.caption("No card shares a board with it.")]
            return [parts.caption(
                f"The {cards} most often beside it on the same board{lands}.",
                f"{beside:,}")]
    return []


# The smallest share the app's numeric convention writes: `numfmt.share` carries two
# decimals of percent, so 0.01% is its last step and everything under half of that reads
# as a flat "0%". The strongest gems land far below it, and "chance alone would never do
# this" is a different claim from "less often than we can write", so the table says
# "under the last step" instead of printing a zero it does not mean.
_SMALLEST_CHANCE = 0.0001


def _gem_luck_label(luck: float) -> str:
    """A gem's odds as the table prints them: a share, or an "under". Plain text,
    which the table escapes.

    The "under" case is decided by asking the convention rather than by comparing
    against a threshold of its own: the two would have to agree about where `share`
    starts rounding to nothing, and a threshold set a step out would misprint chances
    the convention can in fact write.
    """
    written = numfmt.share(luck)
    if written == numfmt.share(0):
        return f"<{numfmt.share(_SMALLEST_CHANCE)}"
    return written


# What the gem table and a clicked gem call the odds column. It was "By chance",
# which a newcomer could read as how the card got into the deck (issue #330).
_GEM_LUCK_HEADER = "Odds it is luck"


def _gem_table(subgraph: Subgraph, pages: Pages = _NO_PAGES) -> str:
    """The gems as a table: the claim each one makes, and how often chance alone makes it.

    The graph beside it draws which of an archetype's best decks run which card and
    carries no number at all, so the table is where the claim is actually stated. Five
    numbers per gem, in the order the claim is built (#184). The **archetype** is
    where every other number was measured, and it heads its gems because nothing here
    is a format-wide statement: a card is rare, and lands well, *inside one archetype*.
    **Decks running it** is how rare, against that archetype's own ranked decks, and it
    is named for what it counts because "Decks" beside "In top N%" reads as two
    unrelated totals rather than a count and its subset. **In top N%** is
    the whole of the evidence: how much of the card sits in the archetype's best decks,
    over the cut :data:`GEM_TOP_CUT` names and this header prints, so the column and
    the constant cannot drift apart. **Pilots** says whether those decks are as many
    opinions or one pilot's, a
    distinction the deck count cannot make and #175 showed matters more than any
    other. **Odds it is luck** is the exact odds of a card that rare landing that much
    of itself in that cut by luck alone.

    Grouped by archetype and then ordered by those odds, longest first. Grouped rather
    than ranked outright, because a gem is a claim about one archetype and a flat
    ranking invites reading two archetypes' cards against each other, which is exactly
    the comparison the rule refuses to make; within an archetype the ranking is real.
    Ties fall back to the card name, so one artifact always draws one table.

    Each archetype is named once, on a line of its own heading its gems, so where one
    block stops and the next starts is visible at a glance. It used to be a column,
    with every other archetype banded: the one table draws hairline rows only (issue
    #329), and the column was a sixth of a table that ran 125px past its card on a
    phone.

    Each row names its gem's node, so in the panel beside the graph a click on the
    row selects the card it is about (issue #330). The card's name and the
    archetype's are each the way to that subject's own page (issue #333).

    Card and archetype names are free text from the source, which the table escapes.
    """
    archetypes = {node.id: node.label for node in subgraph.nodes
                  if node.kind == "Archetype"}
    # Which archetype a gem was measured inside is carried by the edge that draws it,
    # since the same card can be a gem in two archetypes and is then two nodes.
    found_in = {edge.target: edge.source for edge in subgraph.edges
                if edge.source in archetypes}
    gems = sorted(
        (node for node in subgraph.nodes if node.kind == "Card"),
        key=lambda n: (archetypes[found_in[n.id]], found_in[n.id], n.gem_luck, n.label),
    )

    rows: list = []
    for archetype, block in groupby(gems, key=lambda node: found_in[node.id]):
        rows.append(parts.Group(
            pages.link("archetype", _keyed(archetype), archetypes[archetype])))
        rows += [parts.Row(node.id, [
            pages.link(*_page_of("meta_gems", node), node.label),
            str(node.decks), str(node.top_decks), str(node.pilots),
            _gem_luck_label(node.gem_luck)]) for node in block]
    return parts.table(
        [
            parts.Column("Card"),
            parts.Column("Decks running it", numeric=True),
            parts.Column(f"In top {GEM_TOP_CUT:.0%}", numeric=True),
            parts.Column("Pilots", numeric=True),
            parts.Column(_GEM_LUCK_HEADER, numeric=True, quiet=True,
                         title="How often plain luck would put this much of the card "
                               "in the best decks"),
        ],
        rows,
    )


def _gem_caption(subgraph: Subgraph) -> str:
    """The gem table's caption: how many gems, the cut they were found in, and where.

    The last of those is the archetypes the rule could ask at all. Below
    :data:`MIN_GEM_SLICE` ranked decks the band is empty by construction, so those
    archetypes are skipped in the query rather than answered for, and today that is 128
    of the format's 134. Without the clause a reader whose archetype is absent reads
    "no gems here" off a page that means "not enough decks to tell", which is the
    distinction ADR 0012 raised `SliceTooSmall` for and ADR 0020 dropped along with the
    dropdown. Dropping the refusal removed the user to refuse, not the reason.

    The false-positive count is a different matter, and is deliberately not here. A
    list admitted on a probability threshold has
    a false-positive count whether or not it is printed, and this rule has no validation
    route behind it (a temporal holdout was built, run, and set aside: gems are transient
    by nature, so a card still looking like one is a card nobody acted on), so that count
    stays on the page. It is not on *this* line, because it is a property of the list and
    of no row in it: raised beside the table it asks "which ones?" at the one place with
    no room to answer, and the answer is long. It lives in `faq-gems-certainty` instead,
    inside the answer to that question, where the per-row reading (the odds column, and
    what Decks, In top and Pilots each rest on) can be given properly (issue #184).

    All app-built numerics off the drawn nodes, no user free text, so it is returned as
    trusted markup.
    """
    gems = [node for node in subgraph.nodes if node.kind == "Card"]
    return (
        f"<div class='t-fieldstat'><span class='pct'>{len(gems)} "
        f"gem{'' if len(gems) == 1 else 's'}</span>, each in more of its archetype's "
        f"best {GEM_TOP_CUT:.0%} than luck explains<span class='sample'> · only "
        f"archetypes with {MIN_GEM_SLICE} or more scored decks are checked</span></div>"
    )


# The FAQ entry that says how each chart is measured, by the chart's title, which
# is the plot type alone (§14). What a chart's head links to (issue #333).
_HOW_MEASURED = {
    "Meta share": "faq-meta",
    "Metagame landscape": "faq-landscape",
    "Share over time": "faq-meta",
    "Finishes over time": "faq-archetype-timeline",
    "Adoption over time": "faq-adoption",
    "Finishes": "faq-pilot-page",
    "Specialisation": "faq-affinity",
    "Finishes at shared events": "faq-head-to-head",
    "Running count at shared events": "faq-head-to-head",
    # A table beside a box, and no chart since #432.
    "Usage": "faq-usage",
    # No chart, and the one table with a score and a range to explain (issue #417).
    "Standings": "faq-race",
}


def _chart_heading(title: str, caption: str | None = None, caption_html: str | None = None) -> str:
    """A chart's title as an insight-card head in the insight-title type role (§3/§12).

    The trend charts' titles leave the Plotly figure (where they were font baked into
    an image) and become a heading the app draws above the plot, so a chart reads as a
    titled answer on the page. The title names the plot type only (§14) and takes an
    optional caption for a filter qualifier (a cut). Title and ``caption`` are
    free-text display labels, so they are escaped into the markup. ``caption_html`` is
    for a caption the app has already built as markup: one under the caption rule
    (:func:`graph7ph.parts.caption`, the Pilots and Cards charts since #329), or a
    field-standing line with its figure emphasised. It is inserted as it stands and
    takes precedence over the plain ``caption``.

    A chart's title is followed by a small link to the FAQ entry that says how the
    chart is measured (:data:`_HOW_MEASURED`, issue #333), on the title's own line.
    So is the standings table's, to how the leaderboard is scored (issue #417)."""
    head = f"<div class='t-result-title'>{html.escape(title)}</div>"
    if title in _HOW_MEASURED:
        head = (f"<div class='titled'>{head}<a class='measured' "
                f"href='#{_HOW_MEASURED[title]}'>How this is measured</a></div>")
    if caption_html:
        head += caption_html
    elif caption:
        head += f"<div class='t-caption'>{html.escape(caption)}</div>"
    return head


def _subject_line(prefix: str, *names: str) -> str:
    """The subject stated once for a whole result set (§14), above the insight cards.

    A single line naming what the answer is about (the pilot, the card pair, the
    archetype), so the individual insight titles never repeat it. The prefix is the
    subject's kind in reader language ("Pilot", "Card", "Head-to-head"); the names are
    free-text display labels, escaped, joined by "vs" for the two-pilot case."""
    inner = " vs ".join(
        f"<span class='subject-name'>{html.escape(n)}</span>" for n in names
    )
    return f"<div class='subject-line'>{html.escape(prefix)} {inner}</div>"


def _counted(n: int, one: str, many: str | None = None) -> str:
    """A count with its noun: ``1 event``, ``2 events``, ``2 broad classes``."""
    return f"{n:,} {one if n == 1 else many or one + 's'}"


# What a fact says where the record holds nothing to state.
_NOTHING = "None"


def _pilot_descriptor(record: list[PilotDeck]) -> str:
    """The line under a pilot's name: what they are, and the years they are on record."""
    years = sorted({deck.date.year for deck in record})
    if not years:
        return "Pilot."
    span = (f"in {years[0]}" if len(years) == 1
            else f"from {years[0]} to {years[-1]}")
    return f"Pilot, on record {span}."


def _leaderboard_box(
    ranked: RaceCell | None, places: int, held: tuple[int, int],
) -> parts.Lead:
    """The box a pilot's head leads with (issue #412): their place on the player
    leaderboard, or what they hold of what it asks.

    ``ranked`` is the pilot's cell of the leaderboard, ``None`` for a pilot it does
    not rank, ``places`` how many it ranks, and ``held`` the major events the pilot
    holds and how many of those are recent (:func:`trends.majors_held`).

    A ranked pilot reads their rank, of how many, and the standings table's own
    track on its own scale: the tick is the rank and the bar the range it could sit
    in (ADR 0017). No sentence is under it, by the owner's word of 2026-12-13 ("it
    is too much and not needed"), so the range in numbers and the major events it
    was read off are the track's name, for a screen reader, and its hover text.

    A pilot who is not ranked reads a pip for each major event of the five, filled
    for the ones they hold, and the count beside them. With the five, what they are
    short of is the recent ones, and the count is of those.
    """
    label = "Player leaderboard"
    if ranked is not None:
        said = html.escape(
            f"Could sit anywhere from {_ordinal(ranked.rank_low)} to "
            f"{_ordinal(ranked.rank_high)}, read off {ranked.majors:,} major events",
            quote=True)
        return parts.Lead(label, parts.Markup(
            f"<div class='lb-rank'><span class='tile-value'>{_ordinal(ranked.rank)}</span>"
            f" of {places:,} ranked players</div>"
            f"<div class='lb-track' style='--places:{places}' title='{said}'>"
            "<span>1st</span>"
            f"<span class='rank-track' role='img' aria-label='{said}' "
            f"style='--low:{ranked.rank_low};--high:{ranked.rank_high};"
            f"--rank:{ranked.rank}'><span class='rank-bar'></span>"
            f"<span class='rank-mark'></span></span><span>{_ordinal(places)}</span></div>"
        ))
    return parts.Lead(label, parts.Markup(
        f"<div class='lb-rank'>{_NOT_RANKED}</div>"
        f"<div class='lb-short'>{_short_of(held)}</div>"
    ))


# What a pilot the leaderboard does not rank reads in place of a rank, on their own
# page and where the leaderboard's finder finds them.
_NOT_RANKED = "Not ranked yet"


def _short_of(held: tuple[int, int]) -> str:
    """What a pilot who is not ranked holds of what the leaderboard asks, as markup:
    a pip for each major event of the five, filled for the ones they hold, and the
    count beside them. With the five, what they are short of is the recent ones,
    and the count is of those. ``held`` is :func:`trends.majors_held`'s pair.

    One wording for the pilot's page (issue #412) and the leaderboard's finder
    (issue #417), so the two cannot tell a pilot different things.
    """
    career, recent = held
    pips = "".join(f"<span class='pip{' on' if at < career else ''}'></span>"
                   for at in range(MIN_CAREER_MAJORS))
    short = (f"{recent} of {MIN_RECENT_MAJORS} in the last "
             f"{_words(RACE_RECENCY_MONTHS)} months" if career >= MIN_CAREER_MAJORS
             else f"{career} of {MIN_CAREER_MAJORS} major events")
    return f"<span class='pips' aria-hidden='true'>{pips}</span>{short}"


def _pilot_tiles(
    record: list[PilotDeck], events_on_record: int, pages: Pages = _NO_PAGES,
) -> list[parts.Tile]:
    """The four boxes after the leaderboard's in a pilot's head (issue #412): each
    a count off the record, and none an average.

    An event is counted once however many decks the pilot entered at it. The events
    carry their share of every event on record, ``events_on_record``.

    Top 8s is a conversion rate over the whole record, the owner's ruling of
    2026-12-13 ("if it played 61 how many of those ended top 8"): an event counts at
    the better of the pilot's places there, an event with no finish on record counts
    as played and not as a top 8, and the events that published only a top cut are
    counted like any other, which ADR 0021 does not allow a level and he ruled this
    is not one. Written as every share is (:func:`numfmt.share`).

    The best finish keeps its imputed mark only where every finish at that place is
    one the project decided. The most-played archetype is by events, named as the
    way to its page, and says so when others are level with it: the first by name
    of those, so the one named never moves between runs.

    Where the Specialisation card is on the page (:func:`_has_specialisation`,
    issue #419) the most-played archetype is its to state, with the evidence, and
    the head has the first three boxes alone.
    """
    events = len({deck.event for deck in record})
    best_at: dict[str, int] = {}
    for deck in record:
        if deck.placement is not None:
            best_at[deck.event] = min(deck.placement, best_at.get(deck.event, deck.placement))
    cuts = sum(place <= 8 for place in best_at.values())

    placed = [deck for deck in record if deck.placement is not None]
    if placed:
        lowest = min(deck.placement for deck in placed)
        at_best = [deck for deck in placed if deck.placement == lowest]
        ours = all(deck.placement_imputed is not None for deck in at_best)
        best = parts.Tile(
            "Best finish", _ordinal(lowest) + (numfmt.IMPUTED_MARK if ours else ""),
            "once" if len(at_best) == 1 else f"{len(at_best)} times",
        )
    else:
        best = parts.Tile("Best finish", _NOTHING, "No finish on record")

    played_at = Counter(archetype for archetype, _ in {
        (deck.archetype, deck.event) for deck in record if deck.archetype})
    if played_at:
        name = min(played_at, key=lambda name: (-played_at[name], name))
        level = sum(n == played_at[name] for n in played_at.values()) - 1
        most = parts.Tile(
            "Most-played archetype", pages.named("archetype", name),
            f"at {_counted(played_at[name], 'event')}"
            + (f", level with {_counted(level, 'other')}" if level else ""),
        )
    else:
        most = parts.Tile("Most-played archetype", _NOTHING, "No archetype on record")

    boxes = [
        parts.Tile("Events played",
                   f"{events:,} ({numfmt.share(events / events_on_record)})",
                   f"of {events_on_record:,} on record"),
        parts.Tile("Top 8s", f"{cuts:,} ({numfmt.share(cuts / events)})",
                   f"of {_counted(events, 'event')} played"),
        best,
    ]
    return boxes if _has_specialisation(record) else [*boxes, most]


def _day(when: datetime) -> str:
    """A date as a person would say it: ``6 Dec 2025``."""
    return f"{when.day} {when:%b %Y}"


def _finish_is_imputed(deck: PilotDeck) -> bool:
    """Whether a deck's finish, as :func:`_finish_of` writes it, carries the imputed
    mark on either number: what a surface printing it owes the mark's legend for."""
    return deck.placement is not None and (
        deck.placement_imputed is not None or deck.field_imputed is not None)


def _finish_of(deck: PilotDeck) -> str:
    """A deck's finish: its place over the field it was ranked in, in the app's one
    form for a count against its sample (§4), each number marked where the project
    decided it (issue #166). Empty where no finish is on record."""
    if deck.placement is None:
        return ""
    return numfmt.count_of(
        deck.placement, deck.field_size,
        count_imputed=deck.placement_imputed is not None,
        total_imputed=deck.field_imputed is not None,
    )


# Under this many events a pilot's Finishes card draws no chart (issue #411): one or
# two dots in a plot say nothing the facts of those events do not, and 843 of the
# 1,431 pilots on record on 2026-12-13 had one or two.
_FINISHES_CHART_FLOOR = 3

# How many archetypes the chart gives a hue of their own, the most played first. The
# rest share the neutral ink.
_FINISHES_HUES = 5


def _field_beaten(deck: PilotDeck) -> float | None:
    """The share of the field a deck finished ahead of: 1 a win, 0 last, and ``None``
    where no finish is on record. One less the normalised placement the build mints
    (``(placement - 1) / (fieldSize - 1)``), from the same two numbers."""
    if deck.placement is None:
        return None
    return 1 - (deck.placement - 1) / (deck.field_size - 1)


def _event_facts(deck: PilotDeck, pages: Pages, *, shown: bool = True,
                 explained: bool = False) -> str:
    """One event of a pilot's record, as the Finishes card states it: its name, then
    when its first deck was registered, the archetype as the way to its page, the
    finish as place over field, and the decklist.

    The imputed mark's legend follows the facts of a finish that carries the mark,
    unless the card has ``explained`` it elsewhere. Hidden unless ``shown``: the
    card's script shows the facts of the event that is selected.
    """
    note = (f"<div class='facts-note'>{html.escape(_IMPUTED_LEGEND)}.</div>"
            if _finish_is_imputed(deck) and not explained else "")
    archetype = (pages.named("archetype", deck.archetype) if deck.archetype
                 else html.escape(_NOTHING))
    return (
        f"<div class='fin-facts' data-deck='{html.escape(deck.deck_id, quote=True)}'"
        f"{'' if shown else ' hidden'}>"
        f"<div class='node-name'>{html.escape(deck.event)}</div>"
        "<dl class='facts'>"
        f"<dt>Registered</dt><dd>{_day(deck.date)}</dd>"
        f"<dt>Archetype</dt><dd>{archetype}</dd>"
        f"<dt>Finish</dt><dd>{html.escape(_finish_of(deck) or 'No finish on record')}</dd>"
        f"<dt>Decklist</dt><dd>{parts.link('Open', moxfield_url(deck.deck_id))}</dd>"
        f"</dl>{note}</div>"
    )


def _year_marks(years_of: list[int]) -> tuple[str, str]:
    """The year marks of a chart of events evenly spaced, ``years_of`` each event's
    year, oldest first: the rules and ticks for its plot, and the years' names for
    under it. One place for the Finishes charts and the running count (#433), so
    their marks cannot drift apart.

    A year's run of events: a rule and a tick where each later year starts, and its
    name under the middle of its run. A year whose run is under a tenth of the axis
    is marked by its rule alone, since its name ran into its neighbour's at phone
    width (as #335 found for the pair timeline)."""
    runs: dict[int, list[int]] = {}
    for at, year in enumerate(years_of):
        runs.setdefault(year, []).append(at)
    starts = "".join(
        f"<span class='fin-rule' style='--at:{run[0]}'></span>"
        f"<span class='fin-tick' style='--at:{run[0]}'></span>"
        for run in list(runs.values())[1:])
    years = "".join(
        f"<span class='fin-year' style='--at:{(run[0] + run[-1] + 1) / 2:g}'>{year}</span>"
        for year, run in runs.items() if len(run) >= len(years_of) / 10)
    return starts, years


def _finishes_frame(years_of: list[int], unplaced: bool, plotted: str, x_title: str,
                    key: str, facts: str) -> str:
    """What a Finishes chart is drawn in, the pilot's (:func:`_finishes_chart`) and a
    head-to-head's (:func:`_pair_chart`) alike, so the two cannot drift apart: the
    plot's lines and year marks round ``plotted``, the axis titles, the ``key``, and
    the panel of ``facts`` with the steps, the newest selected. ``years_of`` is each
    event's year, oldest first, and ``unplaced`` whether any dot is on the row of
    no finish."""
    n = len(years_of)
    starts, years = _year_marks(years_of)

    def line(score: float, label: str = "") -> str:
        named = f"<i>{label}</i>" if label else ""
        return (f"<span class='fin-grid{'' if label else ' quarter'}' "
                f"style='--score:{score:g}'>{named}</span>")

    lines = (line(1, "1st") + line(0.75) + line(0.5, "Mid field") + line(0.25)
             + line(0, "Last")
             + ("<span class='fin-grid none'><i>No finish</i></span>" if unplaced else ""))
    return (
        f"<div class='finishes' data-n='{n}'><div class='fin-chart' style='--n:{n}'>"
        "<div class='fin-ytitle'>Place in the field</div>"
        f"<div class='fin-plot{' has-unplaced' if unplaced else ''}'>"
        f"{lines}{starts}{plotted}</div>"
        f"<div class='fin-years'>{years}</div>"
        f"<div class='fin-xtitle'>{x_title}</div>"
        f"<div class='key-chips fin-key'>{key}</div></div>"
        "<aside class='fin-panel'><div class='panel-eyebrow'>Selected</div>"
        f"{facts}"
        "<div class='fin-step'><button type='button' data-step='-1'>‹ Older</button>"
        f"<span class='fin-at'>{n} of {n}</span>"
        "<button type='button' data-step='1' disabled>Newer ›</button></div>"
        "</aside></div>"
    )


def _major_chip(held: int) -> str:
    """The key's chip for the major events a chart draws as diamonds, if any."""
    return ("<span class='key-chip'><span class='key-dot major'></span>"
            f"Major event ({held:,})</span>" if held else "")


def _finishes_chart(played: list[PilotDeck], pages: Pages, majors: frozenset[str]) -> str:
    """The chart of a Finishes card and the panel that answers it, for a record
    handed over oldest first.

    A dot at one of the ``majors`` is a diamond in its archetype's colour, says so
    in its name, and the key counts them (the owner's ask of 2026-12-14).

    Everything is placed by what the markup states, on one scale the stylesheet
    owns: the plot says how many events share its axis (``--n``), and each dot its
    place in that order (``--at``) and the share of the field it beat (``--score``).
    The lines naming 1st, mid field and last state a ``--score`` too, so a dot and
    the line it is read against cannot drift apart.
    """
    n = len(played)
    counts = dict(_archetypes_played(played))
    ranked = list(counts)
    hue = _archetype_hues(ranked)
    neutral = theme.TOKENS["text-mute"]
    # Where the Specialisation card is under this one (issue #419), each dot says
    # which of its rows it answers to, and the key counts nothing: the table does.
    carded = _has_specialisation(played)
    row = {name: at for at, name in enumerate(ranked)}

    dots = []
    for at, deck in enumerate(played):
        score = _field_beaten(deck)
        major = deck.event in majors
        said = html.escape(f"{deck.event}, {_finish_of(deck) or 'no finish'}"
                           + (", major event" if major else ""), quote=True)
        classes = "fin-dot" + ("" if score is not None else " unplaced") + (
            " major" if major else "") + (" picked" if at == n - 1 else "")
        height = f"--score:{score:.4f};" if score is not None else ""
        answers = f"data-arch='{row[deck.archetype]}' " if carded and deck.archetype else ""
        dots.append(
            f"<button type='button' class='{classes}' "
            f"data-deck='{html.escape(deck.deck_id, quote=True)}' {answers}title='{said}' "
            f"aria-label='{said}' "
            f"style='--at:{at};{height}--c:{hue.get(deck.archetype, neutral)}'></button>"
        )

    def chip(colour: str, said: str) -> str:
        return (f"<span class='key-chip'><span class='key-dot' "
                f"style='background:{colour}'></span>{html.escape(said)}</span>")

    key = "".join(chip(colour, name if carded else f"{name} ({counts[name]:,})")
                  for name, colour in hue.items())
    others = ranked[_FINISHES_HUES:]
    if others:
        key += chip(neutral, _counted(len(others), "other archetype") + (
            "" if carded else f" ({sum(counts[name] for name in others):,})"))
    key += _major_chip(sum(deck.event in majors for deck in played))
    return _finishes_frame(
        [deck.date.year for deck in played], any(deck.placement is None for deck in played),
        "".join(dots), "Events, oldest to newest", key,
        "".join(_event_facts(deck, pages, shown=at == n - 1)
                for at, deck in enumerate(played)))


def _finishes_card(record: list[PilotDeck], pages: Pages = _NO_PAGES,
                   majors: frozenset[str] = frozenset()) -> str:
    """A pilot's Finishes card (issue #411): what they played and how they finished,
    over time, as the first card under their head.

    ``record`` is the pilot's record, newest first, and ``majors`` the events the
    leaderboard scores (:func:`trends.major_events`). A deck is an event: no pilot
    on record entered one event twice, which the real-record test of this card
    holds.

    With :data:`_FINISHES_CHART_FLOOR` events or more the card is a chart, one dot
    an event (:func:`_finishes_chart`), and states nothing under its title: the
    event count is a box in the head (issue #412). With fewer it says how many
    events and is the same facts, a block an event, newest first, and the imputed
    mark's legend once under them where a block carries the mark, since every
    block is on screen at once. It states no average either way (issue #412).
    """
    if len(record) >= _FINISHES_CHART_FLOOR:
        return _chart_heading("Finishes") + _finishes_chart(record[::-1], pages, majors)
    head = _chart_heading(
        "Finishes", caption_html=parts.caption(f"{_counted(len(record), 'event')}."))
    legend = (f"<div class='facts-note'>{html.escape(_IMPUTED_LEGEND)}.</div>"
              if any(_finish_is_imputed(deck) for deck in record) else "")
    blocks = "".join(_event_facts(deck, pages, explained=True) for deck in record)
    return f"{head}<div class='finishes few'>{blocks}</div>{legend}"


def _events_by(pairs: Iterable[tuple[str, str]]) -> list[tuple[str, int]]:
    """How many events each name was at, from pairs of a name and an event: an event
    once a name however many times the pair is given, the most events first and
    then by name."""
    events = Counter(name for name, _ in set(pairs))
    return sorted(events.items(), key=lambda entry: (-entry[1], entry[0]))


def _archetypes_played(record: Sequence[PilotDeck]) -> list[tuple[str, int]]:
    """A pilot's archetypes with the events each was entered at, the most events
    first and then by name: the order the Finishes chart gives its hues in and the
    Specialisation card its rows. An event counts once for an archetype however
    many decks of it the pilot entered there, and a deck with no archetype is in
    none."""
    return _events_by((deck.archetype, deck.event) for deck in record if deck.archetype)


def _archetype_hues(ranked: Sequence[str]) -> dict[str, str]:
    """The hue of each of a pilot's most played archetypes, ``ranked`` most played
    first: :data:`_FINISHES_HUES` of them, in the palette's order. One mapping for
    the Finishes chart's dots and key and for the Specialisation card's strip and
    swatches, so a segment is the colour of its dots. An archetype past them has
    none, and is drawn in the muted grey."""
    return dict(zip(ranked[:_FINISHES_HUES], palette.CATEGORICAL))


def _has_specialisation(record: Sequence[PilotDeck]) -> bool:
    """Whether a pilot's page holds the Specialisation card (issue #419): some
    archetype entered at :data:`_FINISHES_CHART_FLOOR` events or more. Under that
    the card was a strip of near-equal blocks and a list the Finishes key already
    holds (205 of the 588 pilots with a chart on 2026-12-12)."""
    played = _archetypes_played(record)
    return bool(played) and played[0][1] >= _FINISHES_CHART_FLOOR


def _class_pie(slices: Sequence[tuple[str, int, str]], n: int, counted: str,
               label: str) -> str:
    """The broad classes as a pie: each of ``slices`` a name, its count of ``n``
    and its fill, the largest first and starting at twelve o'clock. ``counted`` is
    what the counts are of, as each slice's title says it ("events" on a pilot's
    page, "decks running it" on a card's), and ``label`` what the pie is called.

    Each slice is named beside it, with a short line to it. Down each side of the
    pie the names keep a line's height clear of each other, and one moved to make
    that room follows the edge of the pie. Drawn on a disc of radius 1, which the
    stylesheet sizes.
    """
    def at(turn: float) -> tuple[float, float]:
        # A point on the edge, ``turn`` of the way round from twelve o'clock. Rounded
        # here, so the last slice ends at a plain zero and not at minus nothing.
        return (round(math.sin(2 * math.pi * turn), 4) + 0.0,
                round(-math.cos(2 * math.pi * turn), 4) + 0.0)

    paths, labels, turned = "", [], 0.0
    for name, events, fill in slices:
        start, turned = turned, turned + events / n
        (x0, y0), (x1, y1) = at(start), at(turned)
        said = html.escape(f"{name}, {events:,} of {n:,} {counted}")
        paths += (f"<path d='M0 0 L{x0:.4f} {y0:.4f} A1 1 0 {int(2 * events > n)} 1 "
                  f"{x1:.4f} {y1:.4f} Z' fill='{fill}'><title>{said}</title></path>")
        labels.append((*at((start + turned) / 2), name))

    reach, line = 1.16, 0.24
    marks = ""
    for side in (1, -1):
        down = sorted(((x, y, name) for x, y, name in labels if (x >= 0) == (side > 0)),
                      key=lambda label: label[1])
        heights: list[float] = []
        for _, y, _ in down:
            heights.append(max(y * reach, heights[-1] + line) if heights else y * reach)
        # The lowest name is kept no lower than the foot of the pie.
        over = max(heights[-1] - reach, 0) if heights else 0
        for (x, y, name), height in zip(down, heights):
            height -= over
            out = side * max(abs(x) * reach,
                             math.sqrt(max(reach ** 2 - height ** 2, 0)), 0.12)
            marks += (
                f"<line x1='{x * 1.03:.3f}' y1='{y * 1.03:.3f}' x2='{out:.3f}' "
                f"y2='{height:.3f}'/><text x='{out + side * 0.06:.3f}' "
                f"y='{height + 0.055:.3f}' text-anchor='{'start' if side > 0 else 'end'}'>"
                f"{html.escape(name)}</text>")
    return ("<svg class='spec-pie' viewBox='-2 -1.4 4 2.8' role='img' "
            f"aria-label='{html.escape(label, quote=True)}'>{paths}{marks}</svg>")


def _classes_drawn(ranked: Sequence[tuple[str, int]], n: int, steps: Sequence[str],
                   counted: str, label: str) -> str:
    """The broad classes of a box, drawn twice in one figure: a bar a class, as
    long as its share of ``n`` and followed by its count and that share, then a
    pie of the same counts (:func:`_class_pie`).

    ``ranked`` is each class with its count, the largest first. The first
    ``len(steps)`` take a step of the violet each, on their bar and on their
    slice, and the rest are grey: a bar each, and one slice between them, named by
    how many they are (the owner's note of 2026-12-14). One class has no pie: it
    would be a disc.
    """
    neutral = theme.TOKENS["text-mute"]
    named, rest = ranked[:len(steps)], ranked[len(steps):]
    fills = [*steps, *[neutral] * len(rest)]
    bars = "".join(
        f"<span>{html.escape(klass)}</span>"
        f"<span class='spec-bar'><i style='--w:{count / n:.4f};--c:{fill}'></i></span>"
        f"<span>{count:,} <i>({numfmt.share(count / n)})</i></span>"
        for (klass, count), fill in zip(ranked, fills))
    pie = ""
    if len(ranked) > 1:
        pie = _class_pie(
            [(klass, count, fill) for (klass, count), fill in zip(named, fills)]
            + ([(_counted(len(rest), "other"), sum(count for _, count in rest), neutral)]
               if rest else []), n, counted, label)
    return f"<div class='spec-bars'>{bars}</div>{pie}"


def _specialisation_card(
    record: Sequence[PilotDeck], classes: Mapping[str, str], pages: Pages = _NO_PAGES,
) -> str:
    """A pilot's Specialisation card (issue #419): what they play, and whether they
    are a specialist or play everything. Empty for a pilot who gets none
    (:func:`_has_specialisation`).

    ``record`` is the pilot's record and ``classes`` the broad class of each of its
    decks, by deck id (:func:`graph7ph.query.pilot_classes`). Everything is counted
    in events, a deck under its primary archetype alone (ADR 0023).

    It opens on the answer as a sentence, with its one figure lit, and a quieter
    line counting how wide the record is. Under them a strip cuts the record by
    archetype in the Finishes chart's own hues, the five most played a segment
    each and the rest one grey segment, and a table gives every archetype its
    events, share, top 8s and wins, one number a column. Beside those, a box asks
    the same of the broad classes: a bar a class, and a pie of the largest
    (:func:`_class_pie`). A segment and a row each say which archetype they are
    (``data-spec``), which is what the card's script lights them and dims the
    chart's dots by (:func:`graph7ph.theme.specialisation_js`).

    The table is built here and not by :func:`graph7ph.parts.table`, in that
    table's styles, as the standings are: its rows answer a pointer. The pie names
    the three classes of :data:`graph7ph.palette.CLASS_STEPS`.
    """
    if not _has_specialisation(record):
        return ""
    played = _archetypes_played(record)
    n = len({deck.event for deck in record})
    top, most = played[0]
    if most == n:
        answer = parts.caption(f"All {{}} on {top}.", f"{n:,} events")
    elif len(played) > 1 and played[1][1] == most:
        answer = parts.caption("No archetype at more than {} events.", f"{most:,} of {n:,}")
    elif 2 * most >= n:
        answer = parts.caption(f"{{}} events on {top}.", f"{most:,} of {n:,}")
    else:
        answer = parts.caption(f"Most played: {top}, at {{}} events.", f"{most:,} of {n:,}")
    of_class = {deck.deck_id: classes[deck.deck_id] for deck in record
                if deck.deck_id in classes}
    breadth = (f"{_counted(len(played), 'archetype')} in "
               f"{_counted(len(set(of_class.values())), 'broad class', 'broad classes')}.")
    head = _chart_heading("Specialisation", caption_html=(
        answer + f"<div class='spec-breadth'>{html.escape(breadth)}</div>"))

    hue = _archetype_hues([name for name, _ in played])
    neutral = theme.TOKENS["text-mute"]

    def row(at: int, name: str, events: int) -> str:
        with_it: dict[str, int] = {}
        for deck in record:
            if deck.archetype == name and deck.placement is not None:
                with_it[deck.event] = min(deck.placement,
                                          with_it.get(deck.event, deck.placement))
        cells = (f"{events:,}", numfmt.share(events / n),
                 f"{sum(place <= 8 for place in with_it.values()):,}",
                 f"{sum(place == 1 for place in with_it.values()):,}")
        thin = "" if events >= _FINISHES_CHART_FLOOR else " class='thin'"
        return (
            f"<tr data-spec='{at}'{thin}><td><span class='spec-name'>"
            f"<span class='key-dot' style='background:{hue.get(name, neutral)}'></span>"
            f"<span>{pages.named('archetype', name)}</span></span></td>"
            + "".join(f"<td class='num'>{cell}</td>" for cell in cells) + "</tr>")

    def segment(key: str, name: str, events: int, colour: str) -> str:
        said = html.escape(f"{name}, {events:,} of {n:,} events", quote=True)
        return (f"<span class='spec-seg' data-spec='{key}' title='{said}' "
                f"style='--w:{events};--c:{colour};--ink:{theme.ink_on(colour)}'>"
                f"<b></b><span>{html.escape(name)}</span></span>")

    strip = ""
    if len(played) > 1:
        segments = "".join(segment(str(at), name, events, hue[name])
                           for at, (name, events) in enumerate(played[:_FINISHES_HUES]))
        rest = played[_FINISHES_HUES:]
        if rest:
            segments += segment("tail", _counted(len(rest), "other"),
                                sum(events for _, events in rest), neutral)
        strip = (f"<div class='spec-strip' role='img' aria-label='Events by archetype'>"
                 f"{segments}</div>")

    table = (
        "<table class='data-table spec-table'><thead><tr><th>Archetype</th>"
        "<th class='num' title='Events entered with the archetype'>Events</th>"
        "<th class='num' title='Their share of the pilot&#39;s events'>Share</th>"
        "<th class='num' title='Events with it that ended in the top 8'>Top 8s</th>"
        "<th class='num' title='Events won with it'>Wins</th></tr></thead><tbody>"
        + "".join(row(at, name, events) for at, (name, events) in enumerate(played))
        + "</tbody></table>")

    ranked = _events_by(
        (of_class[deck.deck_id], deck.event) for deck in record if deck.deck_id in of_class)
    lead, most_in = ranked[0]
    said = parts.caption(f"{{}} events in {lead} decks.", f"{most_in:,} of {n:,}")
    drawn = _classes_drawn(ranked, n, palette.CLASS_STEPS, "events",
                           "Events by broad class")
    box = ("<aside class='spec-classes'><div class='panel-eyebrow'>By broad class</div>"
           f"{said}{drawn}</aside>")
    return (f"<div class='specialisation'>{head}<div class='spec-split'>"
            f"<div>{strip}{table}</div>{box}</div></div>")


# The two pilots of a head-to-head, each in a hue of their own: the first in the
# picker takes the first chart hue, and the second the second.
_PAIR_HUES = palette.CATEGORICAL[:2]


@dataclass(frozen=True)
class _SharedEvent:
    """One event both pilots of a head-to-head entered, with each one's deck there."""

    event: str
    date: datetime
    decks: tuple[PilotDeck, PilotDeck]


def _shared_events(records: tuple[list[PilotDeck], list[PilotDeck]]) -> list[_SharedEvent]:
    """The events both records hold, whether or not either pilot has a finish there,
    oldest first as the Finishes card runs. No pilot on record entered one event
    twice, so a record holds one deck an event."""
    theirs = {deck.event: deck for deck in records[1]}
    return sorted(
        (_SharedEvent(deck.event, deck.date, (deck, theirs[deck.event]))
         for deck in records[0] if deck.event in theirs),
        key=lambda meeting: (meeting.date, meeting.event))


def _swatch(colour: str) -> str:
    return f"<span class='key-dot' style='background:{colour}'></span>"


def _pair_head(meetings: list[_SharedEvent], names: tuple[str, str], labels: tuple[str, str],
               boxes: tuple[parts.Lead, parts.Lead]) -> str:
    """The head of a head-to-head (issue #422): one row of boxes built alike, each
    what it is about, a label, a figure with what it is of, and a track.

    Each pilot's box is the leaderboard box of their own page (#412), under their
    name in their hue. From :data:`_FINISHES_CHART_FLOOR` shared events a box between
    them states how often the first pilot finished ahead of the second, as a share
    of the shared events both finished, by the owner's ruling of 2026-12-14. A level
    finish counts for neither: it is the ground between the bar's two parts.
    """
    def pilot(at: int) -> str:
        return (f"<div class='tile lead'><div class='h2h-about'>"
                f"{_swatch(_PAIR_HUES[at])}{names[at]}</div>"
                f"<div class='tile-label'>{html.escape(boxes[at].label)}</div>"
                f"{boxes[at].body}</div>")

    both = [m for m in meetings if None not in (m.decks[0].placement, m.decks[1].placement)]
    middle = ""
    if len(meetings) >= _FINISHES_CHART_FLOOR and both:
        ahead = sum(m.decks[0].placement < m.decks[1].placement for m in both)
        behind = sum(m.decks[0].placement > m.decks[1].placement for m in both)
        of = _counted(len(both), "event") + ("" if len(both) == len(meetings)
                                             else " both finished")
        said = html.escape(
            f"{labels[0]} finished ahead at {ahead:,}, {labels[1]} at {behind:,}"
            + (f", level at {len(both) - ahead - behind:,}" if ahead + behind < len(both)
               else ""), quote=True)
        middle = (
            "<div class='tile lead'><div class='h2h-about'>Shared events</div>"
            f"<div class='tile-label'>{html.escape(labels[0])} finished ahead of "
            f"{html.escape(labels[1])}</div>"
            f"<div class='lb-rank'><span class='tile-value'>"
            f"{numfmt.share(ahead / len(both))}</span> of {of}</div>"
            f"<div class='lb-track' title='{said}'><span>{ahead:,}</span>"
            f"<span class='h2h-split' role='img' aria-label='{said}' "
            f"style='--a:{ahead};--b:{behind};--n:{len(both)}'><i></i><i></i></span>"
            f"<span>{behind:,}</span></div></div>")
    return (f"<div class='tiles h2h-head{'' if middle else ' two'}'>"
            f"{pilot(0)}{middle}{pilot(1)}</div>")


def _head_to_head(
    pilots: tuple[tuple[str, str], tuple[str, str]],
    records: tuple[list[PilotDeck], list[PilotDeck]],
    boxes: tuple[parts.Lead, parts.Lead],
    pages: Pages = _NO_PAGES,
    majors: frozenset[str] = frozenset(),
) -> tuple[str, str]:
    """Two pilots' head-to-head (issue #422): its head and its card, as markup.

    ``pilots`` is each pilot's key and name, the first in the picker first, and
    ``records`` and ``boxes`` each one's record (newest first, as
    :func:`graph7ph.query.pilot_record` hands it) and leaderboard box. Everything
    is the first pilot against the second. A pair who share no event has no head,
    and a card that says so.
    """
    labels = (pilots[0][1], pilots[1][1])
    # A name is the way to that pilot's page (issue #333).
    names = tuple(pages.link("pilot", key, label) for key, label in pilots)
    meetings = _shared_events(records)
    if not meetings:
        return "", _state_message(f"{labels[0]} and {labels[1]} have never met.")
    title = "Finishes at shared events"
    if len(meetings) >= _FINISHES_CHART_FLOOR:
        card = _chart_heading(title) + _pair_chart(meetings, names, labels, pages, majors)
    else:
        blocks = "".join(_meeting_facts(at, m, names, pages, explained=True)
                         for at, m in reversed(list(enumerate(meetings))))
        legend = (f"<div class='facts-note'>{html.escape(_IMPUTED_LEGEND)}.</div>"
                  if any(_finish_is_imputed(d) for m in meetings for d in m.decks) else "")
        card = (_chart_heading(title, caption_html=parts.caption(
                    f"{_counted(len(meetings), 'shared event')}."))
                + f"<div class='finishes few'>{blocks}</div>{legend}")
    return _pair_head(meetings, names, labels, boxes), card


def _meeting_facts(at: int, meeting: _SharedEvent, names: tuple[str, str], pages: Pages, *,
                   shown: bool = True, explained: bool = False) -> str:
    """One shared event, as the panel states it: its name and the day its first deck
    was registered, then under each pilot's name the archetype, the finish and the
    decklist. The imputed mark's legend follows where a finish carries the mark,
    unless the card has ``explained`` it elsewhere. Hidden unless ``shown``."""
    def side(index: int, deck: PilotDeck) -> str:
        archetype = (pages.named("archetype", deck.archetype) if deck.archetype
                     else html.escape(_NOTHING))
        return (
            f"<div class='h2h-about'>{_swatch(_PAIR_HUES[index])}{names[index]}</div>"
            "<dl class='facts'>"
            f"<dt>Archetype</dt><dd>{archetype}</dd>"
            f"<dt>Finish</dt><dd>{html.escape(_finish_of(deck) or 'No finish on record')}</dd>"
            f"<dt>Decklist</dt><dd>{parts.link('Open', moxfield_url(deck.deck_id))}</dd></dl>"
        )

    note = (f"<div class='facts-note'>{html.escape(_IMPUTED_LEGEND)}.</div>"
            if not explained and any(_finish_is_imputed(d) for d in meeting.decks) else "")
    return (
        f"<div class='fin-facts' data-at='{at}'{'' if shown else ' hidden'}>"
        f"<div class='node-name'>{html.escape(meeting.event)}</div>"
        f"<div class='h2h-when'>Registered {_day(meeting.date)}</div>"
        + "".join(side(index, deck) for index, deck in enumerate(meeting.decks))
        + f"{note}</div>"
    )


# Two finishes this close on the place scale would be one dot over the other. Each
# keeps the event's line and is drawn as half a dot, the first pilot's the left.
_LEVEL_GAP = 0.025


def _pair_chart(meetings: list[_SharedEvent], names: tuple[str, str], labels: tuple[str, str],
                pages: Pages, majors: frozenset[str]) -> str:
    """The chart of a head-to-head's card and the panel that answers it: the
    Finishes card's chart (:func:`_finishes_chart`) with two dots an event, one a
    pilot, on the event's vertical line and joined, each in its pilot's hue.

    Placed as that chart is, by what the markup states: ``--n`` events, an event's
    place in order (``--at``) and the share of the field a dot beat (``--score``).
    A selected event has both its dots marked, a band up its column and its facts
    in the panel; the card opens on the newest (``theme.HEAD_TO_HEAD_JS``).
    """
    n = len(meetings)
    marks = []
    for at, meeting in enumerate(meetings):
        scores = [_field_beaten(deck) for deck in meeting.decks]
        placed = [score for score in scores if score is not None]
        if len(placed) == 2:
            marks.append(f"<span class='h2h-join' style='--at:{at};--lo:{min(placed):.4f};"
                         f"--hi:{max(placed):.4f}'></span>")
        # Level, too close to part, or neither finished: two halves on the line.
        halved = scores[0] == scores[1] or (
            len(placed) == 2 and abs(placed[0] - placed[1]) < _LEVEL_GAP)
        major = meeting.event in majors
        for index, deck in enumerate(meeting.decks):
            score = scores[index]
            said = html.escape(
                f"{labels[index]} at {meeting.event}, {_finish_of(deck) or 'no finish'}"
                + (", major event" if major else ""), quote=True)
            classes = ("fin-dot" + ("" if score is not None else " unplaced")
                       + (" major" if major else "") + (" picked" if at == n - 1 else "")
                       + (f" level-{'ab'[index]}" if halved else ""))
            height = f"--score:{score:.4f};" if score is not None else ""
            marks.append(
                f"<button type='button' class='{classes}' data-at='{at}' title='{said}' "
                f"aria-label='{said}' style='--at:{at};{height}--c:{_PAIR_HUES[index]}'>"
                "</button>")

    # The head is the key to the two hues: this one holds only the mark it cannot.
    key = _major_chip(sum(meeting.event in majors for meeting in meetings))
    return _finishes_frame(
        [meeting.date.year for meeting in meetings],
        any(deck.placement is None for m in meetings for deck in m.decks),
        f"<span class='h2h-band' style='--at:{n - 1}'></span>{''.join(marks)}",
        "Shared events, oldest to newest", key,
        "".join(_meeting_facts(at, m, names, pages, shown=at == n - 1)
                for at, m in enumerate(meetings)))


def _running_count(meetings: list[_SharedEvent]) -> list[int]:
    """The running count of a head-to-head (issue #433): after each shared event,
    oldest first, how many events the first pilot is ahead of the second.

    It moves once an event, by the middle box's rules (:func:`_pair_head`): up one
    where the first finished ahead, down one where the second did, and not at all
    where the two are level or either has no finish. So it ends at the middle box's
    two counts less each other."""
    count, counts = 0, []
    for meeting in meetings:
        first, second = (deck.placement for deck in meeting.decks)
        if first is not None and second is not None:
            count += (first < second) - (first > second)
        counts.append(count)
    return counts


def _running_count_card(meetings: list[_SharedEvent], labels: tuple[str, str]) -> str:
    """A head-to-head's second card (issue #433): the running count
    (:func:`_running_count`) as a line over the shared events, to see whether the pair
    turned and when. Empty under :data:`_FINISHES_CHART_FLOOR` shared events.

    The events are evenly spaced, each a step at the middle of its column, under the
    Finishes chart's year marks (:func:`_year_marks`). The scale is symmetric, the
    furthest the count goes from level (at least 1) at the top and at the foot. The
    ground between the line and level is in the first pilot's hue above it and the
    second's below, and each is named in a right corner of the plot, the first at
    the top, in a band the line never enters. Each step is one real result, so the
    count takes no floor (ADR 0013). Nothing on it is clicked.
    """
    n = len(meetings)
    if n < _FINISHES_CHART_FLOOR:
        return ""
    counts = _running_count(meetings)
    top = max(1, *(abs(count) for count in counts))
    # Drawn on a box ``n`` wide and ``2 * top`` high, level across its middle.
    line = " ".join(f"{x:g},{top - count:g}" for x, count in (
        (0, 0), *((at + 0.5, count) for at, count in enumerate(counts)), (n, counts[-1])))
    ground = f"{line} {n},{top} 0,{top}"
    end = counts[-1]
    said = html.escape(
        f"Running count over {n:,} shared events: "
        + (f"{labels[0 if end > 0 else 1]} {abs(end):,} ahead" if end else "level"),
        quote=True)
    halves = "".join(
        f"<clipPath id='count-{side}'><rect x='0' y='{y}' width='{n}' height='{top}'/>"
        "</clipPath>" for side, y in (("first", 0), ("second", top)))
    fills = "".join(
        f"<polygon points='{ground}' fill='{hue}' fill-opacity='0.35' "
        f"clip-path='url(#count-{side})'/>"
        for side, hue in zip(("first", "second"), _PAIR_HUES))
    plot = (f"<svg viewBox='0 0 {n} {2 * top}' preserveAspectRatio='none' role='img' "
            f"aria-label='{said}'><defs>{halves}</defs>{fills}"
            f"<polyline class='count-line' points='{line}'/></svg>")
    scale = (f"<i class='count-top'>+{top:,}</i><i class='count-level'>Level</i>"
             f"<i class='count-foot'>+{top:,}</i>")
    names = "".join(
        f"<div class='count-who {side}'>{_swatch(_PAIR_HUES[at])}"
        f"{html.escape(labels[at])} ahead</div>"
        for at, side in enumerate(("first", "second")))
    starts, years = _year_marks([meeting.date.year for meeting in meetings])
    return (
        _chart_heading("Running count at shared events")
        + f"<div class='count-chart' style='--n:{n}'>"
        "<div class='fin-ytitle'>Events ahead</div>"
        f"<div class='count-plot'>{starts}<div class='count-data'>{plot}{scale}</div>"
        f"{names}</div><div class='fin-years'>{years}</div>"
        "<div class='fin-xtitle'>Shared events, oldest to newest</div></div>")


def _adoption_tiles(adoption: Series, this_year: str) -> list[parts.Tile]:
    """The two tiles an adoption series states: the share in the record's latest
    year, labelled ``this_year`` with that year, and its change from the year before.

    The series' last two cells, so the tiles are the chart's last two points. The
    change is the difference of the two shares as written (:func:`numfmt.share_change`).
    """
    latest = adoption.cells[-1]
    if len(adoption.cells) > 1:
        before = adoption.cells[-2]
        change = parts.Tile(
            f"Change from {before.year}",
            numfmt.share_change(latest.share, before.share),
            f"from {numfmt.share(before.share)}",
        )
    else:
        change = parts.Tile("Change from last year", "n/a", "No earlier year on record")
    return [
        parts.Tile(f"{this_year} in {latest.year}", numfmt.share(latest.share),
                   numfmt.count_of(latest.count, latest.year_total, "decks")),
        change,
    ]


def _card_tiles(
    usage: Subgraph, adoption: Series, archetypes_on_record: int,
    classes: Mapping[str, int],
) -> list[parts.Tile]:
    """A card's four tiles, read off its usage query and its adoption chart (#329).

    The adoption in the record's latest year and its change from the year before
    are the chart's last two points. The decks running it and the archetypes that
    do are the usage query's card node and its archetype nodes, the ones the Usage
    card's table reads (#432). So a tile cannot disagree with the table or the
    chart, and a board filter scopes all four as it scopes both.
    Each count carries its share of the whole on record (#340): the decks of every
    deck, the archetypes of ``archetypes_on_record``.

    The broad classes the last tile counts are ``classes``, the decks running the
    card by each deck's own class (:func:`graph7ph.query.card_classes`): the ones
    the Usage card's box draws a bar for. The usage query's own classes are only
    those an archetype is drawn under, fewer for a quarter of the cards on the
    2026-12 record, where the tile read "in 3 broad classes" over four bars.
    """
    card = usage.nodes[0]
    archetypes = sum(node.kind == "Archetype" for node in usage.nodes)
    return [
        *_adoption_tiles(adoption, "Adoption"),
        parts.Tile("Decks",
                   f"{card.decks:,} ({numfmt.share(card.decks / card.total_decks)})",
                   f"of {card.total_decks:,} on record"),
        parts.Tile("Archetypes running it",
                   f"{archetypes:,} ({numfmt.share(archetypes / archetypes_on_record)})",
                   f"of {archetypes_on_record:,} on record"
                   + (f", in {_counted(len(classes), 'broad class', 'broad classes')}"
                      if archetypes else "")),
    ]


# What the decks running two cards are called, on the tile and on the chart's line.
_TOGETHER = "Together"


def _pair_tiles(together: Series, cards: list[tuple[str, Series]]) -> list[parts.Tile]:
    """Two cards' four tiles: how much they are played together, and how much of
    each card that is (issue #329).

    The first two are a card's own, for the decks running both: their share of the
    latest year's decks, and how that moved. They move when either card is played
    more or less, whatever the two have to do with each other. The last two are the
    co-occurrence itself, once from each side: of the decks running one card, the
    share that also run the other. The two sides differ, since a staple's decks are
    mostly not running any one partner while that partner's decks mostly run the
    staple, so each is stated under its own card's name.

    ``together`` is the pair's adoption series and ``cards`` each card's own, by
    display name: the three lines the chart under the head draws. A deck count is
    a series' counts summed over the years, so every figure here is the chart's,
    and each card's two numbers are the ones its line to the hub in the graph
    carries. A card no deck runs has no share to state.
    """
    both = sum(cell.count for cell in together.cells)
    tiles = _adoption_tiles(together, _TOGETHER)
    for name, adoption in cards:
        decks = sum(cell.count for cell in adoption.cells)
        tiles.append(parts.Tile(
            f"Of {name}'s decks",
            numfmt.share(both / decks) if decks else "n/a",
            f"{numfmt.count_of(both, decks)} run both",
        ))
    return tiles


def _pair_years_card(together: Series, cards: list[tuple[str, Series]]) -> str:
    """Two cards' co-occurrence year by year, as a table under their adoption chart
    (issue #351).

    The head's last two tiles, once for each year on record: of the decks running
    one card that year, the share that also run the other, with both counts. The
    chart over it draws the decks running both as a share of all decks, which moves
    when either card is played more or less, whatever the two have to do with each
    other. This is the share of each card's own decks: the co-occurrence itself,
    once from each side.

    ``together`` and ``cards`` are what :func:`_pair_tiles` takes, the three lines
    of the chart, so a card's counts here sum to its tile. A share of a count is a
    direct observation (ADR 0013): every year is stated, however few decks it
    rests on, with the counts beside it. Only a year the card has no deck in has no
    share to state. The caption names the columns and no direction: nothing here
    tests a trend.
    """
    rows = []
    for at, both in enumerate(together.cells):
        row = [str(both.year)]
        for _, adoption in cards:
            decks = adoption.cells[at].count
            row.append(parts.with_base(numfmt.share(both.count / decks),
                                       numfmt.count_of(both.count, decks))
                       if decks else "No decks")
        rows.append(row)
    return parts.card_head(
        "Co-occurrence by year",
        parts.caption("Each figure is the share of that card's decks in the year that "
                      "also run the other."),
    ) + parts.table(
        [parts.Column("Year"),
         *(parts.Column(f"Of {name}'s decks", numeric=True) for name, _ in cards)],
        rows,
    )


def _archetype_tiles(
    tag: str, shares: Series, landscape: Series | None, played_at: int, year_events: int,
) -> list[parts.Tile]:
    """An archetype's four tiles: its dot on the metagame landscape for the record's
    latest year, stated in numbers (issue #332).

    Its share of that year's decks, where that ranks it among the archetypes played,
    its mean finish, and the events it was played at. ``shares`` is the
    meta-share matrix, so the share is the last point of the chart under the head.
    ``landscape`` is that year's landscape, and the finish is the archetype's cell of
    it: the mean with the 90% interval the landscape draws as its bar, since no mean
    is stated without one (ADR 0013). ``None`` where the year is too thin to place on
    a landscape. A test holds them to the landscape and to the archetype's timeline.

    ``played_at`` is the events a deck of it was at that year, placed or not, and
    ``year_events`` every event of the year (:func:`trends.archetype_events_played`),
    stated with the share of the year's events they are, so the count reads against
    the season (issue #340). It was the events a finish was read from with the scored
    decks behind them, the landscape's evidence for the mean: the maintainer asked
    for the events it was registered at, and those differ (Grixis in 2026: played at
    75 of 87, placed at 63).

    The rank is by decks, and archetypes on as many share a rank, so the tile says how
    many are level with it rather than placing one of several equals ahead.
    """
    year = latest_deck_year(shares)
    played = [cell.n for cell in shares.cells if cell.year == year and cell.n]
    own = next(cell for cell in shares.cells if cell.tag == tag and cell.year == year)
    if own.n:
        level = played.count(own.n) - 1
        rank = parts.Tile(
            f"Rank in {year}", _ordinal(1 + sum(n > own.n for n in played)),
            f"of {_counted(len(played), 'archetype')} by share"
            + (f", level with {_counted(level, 'other')}" if level else ""),
        )
    else:
        rank = parts.Tile(f"Rank in {year}", "n/a", f"No deck in {year}")
    cell = next((cell for cell in landscape.cells if cell.tag == tag),
                None) if landscape else None
    if cell and cell.mean_norm is not None:
        # Flipped, as every finish is drawn: the raw low bound is the better end.
        within = (f"90% range {1 - cell.mean_high:.2f} to {1 - cell.mean_low:.2f}, 1 = first"
                  if cell.mean_low is not None else _SCORE_DIRECTION)
        finish = parts.Tile(
            f"Mean finish in {year}", numfmt.score(1 - cell.mean_norm, sense=False), within)
    else:
        finish = parts.Tile(f"Mean finish in {year}", "n/a", f"No scored deck in {year}")
    return [
        parts.Tile(f"Share in {year}", numfmt.share(own.share),
                   numfmt.count_of(own.n, own.year_total, "decks")),
        rank,
        finish,
        parts.Tile(f"Events played in {year}",
                   f"{played_at:,} ({numfmt.share(played_at / year_events)})",
                   f"of {_counted(year_events, 'event')}"),
    ]


def _archetype_descriptor(tag: str, shares: Series) -> str:
    """The line under an archetype's name: what it is, and the years it has a deck
    in."""
    years = sorted(cell.year for cell in shares.cells if cell.tag == tag and cell.n)
    span = (f"in {years[0]}" if len(years) == 1
            else f"from {years[0]} to {years[-1]}")
    return f"Archetype, on record {span}."


def _example_archetypes(shares: Series, labels: dict[str, str]) -> list[tuple[str, str]]:
    """The archetypes the Archetypes tab offers to try before a first pick, as
    ``(label, tag)`` (issue #340).

    The most played of the record's latest year, in the order Metagame lists them
    (:func:`trends.most_played`), so the chips are read off the meta-share matrix
    ``shares`` and follow the meta from one build to the next. ``labels`` is the
    picker's own names by tag: only an archetype it offers is an example, since a
    chip is a pick.
    """
    return [(labels[tag], tag) for tag in most_played(shares)
            if tag in labels][:_EXAMPLE_ARCHETYPES]


# Two mean finishes closer than this are level: the gap float arithmetic leaves
# between equal means, and nothing a placement can produce.
_LEVEL_FINISH = 1e-9


def _shared_finishes(series: Series) -> tuple[int, int, int]:
    """Two archetypes' meetings, counted as the pair chart draws them: the events
    the first finished better at, the events the second did, and the events the two
    are compared at (:func:`comparable_points`). The first two fall short of the
    third by the meetings the two drew level at.

    Compared at the values the chart plots, not at the raw means, so a bounded
    meeting counts to the side that was scored there (ADR 0024). One count for the
    chart's headline and for the pair's tile, so the two cannot disagree.

    A side's value is a mean, so two that are level can differ in their last bit:
    on the real record one deck at 38th of 77 and two at 37th and 39th came out
    5e-17 apart, and the meeting was counted as a win (issue #340). Level is level
    to within :data:`_LEVEL_FINISH`, far under the smallest gap two placements leave.
    """
    comparable = comparable_points(series.cells, paired=True)
    apart = [(a_side[0], b_side[0])
             for a_side, b_side in (c.drawn() for c in comparable)
             if abs(a_side[0] - b_side[0]) > _LEVEL_FINISH]
    return (sum(1 for norm_a, norm_b in apart if norm_a < norm_b),
            sum(1 for norm_a, norm_b in apart if norm_b < norm_a),
            len(comparable))


def _archetype_pair_tiles(
    sides: list[tuple[str, str]], shares: Series, landscape: Series | None,
    played: dict[str, int], finishes: Series | None, met: int = 0,
) -> list[parts.Tile]:
    """Two archetypes' four tiles: the comparison, each side's value kept (#340).

    ``sides`` is the two archetypes as ``(tag, name)``, in the order the head names
    them, and every value reads in that order. Both values are stated and never
    their gap, since two archetypes that finish alike is as much an answer as two
    that do not. Each tile says only what its value is: the evidence each one
    rests on is on the archetype's own page and in the charts under the head, by
    the maintainer's ruling at his look at the whole app (2026-11-18).

    The share of the record's latest year's decks, read off the meta-share matrix
    ``shares``. The mean finish that year, the landscape's cell as on the
    archetype's own page, stated without the 90% interval that page gives it (an
    exception to ADR 0013, amended the same day). The events each was played at
    that year, ``played`` by tag (:func:`trends.archetype_events_played`), which
    count every event a deck of it was at, placed or not.

    The fourth names the archetype that finished better more often over the events
    both were placed at, over every year (:func:`_shared_finishes`, the count the
    chart under the head opens on), and how often. A split a fair coin produces is
    no lead (issue #175), so the note says so in the chart headline's words.
    ``finishes`` is the pair's timeline, ``None`` where it was refused for too few
    shared events, and ``met`` is then how many the two share.
    """
    year = latest_deck_year(shares)
    own = [next(cell for cell in shares.cells if cell.tag == tag and cell.year == year)
           for tag, _ in sides]
    placed = [next((cell for cell in landscape.cells if cell.tag == tag), None)
              if landscape else None for tag, _ in sides]
    scored = [cell if cell and cell.mean_norm is not None else None for cell in placed]
    if finishes is None:
        meetings = parts.Tile(
            "Finished better", "n/a",
            f"Both placed at only {_counted(met, 'event')}" if met
            else "Never both placed at one event")
    else:
        wins_a, wins_b, shared = _shared_finishes(finishes)
        if wins_a == wins_b:
            meetings = parts.Tile("Finished better", "Level",
                                  f"Each ahead at {wins_a} of {shared} shared events")
        else:
            first, second = (name for _, name in sides)
            leader, other, led = ((first, second, wins_a) if wins_a > wins_b
                                  else (second, first, wins_b))
            note = (f"Ahead of {other} at {numfmt.share(led / shared)} of shared events "
                    f"({led} of {shared})")
            if not beats_a_coin(led, shared):
                note += ", a split a coin could produce"
            meetings = parts.Tile("Finished better", leader, note)
    return [
        parts.Tile(f"Share in {year}",
                   " vs ".join(numfmt.share(cell.share) for cell in own)),
        parts.Tile(
            f"Mean finish in {year}",
            " vs ".join(numfmt.score(1 - cell.mean_norm, sense=False) if cell else "n/a"
                        for cell in scored),
            "First place = 1" if any(scored) else f"No scored deck in {year}"),
        parts.Tile(f"Events played in {year}",
                   " vs ".join(f"{played.get(tag, 0):,}" for tag, _ in sides)),
        meetings,
    ]


def _edge_share(edge) -> str:
    """The share an edge states, in the app's one form for a share (§4), off the two
    numbers the edge carries rather than parsed off its label."""
    return numfmt.share(edge.decks / edge.total_decks)


# Which archetypes a card's Usage table lists (issue #432): one with this many decks
# running the card or more, or with a quarter of its decks or more running it, or
# holding a tenth or more of the decks running the card. A row of one or two decks
# says little about a staple, and the third clause is what a card in few decks is
# listed by: measured over the 5,610 cards on the 2026-12 record, the first two
# alone left 3,287 (59%) with no row, and with it none has.
_USAGE_FLOOR = 5


def _usage_card(
    usage: Subgraph, classes: Mapping[str, int], pages: Pages = _NO_PAGES,
    examples: Mapping[str, DeckExample] = _NO_EXAMPLES,
) -> str:
    """A card's Usage card (issue #432): which decks run the card, and how much of
    each. A table of archetypes beside a box of broad classes, and no graph.

    ``usage`` is the usage query's result and ``classes`` the decks running the
    card by each deck's own broad class (:func:`graph7ph.query.card_classes`),
    both under the board picked.

    The table is a row an archetype, one number a column: the decks of the
    archetype running the card, the decks it has, and the first over the second.
    The broad class of a row is the one the query draws the archetype under, the
    class most of its decks running the card sit in. Not every archetype is listed
    (:data:`_USAGE_FLOOR`). It opens with the most decks running the card first,
    then the larger share, then the name, and a heading sorts it by its column
    (``theme.STANDINGS_JS``, as the standings are): each cell carries what it
    sorts by in ``data-v``, the share unrounded, and each row its place in the
    opening order, which rows level on a column keep.

    The last column links ``examples``, the best recent deck of each archetype
    running the card under the board picked (:func:`graph7ph.query.deck_examples`,
    issue #430). It sorts by its event's date, newest first. Where the table has no
    room for it (under 776px, and beside the box under 1120px), it goes and the link
    is a line under the name, as the class is on a phone, which names itself there
    ("Deck example, Nov 2026 \u2197"): on a card's page it is the only way to that
    deck (ruled 2026-12-15).

    The box is one figure throughout, the decks running the card cut by broad
    class: a sentence for the class holding most, then a bar a class and a pie
    (:func:`_classes_drawn`), in the four steps of
    :data:`graph7ph.palette.CARD_CLASS_STEPS`. It counts a deck under its own
    class and the table sets an archetype under one, so a class's rows need not
    add up to its bar.

    A card no archetype runs under the board picked has its title and one line.
    """
    names = {node.id: node.label for node in usage.nodes}
    kinds = {node.id: node.kind for node in usage.nodes}
    running = sorted(
        (edge for edge in usage.edges if kinds[edge.target] == "Archetype"),
        key=lambda e: (-e.decks, -e.decks / e.total_decks, names[e.target], e.target))
    if not running:
        return (f"<div class='usage'>{_chart_heading('Usage')}"
                + _state_message("No archetype runs it under these filters.") + "</div>")
    card = usage.nodes[0]
    # In whole numbers, so a row at a quarter or a tenth exactly is never a
    # rounding away from it.
    listed = [edge for edge in running
              if edge.decks >= _USAGE_FLOOR or 4 * edge.decks >= edge.total_decks
              or 10 * edge.decks >= card.decks]

    def cell(key, shown: str, classes: str = "") -> str:
        return (f"<td{f' class={classes!r}' if classes else ''} "
                f"data-v='{html.escape(str(key), quote=True)}'>{shown}</td>")

    def row(at: int, edge) -> str:
        name, klass = names[edge.target], names[edge.source].capitalize()
        pick = examples.get(_keyed(edge.target))
        return (
            f"<tr data-at='{at}'>"
            + cell(name.casefold(),
                   f"{pages.link('archetype', _keyed(edge.target), name)}"
                   f"<span class='sub'>{html.escape(klass)}</span>"
                   + (f"<span class='sub-example'>{_deck_example(pick, 'Deck example, ')}"
                      "</span>" if pick else ""))
            + cell(klass.casefold(), html.escape(klass), "wide-only quiet")
            + cell(edge.decks, f"{edge.decks:,}", "num")
            + cell(edge.total_decks, f"{edge.total_decks:,}", "num quiet")
            + cell(repr(edge.decks / edge.total_decks),
                   numfmt.share(edge.decks / edge.total_decks), "num")
            + cell(int(pick.date.timestamp()) if pick else "", _deck_example(pick),
                   "example")
            + "</tr>")

    def heading(label: str, kind: str, classes: str = "", title: str = "",
                sorted_now: bool = False) -> str:
        return (f"<th{f' class={classes!r}' if classes else ''} data-sort='{kind}' "
                f"data-first='{'low' if kind == 'text' else 'high'}'"
                f"{' aria-sort=' + repr('descending') if sorted_now else ''}"
                f"{f' title={title!r}' if title else ''}>"
                f"<button type='button'>{label}</button></th>")

    table = (
        "<table class='data-table usage-table'><thead><tr>"
        + heading("Archetype", "text")
        + heading("Broad class", "text", "wide-only")
        + heading("Running it", "num", "num", "Decks of it running the card",
                  sorted_now=True)
        + heading("Decks", "num", "num", "Decks of it on record")
        + heading("Share", "num", "num", "Running it, of its decks")
        + heading("Deck example", "num", "example",
                  "Its best recent deck running the card")
        + "</tr></thead><tbody>"
        + "".join(row(at, edge) for at, edge in enumerate(listed))
        + "</tbody></table>")

    ranked = sorted(((klass.capitalize(), count) for klass, count in classes.items()),
                    key=lambda klass: (-klass[1], klass[0]))
    n = sum(classes.values())
    lead, most = ranked[0]
    said = parts.caption(f"{{}} decks running it are {lead.lower()}.", f"{most:,} of {n:,}")
    drawn = _classes_drawn(ranked, n, palette.CARD_CLASS_STEPS, "decks running it",
                           "Decks running it, by broad class")
    box = ("<aside class='spec-classes'><div class='panel-eyebrow'>By broad class</div>"
           f"{said}{drawn}</aside>")
    return (f"<div class='usage'>{_chart_heading('Usage')}<div class='spec-split'>"
            f"<div>{table}</div>{box}</div></div>")


def _graph_list(view: str, subgraph: Subgraph, pages: Pages = _NO_PAGES) -> tuple[str, str]:
    """The list a graph's panel carries: its title, and its body as markup (#330).

    The readable answer beside the picture, and on a phone ahead of it. Every row
    names the node it is about, so a click on it selects that node in the graph.

    - A co-occurrence graph: every card the graph draws beside the subject, in the
      graph's own order (most decks together first), with the rate its edge
      carries. With one card a rate is a share of that card's decks; with two it
      is a share of the decks running both, the hub every shared card hangs off.
      The caption says which, since the number means nothing without what it is a
      share of. This is the whole list: it was a card of its own under the plots.
    - The gem view: the gem table, which is where its claims are stated.
    """
    names = {node.id: node.label for node in subgraph.nodes}

    match view:
        case "card_cooccurrence":
            hub = next((n for n in subgraph.nodes if n.kind == "Intersection"), None)
            seeds = _seeds(subgraph)
            source = hub or seeds[0]
            partners = [edge for edge in subgraph.edges if edge.source == source.id]
            if not partners:
                return "Played with", _state_message("No card to list beside it.")
            if hub:
                said = parts.caption(
                    "Each rate is a share of the {} decks running both "
                    f"{seeds[0].label} and {seeds[1].label}.", f"{hub.decks:,}")
            else:
                said = parts.caption(
                    f"Each rate is a share of {source.label}'s {{}} decks, counting a card "
                    "on the same board.", f"{partners[0].total_decks:,}")
            return "Played with", said + parts.table(
                [parts.Column("Card"),
                 parts.Column("Decks together", numeric=True, quiet=True),
                 parts.Column("Rate", numeric=True)],
                [parts.Row(edge.target, [
                    pages.link("card", _keyed(edge.target), names[edge.target]),
                    numfmt.count_of(edge.decks, edge.total_decks),
                    _edge_share(edge)]) for edge in partners],
            )
        case "meta_gems":
            return "The gems", _gem_table(subgraph, pages)


# How many of a node's neighbours its facts name before the rest are counted.
_LINKED = 8


def _node_facts(
    view: str, subgraph: Subgraph, decks: dict[str, DeckRecord], pages: Pages = _NO_PAGES,
) -> list[parts.Facts]:
    """What each node of a drawn graph answers a click with (issue #330).

    The answer was a kind and a name, which the node's own label had already said.
    Each kind now states what a reader asks of it next, off numbers the graph
    already carries: a node's own counts, the edge that draws it, the nodes round
    it. The one thing a graph does not carry is a deck's row of the record, which
    ``decks`` holds by deck id (:func:`graph7ph.query.deck_records`): a deck answers
    from it.

    A node with more than one neighbour also names up to :data:`_LINKED` of them,
    each with what ties the two where an edge carries it, so a reader can walk the
    graph from the panel. Three kinds of node name none: a deck, whose facts
    already say all that hangs off it; a node with one neighbour,
    which the picture shows; and any node of a co-occurrence graph, where the list
    under the facts is those same neighbours in full. One :class:`parts.Facts` per
    node, in the graph's order.

    A pilot, a card or an archetype is named as the way to its own page (issue
    #333): as the node's name where the node is one, and among the facts of a deck
    (who played it, its archetype) and of a gem (the archetype it was found in). The
    neighbours listed under the facts are not: a click on one walks the graph.

    Where one of a node's facts carries the imputed mark, the mark's legend is the
    note under them, so it shows exactly when a mark is on screen (§14).
    """
    by_id = {node.id: node for node in subgraph.nodes}
    colours = node_colours(subgraph)
    two_cards = len(_seeds(subgraph)) == 2
    incoming: dict[str, object] = {}
    around: dict[str, list] = {node.id: [] for node in subgraph.nodes}
    for edge in subgraph.edges:
        incoming.setdefault(edge.target, edge)
        around[edge.source].append((by_id[edge.target], edge))
        around[edge.target].append((by_id[edge.source], edge))

    def near(node: Node, kind: str) -> list[Node]:
        return [other for other, _ in around[node.id] if other.kind == kind]

    def deck_of(node: Node) -> DeckRecord:
        return decks[node.id.partition(":")[2]]

    def result(deck: DeckRecord) -> list[tuple[str, str]]:
        return [("Event", deck.event), ("Finish", _finish_of(deck) or "Not on record"),
                ("Registered", _day(deck.date))]

    def rows(node: Node) -> list[tuple[str, str]]:
        edge_in = incoming.get(node.id)
        match node.kind:
            case "Deck":
                deck = deck_of(node)
                return [("Pilot", pages.named("pilot", deck.pilot)), *result(deck),
                        ("Archetype", pages.named("archetype", deck.archetype)
                         if deck.archetype else _NOTHING)]
            case "Archetype":
                # The gem view: the archetype a gem is rare in.
                return [("Scored decks", f"{node.decks:,}"),
                        ("Gems", f"{len(near(node, 'Card')):,}")]
            case "Intersection":
                return [("Decks running both", f"{node.decks:,}")]
            case "Card" if view == "meta_gems":
                found_in = near(node, "Archetype")[0]
                return [
                    ("Archetype", pages.link(*_page_of(view, found_in), found_in.label)),
                    ("Decks running it", numfmt.count_of(node.decks, node.total_decks)),
                    (f"In top {GEM_TOP_CUT:.0%}", numfmt.count_of(node.top_decks, node.decks)),
                    ("Pilots", f"{node.pilots:,}"),
                    (_GEM_LUCK_HEADER, _gem_luck_label(node.gem_luck)),
                ]
            case "Card" if node.group == "cooccur":
                # A card played with the subject: the rate its edge carries.
                return [("Decks together", numfmt.count_of(edge_in.decks, edge_in.total_decks)),
                        ("Rate", _edge_share(edge_in))]
            case "Card" if two_cards:
                # One of two subjects: how much of it is in the pair, off its edge
                # to the hub. With no deck running both there is no hub to reach.
                to_hub = [edge for other, edge in around[node.id]
                          if other.kind == "Intersection"]
                if not to_hub:
                    return [("Decks running both", "0")]
                return [("Decks running both",
                         numfmt.count_of(to_hub[0].decks, to_hub[0].total_decks)),
                        ("Share of its decks", _edge_share(to_hub[0]))]
            case "Card":
                # The one subject of a co-occurrence graph. Every rate round it is a
                # share of its own decks, so any edge states how many those are.
                beside = [edge for _, edge in around[node.id]]
                own = [("Decks", f"{beside[0].total_decks:,}")] if beside else []
                return [*own, ("Cards beside it", f"{len(beside):,}")]

    def tie(other: Node, edge) -> str:
        if other.kind == "Deck":
            # The gem view, the one that draws decks, labels a deck by pilot and
            # finish, so two decks of one pilot can share a label: the event is what
            # tells them apart.
            return deck_of(other).event
        if edge.decks is not None and edge.total_decks is not None:
            return _edge_share(edge)
        return ""

    out = []
    for node in subgraph.nodes:
        link = None
        linked: list[parts.Linked] = []
        marked = False
        if node.kind == "Deck":
            link = parts.link("Open the decklist on Moxfield \u2197",
                              moxfield_url(deck_of(node).deck_id))
            marked = _finish_is_imputed(deck_of(node))
        elif len(around[node.id]) > 1 and view != "card_cooccurrence":
            named = around[node.id][:_LINKED]
            linked = [parts.Linked(other.id, other.label, colours[other.id], tie(other, edge))
                      for other, edge in named]
        page = _page_of(view, node)
        out.append(parts.Facts(
            node.id, node.kind,
            pages.link(*page, node.label) if page else node.label,
            colours[node.id], rows(node),
            note=f"{_IMPUTED_LEGEND}." if marked else None,
            link=link, linked=linked,
            more=len(around[node.id]) - len(linked) if linked else 0,
        ))
    return out


def _drawn_card(
    view: str, values: dict, subgraph: Subgraph, decks: dict[str, DeckRecord],
    pages: Pages = _NO_PAGES,
) -> str:
    """A drawn graph's card: its head, then the graph beside the panel that answers
    it (#330), which holds the colour key, the facts of whichever node is clicked,
    and the view's list.

    ``decks`` is the record of every deck the graph draws. The gem view's list is its
    evidence, the table that stops a threshold crossing reading as a settled fact
    (#176), under the line that says what the list is.

    The panel names each subject with a page as the way to it (#333): the cards a
    co-occurrence graph starts from are links, since their own pages are another
    view. No graph is drawn on its subject's own page (a pilot's since #419, a
    card's since #432).
    """
    subjects = _subjects(view, subgraph)
    said = parts.card_head(_PLOT_LABELS[view], *_graph_captions(view, values, subgraph))
    if view == "meta_gems":
        said += _gem_caption(subgraph)
    title, body = _graph_list(view, subgraph, pages)
    facts = _node_facts(view, subgraph, decks, pages)
    return said + parts.beside_graph(
        _embed(render_subgraph(subgraph, subjects)),
        colour_key(subgraph), facts, title, body)


# Who to reach about the graph, under the coverage line: the data behind it is
# curated by hand, so a reader who spots a wrong archetype or a missing pilot needs
# a person to tell, not an issue tracker.
_MAINTAINER = "Alejandro de la Fuente"
_CONTACT_EMAIL = "alejandrofuentepinero@gmail.com"
_CONTACT_DISCORD = "alejandrofp92"

# The standing offer to be taken off the graph, written once and shown wherever a
# person is named. Two tabs name people to their face: Pilots picks one out by name,
# and the player leaderboard ranks them, so both carry the offer above what they
# draw, as one line that opens this note (`_PRIVACY_LINE`). The note in full is the
# FAQ's answer. Hidden gems labels its decks by pilot too, and the footer's one-line
# version covers that tab and every other.
#
# The tone is the point, not the legal position: nobody registered a deck expecting a
# graph, so the note refuses to ask for a reason and refuses to treat wanting off as
# odd. It promises what a rebuild can actually deliver, which is that identifiable
# records go, and never that a decklist is unpublished: the source is public and not
# this project's to take down.
_PRIVACY_NOTE = (
    "Every name here comes from a public decklist. Still, seeing your own results "
    "plotted on someone else's graph is a different thing from posting a list. Some "
    "people like it, some don't, and I don't think either reaction needs "
    "justifying.\n\n"
    f"Want off? Message me on Discord ({_CONTACT_DISCORD}) or email "
    f"[{_CONTACT_EMAIL}](mailto:{_CONTACT_EMAIL}). I'll pull your identifiable "
    "records in the next update, no reason needed."
)

# The offer in one line, for the two tabs that carried the note in full until #327:
# there it stood 384px tall on a phone and pushed the pilot picker to the foot of
# the screen. Shorter, and the same promise: what goes (identifiable records), when
# (the next update), and that nobody is asked why. How to ask is the one thing left
# to the note, which the link opens.
_PRIVACY_LINE = (
    "Every name here comes from a public decklist. Want yours off? Ask and I'll pull "
    "your identifiable records in the next update, no reason needed. "
    "<a href='#faq-privacy'>How to ask</a>"
)

# What that link does is the page's one script for a link to another tab
# (`_JUMPS_JS`): the note is a box on the FAQ tab, which an address cannot open, so
# the click opens the tab and brings the box into view.


def _privacy_line() -> gr.HTML:
    """The one-line offer, as a block of the tab being built."""
    return gr.HTML(
        f"<div class='t-body'>{_PRIVACY_LINE}</div>",
        elem_classes="privacy-line", padding=False,
    )


def _built_day(built_iso: str | None) -> str | None:
    """The day an artifact was built, as a person would say it (``6 Nov 2026``), or
    ``None`` where its stamp is absent or unreadable.

    Day granularity: the stamp records a UTC instant, but the finest thing it
    honestly identifies is which day's data the artifact was built from, so a
    reader gets the date and not a spurious wall-clock second.
    """
    try:
        day = datetime.fromisoformat(built_iso).date()
    except (TypeError, ValueError):
        return None
    return f"{day.day} {day:%b %Y}"


def _last_updated(built_iso: str | None) -> str:
    """The artifact's build date as the footer's last-updated line, or that it is
    unknown. An absent stamp (``None``) reads as unknown rather than as ``None``,
    and one that is no date is shown as it stands.
    """
    if not built_iso:
        return "Last updated unknown"
    return f"Last updated {_built_day(built_iso) or built_iso}"


def _freshness(cov: Coverage, built_iso: str | None) -> str:
    """How much the graph holds and when it was last built, in a few words, for the
    header: ``162 events, updated 6 Nov 2026``. A bundle with no readable stamp gives
    the count alone.
    """
    events = f"{cov.events:,} events"
    day = _built_day(built_iso)
    return f"{events}, updated {day}" if day else events


def _masthead_html(cov: Coverage, built_iso: str | None) -> str:
    """The page's header (issue #327): the graph mark and the short name at one end,
    how fresh the data is at the other.

    The tab strip sits between them, on the same row. It is Gradio's own element, so
    it is not in this markup: the stylesheet lays the two halves out either side of
    it (``theme.build_css``). The name is the tab's (``theme.TAB_TITLE``) rather than
    the full one, which would not leave the strip its room, and it is the page's one
    top-level heading. The mark is decoration beside a name that says the same.
    """
    return (
        "<div class='brand'>"
        f"<span class='brand-mark' aria-hidden='true'>{theme.mark_svg()}</span>"
        f"<h1 class='brand-name'>{theme.TAB_TITLE}</h1>"
        "</div>"
        f"<div class='freshness tabular'>{_freshness(cov, built_iso)}</div>"
    )


def _masthead(cov: Coverage, built_iso: str | None) -> gr.HTML:
    """The header, as the first block of the page being built. The class is what
    the stylesheet finds the page's column by, and is not ``header`` because
    Gradio's own components use that one."""
    return gr.HTML(_masthead_html(cov, built_iso), elem_classes="masthead", padding=False)


def _provenance_html(cov: Coverage, built_iso: str | None) -> str:
    """The coverage and contact surface (issue #115): how much of the metagame the
    graph holds, when it was last updated, who to reach about it, and that anyone
    named on it can ask to be taken off.

    The coverage row uses the one numeric convention (§4): each count
    thousands-comma'd and set in tabular figures so the digits align, the years as a
    span (a single year where the graph is one year deep). Every value is an
    app-generated count or a fixed contact string, so nothing here is user free text
    to escape.

    The opt-out line rides here because this surface is under every tab: Pilots and the
    player leaderboard state the offer above what they draw (``_PRIVACY_LINE``), and this
    is what carries it on the tabs that name people in passing, Hidden gems above all. It sits
    directly under the contact it depends on, since "just ask" is only an offer beside
    the address to ask at.
    """
    years = (
        str(cov.first_year) if cov.first_year == cov.last_year
        else f"{cov.first_year}–{cov.last_year}"
    )
    row = " · ".join([
        f"<b>{cov.events:,}</b> events",
        f"<b>{cov.pilots:,}</b> pilots",
        f"<b>{cov.decks:,}</b> decks",
        f"<b>{cov.cards:,}</b> distinct cards",
        years,
    ])
    contact = " · ".join([
        _last_updated(built_iso),
        _MAINTAINER,
        f"<a href='mailto:{_CONTACT_EMAIL}'>{_CONTACT_EMAIL}</a>",
        f"Discord {_CONTACT_DISCORD}",
    ])
    return (
        "<div class='provenance'>"
        f"<div class='coverage tabular'>{row}</div>"
        f"<div class='t-caption'>{contact}</div>"
        "<div class='t-caption'>Would rather not be named on this graph? "
        "Just ask, no reason needed.</div>"
        "</div>"
    )


def _embed(doc: str) -> str:
    """Wrap a standalone pyvis document in an iframe so its scripts run.

    gr.HTML does not execute injected <script> tags, so the widget is isolated in
    an iframe via srcdoc (which the browser renders as its own document). The
    document inside is a full-height flex column the graph fills (see
    ``render._DOC_STYLE``), so it takes whatever size the frame is given, and that
    is the stylesheet's to say: every graph shares one frame beside its panel
    (``theme.GRAPH_HEIGHT`` and friends, ``parts.beside_graph``)."""
    return f'<iframe srcdoc="{html.escape(doc, quote=True)}"></iframe>'


# The Draw button's two states, and the running state's words.
#
# §8 asks for progress on *every* query-running action and for running to share one look
# with the other four states. Those four all speak as a line in the results region
# (:func:`_state_message`), and running says the same word wherever it appears, so the
# app reads as saying one thing while it works rather than two:
#
# - The one view driven by a Draw button (the pilot head-to-head, since #328) carries
#   it on the button, which is the component certain to be on screen at the moment of
#   the click (:func:`_draw_with_progress`).
# - A view drawn by a pick has no button to carry it, so it speaks in the results
#   region: through the note line the other four states already use on the Archetypes
#   tab's landscape and timeline, and as a line of its own on Cards and Pilots, where
#   the results are hidden while their query runs.
DRAW_LABEL = "Draw"
DRAWING_LABEL = "Drawing…"


def _draw_busy():
    """The Draw button while its query runs."""
    return gr.update(value=DRAWING_LABEL, interactive=False)


def _draw_idle(*picked):
    """The Draw button at rest: open only while everything it draws from is picked."""
    return gr.update(value=DRAW_LABEL, interactive=all(picked))


def _draw_with_progress(button, fn, *, inputs, outputs):
    """Wire a Draw button to its query so that the click is visibly acknowledged,
    and hand back the last step, for whatever is to follow the answer.

    Gradio does give every event a progress indicator, but it paints it *over the
    output components*, and since #132/#138 a view's results stack is hidden until its
    callback fills it (and changing the subject hides it again). So on a Draw there is
    nothing on screen for that indicator to sit on, and the panel simply holds still
    for the whole round trip. Against a local artifact that is invisible; on a phone
    over a slow link it is a click that appears to do nothing, which is the case user
    story 17 exists for.

    The button itself carries the state instead, because it is the one component
    certain to be on screen at the moment of the click and the one the reader is
    already looking at. It reads "Drawing…" and stops taking clicks while the query
    runs (which also rules out a second Draw queued behind the first), then returns.

    The return is chained with ``.then`` rather than ``.success`` deliberately:
    ``.then`` runs whether the query returned or raised, so a query that fails cannot
    strand the button disabled with no way back.

    It returns open only if the query's inputs are all still picked (#328). The
    button takes no press with a subject missing, and the inputs can change while
    the query runs: a pilot cleared mid-draw would otherwise leave it open again.
    """
    return (
        button.click(_draw_busy, outputs=button)
        .then(fn, inputs=inputs, outputs=outputs)
        .then(_draw_idle, inputs=inputs, outputs=button)
    )


def _refine_alert(plan: RenderPlan) -> str:
    """The too-large-to-draw state, as one line in the app's voice (#114).

    A result over the render threshold is never drawn or truncated; rather than the old
    multi-paragraph inline-styled div with a ``<ul>`` of hints, it refuses in one short
    line through the shared on-theme treatment (:func:`_state_message`): the count, the
    kind flooding the view (the most numerous, so the reader narrows the axis that is
    actually oversized), the draw limit, and what to do. The count carries a thousands
    separator, since a refused result is well over the 250-node line. It sends the
    reader to the filters and names no button: since #328 a changed filter redraws on
    every view but the pilot head-to-head, which has a Draw and no filters."""
    dominant = dominant_kind(plan.by_kind)
    return _state_message(
        f"Too much to draw: {plan.node_count:,} nodes, mostly {dominant.lower()}s, "
        f"against a limit of {plan.threshold}. Narrow the filters to draw it."
    )


def _num(value: object, default: float) -> float:
    """A cleared ``gr.Number`` arrives as ``None``; fall back to its default."""
    return default if value is None else value  # type: ignore[return-value]


def _spec(view: str, values: dict) -> QuerySpec | None:
    """Build the query spec a view's control values describe, or ``None`` when a
    required entity has not been chosen yet."""
    match view:
        case "card_cooccurrence":
            if not values["card"]:
                return None
            return CardCooccurrence(
                values["card"],
                values["cooccur_card2"] or None,
                int(_num(values["cooccur_top_n"], 15)),
                bool(values["cooccur_drop_lands"]),
            )
        case "meta_gems":
            return HiddenGems()
    return None


def _distinguish(pairs: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Make (label, value) pairs safe for a dropdown.

    A label shared by more than one value is suffixed with its value so the
    duplicates stay distinguishable: two pilots the data could not tell apart
    (an under-merge, ADR 0004) would otherwise show as identical rows.
    """
    seen = Counter(label for label, _ in pairs)
    return [
        (f"{label} ({value})" if seen[label] > 1 else label, value)
        for label, value in pairs
    ]


def _own_name_first(
    choices: list[tuple[str, str]], names: list[str] | None = None,
) -> list[tuple[str, str]]:
    """Order a picker so typing an entry's full name and pressing Enter picks it.

    Gradio's dropdown keeps every choice whose label holds the typed text anywhere,
    case ignored, in list order, and Enter takes the first one kept. So a name that
    is part of a longer one listed above it could not be reached by typing it:
    "Grixis" then Enter picked "Bus Stop Grixis" (#326). Each such entry is moved to
    just ahead of the first label that holds its name, and nothing else moves, so the
    list stays in the order it was handed apart from those entries.

    ``names`` is what a reader types for each choice, where that is not the whole
    label: the archetype timeline's labels carry an event count after the name.
    """
    ordered: list[tuple[str, str]] = []
    lowered: list[str] = []
    for (label, value), name in zip(choices, names or [label for label, _ in choices]):
        typed = name.lower()
        at = next((i for i, held in enumerate(lowered) if typed in held), len(ordered))
        ordered.insert(at, (label, value))
        lowered.insert(at, label.lower())
    return ordered


# The FAQ tab (#133): the how-it-is-calculated notes #132 strips off the plots, homed
# one click away so the plot surfaces stay scannable, plus the qualifiers #156 took off
# the captions. Each entry is (elem_id, category, question, answer); the id anchors the
# box for any deep link. The headline plots reduce to two shared primitives (a
# normalised finish and a year) plus one entry each, so both primitives are explained
# first and the rest lean on them. The category is the subject the answer is about,
# from `theme.FAQ_TAGS`, and the entries are held in category order: the tab renders
# them down the page in this order, so the boxes read as grouped by subject rather than
# as an arbitrary sequence.
#
# The review pass #142 asked for grew the tab from twelve entries to twenty, against
# the surfaces as they stand rather than as they stood when #141 wrote the first six.
# Three shapes came out of it. The graph views (usage, co-occurrence and a pilot's
# archetypes, a graph until #419) print rates whose denominators appear on no
# surface, so each got an entry.
# A "how settled is it" question is a sibling entry rather than a last paragraph, which
# is why `faq-landscape-certainty` exists beside `faq-landscape` the way
# `faq-race-certainty` and `faq-gems-certainty` already sat beside theirs. And two
# answers were not merely thin but wrong: the landscape blamed its own display cut on
# the source, and the gem odds described a rule ADR 0020 measured and rejected.
#
# **The answers are the app's one long-form surface, and they carry the app's one
# explanation of each quantity (§14, #156).** Two rules hold them together. Plain
# English: ordinary words, one idea per sentence, paragraphs rather than a wall, and
# only as much detail as the question needs. And one description per quantity: the
# bracket-only-event rule is defined once, in `faq-finish`, and every answer that
# depends on it ("see the finish question above") points there instead of re-deriving
# it, which is how the four charts that drop those events came to describe the same
# rule four different ways. An answer never restates what its own surface already says;
# what it is for is what the surface had no room for.
#
# These are templates (issue #265): every corpus figure an answer quotes is a
# ``{placeholder}`` that :func:`faq_entries` fills from the bundle's figures file
# (issue #264) when the app starts, so no number on this tab can lag the graph it
# describes. The rule constants (the floor of 24, the 64-deck majors cut, the 90%
# interval, the one-in-a-hundred gem bar) are design, not data, and stay written in.
_FAQ_ENTRIES: list[tuple[str, str, str, str]] = [
    (
        "faq-finish",
        "Metric",
        'What does a "finish" mean, and why is it shown as a percentage?',
        "5th out of 200 is not 5th out of 12, so every placement is rescaled to where "
        "it landed in its own field: 1 is a win, 0 is last, and 0.5 is what a random "
        "finisher would average. Written as a percentage it says the same thing: 0.62 "
        "means the deck finished ahead of 62% of the field. That single number lets "
        "finishes from events of any size be compared and averaged. A deck is "
        "**scored** wherever a finish ended up on record for it; unscored decks still "
        "count as decks played, they just have no finish.\n\n"
        "The field a placement is measured against is the number the event published, "
        "where it published a usable one. {settled_fields} of the {events} events on record "
        "carry a field this project settled instead, {settled_at_floor} of those at a "
        "floor of 24 that nobody counted. At the {teams_events} teams events the field "
        "counts teams rather than "
        "pilots, so teammates share one placement. Those finishes are averaged in like "
        "any other, and a pilot's Finishes chart and the head-to-head are the only "
        "charts that mark the individual numbers they draw.\n\n"
        "Some events published only their top eight, not full standings. At those "
        "events the only finishes on record are the good ones, so their average is "
        "misleadingly high: {mean_finish_cut_only}, against {mean_finish_full} at an event "
        "that published its whole "
        "field. Everything that averages finishes leaves those events out: the "
        "metagame landscape's vertical axis, the archetype timeline and the player "
        "leaderboard. Three charts keep them. A pilot's "
        "Finishes chart and the pilot head-to-head plot single placements rather than "
        "averages, so there is nothing "
        "to distort; hidden gems asks its question inside one event at a time, "
        "comparing a card's decks only against the other decks of that same archetype "
        "at that same event. Counting decks is a "
        "different matter, and meta share, the landscape's sideways axis and card "
        "adoption all count every deck the source shipped, brackets included, because "
        "those decks were genuinely played.\n\n"
        "Where an average finish carries an error bar, the bar is the range that "
        "average could reasonably be in, 90% of the time, given how few events stand "
        "behind it. Every interval in the app is a 90% one. The spread it is built "
        "from is the whole field's rather than the two or three finishes under that one "
        "point, so a bar says how thin the evidence is, not how erratic that "
        "particular pilot or archetype was.",
    ),
    (
        "faq-year",
        "Metric",
        "Where does a year come from?",
        "The source records no date for an event at all. What it does record is when "
        "each deck was registered, so an event is dated by the earliest registration "
        "among its decks, and a year is the coarsest, safest slice of that: it is what "
        "the charts that cut up the metagame are grouped by, rather than anything "
        "finer.\n\n"
        "Every year axis, the list and the landscape's year selector on the "
        "Metagame tab, the tiles on an archetype's page, and the span in the "
        "footer read that one number. The newest year is still filling, so its figures "
        "move as events are added. The timelines are the exception: they take each "
        "event on its own registration date rather than in a year, to place it (one "
        "archetype's) or to put the events in order (a pair's).",
    ),
    (
        "faq-meta",
        "Archetypes",
        'How is "Meta share" calculated?',
        "Each deck counts once, under its main archetype. The versions of one archetype "
        "that the source names apart count as that archetype: Bus Stop Grixis and "
        "Grixis Oko decks count as Grixis. An archetype's share in a "
        "year is its decks that year divided by every deck that year. Small numbers are "
        "kept rather than hidden: a thin share is a real sign of an archetype arriving "
        "or leaving, and a year with none is a real zero, not a gap.\n\n"
        "The Metagame tab lists the archetypes with at least "
        f"{numfmt.share(MIN_LISTED_SHARE)} of the most recent year's decks, most played "
        "first. The change beside a share is against the year before. The small "
        "columns at the end of a row are that archetype's share in every year on "
        "record, all drawn on one scale, so a column in one row can be compared with "
        "a column in another. An archetype below the line is not listed, and its share "
        "over the years is on its own page, on the Archetypes tab.",
    ),
    (
        "faq-deck-example",
        "Archetypes",
        'Which deck does "Deck example" open?',
        "A real list of that archetype that did well lately, on Moxfield. The link "
        "reads the month and year of the event the deck was played at, so it says "
        "how old the list is.\n\n"
        "It is the archetype's deck with the least of its field finishing at or above "
        "it: its place divided by the size of its field. 5th of 300 (1.7%) beats 1st "
        "of 24 (4.2%), so a good result at a large event wins without a rule of its "
        "own. Only events that published their whole field count. An event that "
        "published just its top eight is left out, since the size of its field is "
        "often not known there, and the size is half of the measure.\n\n"
        f"The deck is looked for in the last {DECK_EXAMPLE_WINDOWS[0]} months first, "
        "counted back from the newest event on record, then the last "
        f"{DECK_EXAMPLE_WINDOWS[1]}, then the last {DECK_EXAMPLE_WINDOWS[2]}, then "
        "everything on record. Where two decks are level, the more recent event "
        "wins.\n\n"
        "On a card's page the deck is the best one of that archetype that runs the "
        "card, on the board picked, so it can be another list than the one on the "
        "archetype's own page. A row with no link has no such deck at an event that "
        "published its field.",
    ),
    (
        "faq-landscape",
        "Archetypes",
        'How is the "Metagame landscape" built?',
        "For the year you pick, each archetype is placed by two numbers: how far "
        "right it sits is its share of that year's decks, and how high it sits is the "
        "average of its finishes. The dot's size is how many separate events those "
        "finishes came from.\n\n"
        "The two directions count different decks, and the hover shows both. The "
        "share counts every deck played. The height uses only events that published "
        "full standings (see the finish question above); an archetype with none of "
        "those still counts in the year's total but is not drawn.\n\n"
        "Only the 25 most-played archetypes of the year are drawn, and the caption "
        "says how many the year held in all. A name is printed beside a dot where it "
        "fits without covering another name or another dot, the most played first. "
        "Every dot gives its name when you point at it or tap it, and dragging "
        "either end of the strip under the chart opens a crowd up and brings its "
        "names back.",
    ),
    (
        "faq-landscape-certainty",
        "Archetypes",
        'How settled is the "Metagame landscape"?',
        "Each dot carries an error bar: the 90% range its average could reasonably sit "
        "in (see the finish question above). Most bars cross the 0.5 line, so most dots "
        "could sit on either side of the middle. That is why "
        "the caption gives two numbers: how many dots sit above the line, and how many "
        "are far enough above that their whole bar clears it. A dot just above the line "
        "could easily be there by luck.\n\n"
        "More dots sit above the line than below, and that is a real pattern rather "
        "than a fault in the data. The 25 most-played archetypes of a year do finish "
        "better than the ones the cut leaves out, in every year on record. Taken across "
        "the whole field, once the top-eight-only events are gone, the average finish "
        "lands within about a hundredth of the middle, so nothing lopsided is left in "
        "the source that could account for the tilt. Read it as what it is: a chart of "
        "the year's most-played archetypes, which are also the year's better-performing "
        "ones.",
    ),
    (
        "faq-archetype-timeline",
        "Archetypes",
        'How is an archetype\'s "Finishes over time" built?',
        "Each point is one event, placed on the date its first deck was registered "
        "(see the year question above). Its height is the average of that archetype's "
        "finishes there, usually over just one to three scored decks, so a single point "
        "is thin evidence. The hover gives the exact count. Events that published only "
        "their top eight get no point (see the finish question above).\n\n"
        "The headline above the chart always shows a count, and it hedges itself "
        "whenever that count is one luck could easily produce. With a single archetype "
        "picked, the count is the events where it finished ahead of the middle of the "
        "field (see the finish question above), out of the events it was scored at, "
        "which is the number beside its name "
        "in the picker. Winning about half the time is what a coin does, and "
        "{archetypes_coin_close} of the {archetypes_offered} archetypes the picker offers "
        "are that close, so most of the time the "
        "headline says the count could be luck.\n\n"
        "Picking a second archetype narrows the chart to the events both attended. "
        "Those are spaced evenly, oldest first, so a busy season does not crowd them, "
        "and the hover gives each one's date. "
        "The headline counts how many of them each finished ahead at, hedged the same "
        "way. It counts every meeting the record settles, which is every point you can "
        "see: one event published just {bound_published} of its {bound_field} finishes, so "
        "an archetype can have "
        "been there with nothing of its own on record. Its decks finished below every "
        "one that event did publish, so the point is drawn at the best it could have "
        "been and marked with a ▽, meaning the real finish is that or worse, and the "
        "other archetype is counted the winner of that meeting. {archetype_pairs_bounded} of "
        "the {archetype_pairs_drawn} pairs "
        "the chart will draw carry one. Where neither archetype was scored there is "
        "nothing to compare, so that meeting is neither drawn nor counted and both "
        "lines break over it instead.\n\n"
        "The chart spans every year in the data. The four figures over it are the "
        "latest year's alone: the ones that place the archetype on the metagame "
        "landscape. If two archetypes were scored together at fewer than two "
        "events, the chart says so instead of drawing.",
    ),
    (
        # The paired-names figure counts the ids in both identity queues, the pairs
        # nobody has examined and the pairs a human examined and could not settle
        # (issues #228, #231): a hold parks the question, and the two names are still
        # offered apart, which is what this sentence is about.
        # `test_app.py::test_the_pilot_identity_answer_counts_what_the_graph_holds`
        # grades both figures, as rendered, against the live record.
        "faq-pilot-identity",
        "Pilots",
        "Is a pilot one person, and where do the names come from?",
        "A pilot is whoever registered a deck, held together by the id the source gives "
        "them. The name is not the source's: it is recovered from the titles of that "
        "pilot's own decks, by taking whichever name appears most often across them.\n\n"
        "Names ending in a number, like \"Dan S 1\" and \"Dan S 2\", are one place a "
        "pilot may not be a single person. The source sometimes files several "
        "entries at one event under one id, which no one person can be, so this "
        "project separates them into numbered careers. {pilots_numbered} of the "
        "{pilots_offered} names offered "
        "are one of these, and where one career ends and the next begins is this "
        "project's reading rather than a fact on record. Two numbered names sharing a "
        "stem may or may not be the same person, so a head-to-head between them is not "
        "a rivalry.\n\n"
        "It happens the other way round too: one person can be listed as two names. "
        "Two spellings are joined when the names recovered from the titles match "
        "outright, or when a related name (a nickname, a handle, a one-letter slip) "
        "plays the same list at different events; a pair that shares neither, or that "
        "entered one event twice, stays apart. {pilots_paired} of the names offered are "
        "currently paired with another "
        "that may be the same person, which is a question this project has not settled "
        "rather than an answer it got wrong. If you find yourself in here twice, the "
        "email and Discord at the foot of the page are the way to say so.",
    ),
    (
        # The note in full, which the one line on the two people-naming tabs opens,
        # and reachable from the one tab a reader goes to with a question rather than a
        # subject. Phrased as a question here because every other box is.
        "faq-privacy",
        "Pilots",
        "Can I have my name taken off this graph?",
        _PRIVACY_NOTE,
    ),
    (
        # In `faq-performance`'s place since #412: the average it explained left the
        # pilot page, and the head's boxes arrived with nothing to explain them.
        "faq-pilot-page",
        "Pilots",
        "On a pilot's page, how are the boxes at the top counted, and what does a "
        'dot on "Finishes" mean?',
        "The boxes under a pilot's name are counts off their record, and none of "
        'them is an average. "Events played" is every event they entered, with its '
        'share of all the events on record. "Top 8s" is how many of those events '
        "ended in a top eight, and the share is of every event they played. That "
        "includes the events that published only their top eight (see the finish "
        "question above). At those, a pilot who missed the cut is not on record at "
        "all, so the event counts only when it went well, and a record holding "
        "several of them reads higher for it. An event with no finish on record "
        'counts as played and not as a top 8. "Best finish" is their best place and '
        "how many times they took it, marked with a * where this project worked the "
        'place out. "Most-played archetype" is the one they entered at the most '
        "events, and it says so when others are level with it. It is left out where "
        'the "Specialisation" card is on the page, which says it with the counts '
        "behind it (see its question below). These boxes "
        "show for a pilot with three or more events. With one or two, the events "
        "themselves are listed under the name.\n\n"
        "The first box is the pilot's place on the player leaderboard (see its "
        "question below). The bar under the rank is the range that rank could sit "
        "in: the places it landed in across 900 of a thousand redraws of the "
        "leaderboard (see the question below on how settled the order is). It is "
        "drawn on a line of every place on the leaderboard, first at the left and "
        "last at the right, with a tick at the rank itself. Pointing at the bar "
        "gives the range in numbers, and most bars are wide.\n\n"
        "Most pilots are not ranked: the leaderboard ranks {leaderboard_pilots} of "
        "the {pilots_offered} pilots on record. To be ranked a pilot needs five "
        "major events, two of them in the last twelve months. The five dots in the "
        "box fill as a pilot collects major events, and once they hold five the box "
        "counts the recent ones instead. A major event is one with a field over 64 "
        "that published full standings.\n\n"
        'On the "Finishes" chart each dot is one event the pilot entered, oldest at '
        "the left. Its height is the share of the field that deck finished ahead of "
        "(see the finish question above): a win sits on the top line, last place on "
        "the bottom one, and the line halfway up is the middle of the field. A "
        "diamond is a major event. A dot is one real placement, not an average, so "
        "top-eight-only events are drawn like any other. A deck with no finish on "
        "record sits on a row of its own under the chart, never at a height nobody "
        "recorded.",
    ),
    (
        "faq-head-to-head",
        "Pilots",
        'On a "Head-to-head", how are "Finishes at shared events" and '
        '"Running count at shared events" built?',
        "A shared event is an event both pilots entered, whether or not either has a "
        "finish there. A pair with three shared events or more gets a chart; with one "
        "or two, each event's facts are written out instead.\n\n"
        "The chart puts each shared event on a vertical line of its own, oldest first by "
        "the date each event's first deck was registered (see the year question above) "
        "and evenly spaced, so a busy season does not crowd them. Each pilot has a dot "
        "on that line, in their colour from the boxes above the chart, as high as the "
        "share of the field their deck finished ahead of (see the finish question "
        "above): a win on the top line, last place on the bottom one. A diamond is a "
        "major event. Each dot is one real placement, not an average, so the "
        "top-eight-only events the averaging charts drop are kept here. Where two "
        "finishes are level, or too close to draw apart, each pilot's is half a dot on "
        "the event's line, the first pilot's on the left. A pilot with no finish on "
        'record at a shared event sits on the "No finish" row under the chart, never at '
        "a height nobody recorded.\n\n"
        "The box between the two pilots takes the shared events both pilots finished, "
        "and is the share of them where the first pilot named finished ahead of the "
        "second. A level finish counts for neither, so the two counts at the "
        "ends of its bar can add up to less than the events it is of.\n\n"
        "A pair with three shared events or more also gets the running count: a line "
        "over the same shared events, in the same order. It starts at level and moves "
        "once an event, by the box's own rules: up one where the first pilot named "
        "finished ahead of the second, down one where the second finished ahead, and "
        "not at all where their finishes are level or either has no finish. So it "
        "ends at the box's two counts less each other: 5 events ahead and 3 behind "
        "end at 2 ahead. The top and the foot of its scale are the furthest the count "
        "reaches from level, either way. A year mark is where that year's shared events "
        "start, each event in the year its first deck was registered.\n\n"
        "A finish reads like 3 / 24: the placement, then the field it was ranked "
        "against. That second number is the field, not a headcount, and at a teams event "
        "it counts teams (see the finish question above). Placements can be shared, by a "
        "tie or by teammates, so two pilots sometimes finish level.\n\n"
        "Each of those numbers is marked with a * separately where this project decided "
        "it, because they are decided separately. Sometimes the source recorded no "
        "placement at all and one was recovered from the deck's own title or from the "
        "event's cut: 3* / 24 is such a placement against a field the source counted, "
        "and 3 / 24* is a placement the source recorded against a field this project "
        "settled instead. A decided number is "
        "plotted rather than dropped, since leaving it out would quietly shorten a "
        "career, and the mark is there so it can be weighed for what it is.",
    ),
    (
        "faq-affinity",
        "Pilots",
        'What does a pilot\'s "Specialisation" card count?',
        "It says what a pilot plays, and whether they keep to one archetype or play "
        "many. A pilot gets the card once some archetype is on their record at three "
        "or more events. Under that there is nothing to call a specialism, and the "
        "page has no card.\n\n"
        "Everything on it is counted in separate events rather than decks, so a day "
        "the pilot entered several variants counts once. The first line names the "
        "archetype with the most events, the strip cuts the record by archetype, and "
        'the table has a row for each one. "Events" is the events the pilot entered '
        'with that archetype, and "Share" is those events out of all the pilot\'s '
        'events, as a whole percent. "Top 8s" is the events with it that ended 8th '
        'or better, and "Wins" is the events with it that the pilot won. Both count '
        "every event, as the boxes at the top of the page do (see the pilot's page "
        'question above), so the "Top 8s" column adds up to the box of that name. A '
        "deck the source gave no archetype counts among the pilot's events and has "
        "no row.\n\n"
        "Many of the decks on record carry more than one archetype "
        "({decks_multi_archetype} of {decks}), each weighted, and a deck counts only "
        "under its main one. So a "
        "pilot who played a Grixis deck with a little Storm in it is counted as playing "
        "Grixis, not both. Counting every tag instead read half the specialists in "
        "the record as generalists, which is the question this card exists to "
        "answer. Meta share reads a deck's archetype the same way, so the two "
        "name archetypes identically; they still count different things (decks "
        "there, events here), so their numbers are not meant to match.\n\n"
        "The box beside the table counts the same events by broad class (aggro, "
        "control and the like). A broad class belongs to the deck, not to the "
        "archetype: the same archetype can be built as aggro for one event and as "
        "midrange for another, so one archetype can sit in two classes, and the "
        "classes are counted from the decks themselves.\n\n"
        'The strip, the table and the "Finishes" chart above answer each other. '
        "Point at a segment of the strip or a row of the table and the other lights "
        "up, and the chart keeps only that archetype's events lit, which shows when "
        "it was played and how it finished. A click or a tap holds it, and a second "
        "lets go.",
    ),
    (
        "faq-race",
        "Pilots",
        'How is the "Player leaderboard" scored?',
        "Only the biggest events count: fields over 64, about the top fifth of all "
        "events, so every pilot here is measured on the same kind of event. "
        "This is the only view here that drops events for being small, so a pilot's "
        "standing here and their record elsewhere answer different questions and will "
        "not always agree (see the pilot's page question above). Top-eight-only events "
        "are dropped too (see the finish question above).\n\n"
        "A pilot's score is the average of their finishes at those events, nudged "
        "toward the average score of everyone on the leaderboard when little evidence "
        "stands behind it. That average sits well above the middle of the field, since "
        "everyone here cleared a bar to get on it. A pilot with five such events "
        "is scored about half on their own record and half on everyone's; one with "
        "fifteen is scored mostly on their own. That stops one good weekend from "
        "outranking a long, strong record.\n\n"
        "To be on the leaderboard a pilot needs five of these events, two of them in "
        "the last year, so the leaderboard is who is playing now.\n\n"
        "The score is written to two decimals, as every other finish here is, so "
        "pilots a few thousandths apart print the same score (see the question below "
        "on how settled the order is).\n\n"
        'The four columns under "At major events" are counted over those same events '
        'and no others. "Events" is how many of them the pilot has a finish at, which '
        'is what the score rests on. "Top 8s" is how many of those ended eighth or '
        'better. "Best finish" is their best place at one, with a × and a count when '
        "they reached it more than once, and a * where this project worked the place "
        'out. "Most-played archetype" is the one they entered at the most of them, '
        "with that count in brackets, and where several are level it is the first by "
        "name. A pilot's own page counts every event, the top-eight-only ones "
        'included (see the pilot\'s page question above), so its "Top 8s" and "Best '
        'finish" can read better than the ones here.',
    ),
    (
        "faq-race-winning",
        "Pilots",
        "Why is a pilot who has won majors ranked below one who never has?",
        "Because the score reads how far up the field a pilot finished and nothing "
        "else. Places are evenly spaced, so at a major of three hundred decks first "
        "counts barely three thousandths better than second, and a win is worth almost "
        "exactly what a near-miss is worth. A pilot who finishes near the top again "
        "and again will outrank a pilot with a trophy and a thinner record.\n\n"
        "A bonus for winning was built and measured, and it predicted a pilot's later "
        "results no better than the plain score did, so it was left out rather than "
        "added for the look of the thing. Read the standings as a measure of sustained "
        "finishing, not as a trophy count.",
    ),
    (
        "faq-race-certainty",
        "Pilots",
        'How settled is the "Player leaderboard" order?',
        "Less settled than a numbered list suggests. These are the biggest "
        "events, so there are only a couple of dozen of them, and a typical contender "
        "has played eight. That is not enough to separate pilots whose scores are a "
        "few hundredths apart, and many of them print the same score.\n\n"
        'The "Could be" column puts a number on that. It is built by '
        "re-picking each pilot's own results at random, repeats allowed, rescoring the "
        "whole leaderboard, and doing that a thousand times over. The two numbers are "
        "the band of places a pilot landed in across 900 of those thousand runs, so "
        "1–25 is a rank that could sit anywhere from 1st to 25th. The "
        "bar beside them draws that band on a line of every place on the leaderboard, "
        "first at its left end and last at its right, with a tick at the pilot's own "
        "rank. Near the "
        "top the bands are wide and overlap heavily, so read the leading group as a "
        "group, not as a 1-2-3.\n\n"
        "The table lists the top 100 and never the whole leaderboard. Anyone else is "
        'found by name: "Find players", above the table, shows a ranked pilot\'s row '
        "wherever they stand, and tells a pilot who is not ranked how many major "
        "events they hold of the five it takes. A ranked pilot's place is on their "
        "own page too.",
    ),
    (
        "faq-adoption",
        "Cards",
        'How is "Adoption over time" calculated?',
        "For each year, it is the share of decks that ran the card: decks with the card "
        "that year divided by all decks that year. Small numbers are shown rather than "
        "hidden and a year with none is a real zero (see the meta share question "
        "above).\n\n"
        "The board control changes the top of that fraction only. Picking \"Side\" "
        "counts only the decks that ran the card there, still against every "
        "deck played that year, so it narrows what counts as running the card but not "
        "what it is a share of.",
    ),
    (
        "faq-usage",
        "Cards",
        'What do the numbers on a card\'s "Usage" card mean?',
        "The table has a row for an archetype that runs the card, with three numbers. "
        '"Running it" is the decks of that archetype running the card, "Decks" is the '
        'decks the archetype has on record, and "Share" is the first over the second. '
        "All three are counted on the board picked.\n\n"
        "Not every archetype running the card has a row. One is listed where five or "
        "more of its decks run the card, where a quarter or more of its decks do, or "
        "where it holds a tenth or more of the decks running the card. What is left out "
        "is at most four decks of an archetype that mostly does not run it. The tile "
        '"Archetypes running it" counts every one, so it can read higher than the table '
        "is long.\n\n"
        "An archetype's decks are not all of one broad class (aggro, control and the "
        'like). A row\'s "Broad class" is the class most of that archetype\'s decks '
        'running the card are in. The box "By broad class" counts another way: each '
        "deck running the card under its own class, whatever its archetype. A bar is "
        "the decks of that class running the card, and their share of all the decks "
        "running it. So the rows of a class need not add up to that class's bar.\n\n"
        "An archetype's numbers count the decks whose main archetype it is, the same "
        "decks meta share counts, so a deck carrying that archetype as a lesser tag "
        "beside a stronger one is not in either term. Counting every tag instead would "
        "describe a pool of other engines wearing this archetype's name: Golgari, for "
        "one, is "
        "tagged on {golgari_tagged} decks and is the engine of {golgari_primary}.",
    ),
    (
        "faq-cooccurrence",
        "Cards",
        'What does a percentage on the "Co-occurrence" graph mean?',
        "With one card picked, a partner card's percentage is how often the two turn up "
        "in the same deck *and* in the same board: decks running both in Main, or both "
        "in Side, out of all the decks running the picked card in "
        "either. Because the top of that fraction insists on one board and the bottom "
        "does not, the percentage reads lower than the share of decks that simply run "
        "both cards somewhere, sometimes far lower.\n\n"
        '"Cards to show" keeps the partners with the highest of these percentages. For '
        "a single card that is the same order as the decks they share with it, since "
        "every one of them is measured against the same total.\n\n"
        "With two cards picked, the hub in the middle is the decks running both of "
        "them, and every partner hanging off the hub is a share of that hub. The two "
        "links from the picked cards into the hub are the exception: each is a share of "
        "that card's own decks, so the hub's count is the wrong number to read them "
        "against.",
    ),
    (
        "faq-gems",
        "Cards",
        'What makes a card a "Hidden gem"?',
        "Everything is measured inside one archetype. Put that archetype's scored decks "
        "in order by finish (see the finish question above), and the best "
        f"{GEM_TOP_CUT:.0%} of them are its best decks. A card then has to pass two "
        f"tests. It has to be rare in the archetype: in at least {MIN_GEM_DECKS} of its "
        f"decks, but no more than {MAX_GEM_SHARE:.0%} of them. And it has to turn up in "
        "so many of that archetype's best decks that luck alone would manage it no more "
        "than one time in a hundred.\n\n"
        "That second test is asked inside each event, comparing the card's decks only "
        "against the other decks of the same archetype at that same event, which is why "
        f"the top-eight-only events are safe to keep here. An archetype needs "
        f"{MIN_GEM_SLICE} scored decks before the question can be asked at all, which "
        "today rules most of the format out.\n\n"
        "Nothing is compared across archetypes, so a card is never a gem just because "
        "its archetype wins a lot. The only question is whether the archetype's own "
        "best decks are the ones running it. That is also why the table is grouped by "
        "archetype rather than ordered best to worst down the page: a single ranking "
        "would invite exactly the comparison between archetypes the rule refuses to "
        "make. A card can be a gem in two archetypes at once; that is two separate "
        "findings.\n\n"
        "The graph shows each gem's archetype on one side and, on the other, every one "
        "of the best decks that run it, each openable on Moxfield. The decks drawn "
        f'around a card match its "In top {GEM_TOP_CUT:.0%}" column exactly. Decks of '
        "one archetype "
        "sit close together because many of its best decks run the same one card; a "
        "deck drawn between two cards runs both.",
    ),
    (
        "faq-gems-board",
        "Cards",
        "Does it matter which board a card is in?",
        "Not to the rule. A deck counts once whether the card sat in Main, in Side, or "
        'in both, so "Decks running it" is not a count of Main play alone. Every card '
        "on the list today is a Main deck card, but a card the archetype's best decks "
        "bring alongside in Side would count the same way, and by this measure that is "
        "worth what playing one in Main is worth.\n\n"
        "It is worth knowing which before acting on a gem, since a card the best decks "
        "bring to a matchup is different advice from one they play every game. The link "
        "between a deck and a card says which board it was in.",
    ),
    (
        "faq-gems-certainty",
        "Cards",
        'How settled is a "Hidden gem"?',
        "Less settled than a printed list suggests. A card only counts as a gem if luck "
        "alone would produce its crowding no more than one time in a hundred (see the "
        "hidden gem question above). But every rare card of every archetype is put to "
        "that test, which is more than a thousand chances for a coincidence, so even a "
        f"bar of {MAX_GEM_LUCK:.0%} lets some cards through on luck alone: about "
        "{gems_by_luck} of the {gems_listed} on the list today, and nothing says which "
        "ones. The list cannot be checked "
        "against later results either: a gem that works stops being rare, so a card "
        "still looking like a gem a year on is a card nobody acted on.\n\n"
        "The odds are discounted for the pilots behind a card rather than counted per "
        "pilot. The same pilot is often behind several of a card's decks, and one "
        "pilot's decks rise and fall together, so a card in seven decks by three pilots "
        "is charged as about five and a half pieces of evidence rather than seven. The "
        "discount is deliberately partial: counting once per pilot instead was tried, "
        "and it left nothing on the list at all.\n\n"
        "A card's deck count is not all evidence either. Because the question is asked "
        "one event at a time, the card's decks at events where none of that archetype's "
        f"decks reached the best-{GEM_TOP_CUT:.0%} cut could not have landed there, and "
        "so say nothing either way. A card in seventeen decks with four in the best "
        f"{GEM_TOP_CUT:.0%} is usually a "
        "shorter story than that sounds: most of the seventeen never had the chance, and "
        "the odds rest on the few events that could have gone either way.\n\n"
        'The table says what each gem rests on. "Decks running it" is how rare the '
        f'card is in that archetype, "In top {GEM_TOP_CUT:.0%}" is how many of those '
        "landed in the "
        'archetype\'s best decks, and "Pilots" is how many people are behind them, '
        "which matters because a finish follows the pilot more than any card. A card "
        "carried by one pilot is kept and labelled, not hidden. Read a gem as a card "
        "worth trying, not as a card proven good.",
    ),
    (
        "faq-gems-unfiltered",
        "Cards",
        "Why can I not filter the hidden gems?",
        "Because there is nothing left to narrow. The rule is strict enough that the "
        "whole format produces well under a dozen gems across a couple of "
        "archetypes, which fits in one picture, so the tab draws all of them at once. "
        "It recalculates as decks are added, and if it ever finds more gems than the "
        "picture can hold, it draws the ones least likely to be luck and the caption "
        "counts what is shown.",
    ),
]


def _words(n: int) -> str:
    """A count in words, the way the prose writes a small one: ``24`` -> ``twenty-four``.

    Through ninety-nine, since that is as far as the answers spell a count out; a
    larger one is written in digits, thousands-comma'd like every other figure.
    """
    ones = ["none", "one", "two", "three", "four", "five", "six", "seven", "eight",
            "nine", "ten", "eleven", "twelve", "thirteen", "fourteen", "fifteen",
            "sixteen", "seventeen", "eighteen", "nineteen"]
    tens = [None, None, "twenty", "thirty", "forty", "fifty", "sixty", "seventy",
            "eighty", "ninety"]
    if n < 20:
        return ones[n]
    if n < 100:
        return tens[n // 10] + (f"-{ones[n % 10]}" if n % 10 else "")
    return f"{n:,}"


def _finish(mean: float | None) -> str:
    """A mean finish at the two places the prose quotes, or ``n/a`` where a bundle has none."""
    return "n/a" if mean is None else f"{mean:.2f}"


def _faq_fills(figures: dict) -> dict[str, str]:
    """Each figure the answers quote, written the way its sentence writes it.

    The figures file (issue #264) holds numbers; the prose holds words in some slots
    ("twenty-one of those", "the four teams events") and digits in the rest, and
    one sentence chooses its wording by the number (issue #265): the gem certainty
    answer rounds the luck count into words against the list's length. The bounded
    event is the one ADR 0024 names; a bundle without one fills its slots with
    zeros, since the sentence has nothing to describe there.
    """
    bound = (figures["tail_bounds"] or [{"published": 0, "field": 0}])[0]
    return {
        "events": f"{figures['events']:,}",
        "settled_fields": _words(figures["settled_fields"]).capitalize(),
        "settled_at_floor": _words(figures["settled_at_floor"]),
        "teams_events": _words(figures["teams_events"]),
        "mean_finish_cut_only": _finish(figures["mean_finish_cut_only"]),
        "mean_finish_full": _finish(figures["mean_finish_full"]),
        "archetypes_coin_close": f"{figures['archetypes_coin_close']:,}",
        "archetypes_offered": f"{figures['archetypes_offered']:,}",
        "bound_published": f"{bound['published']:,}",
        "bound_field": f"{bound['field']:,}",
        "archetype_pairs_bounded": f"{figures['archetype_pairs_bounded']:,}",
        "archetype_pairs_drawn": f"{figures['archetype_pairs_drawn']:,}",
        "pilots_numbered": f"{figures['pilots_numbered']:,}",
        "pilots_offered": f"{figures['pilots_offered']:,}",
        "pilots_paired": f"{figures['pilots_paired']:,}",
        "leaderboard_pilots": f"{figures['leaderboard_pilots']:,}",
        "decks_multi_archetype": f"{figures['decks_multi_archetype']:,}",
        "decks": f"{figures['decks']:,}",
        "golgari_tagged": f"{figures['golgari_tagged']:,}",
        "golgari_primary": f"{figures['golgari_primary']:,}",
        "gems_by_luck": _words(round(figures["gems_expected_by_luck"])),
        "gems_listed": _words(figures["gems_listed"]),
    }


def faq_entries(figures: dict) -> list[tuple[str, str, str, str]]:
    """The FAQ with every corpus figure filled from a bundle's figures file.

    ``_FAQ_ENTRIES`` holds the templates; this is what the tab renders (issue #265).
    A placeholder the figures cannot fill raises here, at app start, rather than
    reaching a reader as a brace.
    """
    fills = _faq_fills(figures)
    return [(eid, cat, q, a.format_map(fills)) for eid, cat, q, a in _FAQ_ENTRIES]


# The id of the block that holds the FAQ's list of questions: what the button back
# to the list links to. It starts `faq-` because that is what makes a link to it one
# the page answers (``_JUMPS_JS``), and it is no entry's id.
_FAQ_QUESTIONS = "faq-questions"

# The button back to the list is on show while the list is not (issue #338). It is
# a link to the list's block, so the click is one the page already answers
# (``_JUMPS_JS``), and this only says when there is somewhere to go back to.
#
# The list counts as out of view once nothing but its foot is left, the 16px of
# space under its last question. A jump to the first box stops with the list's
# foot on the window's edge, to within a fraction of a pixel either way, and
# measured against the edge itself the list was still on screen at some widths
# and the button never showed.
_FAQ_UP_JS = """
const up = element.querySelector('.faq-up');
new IntersectionObserver(
  ([list]) => up.classList.toggle('shown', !list.isIntersecting),
  {rootMargin: '-16px 0px 0px 0px'},
).observe(element.querySelector('nav'));
"""


def _faq_index(entries: list[tuple[str, str, str, str]]) -> str:
    """The FAQ's questions as a list of links, each to its own box, grouped under
    the tag its box wears, and the button that goes back to the list (issue #338).

    The entries are held in category order, so a group is a run of them, and the
    list reads down in the order the boxes do. A link names its box by id, which is
    the click the page already answers for a chart's "How this is measured"
    (``_JUMPS_JS``).
    """
    groups = []
    for cat, run in groupby(entries, key=lambda entry: entry[1]):
        links = "".join(
            f"<li><a href='#{eid}'>{html.escape(q)}</a></li>" for eid, _, q, _ in run
        )
        groups.append(
            f"<section><span class='faq-tag faq-tag-{cat.lower()}'>{cat}</span>"
            f"<ul>{links}</ul></section>"
        )
    return (
        f"<nav aria-label='Questions'>{''.join(groups)}</nav>"
        f"<a class='faq-up' href='#{_FAQ_QUESTIONS}'>&uarr; All questions</a>"
    )


# The board filter, shared by the card views: the label the dropdown shows, the
# empty string standing for "either board" the query reads as no filter. Kept in
# one place so the adoption chart's title label and the dropdown never disagree.
_BOARD_CHOICES = [("Main or side", ""), ("Main", "Main"), ("Side", "Side")]
_BOARD_LABELS = {value: label.lower() for label, value in _BOARD_CHOICES}


def _board_phrase(board: str) -> str:
    """A board filter in a sentence: ``on the main or side board``."""
    return f"on the {_BOARD_LABELS[board]} board"


def _adoption_cards(subject: str, second: str | None) -> list[str]:
    """The cards an adoption trend plots: the subject, then an optional second card.

    The subject leads (its trace draws first and keeps its colour, §5), and with no
    subject nothing draws even if a second is chosen. A second card equal to the
    subject collapses to one line. This is the only multi-card compare (#126): the
    arbitrary overlay is gone, so the list holds at most two cards.
    """
    if not subject:
        return []
    if second and second != subject:
        return [subject, second]
    return [subject]


# How many archetypes the landscape draws, the display cut the tool never sees (the
# same division of labour as `trends.most_played`: `archetype_landscape` returns the
# year's whole field and this picks what is drawn). Twenty-five, because that is
# 78 / 73 / 69 / 68 percent of the field for 2023 / 2024 / 2025 / 2026. Every one of
# the 25 carried its name on the chart until #337, on the argument that labelling a
# subset would read as arbitrary (issue #145); the names printed over each other, so
# the page now draws the ones that fit, the most played first, and every dot keeps
# its name on hover.
_LANDSCAPE_TOP_N = 25

# The landscape draws taller than Plotly's 450px default, because it is the one chart
# whose furniture crowds out its own plot: 25 named dots and their intervals, over an
# axis carrying the share range control. At 450 the control's band (44px then), the tick
# labels and the axis title took 166 of it and left the dots 276px, 61 percent of the
# frame, which squeezed a year's finishes (0.43 to 0.62 in 2026) into a strip with 25
# names over it. 640 left them 492 when it was set. Measured on the running page for
# #366, it left them 515 to 523 under that band and leaves them 535 to 543 now the
# control is the 24px strip, whose 20px went to the plot. The same height the
# legend-below charts take, so the cards keep one rhythm down the page rather than each
# picking its own number.
_LANDSCAPE_HEIGHT = 640


def _landscape_top(series: Series, top_n: int) -> list[LandscapeCell]:
    """The ``top_n`` archetypes of a landscape by share, strongest first.

    The cut is recomputed for whichever year is drawn, so the chart follows the meta
    rather than being pinned to one year's ranking. Ties are broken on the tag, so a
    year always draws the same set rather than leaving it to the row order.

    The cut runs over every archetype the year held and an archetype the year never
    scored is dropped **after** it, so it leaves a gap rather than pulling a deeper
    archetype up into the drawn set. A dot needs both axes, and such an archetype has a
    share but no finish to place it at; promoting rank 26 in its place would quietly
    redraw the claim the caption makes, which is a cut of the year's most-played
    archetypes. It stays in the series either way, and so in the count of archetypes the
    year held that the surface states. No corpus year exercises this: 2023 is the only
    year with unscored archetypes (4 of 56, every one of them scored at a bracket alone
    and nowhere else, ADR 0022) and none of them fall inside a top 25.
    """
    ranked = sorted(series.cells, key=lambda c: (-c.n, c.tag))[:top_n]
    return [cell for cell in ranked if cell.mean_norm is not None]


# How many contenders the standings list. A display cut the tool never sees, the same
# division of labour as `_LANDSCAPE_TOP_N`: `player_leaderboard` returns every contender
# and this picks what is tabled. The top and never the field, by the owner's ruling of
# 2026-12-14: a list that reaches the foot names the last players (issue #417).
_LEADERBOARD_ROWS = 100
# How many pilots the leaderboard's finder holds at once.
_FIND_LIMIT = 6


def _rgba(hex_colour: str, alpha: float) -> str:
    """A hex palette colour as an ``rgba()`` string at the given opacity."""
    r, g, b = pc.hex_to_rgb(hex_colour)
    return f"rgba({r}, {g}, {b}, {alpha})"


# The chart chrome, drawn once from the design tokens (§2/§6) so a hardcoded grey
# can never assume a background the app no longer inherits: the gridline is the
# hairline border token, the axis, ticks, and font the muted token. Concrete hexes
# rather than `var(--token)` because Plotly draws the chart as SVG the CSS custom
# properties never reach.
_GRID = theme.TOKENS["border"]
_AXIS = theme.TOKENS["text-mute"]
_SURFACE = theme.TOKENS["surface"]
# The reference a reader checks a mark against (:func:`_midpoint_line`), one step up the
# neutral ramp from the axis so it reads over the gridlines without taking a hue. It is
# neutral on purpose and not by omission: §5-6 spends colour on entities, and the
# palette refuses a ninth hue, so chrome that names no entity stays off the wheel.
_REFERENCE = theme.TOKENS["text-dim"]
# The glyph a bounded point takes, and the line under the plot that says what it means.
# Not `numfmt.IMPUTED_MARK`: the asterisk means "a number this project worked out in
# place of one the source did not record" (ADR 0016), and a bound is a different claim,
# an inequality rather than a value. Marking both with `*` would blur a distinction that
# ADR spent a provenance column per value establishing, so the bound carries its own
# glyph and its own line (ADR 0024).
#
# The plain `triangle-down`, never the `-open` variant, and that is load-bearing rather
# than a preference. An `-open` symbol draws no fill and strokes itself in
# `marker.color`, ignoring `marker.line` entirely; the archetype pair chart sets
# `marker.color` fully transparent so its rings read hollow over the band
# (:func:`_observation_marker`, ``over_fill=True``), so an open caret strokes in
# transparent and renders nothing at all. The plain symbol takes its outline from
# `marker.line` exactly as the rings beside it do, which is what makes it hollow here.
_BOUND_SYMBOL = "triangle-down"
_BOUND_LEGEND = (
    "▽ no finish published, so the point is drawn at the best it could have been"
)


def _bound_symbols(values) -> list[str]:
    """One marker symbol per point: a ring for a finish, a caret for a bound."""
    return [_BOUND_SYMBOL if is_bound else "circle" for _, is_bound in values]


# The least a bound's triangle is drawn at, the size it had on the archetype chart
# before a pair's rings were sized to its events (issue #335).
_BOUND_SIZE = 9


def _bound_sizes(values, ring: int) -> int | list[int]:
    """The marker size for a line drawn in ``ring``-pixel rings: one size, or one per
    point where the line carries a bound.

    A long pair draws its rings at 6px, and a triangle that small stops reading apart
    from the rings beside it, which is the one thing the mark is for (ADR 0024). It
    keeps :data:`_BOUND_SIZE` there; where the rings are larger it takes their size.
    """
    if not any(is_bound for _, is_bound in values):
        return ring
    return [max(ring, _BOUND_SIZE) if is_bound else ring for _, is_bound in values]


def _swatch_pin(name: str, group: str, colour: str, marker: dict) -> pgo.Scatter:
    """A data-less trace that pins a series' legend swatch to the ring (issue #216).

    The legend swatch copies ``marker.symbol[0]`` straight off the trace (the bundled
    plotly.min.js legend code reads the array's first element), so a series whose
    chronologically first point is bounded took the caret as its swatch, presenting
    the whole line as "no finish published" when only one point is. The caller hides
    that trace's own legend entry and adds this one in its place: the same name, line
    and ring, a scalar symbol the swatch cannot misread, and no data to draw.
    ``group`` ties the two traces into one legend item so clicking the swatch still
    toggles the drawn line; it is the side's slot rather than its display label,
    because two distinct entities can share a label, and a label-keyed group would
    toggle both sides at once.
    """
    return pgo.Scatter(
        x=[None], y=[None], name=name, legendgroup=group,
        mode="lines+markers",
        line=dict(width=1, dash="dash", color=colour),
        marker=marker,
        hoverinfo="skip",
    )


def _bounded_readout(norm, is_bound: bool, tail: str = "", *, imputed: bool = False) -> list:
    """One point's hover pair: the score, and whatever the chart states beside it.

    A bounded point reads ``≤ 0.41 (1 = 1st)``, the inequality in the readout itself
    rather than in a footnote a reader has to carry back up to the mark, and its ``tail``
    is replaced: the deck count or the field ratio that sits there describes a finish on
    record, and a bounded point has none. A point the line breaks over gets nulls, which
    render no hover at all.

    ``imputed`` marks the bound's own number, and it is not the ADR 0024 distinction
    coming back. That decision was that ``*`` must not be the glyph for *being* a bound,
    since an inequality and a decided value are different claims; the ▽ and the ≤ carry
    that one. This is the orthogonal question of where the number inside the inequality
    came from, and it is the same question ``*`` answers everywhere else. A bound is
    ``published count / (fieldSize - 1)``, so it is the project's arithmetic exactly
    when the field size is: at ``GGWAD`` the 28 is Rule A's, which is why the scored
    side of that meeting already hovers ``9 / 28*``. Leaving the bound beside it bare
    said the source published it.
    """
    if norm is None:
        return [None, None]
    if is_bound:
        return [f"≤ {numfmt.score(1 - norm, imputed=imputed)}", "no finish published"]
    return [numfmt.score(1 - norm), tail]


def _observation_marker(colour: str, *, over_fill: bool = False) -> dict:
    """A hollow observation marker (ADR 0013) on a 2px surface ring (§6).

    The points are the observations, so they read as hollow rings in the series
    colour. The ring is a filled marker whose fill is the chart surface: on the
    surface it reads hollow, but where two markers overlap the top one's surface
    fill occludes the ring beneath it rather than letting the two rings cross into
    mud. The 2px outline is the series colour; the thin dashed join stays the
    caller's line, which only joins the points and asserts no trend between them.

    ``over_fill`` is for the callers that paint something under their points: the
    opaque fill is only a stand-in for hollow where the points sit on bare surface,
    and where a translucent band is painted beneath them it stops reading as hollow
    and punches a hole in the band instead (measured on the rivalry charts: 0 of 6
    band-facing half-discs matched the band on the pilot head-to-head, 1 of 67 on the
    archetype one, median channel delta 36, and every marker straddles the band edge
    by construction since the band's boundary is the line they sit on). Those callers
    get a fully transparent fill, so the ring reads against what it covers; they lose
    nothing to the occlusion the opaque fill buys, which is worth zero there (0 of 8
    markers overlap on the pilot chart at 1440 and at 390).
    """
    fill = "rgba(0,0,0,0)" if over_fill else _SURFACE
    return dict(size=12, symbol="circle", color=fill, line=dict(width=2, color=colour))


def _interval_bars(cells: list[LandscapeCell | None], colour: str) -> dict:
    """The cells' 90% intervals as error bars, flipped onto the score axis (#175).

    The landscape draws a mean ``placementNorm`` flipped (higher is better)
    while the cell keeps the raw finish, so the raw **low** bound, the better finish,
    becomes the upper whisker: the arms are swapped here rather than at the call site,
    since getting that backwards would draw a plausible picture nobody could catch by
    eye. The arms are unequal wherever a bound clamped at a win or at last place, which
    is why they are sent as two arrays rather than one half-width.

    A cell of ``None``, or one whose mean was refused, contributes a ``None`` arm and
    draws no bar, keeping the arrays aligned with the trace's points. Drawn in the
    series colour at 45%, thin and with no crossbar, so the interval reads as the
    point's own uncertainty rather than as a second series: it is wide by
    construction, and a heavy whisker would out-shout the value it qualifies.
    """
    return dict(
        type="data",
        symmetric=False,
        array=[None if c is None or c.mean_low is None else c.mean_norm - c.mean_low
               for c in cells],
        arrayminus=[None if c is None or c.mean_high is None else c.mean_high - c.mean_norm
                    for c in cells],
        color=_rgba(colour, 0.45),
        thickness=1,
        width=0,
    )


def _midpoint_line(fig: pgo.Figure) -> None:
    """The 0.5 line every finish chart is read against, drawn once in the app's accent.

    Three charts (the pilot career, the landscape, and the rivalry pair) ask a reader to
    read a mark against the middle of the field, and each drew this line itself in the
    muted axis grey at 55%. That made the quietest mark on the chart the one three
    captions lean on: "above the 0.5 line" is the landscape's whole headline, and the
    line naming it was fainter than the gridlines around it.

    **Brighter, and deliberately not a colour.** The obvious fix, the app accent, was
    built and rejected on the drawn charts: the rivalry pair gives its second archetype
    the palette's slot-2 orange, so an accent line reads as a third series there, and
    no hue escapes that, because the meta chart draws all eight slots at once. §5-6
    settles it rather than taste: colour names entities, a line at 0.5 is no entity, and
    the palette refuses a ninth hue outright, so the neutral is the correct instrument
    and the lever for "more visible" is brightness. It moves up the neutral ramp from
    the dimmest ink in the set to :data:`_REFERENCE` at 85%, which is legible against
    the surface without competing with a series for attention.

    Still dotted and still a hairline, since it is chrome: a reference a reader checks
    a mark against, never a value in its own right.
    """
    fig.add_hline(
        y=0.5, line=dict(color=_rgba(_REFERENCE, 0.85), width=1, dash="dot")
    )


# Plotly's own figure height, for the charts that state none.
_PLOTLY_DEFAULT_HEIGHT = 450


# How deep the range strip is drawn, on every chart that carries one: the landscape
# and the three finish timelines. The maintainer picked it at the #335 prototype,
# where a 12px strip was too easy to miss and the 44px slab the control used to be
# was more than a control needs.
_RANGE_STRIP_DEPTH = 24


def _range_strip(fig: pgo.Figure) -> None:
    """The range control under the x axis: a plain neutral strip, the same everywhere.

    One control, one look (issue #366). The strip says nothing and takes no hue: its
    handles and its place under the axis say it is a control. It was a 44px slab in
    the app's accent with an instruction written across it, on the timelines until
    #335 and on the landscape until #366. Its depth and its ink are stated here and
    nowhere else, so two charts cannot drift apart again.

    The depth is in pixels because a control is furniture, and furniture does not
    scale with the data it sits under. Plotly takes `thickness` as a fraction of the
    plot the margins leave, which fattens the strip as a chart grows (one fraction
    drew 44px at Plotly's 450 default and 75 at the landscape's 640), so the fraction
    is derived from this chart's own plot height. Read off the figure, which is why
    the callers state their height and top margin before calling.

    The slider's mini-axis is fixed to an off-data band (every chart carrying this plots
    a 0-1 score, so 10-11 is empty), which parks the trace preview out of view: the
    slider stays a plain control instead of a second copy of the data that reads as a
    bug.

    The bottom margin is left to Plotly's own autoexpand, which sizes it to the strip,
    the tick labels and the axis title exactly. Do not reserve room by hand: a request
    of 90px (which the landscape held until it was resized) is a floor autoexpand then
    adds its own content to, and the 55px of empty card it left under the axis title read
    as a broken card rather than as breathing room.
    """
    margin = fig.layout.margin
    plot = (fig.layout.height or _PLOTLY_DEFAULT_HEIGHT) - margin.t - margin.b
    fig.update_xaxes(rangeslider=dict(
        visible=True, thickness=_RANGE_STRIP_DEPTH / plot,
        bgcolor=_rgba(_REFERENCE, 0.14), bordercolor=_rgba(_REFERENCE, 0.6),
        borderwidth=1, yaxis=dict(rangemode="fixed", range=[10, 11]),
    ))


def _confidence_size(events: int) -> float:
    """Marker diameter growing with the events a year's mean is taken over.

    A two-event mean and a twenty-event one sit on the same line and read alike;
    sizing the ring by its event count puts the sample size the reader must weight
    into the marker itself, not only its printed label, so a thin year draws as a
    small dot the eye discounts on sight. Area (not diameter) tracks the count, the
    honest mapping, so the diameter goes as the square root; clamped so the thinnest
    year stays visible and the fattest does not swamp the plot.
    """
    return min(28.0, max(11.0, 8.0 + 3.2 * events ** 0.5))


# A figure carrying its legend below the plot is taller than Plotly's 450px default by
# the room that legend needs. Sized against the worst case, the meta chart's fourteen
# archetypes at phone width, where they stack one per row; the same legend packs into
# two rows at desktop width, so the plot simply gets the difference back. One height has
# to serve both, because a figure has one layout and the row count is a function of the
# width it is drawn at.
#
# It is not optional. A figure merely *told* to put its legend below, without the height
# for it, lays that legend out past its own bottom edge and Plotly clips the overflow --
# measured as the last two of fourteen archetypes missing at phone width, on the meta
# share chart Metagame drew until #334.
_LEGEND_BELOW_HEIGHT = 640

# The legend's title sits a step above its entries, which take the figure's 12px: it
# names what the whole box is, so at the entries' own size it read as one more entry
# rather than as their heading.
_LEGEND_TITLE_SIZE = 14

# Every finish axis says which end is winning. The score is flipped from the raw
# placement (a 1st place is 1, not 1st), so without it the reader's guess about which way
# the plot runs is a coin toss. Named once because three charts state it.
_SCORE_DIRECTION = "1 = first, 0 = last"


def _legend_below_plot(fig: pgo.Figure, title: str) -> None:
    """Lay a figure's legend horizontally under the plot, with the height to fit it.

    Plotly's default puts the legend to the right *inside the figure's width*, so it
    takes its space from the plot: at a phone's 390px the meta chart's fourteen
    archetype names claimed about half of it and crushed the lines into a strip. The
    figure is one image with one layout, so there is no width-conditional fix here
    (no media query reaches into an SVG Plotly lays out itself); the legend has to sit
    somewhere that costs no width at any size, which means above or below.

    Below, not above: on these two charts the legend is long enough to wrap, and a
    wrapping legend above the plot pushes the plot itself down the page, away from
    the heading that names it. The rivalry charts anchor theirs above instead
    (:func:`_style_rivalry_chart`) because they carry two entries and one row, and
    because their range strip already owns the space underneath.

    The title sits on ``top`` rather than Plotly's ``left`` default for a horizontal
    legend: to the left of a wrapping row of entries it reads as a stray label beside
    the strip rather than as its heading. ``y`` clears the x-axis title, which
    the legend otherwise overlaps at the default offset.
    """
    fig.update_layout(legend=dict(
        title=dict(text=title, side="top", font=dict(size=_LEGEND_TITLE_SIZE)),
        orientation="h", yanchor="top", y=-0.22, xanchor="left", x=0,
        # No fill and no outline: a hairline box round the strip was tried and dropped
        # at the maintainer's call (2026-07-26), so do not add one back. The legend
        # sits directly on the chart ground, which is already the card's own surface.
        bgcolor="rgba(0,0,0,0)",
    ))
    # Only reserve the room when a legend will actually be drawn. Plotly draws one for
    # two or more legend-carrying traces and suppresses it for one, so a single-card
    # adoption chart would otherwise hold 190px open under the plot for a legend that
    # never arrives. Counted over the traces that carry an entry, not every trace.
    if sum(1 for t in fig.data if t.showlegend is not False) > 1:
        fig.update_layout(height=_LEGEND_BELOW_HEIGHT)


def _style_trend_chart(fig: pgo.Figure, y_title: str) -> None:
    """The dark-theme styling both trend charts share (the meta and one card).

    Transparent backgrounds so the chart sits on the app's own surface rather than
    Plotly's white card, with the axis, ticks, and gridlines on the design tokens
    (§6). The title no longer rides the figure: it is a page heading the caller
    draws above the plot (§6), so the figure carries no Plotly-font title. Only the
    y-axis label differs between the two charts (a share of the meta, or a card's
    adoption), so it is passed in; the rest is held in one place so the two cannot
    drift apart. The caller adds its own legend, the one thing they do not share.

    The chart chrome is set in the app's own body face, not Plotly's default
    ``"Open Sans", verdana, arial``: a figure left unstated renders its axis titles,
    ticks, legend and hovers in a stack nothing else on the page uses, and the whole
    point of §1 is that every surface follows one direction. ``gr.Plot`` draws into
    the page's own DOM rather than an iframe, so the ``@font-face`` the theme injects
    already covers the SVG, and naming the stack here is all it takes.

    The box over a hovered point is stated here too (issue #325), because it follows
    none of the above: left alone Plotly sets it in Arial whatever the figure's font
    is, fills it with the colour of the trace under it, and outlines and letters it
    in whichever of dark grey and white contrasts with that fill. Measured on the
    running page over the chart Meta opens on, that was a pale pink box with grey
    text over one line and a dark one with white text over another. It is a small
    card, so it takes the card's surface and hairline and the page's primary ink.
    """
    fig.update_layout(
        hovermode="closest",
        hoverlabel=dict(
            bgcolor=theme.TOKENS["surface"], bordercolor=theme.TOKENS["border"],
            font=dict(family=theme.FONT_STACK, color=theme.TOKENS["text"]),
        ),
        paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color=_AXIS, family=theme.FONT_STACK),
        margin=dict(t=8, r=8, b=8, l=8),
    )
    # Caution: this is a category x-axis. An annotation anchored with xref="x" and a
    # numeric-looking value (a year) does NOT snap to the matching category slot; Plotly
    # places it at the linear coordinate (2024), off the categories, and autorange chases
    # it, crushing the real points into one edge. The pilot performance chart (retired
    # by #411) hit exactly this with its refusal captions and moved to a linear year
    # axis; if the meta/adoption charts ever gain an x-anchored annotation, do the same
    # rather than debugging the blow-up from scratch.
    fig.update_xaxes(
        title="Year", type="category", categoryorder="category ascending",
        gridcolor=_GRID, linecolor=_AXIS, zeroline=False,
    )
    # A trimmed two-decimal percent, not a rounded whole one: fringe shares sit
    # below 1% (a card in a handful of a 2000-deck year), and rounding to integer
    # percents would floor them to "0%" and collide adjacent ticks on one label.
    fig.update_yaxes(
        title=y_title, tickformat=numfmt.SHARE_TICKFORMAT, rangemode="tozero",
        gridcolor=_GRID, linecolor=_AXIS, zerolinecolor=_AXIS,
    )


def _trend_figure(series: Series, tags: list[str]) -> pgo.Figure:
    """A line chart of the chosen archetypes' meta share over time.

    One trace per archetype, with the data foregrounded: the points are the
    observations, so they are drawn large and hollow with a thick rim, while the
    connecting line is thin and dashed, a reminder that it only joins points and
    asserts no trend between them (ADR 0013). Every year draws a point: meta share
    carries no floor, so a thin year states its real share and a year the archetype
    was absent drops to a real zero, with no holes for the eye to read as zeros of
    its own. Each point's hover carries its year, share, and deck count N, the
    sample size the reader reasons with.

    Each line is drawn once, at full strength, under a plain legend: an archetype's
    own page draws the one or two lines its reader picked (issue #332). The field of
    thirty faded lines this also drew, on Metagame, is a list now (issue #334).

    ``tags`` is drawn in the order given, and hued in it: the palette's first for the
    page's archetype and its second for the one it is compared with, which is how
    the finishes chart under it draws the same two.

    Traces are keyed by tag, not by display name, because two tags can share a name
    (as ``SeriesCell`` says) and the rectangular matrix gives each of them a cell in
    every year: keyed by name they would merge into one trace holding two y values
    per year and draw as a sawtooth between two archetypes.
    """
    wanted = set(tags)
    by_tag: dict[str, list] = {}
    for cell in sorted(series.cells, key=lambda c: c.year):
        if cell.tag in wanted:
            by_tag.setdefault(cell.tag, []).append(cell)

    fig = pgo.Figure()
    # Drawn in the caller's order, keeping only tags that have cells.
    drawn = [t for t in tags if t in by_tag]
    hues = palette.assign(drawn)
    for tag in drawn:
        cells = by_tag[tag]
        archetype = cells[0].archetype
        fig.add_trace(pgo.Scatter(
            x=[str(c.year) for c in cells],
            y=[c.share for c in cells],
            customdata=[[numfmt.share(c.share), numfmt.count_of(c.n, c.year_total, "decks")]
                        for c in cells],
            name=archetype,
            mode="lines+markers",
            line=dict(width=1, dash="dash", color=hues[tag]),
            marker=_observation_marker(hues[tag]),
            hovertemplate=(
                f"%{{x}} · {archetype} · %{{customdata[0]}} · "
                "%{customdata[1]}<extra></extra>"
            ),
        ))
    _style_trend_chart(fig, "Share of meta")
    _legend_below_plot(fig, "Archetype")
    return fig


def _deck_example(pick: DeckExample | None, said: str = "") -> str:
    """A "Deck example" cell (issue #430): a link to the deck on Moxfield, reading
    its event's month and year ("Nov 2026 \u2197"), which is how old it is, after
    ``said`` where the link has no heading over it to name it. Never a person: the
    deck's own page shows who owns the list. Empty where the archetype has no deck
    to offer."""
    if pick is None:
        return ""
    return parts.link(f"{said}{pick.date:%b %Y} \u2197", moxfield_url(pick.deck_id))


def _with_example(name: str, pick: DeckExample | None) -> parts.Markup:
    """An archetype's name in its page head, with its deck example beside it (issue
    #430): "Grixis (Deck example \u2197)". No finish, event or date: the deck's
    Moxfield title carries them. The name alone where there is no deck to offer."""
    if pick is None:
        return parts.Markup(html.escape(name))
    link = parts.link("Deck example \u2197", moxfield_url(pick.deck_id))
    return parts.Markup(f"{html.escape(name)} <span class='deck-example'>({link})</span>")


def _share_list(
    series: Series, pages: Pages, examples: Mapping[str, DeckExample] = _NO_EXAMPLES,
) -> str:
    """Metagame's lead card: the most played archetypes of the latest year, as a list.

    One row per archetype (:func:`trends.most_played`): its rank by decks, its share
    of that year's decks as a bar and a number over the count pair, the change from
    the year before beside the share it started from (§4), and its share in every
    year on record as a column each. Archetypes on as many decks share a rank, as
    they do on the tile of each one's own page (:func:`_archetype_tiles`), so the
    list never places one of several equals ahead of the others. It answers "who is
    played" by reading a row. It was a chart of up to thirty-five dashed lines over
    four yearly points, and the reader traced a colour to a legend to learn who led
    (issue #334).

    Two scales, each one for the whole list, so any two rows compare. A bar's track
    is the leader's share, so the first row's bar fills it. A year's column is as
    tall as the largest share any listed archetype took in any year. The latest
    year is in the charts' blue in both, and the years before it are set back.

    A column carries its year, its share and the decks behind it on hover, and the
    history states its shares to a reader who cannot see it. On a narrow screen the
    count pair's column is left out and the decks fold in under the share.

    The last column links each archetype's ``examples`` pick, its best recent deck
    (:func:`graph7ph.query.deck_examples`, issue #430). It is left out on a narrow
    screen: the archetype's page, one tap away through its name, carries the link.

    A record of one year has no year before, so no change is stated; one with no
    archetype deck says so where the list would be.
    """
    tags = most_played(series)
    if not tags:
        return _chart_heading("Meta share", caption_html=parts.caption(
            "No archetypes to list yet."))
    latest = latest_deck_year(series)
    years = sorted({cell.year for cell in series.cells})
    earlier = [year for year in years if year < latest]
    before = earlier[-1] if earlier else None
    by_tag: dict[str, dict[int, SeriesCell]] = {tag: {} for tag in tags}
    for cell in series.cells:
        if cell.tag in by_tag:
            by_tag[cell.tag][cell.year] = cell
    leader = by_tag[tags[0]][latest].share
    decks = [by_tag[tag][latest].n for tag in tags]
    tallest = max(cell.share for cells in by_tag.values() for cell in cells.values())

    def history(cells: dict[int, SeriesCell]) -> parts.Markup:
        said = ", ".join(f"{year} {numfmt.share(cells[year].share)}" for year in years)
        columns = "".join(
            f"<span class='share-year{' now' if year == latest else ''}' "
            f"style='--share:{cells[year].share:.5f}' title='{year}: "
            f"{numfmt.share(cells[year].share)}, "
            f"{numfmt.count_of(cells[year].n, cells[year].year_total, 'decks')}'></span>"
            for year in years
        )
        return parts.Markup(
            f"<span class='share-history' role='img' aria-label='{said}'>{columns}</span>"
        )

    def row(tag: str) -> list[str]:
        cells = by_tag[tag]
        now = cells[latest]
        change = [] if before is None else [parts.Markup(
            f"{numfmt.share_change(now.share, cells[before].share)}"
            f"<span class='share-from'>from {numfmt.share(cells[before].share)}</span>"
        )]
        return [
            str(1 + sum(n > now.n for n in decks)),
            pages.link("archetype", tag, now.archetype),
            parts.Markup(
                f"<span class='share-track' aria-hidden='true' "
                f"style='--share:{now.share:.5f}'><span class='share-bar'></span></span>"
                f"<span class='share-now'>{numfmt.share(now.share)}</span>"
                f"<span class='sub'>{_counted(now.n, 'deck')}</span>"
            ),
            numfmt.count_of(now.n, now.year_total),
            *change,
            history(cells),
            _deck_example(examples.get(tag)),
        ]

    # The two ends of the history, named over it. The century is left out on a
    # narrow screen, where the two years did not fit side by side over four columns.
    ends = "".join(
        f"<span><span class='century'>{str(year)[:2]}</span>{str(year)[2:]}</span>"
        for year in (years[0], years[-1])
    )
    table = parts.table(
        [
            parts.Column("#", numeric=True, quiet=True),
            parts.Column("Archetype"),
            parts.Column(f"Share of {latest} decks", numeric=True),
            parts.Column("Decks", numeric=True, quiet=True, wide_only=True),
            *([] if before is None
              else [parts.Column(f"Change from {before}", numeric=True)]),
            parts.Column(parts.Markup(f"<span class='share-years'>{ends}</span>"),
                         numeric=True),
            parts.Column("Deck example", wide_only=True),
        ],
        [row(tag) for tag in tags],
    )
    caption = parts.caption(
        f"The {{}} archetypes with at least {numfmt.share(MIN_LISTED_SHARE)} of "
        f"{latest}'s decks, most played first.",
        str(len(tags)),
    )
    return (
        f"{_chart_heading('Meta share', caption_html=caption)}"
        f"<div class='share-list' style='--leader:{leader:.5f};--tallest:{tallest:.5f}'>"
        f"{table}</div>"
    )


def _adoption_figure(cards: list[tuple[str, Series]]) -> pgo.Figure:
    """One or more cards' adoption (share of that year's decks) over the years.

    A trace per card, so the subject and its co-occurrence pair can be compared on one
    axis, and on the two-card view a last trace for the decks running both. Each takes a direct hue from the shared eight-hue set by entity (§5), the
    subject first, so a card keeps its colour as the compare set changes rather than
    repainting on its position. Adoption carries no floor: every year
    is plotted, including the zeros of years a card sat out, so a line shows the
    card entering rather than skipping a gap (ADR 0013). Share, not raw count, is
    the y-value, because the year bases differ (a thin early year against a fat
    recent one) and a count line would read a bigger meta as more adoption; each
    point's hover carries the raw count over the year total so the sample size is
    in hand. As with the meta-share chart the points are drawn large and hollow and
    the connecting line thin and dashed, a reminder it only joins observations and
    asserts no trend between them. The board the count is scoped to rides in the
    page heading the caller draws above the chart, since it changes what the line means.
    """
    fig = pgo.Figure()
    # Each card takes a direct hue from the shared eight-hue set by entity (§5), the
    # subject first, so a card keeps its colour as the compare set changes. The list is
    # the subject plus at most one co-occurrence card (#126), and with two the line of
    # the decks running both (#329), so the set never runs out and no line reaches
    # `assign`'s past-eight None.
    colours = palette.assign([name for name, _ in cards])
    for card_name, series in cards:
        colour = colours[card_name]
        cells = sorted(series.cells, key=lambda c: c.year)
        fig.add_trace(pgo.Scatter(
            x=[str(c.year) for c in cells],
            y=[c.share for c in cells],
            customdata=[[numfmt.share(c.share), numfmt.count_of(c.count, c.year_total, "decks")]
                        for c in cells],
            name=card_name,
            mode="lines+markers",
            line=dict(width=1, dash="dash", color=colour),
            marker=_observation_marker(colour),
            hovertemplate=(
                f"%{{x}} · {card_name} · %{{customdata[0]}} · "
                "%{customdata[1]}<extra></extra>"
            ),
        ))
    _style_trend_chart(fig, "Adoption (share of decks)")
    _legend_below_plot(fig, "Card")
    return fig




@dataclass(frozen=True)
class AtMajors:
    """What a pilot did at the major events their score rests on (issue #417).

    An event is counted once, at the better place where the pilot entered two decks.
    ``top8s`` is the events placed 8th or better, ``best`` the best place and
    ``times`` the events it was reached at. ``imputed`` says every finish at that
    place is one this project worked out. ``archetype`` is the primary archetype
    played at the most of those events, ``archetype_events`` how many, and where
    several are level it is the first by name, so it never moves between runs.
    """

    top8s: int
    best: int
    times: int
    imputed: bool
    archetype: str | None
    archetype_events: int


def _at_majors(record: Sequence[PilotDeck], majors: frozenset[str]) -> AtMajors:
    """What a pilot's ``record`` holds at the events in ``majors``: the read behind
    the standings' last four columns.

    A deck counts where it has a finish at a major event, which is what the score
    counts (:func:`trends.player_leaderboard`), so "Events" beside these columns is
    their base and the archetype's count can never pass it. An event that
    published only its top cut is no major event (ADR 0021), so a top 8 there is
    not counted here, though a pilot's own page counts it (issue #412).

    For a pilot with a finish at one major event or more, which every ranked one is.
    """
    placed = [deck for deck in record
              if deck.event in majors and deck.placement is not None]
    best_at: dict[str, int] = {}
    for deck in placed:
        best_at[deck.event] = min(deck.placement, best_at.get(deck.event, deck.placement))
    best = min(best_at.values())
    played_at = Counter(archetype for archetype, _ in {
        (deck.archetype, deck.event) for deck in placed if deck.archetype})
    archetype = min(played_at, key=lambda name: (-played_at[name], name), default=None)
    return AtMajors(
        top8s=sum(place <= 8 for place in best_at.values()),
        best=best,
        times=sum(place == best for place in best_at.values()),
        imputed=all(deck.placement_imputed is not None
                    for deck in placed if deck.placement == best),
        archetype=archetype,
        archetype_events=played_at[archetype] if archetype else 0,
    )


def _leaderboard_html(
    standing: Mapping[str, RaceCell], names: Mapping[str, str],
    did: Mapping[str, AtMajors], rows: int, pages: Pages = _NO_PAGES,
    found: Sequence[str] = (), held: Mapping[str, tuple[int, int]] | None = None,
) -> str:
    """The standings as one sortable table of the leading players (issue #417).

    ``standing`` is each contender's cell of the leaderboard in standing order, and
    ``did`` what each did at the major events. The first ``rows`` are listed and the
    rest are not in the markup at all: the board is its top and never the field.

    Eight columns. The rank, the name as the way to the pilot's page (issue #333),
    and the score on the app's own scale, two decimals with the sense said once in
    the heading. It was written to three so that close ranks would not print as a
    tie; they do now, beside the range that says how little parts them.

    "Could be" is what keeps the rank honest (ADR 0017): the interval the rank
    landed in across the resamples, on every row and never in a footnote, drawn as
    a bar on a track of every place in the field with a tick at the rank, and
    written beside it. The bar is placed by the two ranks the cell states, so the
    two cannot disagree, and the scale is set once, on the element the table sits
    in, so no row can be on another. The heading names the track's two ends.

    The last four are read off the major events the score counts, said once in a
    heading that spans them: how many, the top 8s among them, the best finish with
    how often when more than once, and the archetype played at the most of them.

    A heading sorts the listed rows by its column (``theme.STANDINGS_JS``): each
    cell carries what it sorts by in ``data-v``, each heading whether its column is
    a number and which end comes first, and each row its place in the standing
    order, which is the order rows level on a column keep.

    ``found`` is the pilots the finder holds, by key. Each is a row of their own in
    a body headed "Found", above the board, which is then headed by what it lists.
    A ranked player's is the row the board has or would have for them, and where
    the board lists them that row is lit. They are shown alone, with nobody a place
    above or below, since near the foot that would name the last players. A pilot
    who is not ranked reads what they hold of what the leaderboard asks
    (:func:`_short_of`), from ``held``, :func:`trends.majors_held`'s count for each
    pilot with a major event. The board is the table's last body, which is the one
    a heading sorts, so the found rows stay where they are.

    The imputed mark's legend is under the table when a best finish on it wears
    the mark, and only then (§14).

    Display names are free text from the source, so they are escaped.
    """
    def cell(key, shown: str, classes: str = "") -> str:
        return (f"<td{f' class={classes!r}' if classes else ''} "
                f"data-v='{html.escape(str(key), quote=True)}'>{shown}</td>")

    def row(one: RaceCell, opening: str) -> str:
        done = did[one.pilot]
        finish = _ordinal(done.best) + (numfmt.IMPUTED_MARK if done.imputed else "")
        if done.times > 1:
            finish += f" <span class='times'>&times;{done.times}</span>"
        played = (
            f"{pages.named('archetype', done.archetype)} "
            f"<span class='times'>({done.archetype_events})</span>"
            if done.archetype else _NOTHING)
        return (
            opening
            + cell(one.rank, str(one.rank), "num quiet")
            + cell(names[one.pilot].casefold(),
                   pages.link("pilot", one.pilot, names[one.pilot]))
            # The key is the score as written, so two rows that print alike are level.
            + cell(numfmt.score(one.score, sense=False),
                   numfmt.score(one.score, sense=False), "num score")
            + cell(one.rank_low,
                   "<span class='rank-track' aria-hidden='true' "
                   f"style='--low:{one.rank_low};--high:{one.rank_high};--rank:{one.rank}'>"
                   "<span class='rank-bar'></span><span class='rank-mark'></span></span>"
                   f"<span class='rank-numbers'>{one.rank_low}&ndash;{one.rank_high}</span>",
                   "num quiet")
            + cell(one.majors, str(one.majors), "num")
            + cell(done.top8s, str(done.top8s), "num")
            # Best first, and of two alike the one reached more often.
            + cell(done.best * 1000 - done.times, finish, "num")
            + cell((done.archetype or "").casefold(), played)
            + "</tr>")

    def heading(label: str, kind: str, first: str, classes: str = "",
                sorted_now: bool = False) -> str:
        return (f"<th{f' class={classes!r}' if classes else ''} data-sort='{kind}' "
                f"data-first='{first}'{' aria-sort=' + repr('ascending') if sorted_now else ''}>"
                f"<button type='button'>{label}</button></th>")

    contenders = list(standing.values())
    head = (
        "<tr class='over'><td colspan='4'></td>"
        "<th colspan='4' scope='colgroup'>At major events</th></tr><tr>"
        + heading("#", "num", "low", "num quiet", sorted_now=True)
        + heading("Player", "text", "low")
        + heading("Score <span class='sense'>1 = first</span>", "num", "high", "num")
        + heading("<span class='rank-ends' aria-hidden='true'><span>1st</span>"
                  f"<span>{_ordinal(len(contenders))}</span></span>"
                  "<span class='rank-numbers'>Could be</span>", "num", "low", "num quiet")
        + heading("Events", "num", "high", "num")
        + heading("Top 8s", "num", "high", "num")
        + heading("Best finish", "num", "low", "num")
        + heading("Most-played archetype", "text", "low")
        + "</tr>")

    def not_ranked(pilot: str) -> str:
        return (
            "<tr class='found'><td class='num quiet'>&ndash;</td>"
            f"<td>{pages.link('pilot', pilot, names[pilot])}</td>"
            f"<td class='short' colspan='6'>{_NOT_RANKED} <span class='short-of'>"
            f"{_short_of((held or {}).get(pilot, (0, 0)))}</span></td></tr>")

    def group(label: str) -> str:
        return (f"<tr class='group'><th colspan='8' scope='rowgroup'>"
                f"<span>{label}</span></th></tr>")

    listed = contenders[:rows]
    lit = " class='lit'"
    pinned = ""
    if found:
        over = (f"Top {rows:,}" if len(contenders) > rows else f"All {len(contenders):,}")
        pinned = "<tbody class='found'>" + group("Found") + "".join(
            row(standing[pilot], "<tr class='found'>") if pilot in standing
            else not_ranked(pilot) for pilot in found
        ) + group(over) + "</tbody>"
    board = "".join(
        row(one, f"<tr{lit if one.pilot in found else ''} data-at='{at}'>")
        for at, one in enumerate(listed))
    marked = any(did[one.pilot].imputed for one in listed) or any(
        did[pilot].imputed for pilot in found if pilot in standing)
    legend = (f"<div class='facts-note'>{html.escape(_IMPUTED_LEGEND)}.</div>"
              if marked else "")
    return (
        f"<div class='standings' style='--places:{len(contenders)}'>"
        "<div class='standings-box'><table class='data-table'>"
        f"<thead>{head}</thead>{pinned}<tbody>{board}</tbody></table></div>"
        f"{legend}</div>")


def _standings_head(ranked: int, rows: int, pilots: int) -> str:
    """The head of the standings card (issue #417): its title, with the way to how
    the leaderboard is scored, and two captions.

    ``ranked`` is how many players the leaderboard ranks, ``rows`` how many the
    table lists at most, and ``pilots`` every pilot on record.

    The first caption is how much of the board the table holds, stated as the rule
    it applied, the two readings :func:`_landscape_caption` keeps apart: a field
    larger than the cap is its top, and a field smaller than the cap was never cut
    and must not claim a ranking it did not apply. Then what the drawing in the
    fourth column is, and the reading ADR 0017 asks for.

    The second, set back, is who is ranked at all, what a major event is, and how
    many pilots are not on the board, so a pilot who is not listed can tell which
    of the two they are. Its numbers are the record's and the gates' own.
    """
    listed = parts.caption(
        "{} ranked players. The tick is a player's rank and the bar is where it could "
        "sit, so read the leading group as a group, not as a 1-2-3.",
        f"The top {rows:,} of {ranked:,}" if ranked > rows else f"All {ranked:,}")
    who = parts.caption(
        f"{ranked:,} players are ranked: {_words(MIN_CAREER_MAJORS)} major events or "
        f"more, {_words(MIN_RECENT_MAJORS)} of them in the last "
        f"{_words(RACE_RECENCY_MONTHS)} months. A major event has a field over "
        f"{MAJOR_FIELD_SIZE} and published its standings. {pilots - ranked:,} other "
        "pilots are not ranked yet.")
    return _chart_heading("Standings", caption_html=listed + who)


def _landscape_caption(
    series: Series, drawn: list[LandscapeCell], top_n: int, in_progress: bool
) -> str:
    """The landscape's caption: one claim about the 0.5 line, then the sample (§14).

    The reading first with its number in the accent, the sample quiet behind it, the
    field-standing form. The line leads,
    because "above 0.5" is only a reading if the reader is told what it means (above it,
    an archetype beat the middle of the field) and because more dots sit above it than
    below, so the count is stated rather than left to be noticed. Counted on the drawn
    dots, not asserted.

    That skew is a property of the drawn set, not of the source, and the FAQ said the
    opposite until #142 measured it: the top 25 by play average 0.4405 / 0.4756 / 0.4764
    / 0.4762 raw for 2023-2026 against 0.5408 / 0.5652 / 0.5812 / 0.5613 for the
    archetypes the cut leaves out, while the whole field sits 0.007 off the middle once
    ``_cut_only_events`` is dropped. The most-played archetypes really do finish better
    than the fringe, so the residual incompleteness is an order of magnitude too small
    to be the cause and the old wording told a reader to discount a real signal.

    **Two counts, because either alone misleads (issue #175).** The dots are means of a
    handful of decks, so counting the ones that merely sit above the line sells a
    reading the evidence does not carry: 14 to 19 of 25 land above it in each corpus
    year, but only 0 to 2 have an interval that clears it. Reporting only the settled
    count was tried first and was worse, for a reason that shows up only on the drawn
    chart: a reader looking at nineteen dots above the line was told "0 of 25", which is
    2026 today, and the caption lost an argument with the picture it was captioning. So
    the plain count
    leads, agreeing with what the eye does, and the settled count follows in the same
    breath as the qualifier it always was. The bars beside the dots are what makes the
    second number checkable, and explaining what a bar *is* is now ``faq-finish``'s job,
    with the reading of the two counts in ``faq-landscape-certainty``, rather than a
    third clause here (§14, issue #156).

    The tail is the sample, one clause: the cut and the season, the two things that
    decide what a reader may generalise from. The cut is stated as the rule it is
    (``top_n`` of the field), not as the number of dots that survived it, so it stays
    true of a year where an unscored archetype leaves a gap, and a year small enough
    that nothing was cut says so rather than claiming a ranking it never applied. The
    season says "so far" while the latest year is still filling (the corpus ends
    mid-year), so a partial year is never silently compared against a full one. All
    app-built numerics and no user free text, so it is returned as trusted markup for
    :func:`_chart_heading`'s ``caption_html``.
    """
    year = series.cells[0]
    # The flip is the chart's, so above the line reads as a raw norm below 0.5. Settled
    # is the stronger claim: an interval whose worse end is still better than the middle
    # of the field. A dot with no interval (a slice too thin to fit a spread over)
    # settles nothing, so it is counted as above but never as settled (#175).
    above = sum(1 for cell in drawn if cell.mean_norm < 0.5)
    settled = sum(
        1 for cell in drawn if cell.mean_high is not None and cell.mean_high < 0.5
    )
    field = len(series.cells)
    cut = (f"top {top_n} of {field} archetypes by share" if field > top_n
           else f"all {field} archetypes the year held")
    season = f"{year.year_events:,} events, {year.year_total:,} decks"
    season = (
        f"{year.year} so far: {season}" if in_progress
        else f"{year.year}: {season}"
    )
    return (
        f"<div class='t-fieldstat'><span class='pct'>{above} of {len(drawn)}</span> "
        "beat the middle of the field, the 0.5 line, and "
        # "none" rather than a bare "0", which is the common case here and reads as a
        # dropped number rather than as the answer it is.
        f"<span class='pct'>{settled or 'none'}</span> by more than their error bar"
        f"<span class='sample'> · {cut}, {season}</span></div>"
    )


# The page script that decides which of the landscape's names are drawn and fills the
# last field of each dot's hover (:func:`_landscape_figure`, issue #337), for the card
# the app draws the landscape in. The words are the hover's, so they are kept beside
# the rest of that line: a dot standing in for Grixis ends "· also on this spot: Grixis".
_LANDSCAPE_NAMES_JS = theme.chart_names_js("landscape-result", " · also on this spot: ")


def _landscape_figure(cells: list[LandscapeCell]) -> pgo.Figure:
    """One year's metagame as a scatter: meta share against mean finish.

    One dot per archetype, and the quadrants are the point: popular and winning, niche
    and winning, popular and losing. A ranked table cannot show that trade-off, which
    is why this is a scatter and not a leaderboard. The x axis is the archetype's share
    of the year's decks, linear (at 25 dots the share range is only 6 to 11x and steps
    down smoothly, so a log axis crowds the left in two of the four corpus years and
    helps in one, while linear keeps the axis truthful and needs no caveat). The y axis
    is the finish inverted to a higher-is-better score, the same scale and the same 0.5
    reference the other finish charts use, so they read alike while the tool keeps the raw
    ``placementNorm`` (0 a win) the agent reads.

    Every dot is sent with its archetype name, and the page decides which are drawn
    (:func:`theme.chart_names_js`, issue #337). Plotly has no collision avoidance, and
    a real year is past any rule that only moves names about: 2026 puts twenty of its
    twenty-five drawn archetypes between 1% and 3% of share, and the names printed
    over each other at every width. Which of them fit is a matter of pixels (how wide
    a name is set, where its dot lands at this width), so it is settled in the
    browser, which knows both: the most played archetypes keep their names, and a
    name that would land on another name, on another archetype's dot or outside the
    plot is left to the hover, which every dot has. Each name is sent to the right of
    its dot, where the page starts from; it moves a name to the left, above or below
    where the right is not free (#382). Until #337 the sides alternated along the
    share axis (``_label_sides``), which kept neighbours apart and no more, and with
    the page placing the names it kept none the page does not keep without it.

    The hover is what makes leaving a name out safe, so it has to reach every dot,
    and Plotly's answers for one dot at a time: where two overlap, the smaller. In
    2024 Grixis and Boros Moonshine are 1px apart and the pointer finds Boros
    Moonshine on all of Grixis but a rim half a pixel wide. So each dot's hover ends
    in a field the page fills: the archetypes whose dots this one answers the
    pointer for. It is sent empty.

    The share axis is a control as well: this chart takes :func:`_range_strip`, and
    a reader who pulls the crowded end open is given the names the room now allows. The ring's
    size carries the archetype's distinct events, not its decks: within a year share is
    monotone in decks, so sizing by decks would say the same thing the x axis already
    does, while the events are the independent trials the finish rests on. One colour
    throughout, the palette's first slot: the dots are one series (archetypes), so hue
    would encode nothing (§5 tops out at eight hues, and this draws 25).
    """
    scores = [1 - cell.mean_norm for cell in cells]
    colour = palette.CATEGORICAL[0]
    fig = pgo.Figure()
    fig.add_trace(pgo.Scatter(
        x=[cell.share for cell in cells],
        y=scores,
        mode="markers+text",
        text=[cell.archetype for cell in cells],
        textposition="middle right",
        textfont=dict(color=_AXIS, size=11),
        marker={**_observation_marker(colour),
                "size": [_confidence_size(cell.events) for cell in cells]},
        # Each dot's own 90% interval (#175). Uncapped: 25 dots and their names
        # already fill this frame, and a crossbar on each would read as a grid.
        error_y=_interval_bars(cells, colour),
        customdata=[
            [cell.archetype, numfmt.share(cell.share),
             numfmt.count_of(cell.n, cell.year_total, "decks"),
             # The axis below already carries the sense (:data:`_SCORE_DIRECTION`), and
             # a "(1 = 1st)" inside a named half would read as part of the label.
             # The last field is the page's (see the docstring), empty as sent.
             numfmt.score(score, sense=False), cell.scored, cell.events, ""]
            for cell, score in zip(cells, scores)
        ],
        # Let a dot at the edge of the field draw over the axis rather than being
        # clipped out of the plot.
        cliponaxis=False,
        # Named halves, because the dot's two axes are taken over different decks (ADR
        # 0022): every deck of the archetype places it horizontally, and only the ones
        # played at an event that published a field place it vertically. Each count sits
        # inside the half it belongs to, so "238 / 2,095 decks" and "224 scored" cannot
        # read as one number stated twice, or as a rounding error between them.
        hovertemplate=(
            "%{customdata[0]} · share %{customdata[1]} (%{customdata[2]}) · "
            "finish %{customdata[3]} (%{customdata[4]} scored at "
            "%{customdata[5]} events)%{customdata[6]}<extra></extra>"
        ),
        showlegend=False,
    ))
    _style_trend_chart(fig, f"Mean finish ({_SCORE_DIRECTION})")
    # A linear share axis overriding the shared styler's category-Year axis, from zero
    # (a share reads against its whole, so the origin is not optional) and in the one
    # share format the meta chart's axis carries.
    fig.update_xaxes(
        title="Share of the year's decks", type="linear", categoryorder=None,
        tickformat=numfmt.SHARE_TICKFORMAT, rangemode="tozero",
    )
    # The one chart that states its own height (:data:`_LANDSCAPE_HEIGHT`), and it does
    # so before the strip, whose depth is a share of the plot's own height.
    fig.update_layout(height=_LANDSCAPE_HEIGHT)
    # The names crowd the low-share end and most of them are not drawn there, so the
    # reader gets the axis: the strip under it opens that end up.
    _range_strip(fig)
    # The 0-1 score, but ranged to the dots rather than pinned to the full scale:
    # a year's finishes span as little as 0.43 to 0.62, which
    # a 0-to-1 axis would squash into a fifth of the height with 25 labels on top of
    # each other. The range always covers 0.5, so the reference line the caption
    # explains cannot autorange out of frame, and the headroom above is double, since
    # each dot's name is drawn over it.
    # Clamped to the ends of the score, since it is bounded: 2023's best archetype
    # finishes at 0.93, and unclamped headroom carried the axis to 1.09, which is axis
    # no dot could ever occupy. A dot at the very top draws over the edge instead
    # (`cliponaxis` above), rather than the axis growing to hold it.
    # Ranged over the whiskers and not only the dots (#175): an interval drawn past the
    # top of the frame would show a narrower claim than the dot actually carries, which
    # is the overclaim this ticket removes, inverted. Both bounds are already clamped to
    # the ends of the score, so this can only widen the frame as far as the scale goes.
    #
    # It is paid for in exactly the currency the paragraph above spends: the dots'
    # own span drops from 62-79% of the frame to 28-56% across the corpus years, 2026
    # being the worst, because the frame is set by the widest whisker on the chart and
    # that whisker belongs to the least-evidenced dot (a one-event archetype carries a
    # half-width near 0.48). So the squashing this range was written to avoid is partly
    # reintroduced here, knowingly, and the labels sit closer together for it. The
    # trade is taken because a clipped interval misstates the evidence while a crowded
    # one only reads worse, and because the strip under the share axis gives the reader a way
    # out of the crowding that no axis rule can give them out of a wrong bar.
    bounds = [b for cell in cells for b in (cell.mean_low, cell.mean_high)
              if b is not None]
    edges = [*scores, *(1 - b for b in bounds), 0.5]
    low, high = min(edges), max(edges)
    pad = 0.02 + (high - low) * 0.1
    fig.update_yaxes(
        tickformat=numfmt.SCORE_TICKFORMAT, autorange=False,
        range=[max(0.0, low - pad), min(1.0, high + pad * 2)],
    )
    # The reference line at 0.5: above it an archetype beat the middle of the field.
    # Unlabelled, as on the pilot charts; the caption above the plot says what crossing
    # it means, and this chart's headline is a count of dots against it.
    _midpoint_line(fig)
    return fig


def _archetype_timeline_caption(name_a: str, name_b: str | None, series: Series) -> str:
    """The timeline's headline, and the one thing the picture cannot say for itself.

    The countable claim first: the individual points are thin, so what a reader can
    quote is the count across the whole run. With two archetypes that is the win count
    over the events both were scored at ("finished better at 30 of 44 shared events"),
    the tally the shape of the band only suggests; with one it is the same count
    against the middle of the field, the 0.5 line the rest of the app already reads
    finishes against.

    That count is gated on :func:`beats_a_coin` before it is allowed to read as a lead
    (issue #175). Each point is the mean of a median of one scored deck, so under the
    null every event is a coin flip, and 102 of the 121 headlines this surface can print
    are splits a fair coin produces at least a tenth of the time. The count itself is
    printed either way, because it is a fact about the record; what the gate governs is
    whether the sentence gets to sound like a finding, and an ungated one carries "a
    split a coin could produce" in the same breath as the number. A tie needs no gate,
    since it already asserts no leader.

    Then one qualifier, and only one (§14, issue #156): the span. The tiles over this
    chart are the record's latest year alone (issue #332), so a reader who is not told
    otherwise will read this count as that year's. That a point is a mean of one to
    three scored decks lives in ``faq-archetype-timeline`` alone, and the shared-event
    restriction is already in the pair's own headline ("of 44 shared events").

    Under the caption rule since issue #332 (:func:`graph7ph.parts.caption`): a
    sentence in the text colour with the count set apart, the span a sentence of its
    own where it was a clause behind a middle dot, and the names escaped there.
    """
    # The same definition the tool floors on, so the denominator here is the count the
    # refusal would have named.
    comparable = comparable_points(series.cells, paired=name_b is not None)
    # A count that a fair coin produces is not a lead, and most of them are: the count
    # is printed either way (it is a fact) and only the reading is discounted (#175).
    hedge = ", a split a coin could produce"
    if name_b is None:
        # A lower norm is a better finish, so beating the middle of the field is a
        # mean under 0.5, the same reading the 0.5 line carries on every other chart.
        led = sum(1 for c in comparable if c.mean_norm_a < 0.5)
        headline = f"{name_a} beat the middle of the field at {{}} events"
        figure = f"{led} of {len(comparable)}"
        if not beats_a_coin(led, len(comparable)):
            headline += hedge
    else:
        # Compared at the values the chart plots, not at the raw means, so the headline
        # counts a bounded meeting to the side that was scored there. That is what the
        # record says (a bound is worse than every finish its event published, ADR
        # 0024), and it is what the reader is looking at. `comparable_points` admits a
        # point only where both sides draw, so neither value here is ever None.
        wins_a, wins_b, _ = _shared_finishes(series)
        leader, led = (name_a, wins_a) if wins_a >= wins_b else (name_b, wins_b)
        # A tie is a real answer, and naming one side the leader of a draw would not
        # be, so the two counts are stated instead. It asserts no leader, so there is
        # no lead for the coin to take away and it carries no hedge.
        if wins_a == wins_b:
            headline = (f"{name_a} and {name_b} each finished better at {{}} "
                        f"of {len(comparable)} shared events")
            figure = f"{wins_a}"
        else:
            headline = f"{leader} finished better at {{}} shared events"
            figure = f"{led} of {len(comparable)}"
            if not beats_a_coin(led, len(comparable)):
                headline += hedge
    caption = parts.caption(
        f"{headline}. Counted over every year in the data.", figure)
    # The bound's legend, a caption of its own rather than a second qualifier inside
    # the headline (§14 allows the headline one, and the span is it). Drawn only where a
    # caret is actually on the plot, so a legend never stands over a plot with nothing
    # to explain.
    if _has_bounded_point(series.cells):
        caption += parts.caption(f"{_BOUND_LEGEND}.")
    return caption


def _between_line_polys(points):
    """Polygons filling the gap between two lines, one per segment, split at crossings.

    ``points`` is a date-ordered list of ``(x, a, b)`` where ``a`` and ``b`` are the
    two lines' y at ``x``, either ``None`` for a value the source never scored. Yields
    ``(xs, ys, a_above)``: the region between the lines over one segment, with
    ``a_above`` True where line ``a`` is the upper edge. A segment with a null end on
    either line is skipped (the lines break there, so the fill does too, ADR 0013,
    never fabricating area over an unscored event); a segment where the lines cross is
    split at the crossing so each half carries the line above it there. A pure geometry
    seam so the crossing/gap cases can be tested without building a figure.
    """
    for (x0, a0, b0), (x1, a1, b1) in zip(points, points[1:]):
        if None in (a0, b0, a1, b1):
            continue
        d0, d1 = a0 - b0, a1 - b1
        if d0 == 0 and d1 == 0:
            continue
        if d0 * d1 < 0:  # the lines cross inside this segment: split at the crossing
            t = d0 / (d0 - d1)
            xc, yc = x0 + (x1 - x0) * t, a0 + (a1 - a0) * t
            yield [x0, xc, x0], [a0, yc, b0], d0 > 0
            yield [xc, x1, x1], [yc, a1, b1], d1 > 0
        else:  # one line stays above across the whole segment: a single trapezoid
            yield [x0, x1, x1, x0], [a0, a1, b1, b0], d0 + d1 > 0


def _band_traces(points, colour_a: str, colour_b: str) -> list[pgo.Scatter]:
    """The translucent band between two lines, as one trace per side that leads.

    ``points`` is :func:`_between_line_polys`'s input, and the geometry is entirely
    its; this turns the polygons it yields into traces. The band is tinted with the
    colour of whichever line sits higher, so the eye reads the size and the direction
    of the gap at a glance without decoding the two lines apart. Each side's polygons
    collect into one trace, their subpaths joined by a ``None`` gap so ``toself``
    closes each on its own: two fill traces at most, not one per segment. The caller
    adds them before its lines, so the markers and the dashed joins draw on top.
    """
    bands = {True: ([], []), False: ([], [])}  # a_above -> (xs, ys)
    for xs, ys, a_above in _between_line_polys(points):
        bx, by = bands[a_above]
        if bx:  # a None gap separates this polygon from the previous one
            bx.append(None)
            by.append(None)
        bx.extend(xs)
        by.extend(ys)
    return [
        pgo.Scatter(
            x=bx, y=by, fill="toself",
            fillcolor=_rgba(colour_a if a_above else colour_b, 0.18),
            mode="lines", line=dict(width=0),
            hoverinfo="skip", showlegend=False,
        )
        for a_above, (bx, by) in bands.items() if bx
    ]


def _style_timeline(fig: pgo.Figure, legend_title: str) -> None:
    """The chrome every finish timeline shares: the pair chart and the solo one.

    Both plot a finish per event, so both need the same things. (It also held the
    pilots' timeline to the archetype one, issue #151, until #422 took the pilots'
    away.) Only the legend's title differs, so it is passed in; the x axis is the
    caller's, since a pair spaces its events evenly (:func:`_event_axis`) and a solo
    timeline keeps the date.

    The 0-1 score (1 a win at the top), fixed to the full range so a small gap is not
    stretched, with the dotted 0.5 the landscape also carries, and the range
    strip under the x axis. The legend is a horizontal strip above
    the plot, not the shared styler's right-side default: an external right legend
    widens with the names in it and eats into the plot area.
    """
    # The axis states its own direction, as the performance and landscape charts do: a
    # bare "Finish" leaves a reader to guess whether the top of the plot is winning, and
    # this score is flipped from the raw placement so the guess is a coin toss.
    _style_trend_chart(fig, f"Finish ({_SCORE_DIRECTION})")
    # Room above the plot for the centred legend; the range strip seats itself below.
    # Set before the strip, not after: its depth is a share of the plot's own height,
    # which this margin takes from.
    fig.update_layout(margin=dict(t=48))
    # The range control (:func:`_range_strip`). The axis title stays under it, where
    # the chart library draws it, with no way offered to swap the two.
    _range_strip(fig)
    fig.update_yaxes(tickformat=numfmt.SCORE_TICKFORMAT, range=[0, 1], autorange=False)
    _midpoint_line(fig)
    fig.update_layout(legend=dict(
        title=legend_title, orientation="h",
        xanchor="center", x=0.5, yanchor="bottom", y=1.02,
    ))


# What a pair chart is sized against: the plot a phone leaves it (measured on the
# running page at 390px: 262 to 265), and the room an event and a year's name each
# need across it. A chart has one figure for every width, so what has to fit the
# narrowest is decided there.
_NARROW_PLOT = 260
_EVENT_ROOM = 10
_YEAR_NAME_ROOM = 34


# The page script that opens a pair chart too long for its plot on its latest events.
_FIT_EVENTS_JS = theme.fit_events_js(_EVENT_ROOM)


def _events_on_a_phone(events: int) -> int:
    """How many of a pair's events a phone shows at once: all of them, up to the
    number that fit at :data:`_EVENT_ROOM` each. The page script opens a narrow plot
    on that many of the latest (:func:`theme.fit_events_js`)."""
    return min(events, _NARROW_PLOT // _EVENT_ROOM)


def _pair_ring(colour: str, events: int) -> dict:
    """The ring the pair chart draws a point in, sized to how many events it holds.

    The pilot chart drew the shared 12px ring and the archetype chart a fixed 9, and a
    long rivalry overlapped either into a band over the lines it sat on (issue #335).
    A ring takes six tenths of the room an event has on a phone, and never more than
    the shared ring: a handful of meetings keep it, and twenty-six or more draw at 6px.
    Over the band, so the fill is transparent (:func:`_observation_marker`). The
    outline thins with the ring, since 2px all but fills a small one.
    """
    ring = _observation_marker(colour, over_fill=True)
    size = min(ring["size"], round(0.6 * _NARROW_PLOT / _events_on_a_phone(events)))
    width = 2 if size >= 8 else 1.5
    return {**ring, "size": size, "line": dict(width=width, color=colour)}


def _event_axis(fig: pgo.Figure, cells: list) -> None:
    """A pair chart's x axis: its shared events evenly spaced, oldest first (#335).

    On a date axis the seasons the format was busiest pack their events together:
    Grixis and Walks share 84, 42 of them in the ten months of 2026 on record, and
    that half of the chart was a scribble. Evenly spaced, every meeting gets the same
    room, and the date moves to the hover. What the axis still says about time is the
    year: each is named at the middle of its run, with a rule where one gives way to
    the next. A year whose run is too short for its name at phone width keeps the
    rule alone, since the chart library turns every name on its side once two collide.

    The figure states how many events it holds (``layout.meta``), which is what the
    page script reads to open a narrow plot on the latest that fit.
    """
    room = _NARROW_PLOT / _events_on_a_phone(len(cells))
    # Three quarters of an event's room past each end, so the first and last rings
    # clear the axis.
    whole = [-0.75, len(cells) - 0.25]
    runs: dict[int, list[int]] = {}
    for at, cell in enumerate(cells):
        runs.setdefault(cell.date.year, []).append(at)
    named = {year: run for year, run in runs.items()
             if len(run) * room >= _YEAR_NAME_ROOM}
    fig.update_xaxes(
        title="Shared events, oldest to newest", type="linear", categoryorder=None,
        autorange=False, range=whole,
        # The strip spans every event whatever the plot opens on: stated, since it
        # is also what the page script reads the whole run from.
        rangeslider=dict(range=whole),
        tickmode="array",
        tickvals=[(run[0] + run[-1]) / 2 for run in named.values()],
        ticktext=[str(year) for year in named],
        showgrid=False,
    )
    for run in list(runs.values())[1:]:
        fig.add_vline(x=run[0] - 0.5, line=dict(color=_GRID, width=1))
    fig.update_layout(meta=dict(events=len(cells)))


def _style_rivalry_chart(fig: pgo.Figure, legend_title: str, cells: list) -> None:
    """The chrome the two pair charts share (pilots, and archetypes), over ``cells``.

    :func:`_style_timeline`'s, on :func:`_event_axis`. The score axis runs a little
    past each end: a pair's lines are clipped to the plot, since a sliced run would
    otherwise draw its joins out over the axis title, and a win or a last place has to
    keep its whole ring inside it.
    """
    _style_timeline(fig, legend_title)
    _event_axis(fig, cells)
    fig.update_yaxes(range=[-0.03, 1.03], tick0=0, dtick=0.2, zeroline=False)


def _has_bounded_point(cells) -> bool:
    """Whether any point on this series is drawn at a bound, so its legend line is owed.

    Asks the cell what it draws rather than testing ``bound_a is not None`` directly, so
    the legend can never claim a caret the figure did not draw: a bound is carried on a
    cell whenever the event allows one, and drawn only where the other side has a
    finish. Both rivalry cells answer ``drawn()``, so this needs to know neither which
    chart it is serving nor what its fields are called.

    It took a ``sides`` callback for as long as it re-derived the answer, and that was a
    seam things drifted through: the caption pulled four raw values off a cell and
    re-applied the rule with no idea whether the figure had drawn a b side at all, which
    is how 12 solo timelines came to offer a legend for a caret nobody could see.
    """
    return any(is_bound for c in cells for _, is_bound in c.drawn())


# The ring a solo timeline draws its points in: smaller and finer than the shared
# observation ring, which overlaps into a band at a point per event.
_SOLO_RING = 7


def _solo_timeline_figure(name: str, series: Series) -> pgo.Figure:
    """One archetype's events as points against the 0.5 line (issue #335).

    A point per event the archetype attended, on the registration-date x and the
    flipped 0-to-1 finish the pair chart reads. Nothing joins the points and nothing
    is filled under them. It was a dashed line filled down to zero, and zero is not
    what a finish is read against: the reference is the 0.5 line, the one the caption
    over this chart counts against. The join went with the fill, since a point is a
    mean of one to three decks and the line between two of them drew a movement ADR
    0013 could not tell from shuffled data. For the same reason no smoothed or trend
    line stands in for it.

    An event that scored none of the archetype's decks draws no point (ADR 0013), and a
    solo timeline draws no bound (ADR 0024 keeps it out of scope).
    """
    cells = sorted(series.cells, key=lambda c: c.date)
    colour = palette.CATEGORICAL[0]
    fig = pgo.Figure()
    fig.add_trace(pgo.Scatter(
        x=[c.date for c in cells],
        y=[None if c.mean_norm_a is None else 1 - c.mean_norm_a for c in cells],
        customdata=[_bounded_readout(c.mean_norm_a, False, f"{c.decks_a} decks")
                    for c in cells],
        name=name,
        mode="markers",
        # Smaller than the shared ring, which overlaps into a band at an event a
        # point. On the bare surface, so it keeps the opaque fill that lets one
        # point cover another.
        marker={**_observation_marker(colour), "size": _SOLO_RING,
                "line": dict(width=1.5, color=colour)},
        cliponaxis=False,
        hovertemplate=(
            f"%{{x|%d %b %Y}} · {name} · %{{customdata[0]}} · "
            "%{customdata[1]}<extra></extra>"
        ),
    ))
    _style_timeline(fig, "Archetype")
    # A registration-date x-axis (ADR 0013), not the category-Year axis the shared
    # styler sets: this plot spans the whole record, and two events in one year must
    # not share an x.
    fig.update_xaxes(
        title="Registration date", type="date", categoryorder=None, autorange=True,
    )
    return fig


def _archetype_timeline_figure(
    name_a: str, name_b: str | None, series: Series
) -> pgo.Figure:
    """One archetype's finish over time, or two archetypes' over their shared events.

    Two archetypes draw the head-to-head's form at archetype scale, over the same
    evenly spaced events (:func:`_event_axis`) and the same flipped 0-to-1 finish (1 a
    win), so the two read alike: the points are the data, the thin dashed line only
    joins them, a dotted 0.5 marks the middle of the field, and a range strip under
    the axis slices the events client-side. The band between the lines is tinted
    toward whoever is ahead, built by the same :func:`_between_line_polys` geometry.
    It carries through an event one side was not scored at where the record bounds
    that side's finish, the bound being the smallest gap the record allows
    (:func:`drawn_finish`, ADR 0024), and breaks where nothing bounds it. One
    archetype is :func:`_solo_timeline_figure`'s: its events as points, joined by
    nothing.

    What differs from the pilot chart is what a point rests on. A pilot brings one deck
    to an event, so its point is one real result; an archetype brings several, so this
    point is their mean, and usually a mean of very few (typically one to three ranked
    decks). The deck count rides the hover and the caption, not the marker: sizing the
    rings by it (as the year charts do, #151) cost more than it bought here, because this
    plot draws one point per *event* rather than per year, so a busy pair puts hundreds of
    rings of a dozen sizes on one axis and the lines stop being followable. The year
    charts keep :func:`_confidence_size`: a handful of points a year apart carry a size
    channel; sixty overlapping ones cannot.
    """
    if name_b is None:
        return _solo_timeline_figure(name_a, series)
    cells = sorted(series.cells, key=lambda c: c.date)
    colour_a, colour_b = palette.CATEGORICAL[0], palette.CATEGORICAL[1]
    fig = pgo.Figure()

    def flip(norm):
        return None if norm is None else 1 - norm

    # Each side's plotted finish: its own mean, or the best it could have finished at an
    # event that scored none of its decks (ADR 0024).
    drawn_a = [c.drawn()[0] for c in cells]
    drawn_b = [c.drawn()[1] for c in cells]

    # The band first, so the markers and the dashed joins draw over it. Drawn off the
    # bounded values, so the band spans a bounded point rather than breaking over it:
    # at the bound the gap it shows is the smallest the record allows.
    fig.add_traces(_band_traces(
        [(at, flip(na), flip(nb))
         for at, ((na, _), (nb, _)) in enumerate(zip(drawn_a, drawn_b))],
        colour_a, colour_b,
    ))

    sides = [("a", name_a, colour_a, drawn_a, [c.decks_a for c in cells]),
             ("b", name_b, colour_b, drawn_b, [c.decks_b for c in cells])]
    for group, name, colour, values, deck_counts in sides:
        ring = _pair_ring(colour, len(cells))
        symbols = _bound_symbols(values)
        # A first-point bound would become the legend swatch; the pin below carries
        # the legend entry in that case (:func:`_swatch_pin`, issue #216).
        pinned = symbols[0] == _BOUND_SYMBOL
        fig.add_trace(pgo.Scatter(
            # Evenly spaced in date order (:func:`_event_axis`); the date is the hover's.
            x=list(range(len(cells))),
            text=[f"{c.date:%d %b %Y}" for c in cells],
            y=[flip(norm) for norm, _ in values],
            # The deck count rides the hover on a real mean; a bounded point has no
            # scored deck to count, so it says what it is instead of printing "0 decks".
            customdata=[_bounded_readout(norm, is_bound, f"{decks} decks",
                                         imputed=cell.field_imputed is not None)
                        for (norm, is_bound), decks, cell
                        in zip(values, deck_counts, cells)],
            name=name,
            legendgroup=group if pinned else None,
            showlegend=not pinned,
            mode="lines+markers",
            line=dict(width=1, dash="dash", color=colour),
            marker={**ring, "symbol": symbols,
                    "size": _bound_sizes(values, ring["size"])},
            hovertemplate=(
                f"%{{text}} · {name} · %{{customdata[0]}} · "
                "%{customdata[1]}<extra></extra>"
            ),
        ))
        if pinned:
            fig.add_trace(_swatch_pin(name, group, colour, ring))
    # The event axis, range strip, 0-1 score, 0.5 reference and legend strip.
    _style_rivalry_chart(fig, "Archetype", cells)
    return fig


def build_app(artifact: Path) -> gr.Blocks:
    # The Database is shared and each request opens its own Connection over
    # Gradio's worker threads. That per-request Connection sidesteps the question
    # of whether one Connection may be shared across those threads, which this
    # repo cannot answer and which four earlier passes at this comment answered
    # anyway, each time wrongly (#73).
    #
    # What is actually readable on 0.18.2: the compiled pybind module ships, so
    # `Connection.execute` always takes the pybind path into
    # `_execute_with_pybind` and the C-API branch is dead code in this
    # deployment (every previous wrong citation pointed there). Within
    # `_execute_with_pybind`, a parameterized query holds
    # `_prepared_cache_lock` across prepare and execute; a parameterless query
    # calls through with no Python-level lock. The app runs both. What the C++
    # underneath does is not readable from this repo, since only the compiled
    # module ships, so it was not established.
    #
    # Read-only lets several readers (and a separate build process) share the
    # file. The artifact is the bundle directory; the database sits inside it
    # (issue #47).
    db = open_database(artifact, read_only=True)
    catalogue = ladybug.Connection(db)

    # Every search field's placeholder, by the field's element id. Gradio's dropdown
    # takes no placeholder, so the page's script writes them in once it has loaded
    # (`theme.placeholders_js`, wired at the foot of the page).
    placeholders: dict[str, str] = {}

    def search(elem_id: str, noun: str, **kwargs) -> tuple[gr.Dropdown, gr.Row]:
        """A clearable dropdown over a catalogue, which says so while it is empty."""
        placeholders[elem_id] = _search_placeholder(len(kwargs["choices"]), noun)
        return _clearable(elem_id=elem_id, **kwargs)
    pilots = _own_name_first(_distinguish(pilot_catalogue(catalogue)))
    # Most run first (#326), so the open list leads with the cards a reader is likeliest
    # to want; the sort is stable, so cards in as many decks keep the catalogue's name
    # order.
    card_decks = card_deck_counts(catalogue)
    by_decks = _distinguish(sorted(
        card_catalogue(catalogue), key=lambda card: -card_decks[card[1]]
    ))
    cards = _own_name_first(by_decks)
    # The cards the Cards tab offers as one-click examples (#328): the ones in the
    # most decks, lands left out. The cards in the most decks of all are the fetch
    # lands, and three of those would be one example three times. Read off the list
    # before a name is moved ahead of the longer names that hold it, which is an
    # order for typing and would offer "Scald" for standing ahead of "Scalding Tarn".
    lands = land_cards(catalogue)
    example_cards = [pair for pair in by_decks if pair[1] not in lands][:_EXAMPLE_CARDS]

    # Key -> display label, for the callbacks that name an entity in a chart title
    # or a note. Both keyed off the full catalogue: since #119 one shared subject
    # dropdown per tab feeds every view (the full pilot/card list), so a label
    # lookup must cover every entity the dropdown offers, not a per-view subset.
    pilot_labels = {key: label for label, key in pilots}
    card_names = {canon: label for label, canon in cards}

    # The meta-share matrix, read once (a static, read-only graph): Metagame's list,
    # an archetype's share chart and its tiles are each read off it. The tool returns
    # every archetype and every year (ADR 0013); what is listed or drawn is the app's.
    trend_series = run_series(catalogue, MetaShareOverTime())

    # The latest year the record holds a deck in, read from the data so it follows the
    # graph forward rather than being pinned.
    latest_year = latest_deck_year(trend_series)

    # That year's landscape, read once: an archetype's page states its cell of it in
    # tiles (#332). None for a graph with no archetype deck, and for a year too thin
    # to place on a landscape, where there is no finish to state.
    try:
        latest_landscape = (run_series(catalogue, ArchetypeLandscape(latest_year))
                            if latest_year else None)
    except NotEnoughHistory:
        latest_landscape = None

    # The events each archetype was played at that year, read once: two archetypes'
    # head states them side by side (#340).
    events_played, year_events = (archetype_events_played(catalogue, latest_year)
                                  if latest_year else ({}, 0))
    # Each archetype's best recent deck, which the Meta share table and an
    # archetype's page link (#430). The same for every visitor, so read once here.
    best_decks = deck_examples(catalogue)

    # Every year the graph holds, newest first: the landscape's year selector's
    # choices and its default. Read off the meta-share matrix already in hand, which is
    # rectangular over every year with decks, so the selector costs no query of its own.
    # Empty only for a graph with no archetype at all, which still has to build (a
    # deckless artifact and one whose decks carry no engine tag both build today), so
    # the default year is optional the way `latest_deck_year` is for the list.
    corpus_years = sorted({c.year for c in trend_series.cells}, reverse=True)
    latest_landscape_year = corpus_years[0] if corpus_years else None

    def _landscape_view(year: int):
        # The landscape's heading, figure, and refusal note for one year, as plain
        # values rather than `gr.update`s, so the card can be drawn at build time
        # from the same code path the year selector re-draws through (a Plotly
        # aggregate needs no Draw button). Exactly one of the figure and the note is
        # ever set.
        try:
            series = run_series(ladybug.Connection(db), ArchetypeLandscape(year))
        except NotEnoughHistory as e:
            # One short line in the app's voice (#114, §14), phrased from the count
            # the refusal carries, so a year with a couple of archetypes reads
            # differently from a year with none.
            had = ("no archetype" if not e.found
                   else f"only {e.found} archetype" + ("" if e.found == 1 else "s"))
            return None, None, f"{year} has {had} with a finish to place on a landscape."
        drawn = _landscape_top(series, _LANDSCAPE_TOP_N)
        return (
            _chart_heading(
                "Metagame landscape",
                # The corpus's latest year is the year still filling: a snapshot cannot
                # hold decks from after it was taken, so its newest year is partial
                # unless the snapshot happened to land on a 31 December. Read off the
                # data rather than a calendar, so it follows the graph forward.
                caption_html=_landscape_caption(
                    series, drawn, _LANDSCAPE_TOP_N,
                    in_progress=year == latest_landscape_year,
                ),
            ),
            _landscape_figure(drawn),
            None,
        )

    def landscape_drawing():
        """The landscape card as the running line while its query runs (§8).

        The year dropdown has no Draw button to carry the running state, so it speaks
        here, in the note line the tab's refusals already use. The old figure is taken
        down rather than left sitting under a spinner: a stale plot beside a new year in
        the control reads as the answer to the new year, which is the very thing #114's
        running state exists to prevent.
        """
        return (
            gr.update(visible=False),                               # heading
            gr.update(visible=False),                               # plot
            gr.update(value=DRAWING_LABEL, visible=True),           # note
        )

    def draw_landscape(year):
        heading, fig, note = _landscape_view(int(year))
        return (
            gr.update(value=heading, visible=heading is not None),
            gr.update(value=fig, visible=fig is not None),
            gr.update(value=note, visible=note is not None),
        )

    # The Archetypes picker's catalogue, offering every archetype that can draw a
    # finishes line (137 of 143 today) with its count in the label: the page is the
    # escape hatch for everything the landscape's top 25 hides, so the offer is
    # filtered by drawability alone. `_distinguish` still runs over the finished
    # labels, since two archetypes can share a display name and would then share a
    # label even with the count on it.
    drawable_archetypes = archetypes_with_history(catalogue)
    # Listed by the count each label carries, most events first (#326); the sort is
    # stable, so archetypes with as many events keep the name order they came in.
    by_events = sorted(drawable_archetypes, key=lambda row: -row[2])
    timeline_archetypes = _own_name_first(
        _distinguish([
            (f"{name} ({events} events)", tag) for name, tag, events in by_events
        ]),
        names=[name for name, _, _ in by_events],
    )
    # The names the headline and the legend use: the plain display name, suffixed
    # with the tag only where two archetypes share one, exactly as the pilot labels
    # are built. Not the dropdown label, which carries the event count as well and
    # would read as "Grixis (12 events) finished better at ..." in a sentence.
    timeline_labels = dict(reversed(pair) for pair in _distinguish(
        [(name, tag) for name, tag, _ in drawable_archetypes]
    ))

    # The archetypes the Archetypes tab offers as one-click examples (#340).
    example_archetypes = _example_archetypes(trend_series, timeline_labels)
    # The whole a card's count of archetypes running it is read against (#340).
    archetype_total = archetypes_on_record(catalogue)

    # What has a page, by the key its picker draws it from: what a name on any page
    # links to (#333).
    pages = Pages(pilot_labels, card_names, timeline_labels)
    # The events a pilot's Finishes chart draws as diamonds: the same for every
    # pilot, so read once here and not on each draw.
    majors = frozenset(major_events(catalogue))
    # The major events each pilot holds, and how many are recent: what the head of
    # a pilot the leaderboard does not rank states (#412). Read once, as the
    # leaderboard is.
    held = majors_held(catalogue)

    def draw_archetype_page(a: str | None, b: str | None):
        # One pick draws the whole page (#332): the head with its four tiles, the
        # archetype's share over time and its finishes over time. Returns the head,
        # the results stack, the share card's heading and plot, and the finishes
        # card's heading, plot and note. With nothing picked the head and the stack
        # hide, and the panel above is the whole surface, as on Cards and Pilots.
        hide = gr.update(visible=False)
        if not a:
            return (hide, hide, *[gr.update()] * 5)
        # A second archetype equal to the first is that archetype alone, as the
        # adoption chart's second card is, rather than one line drawn twice.
        second = b if b and b != a else None
        name = timeline_labels[a]
        name_b = timeline_labels[second] if second else None
        # What the pair's head states of the meetings: the timeline where it drew,
        # and where it was refused the events the two do share.
        pair_finishes, events_met = None, 0
        try:
            # Alone this never refuses: the picker offers only archetypes it can
            # draw (`archetypes_with_history`). A pair can.
            finishes = run_series(ladybug.Connection(db), ArchetypeTimeline(a, second))
        except NotEnoughHistory as e:
            # One short line in the app's voice (#114, §14), phrased from the count the
            # refusal carries. Refusal is a common path for a pair, not an edge case
            # (the median pair of the 105 best-covered archetypes shares 4 events and a
            # fifth share one or none), so it has to read as an answer about the two
            # archetypes rather than as a failure. It takes the finishes card alone:
            # the head and the share chart need no shared event.
            met = ("were never both placed at the same event" if not e.found
                   else f"were both placed at only {e.found} event"
                        + ("s" if e.found > 1 else ""))
            finishes_card = (hide, hide, gr.update(
                value=f"{name} and {name_b} {met}, so there is no run to compare.",
                visible=True))
            events_met = e.found
        else:
            pair_finishes = finishes
            finishes_card = (
                gr.update(
                    value=_chart_heading(
                        "Finishes over time",
                        caption_html=_archetype_timeline_caption(name, name_b, finishes)),
                    visible=True,
                ),
                gr.update(value=_archetype_timeline_figure(name, name_b, finishes),
                          visible=True),
                hide,
            )
        drawn = [a, second] if second else [a]
        if second:
            # Two archetypes: the page is the comparison, so its head is too (#340),
            # as two cards' is. One archetype's head is its own, as it was.
            head = parts.page_head(
                parts.Markup(f"{_with_example(name, best_decks.get(a))} vs "
                             f"{_with_example(name_b, best_decks.get(second))}"),
                f"Two archetypes, compared in {latest_year} and over the events both "
                "were placed at.",
                _archetype_pair_tiles([(a, name), (second, name_b)], trend_series,
                                      latest_landscape, events_played, pair_finishes,
                                      events_met))
        else:
            head = parts.page_head(_with_example(name, best_decks.get(a)),
                                   _archetype_descriptor(a, trend_series),
                                   _archetype_tiles(a, trend_series, latest_landscape,
                                                    events_played.get(a, 0), year_events))
        return (
            gr.update(value=head, visible=True),
            gr.update(visible=True),
            gr.update(value=_chart_heading("Share over time")),
            # The meta-share chart of this page's archetypes, in the palette's first
            # two hues in pick order: the ones the finishes chart under it draws the
            # same archetypes in.
            gr.update(value=_trend_figure(trend_series, drawn)),
            *finishes_card,
        )

    # Adoption is per-card, so it is run on demand (a fresh Connection like
    # `run_graph`) rather than precomputed like the whole meta matrix. It is the same
    # trend in both card views (#126): Card overview draws the subject alone scoped to
    # a board, Co-occurrence draws the subject plus the co-occurrence pair's second
    # card, board-agnostic (board is None, no board qualifier reaches the plot).
    def adoption_series(subject: str, second: str | None, board: str | None):
        # Each card's adoption, by display name, the subject first. Read once per
        # draw and handed to the chart and to the tiles (#329), so the two are one
        # reading. `board or None` collapses the either-board reading ("") and the
        # board-agnostic sentinel (None) to the same unfiltered count over both boards.
        conn = ladybug.Connection(db)
        return [
            (card_names[canon], run_series(conn, CardAdoptionOverTime(canon, board or None)))
            for canon in _adoption_cards(subject, second)
        ]

    def draw_adoption(series: list[tuple[str, Series]]):
        # Returns the heading, the plot, and a refusal note. With no card picked the
        # whole results stack is hidden by the view callback, so this simply hides its
        # three parts; a drawn result fills the heading and plot.
        if not series:
            hide = gr.update(visible=False)
            return hide, hide, hide
        return (
            gr.update(
                # No caption: the board is stated once, in the page head (#425).
                value=_chart_heading("Adoption over time"),
                visible=True,
            ),
            gr.update(value=_adoption_figure(series), visible=True),
            gr.update(visible=False),
        )

    # The race is field-wide, so it is computed once here rather than behind a
    # callback: one query at startup, and the tab below is what it produced. Exactly
    # one of the table and the note is ever set.
    race_standing: dict[str, RaceCell] = {}
    race_did: dict[str, AtMajors] = {}
    try:
        race = run_series(catalogue, PlayerLeaderboard())
    except NotEnoughHistory as e:
        # One short line in the app's voice (#114, §14), phrased from the count the
        # refusal carries, so a graph one contender short reads differently from one
        # holding no major at all.
        race_note = (
            "No pilot has" if not e.found
            else f"Only {e.found} pilot has" if e.found == 1
            else f"Only {e.found} pilots have"
        ) + " enough major events to rank here yet."
    else:
        race_note = None
        # Each contender's own cell, by pilot and in standing order: what the
        # standings list, and what a pilot's head states their rank and its range
        # from (#412), so the page and this tab cannot disagree. Every cell of a
        # pilot carries the same career standing.
        race_standing = {cell.pilot: cell for cell in race.cells}
        # What each ranked player did at the major events (#417), off the record
        # their own page is drawn from. Read once, for all of them: a player past
        # the table's cut is drawn when found, and a find reads nothing.
        race_did = {pilot: _at_majors(pilot_record(catalogue, pilot), majors)
                    for pilot in race_standing}

    def find_players(found: list[str] | None) -> str:
        # The standings with the pilots the finder holds (#417), drawn from what
        # was worked out above. The keys arrive from the browser: one the record
        # does not hold names nobody, and the finder's own limit is held here too.
        return _leaderboard_html(
            race_standing, pilot_labels, race_did, _LEADERBOARD_ROWS, pages,
            found=[pilot for pilot in found or [] if pilot in pilot_labels][:_FIND_LIMIT],
            held=held)

    race_table = find_players(None) if race_standing else None
    race_head = _standings_head(len(race_standing), _LEADERBOARD_ROWS, len(pilot_labels))

    def graph_card(view: str, values: dict, subgraph: Subgraph) -> str:
        # A query's result as its insight card. Apart from `run_graph` so a view that
        # also states the result in tiles or a table (#329) runs the query once and
        # hands the one subgraph to both. The graph and chart pipelines stay separate:
        # this renders a subgraph, never a Series (ADR 0013).
        #
        # A result too big to draw refuses with its own node count and narrowing
        # hints, so it carries no page-type header (#110).
        plan = assess(subgraph)
        if not plan.render:
            return _refine_alert(plan)
        # A drawn or empty result is framed as an insight-card head before it is shown
        # (#110/#132): the plot type as the title and what the picture holds as the
        # caption, so no result is left as an unlabelled graph. The subject is stated
        # once above the cards (§14), sourced from the view callback.
        if not subgraph.nodes:
            # The gem view has no filters to blame an empty result on: it is the whole
            # format, and empty means no card in it cleared the bar.
            return parts.card_head(_PLOT_LABELS[view]) + _state_message(
                "No card in the format clears the bar yet."
                if view == "meta_gems" else "No matches for these filters."
            )
        # A deck's facts in the panel are its row of the record, read here for
        # every deck the graph draws.
        deck_ids = [node.id.removeprefix("deck:") for node in subgraph.nodes
                    if node.kind == "Deck"]
        decks = deck_records(ladybug.Connection(db), deck_ids) if deck_ids else {}
        return _drawn_card(view, values, subgraph, decks, pages)

    def run_graph(view: str, values: dict) -> str:
        # A graph view hands its view id and the values it surfaces; _spec turns them
        # into a query, or None (returns the prompt) until the subject is picked.
        spec = _spec(view, values)
        if spec is None:
            return _PROMPT
        return graph_card(view, values, run_query(ladybug.Connection(db), spec))

    with gr.Blocks(
        # The tab is the one place the name is read at a glance and truncated hard, so
        # it takes the short form while the share card keeps the full one. A tab strip
        # shows a few characters: "7PH Graph" survives that, "7 Point Highlander Graph"
        # arrives as "7 Point High...". The page's header takes the short form too
        # (#327), for the room it leaves the tabs beside it.
        title=theme.TAB_TITLE,
    ) as demo:
        # One slim row over every tab (issue #327): the mark and the short name, the
        # tab strip, and how fresh the data is. It replaces a full-width title, the
        # strip under it and a heading under that repeating the open tab's label.
        cov, built = coverage(catalogue), built_at(artifact)
        _masthead(cov, built)

        # The app is organised by subject (issue #119), and since #126 each subject
        # tab collapses to two views, one pick per view rendering all of that view's
        # plots stacked (graph(s) first, then trend). All controls sit in one raised
        # panel above the results (§13), on one row since #328; each view's own
        # controls toggle with the picker, so none is ever stranded below a plot.
        # Each plot renders in its own bounded insight card (§12). The graph and trend
        # pipelines stay separate under the hood (ADR 0013); only the presentation is
        # combined.

        # The site opens on Community (#346): the title, then the community's own
        # numbers, which no other tab shows, and a doorway to each content tab. Everything on it is read from the
        # figures file sealed beside this graph, the FAQ's source too (#264), so the
        # page shows what the bundle holds and the app counts none of it. Its charts
        # are drawn by its own script, and the chart library is not asked for until
        # a tab that needs it is opened.
        figures = json.loads(figures_path(artifact).read_text())
        with gr.Tab("Community"):
            gr.HTML(community.page(figures["community"]), js_on_load=community.SCRIPT,
                    elem_id="community", padding=False)

        # The pilots' two tabs come straight after Community (#394). Pilots are the
        # priority reader (167 of the 262 draws in the app's own record, 2026-11-17 to
        # 2026-12-13, were pilot views), and sixth and seventh of eight put both tabs
        # off a phone's screen.
        with gr.Tab("Pilots"):
            gr.Markdown(
                "Explore any pilot's decks, rivalries, and placements over time.",
                elem_classes="t-lede",
            )
            # Above the picker, not below the plots: this is the tab where a reader
            # types a name in, and the person whose name it is should meet the offer
            # before the graph rather than after it.
            _privacy_line()
            pilots_default = next(iter(_PILOTS_TAB))
            po_default = pilots_default == "pilot_overview"
            h2h_default = pilots_default == "pilot_head_to_head"

            # §13 control panel: subject, view, and every plot-affecting control in one
            # raised surface above the results. The results below open empty rather than
            # as duplicated prompt cards (§14), and no control carries a "pick and Draw"
            # sentence. The second pilot and the head-to-head's Draw toggle with the
            # picker (`toggle_pilots_view`).
            with gr.Group(elem_classes="control-panel"):
                pilot, _ = search(
                    "pilot-search", "pilots",
                    choices=pilots, label="Pilot", value=None,
                    elem_classes="primary-control",
                )
                pilots_view = gr.Radio(
                    choices=_picker(_PILOTS_TAB), value=pilots_default, label="View",
                )
                h2h_pilot_b, h2h_pilot_b_row = search(
                    "second-pilot-search", "pilots",
                    choices=pilots, value=None, label="Second pilot (required)",
                    visible=h2h_default,
                )
                # The one Draw left (#328): a rivalry needs two pilots, so picking the
                # first cannot draw it. It takes no press until both are chosen.
                h2h_go = gr.Button(
                    DRAW_LABEL, variant="primary", visible=h2h_default, interactive=False,
                )

            # The running state of a pick, as on Cards.
            pilots_running = gr.HTML(
                _state_message(DRAWING_LABEL), visible=False, padding=False,
            )

            # Pilot overview: one pilot, their Finishes card (#411) and, for a pilot
            # with an archetype at three events or more, their Specialisation card
            # (#419), each in its own insight card. The results stack is hidden until
            # a pilot is picked, so the view opens as controls over empty ground rather
            # than a row of duplicated empty-prompt cards. The page head (#329) sits
            # above the stack.
            with gr.Group(
                visible=po_default, elem_classes="view-body", elem_id="pilot-overview",
            ) as g_pilot_overview:
                po_head = gr.HTML(visible=False, padding=False)
                with gr.Group(visible=False, elem_classes="results-stack") as po_results:
                    # The card's own script answers a click on a dot or on a step
                    # (`theme.FINISHES_JS`), so a selection asks the app nothing.
                    with gr.Group(elem_classes="insight-card"):
                        po_finishes_out = gr.HTML(padding=False, js_on_load=theme.FINISHES_JS)
                    # The card's own script lights a segment, its row and its dots
                    # in the chart above (`theme.specialisation_js`). The card is
                    # shown only for a pilot who gets one.
                    with gr.Group(elem_classes="insight-card", visible=False) as po_spec_card:
                        po_spec_out = gr.HTML(
                            padding=False,
                            js_on_load=theme.specialisation_js(_FINISHES_HUES))

            # Head-to-head: two pilots, the second required (#422): the subject line,
            # a head of the two pilots' boxes, a card of the events both entered and,
            # from three of them, a card of the running count (#433).
            with gr.Group(
                visible=h2h_default, elem_classes="view-body", elem_id="pilot-head-to-head",
            ) as g_pilot_head_to_head:
                h2h_subject = gr.HTML(visible=False, padding=True)
                with gr.Group(visible=False, elem_classes="results-stack") as h2h_results:
                    h2h_head = gr.HTML(visible=False, padding=False, elem_classes="pair-head")
                    # The card's own script answers a click on a dot or on a step
                    # (`theme.HEAD_TO_HEAD_JS`), so a selection asks the app nothing.
                    with gr.Group(elem_classes="insight-card"):
                        h2h_out = gr.HTML(padding=False, js_on_load=theme.HEAD_TO_HEAD_JS)
                    # Nothing on it is clicked, so it takes no script.
                    with gr.Group(elem_classes="insight-card", visible=False) as h2h_count_card:
                        h2h_count = gr.HTML(padding=False)

            def leaderboard_box(p: str) -> parts.Lead:
                # A pilot's box on the player leaderboard (#412), read off the
                # leaderboard worked out at startup: the same on their own page and
                # in a head-to-head (#422).
                return _leaderboard_box(race_standing.get(p), len(race_standing),
                                        held.get(p, (0, 0)))

            def draw_pilot_overview(p: str):
                # One pick draws all the page's parts off the pilot's record. The
                # results stack shows only when a pilot is picked (§14); with none
                # the stack stays hidden and the panel above is the whole surface.
                if not p:
                    hide = gr.update(visible=False)
                    return hide, hide, gr.update(), gr.update(), gr.update()
                conn = ladybug.Connection(db)
                record = pilot_record(conn, p)
                # The head (#412): the leaderboard's box for every pilot, read off
                # the leaderboard worked out at startup, and the boxes for a pilot
                # with a chart. With one or two events each box would only repeat
                # the event blocks under it.
                charted = len(record) >= _FINISHES_CHART_FLOOR
                head = parts.page_head(
                    pilot_labels[p], _pilot_descriptor(record),
                    _pilot_tiles(record, cov.events, pages) if charted else (),
                    leaderboard_box(p),
                )
                return (
                    gr.update(value=head, visible=True),
                    gr.update(visible=True),
                    gr.update(value=_finishes_card(record, pages, majors)),
                    gr.update(visible=_has_specialisation(record)),
                    gr.update(value=_specialisation_card(
                        record, pilot_classes(conn, p), pages)),
                )

            def draw_head_to_head_view(a: str, b: str):
                # One Draw draws the pair (#422). A missing pair keeps the stack
                # hidden; the same pilot twice shows the stack with one message and
                # no subject line; any other pair is named once above its head and
                # its card. A pair who never met have no head. The running count
                # (#433) is drawn only for a pair the Finishes card charts.
                hide = gr.update(visible=False)
                if not a or not b:
                    return hide, hide, hide, gr.update(), hide, gr.update()
                if a == b:
                    return (hide, gr.update(visible=True), hide, gr.update(
                        value=_state_message("Pick two different pilots to compare.")),
                        hide, gr.update())
                conn = ladybug.Connection(db)
                labels = (pilot_labels[a], pilot_labels[b])
                records = (pilot_record(conn, a), pilot_record(conn, b))
                head, card = _head_to_head(
                    ((a, labels[0]), (b, labels[1])), records,
                    (leaderboard_box(a), leaderboard_box(b)), pages, majors)
                count = _running_count_card(_shared_events(records), labels)
                subject = _subject_line("Head-to-head", *labels)
                return (gr.update(value=subject, visible=True), gr.update(visible=True),
                        gr.update(value=head, visible=bool(head)), gr.update(value=card),
                        gr.update(visible=bool(count)), gr.update(value=count))

            po_outputs = [po_head, po_results, po_finishes_out, po_spec_card, po_spec_out]

            def pilots_drawing(view, a, b):
                # The step ahead of every draw, as on Cards: the running line (only
                # where the pick itself draws, which is the overview), the drawn stacks
                # taken down so a stale answer never sits under changed controls, and
                # the head-to-head's Draw open only once it has both its pilots.
                hide = gr.update(visible=False)
                return [
                    gr.update(visible=view == "pilot_overview" and bool(a)),
                    gr.update(interactive=bool(a and b)),
                    hide, hide, hide, hide,
                ]

            def draw_pilots(view, p):
                # A pick draws the overview (#328). The head-to-head waits for its
                # Draw, since one pilot is half of what it asks for.
                if view != "pilot_overview":
                    return [gr.update()] * len(po_outputs)
                return draw_pilot_overview(p)

            def toggle_pilots_view(v):
                # The picker swaps the view: its own controls (head-to-head's second
                # pilot and its Draw) and its cards show; the other view's hide.
                is_ov = v == "pilot_overview"
                is_h2h = v == "pilot_head_to_head"
                return [
                    gr.update(visible=is_h2h),  # h2h_pilot_b_row
                    gr.update(visible=is_h2h),  # h2h_go
                    gr.update(visible=is_ov),   # g_pilot_overview
                    gr.update(visible=is_h2h),  # g_pilot_head_to_head
                ]

            pilots_drawing_io = dict(
                inputs=[pilots_view, pilot, h2h_pilot_b],
                outputs=[pilots_running, h2h_go,
                         po_head, po_results, h2h_subject, h2h_results],
            )

            def draw_pilots_after(listen):
                (
                    listen(pilots_drawing, **pilots_drawing_io)
                    .then(draw_pilots, inputs=[pilots_view, pilot], outputs=po_outputs)
                    .then(lambda: gr.update(visible=False), outputs=pilots_running)
                    .then(fn=None, js=theme.into_view_js("pilot-overview"))
                )

            draw_pilots_after(pilot.change)
            draw_pilots_after(pilots_view.change(
                toggle_pilots_view, inputs=pilots_view,
                outputs=[h2h_pilot_b_row, h2h_go, g_pilot_overview, g_pilot_head_to_head],
            ).then)
            # The second pilot draws nothing by being picked: it takes down a rivalry
            # drawn for another pair, and opens or closes the Draw.
            h2h_pilot_b.change(pilots_drawing, **pilots_drawing_io)
            _draw_with_progress(
                h2h_go, draw_head_to_head_view, inputs=[pilot, h2h_pilot_b],
                outputs=[h2h_subject, h2h_results, h2h_head, h2h_out,
                         h2h_count_card, h2h_count],
            ).then(fn=None, js=theme.into_view_js("pilot-head-to-head"))

        # The race sits after Pilots and asks the question that tab cannot: not how one
        # pilot did, but who the leading pilots are (#135). It is field-wide, so it
        # takes the Metagame tab's shape rather than the Pilots one: no subject picker
        # and no Draw. Everything on it is fixed at build time, so unlike the landscape
        # it needs no callbacks at all.
        with gr.Tab("Player leaderboard"):
            # Held inside the 62ch reading measure (`theme.MEASURE_CH`) so it sits on
            # one row: the measure is repo-wide.
            # It used to promise "how they rose and fell", and then "how long the
            # record took to say so": both described the "Score over time" chart, whose
            # movement measured as noise (ADR 0017) and which is gone (#396). It names
            # what the table carries: the players, and what each did (#417).
            gr.Markdown(
                "The leading players of the biggest events, and what each has done at them.",
                elem_classes="t-lede",
            )
            # Above the standings, since this is the one surface that ranks named
            # people against each other, and the reader it is written for is whoever
            # finds themselves on it.
            _privacy_line()
            # The finder (#417): the board is its top and never the field, so anyone
            # else is found by name, ranked or not. Over every pilot, as the Pilots
            # tab's search is, and empty until someone is looked for: it offers no
            # name. Not `search`'s clearable field: a field that holds several has
            # Gradio's own clear. A find draws the table again from what was worked
            # out at startup.
            with gr.Group(elem_classes="control-panel", visible=race_table is not None):
                placeholders["find-players"] = _search_placeholder(len(pilots), "pilots")
                find = gr.Dropdown(
                    choices=pilots, value=[], multiselect=True, max_choices=_FIND_LIMIT,
                    label=f"Find players (up to {_words(_FIND_LIMIT)})",
                    elem_id="find-players",
                )
                find._skip_api = True
            # The standings are the tab (#396 took out the chart that sat under them).
            # In their own card, and only when there is a race to stand in: a refused
            # race leaves no empty bordered table behind it (§12, the timeline card's
            # precedent), only the line that says so, in a card of its own.
            with gr.Group(elem_classes=["insight-card", "standings-card"],
                          visible=race_table is not None):
                gr.HTML(value=race_head, padding=False)
                standings = gr.HTML(value=race_table, padding=False,
                                    js_on_load=theme.STANDINGS_JS)
            find.change(find_players, inputs=find, outputs=standings,
                        show_progress="hidden")
            with gr.Group(elem_classes="insight-card", visible=race_note is not None):
                gr.Markdown(value=race_note)

        # Metagame is the whole field (#332): who is played, then the metagame
        # landscape. It was "Meta" and held the share chart alone, with the landscape
        # on Archetypes (#145: who is played, against who wins); the two tabs are cut
        # by level now, the field here and one archetype there. No subject entity and
        # no view picker, and both cards are drawn at build time, so the tab opens
        # on a drawn answer.
        with gr.Tab("Metagame"):
            gr.Markdown(
                "What the field plays, how that has moved, and what wins.",
                elem_classes="t-lede",
            )
            # Who is played, as a list (#334). It was a chart of dashed lines under a
            # cut control and a focus picker; a list is read without either, so the
            # tab's one control is the landscape's year.
            with gr.Group(elem_classes="insight-card"):
                gr.HTML(value=_share_list(trend_series, pages, best_decks), padding=False)

            # The year governs the landscape alone, so it sits beside it (#332): in a
            # panel of its own directly over the landscape's card, under the list it
            # has no say in.
            with gr.Group(elem_classes="control-panel"):
                landscape_year = gr.Radio(
                    choices=[(str(y), y) for y in corpus_years],
                    value=latest_landscape_year, label="Year",
                )
            # A graph with no archetype at all has no year to open on, so the card shows
            # the same shape of refusal a thin year does rather than failing to build.
            _ls_heading, _ls_fig, _ls_note = (
                _landscape_view(latest_landscape_year) if latest_landscape_year
                else (None, None, "No archetypes to place on a landscape yet.")
            )
            with gr.Group(elem_classes="insight-card", elem_id="landscape-result"):
                landscape_heading = gr.HTML(
                    value=_ls_heading, visible=_ls_heading is not None, padding=False,
                )
                landscape_note = gr.Markdown(
                    value=_ls_note, visible=_ls_note is not None,
                )
                landscape_plot = gr.Plot(value=_ls_fig, visible=_ls_fig is not None)

            # The year's query shows the running state first and then fills (§8).
            # Chained with `.then`, which unlike `.success` runs whether the query
            # returned or raised, so a refusal cannot leave the card stuck reading
            # "Drawing…".
            landscape_outputs = [landscape_heading, landscape_plot, landscape_note]
            landscape_year.change(
                landscape_drawing, outputs=landscape_outputs,
            ).then(
                draw_landscape, inputs=landscape_year, outputs=landscape_outputs,
            ).then(fn=None, js=theme.into_view_js("landscape-result"))

        # Archetypes is one archetype's page (#332), working like Cards and Pilots:
        # pick one and its head, its share over time and its finishes over time draw,
        # and an optional second archetype is compared on both charts. Single-view, so
        # no view picker, and a pick draws, so no Draw button.
        with gr.Tab("Archetypes"):
            gr.Markdown(
                "One archetype: how much it is played and how it finishes.",
                elem_classes="t-lede",
            )
            # The searches hold the archetypes with a run to draw, not every one on
            # record as Community counts them, so they say which (#382): an archetype
            # seen at one event is on Community's count and in neither search.
            searched = f"archetypes with {MIN_ARCHETYPE_EVENTS}+ events"
            with gr.Group(elem_classes="control-panel"):
                timeline_a, _ = search(
                    "timeline-archetype", searched,
                    choices=timeline_archetypes, value=None, label="Archetype",
                    elem_classes="primary-control",
                )
                timeline_b, _ = search(
                    "timeline-second-archetype", searched,
                    choices=timeline_archetypes, value=None,
                    label="Second archetype (optional)",
                )

            # Archetypes to try, while none is picked (#340), as Cards offers cards: a
            # chip sets the archetype, which is a pick like any other and draws as one.
            # A record with no archetype to offer has no row.
            with gr.Row(elem_classes="examples",
                        visible=bool(example_archetypes)) as archetype_examples:
                gr.HTML("<span class='t-control-label'>Try</span>", padding=False)
                for _label, _tag in example_archetypes:
                    gr.Button(_label, size="sm", elem_classes="example-chip").click(
                        lambda tag=_tag: tag, outputs=timeline_a,
                    )

            # The running state of a pick, as on Cards.
            archetypes_running = gr.HTML(
                _state_message(DRAWING_LABEL), visible=False, padding=False,
            )

            # The page: hidden until an archetype is picked, then its head and, under
            # it, a card each for its share and its finishes over time.
            with gr.Group(elem_classes="view-body", elem_id="archetype-page"):
                archetype_head = gr.HTML(visible=False, padding=False)
                with gr.Group(visible=False, elem_classes="results-stack") as archetype_results:
                    with gr.Group(elem_classes="insight-card"):
                        share_heading = gr.HTML(padding=False)
                        share_plot = gr.Plot()
                    with gr.Group(elem_classes="insight-card"):
                        timeline_heading = gr.HTML(visible=False, padding=False)
                        timeline_note = gr.Markdown(visible=False)
                        timeline_plot = gr.Plot(visible=False)

            def archetypes_drawing(a):
                # The step ahead of every draw, as on Cards: the running line where
                # the page will land, and the drawn page taken down, so a stale answer
                # never sits under changed controls. With no archetype there is
                # nothing to wait for: the line stays away and the examples come back.
                hide = gr.update(visible=False)
                return [gr.update(visible=bool(a)),
                        gr.update(visible=not a and bool(example_archetypes)), hide, hide]

            # Either selector redraws the page. The line comes down through `.then`,
            # which runs whether the query returned or raised.
            for control in (timeline_a, timeline_b):
                (
                    control.change(
                        archetypes_drawing, inputs=timeline_a,
                        outputs=[archetypes_running, archetype_examples, archetype_head,
                                 archetype_results],
                    )
                    .then(
                        draw_archetype_page, inputs=[timeline_a, timeline_b],
                        outputs=[archetype_head, archetype_results,
                                 share_heading, share_plot,
                                 timeline_heading, timeline_plot, timeline_note],
                    )
                    .then(lambda: gr.update(visible=False), outputs=archetypes_running)
                    .then(fn=None, js=theme.into_view_js("archetype-page"))
                )

        with gr.Tab("Cards"):
            gr.Markdown(
                "How much a card is played, what it plays with, and how that changed.",
                elem_classes="t-lede",
            )
            cards_default = next(iter(_CARDS_TAB))
            cov_default = cards_default == "card_overview"
            cooc_default = cards_default == "card_cooccurrence"

            # §13 control panel: subject, view, and every plot-affecting control in one
            # raised surface. Each view's own filters (the board; the co-occurrence
            # second card, top-N, and land toggle) toggle with the picker
            # (`toggle_cards_view`), so none is stranded below a plot.
            with gr.Group(elem_classes="control-panel"):
                card, _ = search(
                    "card-search", "cards",
                    choices=cards, label="Card", value=None,
                    elem_classes="primary-control",
                )
                cards_view = gr.Radio(
                    choices=_picker(_CARDS_TAB), value=cards_default, label="View",
                )
                cov_board = gr.Radio(
                    choices=_BOARD_CHOICES, label="Board", value="", visible=cov_default,
                )
                cooc_card2, cooc_card2_row = search(
                    "second-card-search", "cards",
                    choices=cards, value=None, label="Second card (optional)",
                    visible=cooc_default,
                )
                cooc_top_n = gr.Radio(
                    choices=[5, 15, 25], value=15,
                    label="Cards to show", visible=cooc_default,
                )
                cooc_drop_lands = gr.Checkbox(
                    value=False, label="Filter out lands", visible=cooc_default,
                )

            # Cards to try, while none is picked (#328): the tab used to open as an
            # empty box over empty ground. A chip sets the card, which is a pick like
            # any other and draws as one. Cards only: an example on Pilots would be a
            # person put on show unasked (§14).
            with gr.Row(elem_classes="examples") as card_examples:
                gr.HTML("<span class='t-control-label'>Try</span>", padding=False)
                for _label, _canon in example_cards:
                    gr.Button(_label, size="sm", elem_classes="example-chip").click(
                        lambda canon=_canon: canon, outputs=card,
                    )

            # The running state (§8). A pick has no button to carry it (#328), and the
            # results are hidden while their query runs, so it is a line of its own
            # where they are about to land.
            cards_running = gr.HTML(
                _state_message(DRAWING_LABEL), visible=False, padding=False,
            )

            # Card overview: one card + board, two cards (the Usage card and the
            # adoption trend, both scoped to the board). Results stack hidden until a
            # card is picked.
            with gr.Group(
                visible=cov_default, elem_classes="view-body", elem_id="card-overview",
            ) as g_card_overview:
                cov_head = gr.HTML(visible=False, padding=False)
                with gr.Group(visible=False, elem_classes="results-stack") as cov_results:
                    # The Usage card (#432): a table of archetypes, which a heading
                    # sorts in the page as the standings' do, beside the broad classes.
                    with gr.Group(elem_classes="insight-card"):
                        cov_usage_out = gr.HTML(padding=False, js_on_load=theme.STANDINGS_JS)
                    with gr.Group(elem_classes="insight-card"):
                        cov_adopt_heading = gr.HTML(visible=False, padding=False)
                        cov_adopt_note = gr.Markdown(visible=False)
                        cov_adopt_plot = gr.Plot(visible=False)

            # Co-occurrence: card + second card (optional) + top-N + drop-lands, two
            # plots. Board-agnostic: no board control, so the adoption trend counts
            # across both boards and carries no board qualifier text.
            with gr.Group(
                visible=cooc_default, elem_classes="view-body", elem_id="card-cooccurrence",
            ) as g_card_cooccurrence:
                cooc_head = gr.HTML(visible=False, padding=False)
                with gr.Group(visible=False, elem_classes="results-stack") as cooc_results:
                    with gr.Group(elem_classes="insight-card"):
                        cooc_graph_out = gr.HTML(padding=True)
                    with gr.Group(elem_classes="insight-card"):
                        cooc_adopt_heading = gr.HTML(visible=False, padding=False)
                        cooc_adopt_note = gr.Markdown(visible=False)
                        cooc_adopt_plot = gr.Plot(visible=False)
                    # The co-occurrence itself, year by year (#351). Two cards only:
                    # one card has no pair to state, so its card is taken down.
                    with gr.Group(elem_classes="insight-card", visible=False) as cooc_years_card:
                        cooc_years_out = gr.HTML(padding=False)

            def card_head(c: str, descriptor: str, usage: Subgraph, adoption: Series,
                          classes: Mapping[str, int]):
                # The top of a card's page (#329): its name, a descriptor, and the four
                # tiles, read off the usage query, the card's decks by broad class and
                # the adoption chart of this draw.
                return gr.update(
                    value=parts.page_head(
                        card_names[c], descriptor,
                        _card_tiles(usage, adoption, archetype_total, classes)),
                    visible=True,
                )

            def draw_card_overview(c: str, board: str):
                # One draw: the usage query, the card's decks by broad class and the
                # adoption series, all scoped to the one board (#126). The tiles are
                # read off all three, and the Usage card off the first two (#432).
                # No compare card here, so the adoption plots the subject alone.
                # The results stack shows only when a card is picked (§14).
                # draw_adoption returns (heading, plot, note).
                if not c:
                    hide = gr.update(visible=False)
                    return (hide, hide, gr.update(), *draw_adoption([]))
                conn = ladybug.Connection(db)
                usage = run_query(conn, CardUsage(c, board or None))
                classes = card_classes(conn, c, board or None)
                series = adoption_series(c, None, board)
                return (
                    card_head(c, f"Card, counted {_board_phrase(board)}.",
                              usage, series[0][1], classes),
                    gr.update(visible=True),
                    gr.update(value=_usage_card(
                        usage, classes, pages, deck_examples(conn, c, board or None))),
                    *draw_adoption(series),
                )

            def draw_cooccurrence(c: str, c2: str, n: int, dl: bool):
                # One draw: the co-occurrence subgraph and the adoption series. The trend
                # is board-agnostic (board=None, no board qualifier reaches the plot) and
                # plots the pair: the subject alone, or both cards when a second is
                # chosen (#126). With one card the head is that card's, over either
                # board: the view has no board control, so it reads the usage query
                # and the decks by broad class unfiltered, for the two tiles the
                # co-occurrence graph does not hold.
                # With two it is the pair's. The cards the graph draws are listed in
                # the panel beside it (#330).
                if not c:
                    hide = gr.update(visible=False)
                    return (hide, hide, gr.update(), *draw_adoption([]),
                            hide, gr.update())
                values = {
                    "card": c, "cooccur_card2": c2,
                    "cooccur_top_n": n, "cooccur_drop_lands": dl,
                }
                conn = ladybug.Connection(db)
                cooccurrence = run_query(conn, _spec("card_cooccurrence", values))
                series = adoption_series(c, c2, None)
                if len(series) == 2:
                    # Two cards: the page is about the decks running both, so its
                    # head is too, and the chart draws them as a third line, whose
                    # last point is the head's first tile.
                    together = run_series(conn, PairAdoptionOverTime(c, c2))
                    head = gr.update(
                        value=parts.page_head(
                            f"{card_names[c]} and {card_names[c2]}",
                            "Two cards, and what the decks running both also run.",
                            _pair_tiles(together, series)),
                        visible=True,
                    )
                    years = (gr.update(visible=True),
                             gr.update(value=_pair_years_card(together, series)))
                    series = [*series, (_TOGETHER, together)]
                else:
                    head = card_head(
                        c, "Card, and the cards it is most often played with.",
                        run_query(conn, CardUsage(c)), series[0][1],
                        card_classes(conn, c))
                    years = (gr.update(visible=False), gr.update())
                return (
                    head,
                    gr.update(visible=True),
                    gr.update(value=graph_card("card_cooccurrence", values, cooccurrence)),
                    *draw_adoption(series),
                    *years,
                )

            cov_outputs = [cov_head, cov_results, cov_usage_out,
                           cov_adopt_heading, cov_adopt_plot, cov_adopt_note]
            cooc_outputs = [cooc_head, cooc_results, cooc_graph_out,
                            cooc_adopt_heading, cooc_adopt_plot, cooc_adopt_note,
                            cooc_years_card, cooc_years_out]

            def cards_drawing(c):
                # The step ahead of every draw: the running line where the results
                # will land, and the drawn stacks taken down, so a stale answer never
                # sits under changed controls. With no card there is nothing to wait
                # for: the line stays away and the examples come back.
                hide = gr.update(visible=False)
                return [gr.update(visible=bool(c)), gr.update(visible=not c),
                        hide, hide, hide, hide]

            def draw_cards(view, c, board, c2, n, dl):
                # The view on show is the one drawn. The other is left as it was,
                # hidden, and is drawn when the picker turns to it.
                if view == "card_overview":
                    return [*draw_card_overview(c, board),
                            *[gr.update()] * len(cooc_outputs)]
                return [*[gr.update()] * len(cov_outputs),
                        *draw_cooccurrence(c, c2, n, dl)]

            def toggle_cards_view(v):
                # The picker swaps the view: its own filters and its cards show; the
                # other view's hide.
                is_ov = v == "card_overview"
                is_co = v == "card_cooccurrence"
                return [
                    gr.update(visible=is_ov),   # cov_board
                    gr.update(visible=is_co),   # cooc_card2_row
                    gr.update(visible=is_co),   # cooc_top_n
                    gr.update(visible=is_co),   # cooc_drop_lands
                    gr.update(visible=is_ov),   # g_card_overview
                    gr.update(visible=is_co),   # g_card_cooccurrence
                ]

            def draw_cards_after(listen):
                # A pick draws (#328): the card, the view, and each view's own filters
                # all redraw the view on show, with no button between the pick and
                # the answer. The line comes down through `.then`, which runs whether
                # the query returned or raised, so a failure cannot leave it standing.
                (
                    listen(
                        cards_drawing, inputs=card,
                        outputs=[cards_running, card_examples, cov_head, cov_results,
                                 cooc_head, cooc_results],
                    )
                    .then(
                        draw_cards,
                        inputs=[cards_view, card, cov_board,
                                cooc_card2, cooc_top_n, cooc_drop_lands],
                        outputs=[*cov_outputs, *cooc_outputs],
                    )
                    .then(lambda: gr.update(visible=False), outputs=cards_running)
                    .then(fn=None, js=theme.into_view_js("card-overview", "card-cooccurrence"))
                )

            for _control in (card, cov_board, cooc_card2, cooc_top_n, cooc_drop_lands):
                draw_cards_after(_control.change)
            draw_cards_after(cards_view.change(
                toggle_cards_view, inputs=cards_view,
                outputs=[cov_board, cooc_card2_row, cooc_top_n, cooc_drop_lands,
                         g_card_overview, g_card_cooccurrence],
            ).then)

        # Hidden gems is its own top-level tab since #125, promoted out of Meta (v1
        # §11). Since #184 it is also the app's one control-free view: the rule finds
        # the format's few genuinely concentrated rare cards, all of them fit in one
        # picture, and there is nothing left to filter by. So it draws at build time
        # like Meta's opening chart rather than behind a Draw with no choices in front
        # of it, and there is no subject line, because the subject is the format.
        with gr.Tab("Hidden gems"):
            gr.Markdown(
                # What the rule actually asks, in the reader's words: rare in one
                # archetype, and crowding that archetype's best decks. Not "cards that
                # overperform", which the corpus cannot support (ADR 0020).
                "Cards that are rare in an archetype yet keep turning up in its best "
                "decks.",
                elem_classes="t-lede",
            )
            # In a group like every other result, and not as an HTML block classed as
            # a card itself: Gradio gives a block's classes to the block and to the
            # content inside it, which drew one card inset in another (issue #324).
            with gr.Group(elem_classes="insight-card"):
                gr.HTML(run_graph("meta_gems", {}), padding=True)

        # FAQ is the last tab (#133): static content, no controls. Each question is its
        # own box in the same insight-card frame the plots use (§12), so the methodology
        # reads apart from the plot surfaces and is one click away rather than crowding
        # them. One box per row, each the full width of the page, and the answer runs the
        # width of its box: an FAQ answer is four or five sentences, so held to the
        # reading measure inside a wide box it broke into a narrow ragged column against
        # empty space, and in two columns it did the same in half the width. The category
        # tag on each box replaced the table of contents the tab first led with: the
        # tagged boxes were a scannable list themselves then, so a contents list linking
        # to what the reader could see was a page of indirection. The boxes keep their ``faq-``
        # ids, the anchors a deep link uses. The answers are rendered from the
        # figures file sealed beside this graph (issue #265), so what they quote is
        # what the bundle holds.
        #
        # The tab opens on its questions as a list, each a link to its box (#338), with
        # a button back to the list once it has scrolled out of view. That is the
        # contents list come back, on the maintainer's call of 2026-11-18: at 21 boxes
        # and several screens the reader can no longer see what it links to. The
        # boxes under it are unchanged.
        with gr.Tab("FAQ"):
            gr.Markdown(
                "How the numbers here are worked out.",
                elem_classes="t-lede",
            )
            _entries = faq_entries(figures)
            gr.HTML(_faq_index(_entries), elem_id=_FAQ_QUESTIONS, elem_classes="faq-index",
                    padding=False, js_on_load=_FAQ_UP_JS)
            for _eid, _cat, _q, _a in _entries:
                with gr.Group(elem_classes="insight-card faq-card", elem_id=_eid):
                    gr.HTML(
                        f"<span class='faq-tag faq-tag-{_cat.lower()}'>{_cat}</span>",
                        padding=False,
                    )
                    gr.Markdown(f"### {_q}\n\n{_a}", elem_classes="faq")

        # The coverage and contact surface (issue #115), below the tabs so it sits
        # under every one as a page footer: coverage read from this graph's own
        # counts, the last-updated date from the artifact's stamp, and who to reach.
        # It replaces the retired Gradio footer (theme.py) with the app's own line.
        gr.HTML(_provenance_html(cov, built), padding=False)

        demo.load(fn=None, js=theme.placeholders_js(placeholders))
        demo.load(fn=None, js=_LANDSCAPE_NAMES_JS)
        demo.load(fn=None, js=_FIT_EVENTS_JS)

        # The one block that answers a click on a link to another tab (#333): a
        # name, or a link to an FAQ entry. Hidden, and in the page all the same,
        # which is what its script needs.
        def open_page(event: gr.EventData):
            return _open_page(pages, event.kind, event.key)

        gr.HTML("", visible="hidden", js_on_load=_JUMPS_JS).click(
            open_page,
            outputs=[pilot, pilots_view, card, cards_view, timeline_a, timeline_b],
            show_progress="hidden",
        )

    # The page is not told it runs on a Space. Gradio reads the Space's name from the
    # environment, and a page handed one asks huggingface.co about it so it can draw
    # the Hub's badge. This Space is protected, so the Hub refuses an anonymous
    # visitor, and every load logged a failed request and an exception (issue #313).
    # Gradio has no setting for the badge. The name's other readers are sign-in with
    # Hugging Face, a guard on `share=True` and the API page's snippets, none of
    # which this app uses.
    demo.space_id = None

    return demo


def launch_kwargs() -> dict:
    """What every launch of the explorer passes to ``Blocks.launch``.

    Gradio 6 moved the theme, the stylesheet, the page script and the head from the
    ``Blocks`` constructor to ``launch()``, so the page's whole look now belongs to
    whoever launches it, and there are three of those: the Space's ``app.py``,
    ``graph7ph app``, and the Colab cell in ``docs/deploy.md``. Spelled once here so
    none of them can launch a page missing its theme or the middleware that serves
    the graph library (``serve.APP_KWARGS``).
    """
    return {
        "theme": theme.dark_theme(),
        "css": theme.build_css(),
        "head": theme.build_head(),  # the favicon (#115)
        "favicon_path": theme.favicon_file(),
        # With the listener that records visits in front, on the Space and nowhere
        # else (`usage`, issue #356). The two tabs with a view picker are the views
        # a draw can name; every other draw is named by its function.
        "app_kwargs": recording(APP_KWARGS, views=frozenset(_PILOTS_TAB) | frozenset(_CARDS_TAB)),
        # Rendered in the browser, never on the server, which the Space would otherwise
        # ask for (it sets GRADIO_SSR_MODE). ADR 0029 has the measurements. Gradio 6's
        # server-side renderer writes the app's own address into the page with the
        # scheme the proxy in front reports, the custom domain's proxy reports http,
        # and the browser refuses what an https page then asks for: the public address
        # drew a login form over "Failed to fetch" (issue #307). Nor does that
        # renderer buy an earlier first paint, since the page it writes no longer
        # carries the app's content. Held by tests/test_behind_https.py.
        "ssr_mode": False,
    }
