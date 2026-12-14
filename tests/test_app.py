import html
import json
import math
import re
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta
from html.parser import HTMLParser
from typing import NamedTuple

import pytest

from graph7ph import numfmt, palette, parts, theme
from graph7ph.app import (
    Pages,
    _open_page,
    CLEAR_LABEL,
    DRAWING_LABEL,
    DRAW_LABEL,
    _CARDS_TAB,
    _FAQ_ENTRIES,
    _HOW_MEASURED,
    _words,
    faq_entries,
    _LANDSCAPE_HEIGHT,
    _LEADERBOARD_ROWS,
    _LEGEND_BELOW_HEIGHT,
    _PLOT_LABELS,
    _draw_with_progress,
    _adoption_figure,
    _adoption_cards,
    _BOUND_LEGEND,
    _BOUND_SYMBOL,
    _archetype_timeline_caption,
    _archetype_timeline_figure,
    _chart_heading,
    _embed,
    _gem_caption,
    _graph_captions,
    _gem_table,
    _head_to_head_caption,
    _head_to_head_figure,
    _IMPUTED_LEGEND,
    _imputed_placement_note,
    _confidence_size,
    _landscape_caption,
    _landscape_figure,
    _landscape_top,
    _observation_marker,
    _own_name_first,
    _PILOTS_TAB,
    _PRIVACY_NOTE,
    _between_line_polys,
    _masthead_html,
    _provenance_html,
    _leaderboard_html,
    _standings_head,
    AtMajors,
    _rgba,
    _subject_line,
    _trend_figure,
)
from graph7ph.query import (
    GEM_TOP_CUT,
    MAX_GEM_LUCK,
    MAX_GEM_SHARE,
    MIN_GEM_DECKS,
    MIN_GEM_SLICE,
    Coverage,
    Edge,
    Node,
    Subgraph,
    pilot_catalogue,
)
from graph7ph.trends import (
    MAJOR_FIELD_SIZE,
    MIN_CAREER_MAJORS,
    MIN_RECENT_MAJORS,
    RACE_RECENCY_MONTHS,
    AdoptionCell,
    ArchetypeTimelinePoint,
    HeadToHeadPoint,
    LandscapeCell,
    RaceCell,
    Series,
    SeriesCell,
    _months_before,
)


def _meta_series(*tag_year_share):
    """A meta-share Series from ``(tag, year, share)`` triples, one SeriesCell each."""
    return Series(cells=[
        SeriesCell(tag=t, archetype=t.title(), year=y, n=int(s * 1000),
                   share=s, year_total=1000)
        for t, y, s in tag_year_share
    ])


def test_pilots_and_cards_collapse_to_two_views_each():
    # Issue #126 fuses each subject's graph and trend behind one Draw: Pilots goes
    # 4 views -> 2 (Pilot overview, Head-to-head) and Cards 3 -> 2 (Card overview,
    # Co-occurrence). The expectations are v1 §11's amended table, an independent
    # source: a future edit that re-splits a tab or drops a view trips this.
    per_tab = {"Pilots": set(_PILOTS_TAB), "Cards": set(_CARDS_TAB)}
    assert [len(per_tab[t]) for t in ("Pilots", "Cards")] == [2, 2]

    assert set(_PILOTS_TAB) == {"pilot_overview", "pilot_head_to_head"}
    assert set(_CARDS_TAB) == {"card_overview", "card_cooccurrence"}


def test_hidden_gems_is_its_own_tab(tmp_path, snapshot_dir):
    # Issue #125 promotes hidden gems out of Meta to its own top-level tab, so the
    # bar reads Metagame / Archetypes / Cards / Hidden gems / Pilots. The tab order is
    # v1 §11's amended structure, an independent source; the built app is the seam so
    # a group left under the first tab trips here rather than only in the browser.
    # Archetypes (#145) sits between it and Cards. Since #332 the first tab is
    # "Metagame", the whole field, where it was "Meta" and held meta share alone.
    import gradio as gr
    from graph7ph.app import build_app
    from graph7ph.build import build_graph
    from graph7ph.models import load_snapshot

    artifact = tmp_path / "graph"
    build_graph(load_snapshot(snapshot_dir), artifact)
    demo = build_app(artifact)

    tabs = [b.label for b in demo.blocks.values() if isinstance(b, gr.Tab)]
    # Cold start lands on a drawn page (#114): Community leads since #346, drawn at
    # build time, so the opening tab shows a real result rather than an empty canvas.
    # The pilots' two tabs come straight after it (#394): pilots are the priority
    # reader, and sixth and seventh put both tabs off a phone's screen.
    # Pilots still opens with no default pilot. The other tabs keep their order.
    assert tabs == ["Community", "Pilots", "Player leaderboard", "Metagame", "Archetypes",
                    "Cards", "Hidden gems", "FAQ"]
    # Gems still has its own tab. The gems query keeps
    # its plot heading (test_every_underlying_query_still_has_a_plot_heading) and its
    # _spec dispatch on `meta_gems`, so promoting the tab does not drop the view.


def test_the_app_opens_on_the_community_page_filled_from_the_figures_file(
    tmp_path, snapshot_dir
):
    # AC (#346): Community is the first tab, so the one the site opens on, and its
    # page is the builder's reading of the figures file sealed beside the graph:
    # nothing on it is counted by the app. Each doorway carries the label of a tab
    # the app has, which is what its click looks for, and there is one for every
    # tab but the page itself and the FAQ.
    import json

    import gradio as gr
    from graph7ph import community
    from graph7ph.figures import figures_path

    demo = _built_demo(tmp_path, snapshot_dir)
    tabs = [b.label for b in demo.blocks.values() if isinstance(b, gr.Tab)]
    page = next(b for b in demo.blocks.values()
                if isinstance(b, gr.HTML) and b.elem_id == "community")
    figures = json.loads(figures_path(tmp_path / "graph").read_text())

    assert tabs[0] == "Community"
    assert page.value == community.page(figures["community"])
    assert [tab for tab, _ in community.DOORS] == tabs[1:-1]


def test_cold_start_opens_on_a_drawn_page_and_metagame_is_drawn_behind_it(
    tmp_path, snapshot_dir
):
    # AC (#114): cold start shows a real drawn result, never an empty canvas, and with no
    # default pilot. Since #346 the opening tab is Community, a page drawn from the
    # figures file with no pilot on it; until then it was Metagame, which still draws
    # its list of the most played at build time (a subject-free query), so it is a
    # drawn answer too wherever it sits on the strip (fourth since #394). Asserted at
    # the build seam, so a regression that reorders Pilots to the front (opening on an
    # empty canvas) trips here.
    import gradio as gr

    demo = _built_demo(tmp_path, snapshot_dir)
    first_tab = next(b for b in demo.blocks.values() if isinstance(b, gr.Tab))
    assert first_tab.label == "Community"
    assert [b for b in _tab_blocks(demo, "Community") if isinstance(b, gr.HTML) and b.value]
    # The list of the most played is drawn on open (not hidden behind a Draw), so
    # its card carries its rows at build time.
    assert _share_lists(_tab_blocks(demo, "Metagame")), (
        "the Metagame view draws its list at build time")


def test_faq_tab_is_last_with_linked_boxes_for_each_headline_metric(tmp_path, snapshot_dir):
    # AC (#133): a FAQ tab homes the how-it-is-calculated notes #132 strips off the
    # plots, reachable from the app but off the plot surfaces. It is the last tab, and
    # each entry is its own insight-card box with a stable elem_id (the anchor a deep
    # link uses). Every headline metric is explained by its stable plot name, asserted
    # on the names rather than the prose so a copy edit to an answer does not break it.
    import gradio as gr

    demo = _built_demo(tmp_path, snapshot_dir)
    tabs = [b.label for b in demo.blocks.values() if isinstance(b, gr.Tab)]
    assert tabs == ["Community", "Pilots", "Player leaderboard", "Metagame", "Archetypes",
                    "Cards", "Hidden gems", "FAQ"]

    box_ids = {b.elem_id for b in demo.blocks.values()
               if isinstance(b, gr.Group) and (b.elem_id or "").startswith("faq-")}
    # One box per entry, ids and all: a column that dropped or doubled an entry when the
    # entries are split into two trips here.
    assert box_ids == {eid for eid, _, _, _ in _FAQ_ENTRIES}

    # Every box is tagged with its category, and every category is one the stylesheet
    # tints: a tag named here and nowhere in `theme.FAQ_TAGS` would render untinted.
    # The index names each tag once more, over its group (#338), and is not a box.
    tags = [b.value for b in demo.blocks.values()
            if isinstance(b, gr.HTML) and "faq-tag" in (b.value or "")
            and "faq-index" not in (b.elem_classes or [])]
    assert len(tags) == len(_FAQ_ENTRIES)
    for category in {cat for _, cat, _, _ in _FAQ_ENTRIES}:
        assert category in theme.FAQ_TAGS
        assert any(f"faq-tag-{category.lower()}'>{category}<" in tag for tag in tags)

    body = " ".join(b.value for b in demo.blocks.values()
                    if isinstance(b, gr.Markdown) and "faq" in (b.elem_classes or []))
    # The three graph views joined the list in #142's review pass: each prints a rate
    # whose denominator appeared on no surface at all. The archetype timeline was already
    # covered at that point; it is listed here because nothing else pinned its name.
    for metric in ("Meta share", "Metagame landscape", "Finishes",
                   "Head-to-head", "Adoption over time", "Hidden gem",
                   "Player leaderboard", "Finishes over time", "Usage", "Co-occurrence",
                   "Specialisation"):
        assert metric in body, metric


class _FaqIndex(HTMLParser):
    """The FAQ's index as a reader meets it: each link's group, target and text."""

    def __init__(self):
        super().__init__()
        self.links: list[tuple[str, str, str]] = []
        self._group = self._into = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").split()
        if "faq-tag" in classes:
            self._into = "group"
        elif tag == "a" and "faq-up" in classes:
            self.back = attrs["href"]
        elif tag == "a":
            self._into = "link"
            self.links.append((self._group, attrs["href"], ""))

    def handle_data(self, data):
        if self._into == "group":
            self._group = data
        elif self._into == "link":
            group, href, text = self.links[-1]
            self.links[-1] = (group, href, text + data)

    def handle_endtag(self, tag):
        self._into = None


def test_the_faq_leads_with_an_index_of_every_question_under_its_tag(tmp_path, snapshot_dir):
    # Issue #338: 21 questions down one column gave no way to find one. The tab
    # carries a list of them, each a link to its own box, grouped under the tags
    # the boxes already wear and in the order the boxes run down the page.
    import gradio as gr

    demo = _built_demo(tmp_path, snapshot_dir)
    (block,) = [b for b in _tab_blocks(demo, "FAQ")
                if isinstance(b, gr.HTML) and "faq-index" in (b.elem_classes or [])]
    index = block.value
    read = _FaqIndex()
    read.feed(index)

    assert read.links == [(cat, f"#{eid}", q) for eid, cat, q, _ in _FAQ_ENTRIES]
    assert list(dict.fromkeys(group for group, _, _ in read.links)) == [
        "Metric", "Archetypes", "Pilots", "Cards"]
    # A group is named once, over its questions, not on every line.
    assert index.count("faq-tag-") == 4
    # And the way back to the list is a link to the list's own block.
    assert read.back == f"#{block.elem_id}"


def _built_demo(tmp_path, snapshot_dir):
    """Build a real artifact and the app over it, for the structural tab tests."""
    from graph7ph.app import build_app
    from graph7ph.build import build_graph
    from graph7ph.models import load_snapshot

    artifact = tmp_path / "graph"
    build_graph(load_snapshot(snapshot_dir), artifact)
    return build_app(artifact)


def _markdown_values(demo):
    import gradio as gr
    return [b.value for b in demo.blocks.values()
            if isinstance(b, gr.Markdown) and b.value]


def test_no_tab_opens_with_a_heading_that_repeats_its_label(tmp_path, snapshot_dir):
    # AC (#327): the tab strip already says which tab is open, so a heading under it
    # saying so again ("Meta" under the tab then called Meta) was a row of the page spent on
    # nothing. This reverses #113, which gave every tab a section heading so that none
    # opened as a bare dropdown: a tab still opens on its one-sentence intro (below).
    # Read off every heading the built app sets, at any level.
    import gradio as gr

    demo = _built_demo(tmp_path, snapshot_dir)
    labels = {block.label for block in demo.blocks.values() if isinstance(block, gr.Tab)}
    headings = {value.splitlines()[0].lstrip("# ").strip()
                for value in _markdown_values(demo) if value.lstrip().startswith("#")}

    assert labels == {"Community", "Metagame", "Archetypes", "Cards", "Hidden gems",
                      "Pilots", "Player leaderboard", "FAQ"}
    assert headings.isdisjoint(labels)


def _all_surface_text(demo):
    """Every Markdown and HTML value the built app shows on its surface at open."""
    import gradio as gr
    return [b.value for b in demo.blocks.values()
            if isinstance(b, (gr.Markdown, gr.HTML)) and b.value]


def test_no_on_surface_methodology_or_plot_description_remains(tmp_path, snapshot_dir):
    # AC (#132, §14): the per-plot description paragraphs and the on-surface
    # "How this is measured" methodology blocks both leave the surface (the methodology
    # moves to the FAQ / Methodology tab, #133). None of it survives on any Markdown or
    # HTML surface: no `<details>` collapsible, no "How this is measured" summary, and
    # none of the caveat prose (the Meta classification-drift "723..." note, the Hidden
    # gems "over-index" caveat) the demoted blocks used to carry.
    surface = " ".join(_all_surface_text(_built_demo(tmp_path, snapshot_dir)))

    assert "<details" not in surface
    # The words are back since #333, and only as the text of a chart's link to its
    # FAQ entry, which is where the methodology went: the way to it, not a block of it.
    assert "How this is measured" not in re.sub(
        r"<a class='measured' href='#faq-[a-z-]+'>How this is measured</a>", "", surface)
    assert "723" not in surface  # the Meta classification-drift caveat is gone
    assert "over-index" not in surface  # the Hidden gems over-indexing caveat is gone


def test_tab_intros_are_a_single_sentence(tmp_path, snapshot_dir):
    # AC (#132, §14): a tab intro is one short descriptive sentence, no more (the old
    # multi-line Pilots lede becomes one). The intros are the Markdowns carrying the
    # `t-lede` class; each must read as a single sentence: it ends with a period and
    # carries no mid-string sentence break, so a regression to a multi-sentence
    # paragraph trips here.
    import gradio as gr

    intros = [b.value for b in _built_demo(tmp_path, snapshot_dir).blocks.values()
              if isinstance(b, gr.Markdown) and b.value
              and "t-lede" in (b.elem_classes or [])]

    # One per tab: Meta, Archetypes, Cards, Hidden gems, Pilots, Player leaderboard, FAQ.
    assert len(intros) == 7
    for intro in intros:
        assert intro.rstrip().endswith("."), intro
        assert ". " not in intro, intro  # no second sentence


def test_a_view_opens_with_no_prompt_cards_and_no_pick_and_draw_help_text(tmp_path, snapshot_dir):
    # AC (#132/#156, §14): a view no longer opens as a row of identical "Pick an entity
    # and filters, then Draw." cards, and since #156 it does not open with that sentence
    # on the subject dropdown either. Help text exists to change the reader's choice, and
    # "pick a pilot, then Draw" only restates the label and the Draw button beside it, so
    # it is deleted rather than shortened. The per-view results stack starts hidden, so
    # nothing empty is drawn. No control carries a help line at all. The landscape's
    # year was the app's one help line until #328, then two words in its label
    # ("landscape only"), and since #332 it says neither: it sits directly over the
    # landscape, which `test_metagame_shows_the_field_and_archetypes_opens_on_a_picker`
    # holds.
    import gradio as gr

    demo = _built_demo(tmp_path, snapshot_dir)

    controls = [b for b in demo.blocks.values()
                if isinstance(b, (gr.Dropdown, gr.Radio, gr.Checkbox))]
    assert controls and not [b.info for b in controls if b.info]

    # No result surface carries the old duplicated prompt text on open.
    surface = " ".join(
        b.value for b in demo.blocks.values()
        if isinstance(b, (gr.Markdown, gr.HTML)) and b.value
    )
    assert "Pick an entity and filters, then Draw" not in surface


def test_a_search_says_what_it_holds_and_how_many():
    # Issue #328: an empty search field says what it searches and how many, with the
    # count grouped as every other count on the page is.
    from graph7ph.app import _search_placeholder

    assert _search_placeholder(5514, "cards") == "Search 5,514 cards"
    assert _search_placeholder(143, "archetypes") == "Search 143 archetypes"


def test_cards_offers_its_most_run_spells_to_try_and_archetypes_its_most_played(
    tmp_path, snapshot_dir
):
    # AC (#328): Cards opens on two or three one-click examples, and Pilots on none,
    # since an example there is a person put on show unasked. Archetypes offers its
    # most played (issue #340), and none on this snapshot, where no archetype has
    # the events for a page and so the picker offers none. The examples are the
    # cards in the most decks, lands left out, read here off the snapshot's own lists
    # rather than the graph: every one of its three decks runs Badlands and
    # Bloodstained Mire, which lead that list by name and are not offered.
    import gradio as gr

    index = json.loads((snapshot_dir / "cards_index.json").read_text())
    running = Counter(i for lists in index["decks"].values()
                      for i in {*lists["m"], *lists["s"]})
    by_decks = sorted((-running[i], card["name"], card["type"])
                      for i, card in enumerate(index["cards"]))
    assert [(name, kind) for _, name, kind in by_decks[:3]] == [
        ("Badlands", "Lands"), ("Baleful Strix", "Creatures"),
        ("Bloodstained Mire", "Lands"),
    ]

    demo = _built_demo(tmp_path, snapshot_dir)

    def examples(tab):
        return [b.value for b in _tab_blocks(demo, tab)
                if isinstance(b, gr.Button) and "example-chip" in (b.elem_classes or [])]

    assert examples("Cards") == ["Baleful Strix", "Brainstorm", "Cori-Steel Cutter"]
    assert [examples(tab) for tab in ("Metagame", "Archetypes", "Hidden gems", "Pilots",
                                      "Player leaderboard", "FAQ")] == [[]] * 6
    # With archetypes the picker offers, each is a chip: Grixis, Jund and Lands
    # here, two decks each in 2025, so in tag order. No other tab gains one.
    demo = _timeline_demo(tmp_path / "timeline", snapshot_dir)
    assert examples("Archetypes") == ["Grixis", "Jund", "Lands"]
    assert [examples(tab) for tab in ("Metagame", "Hidden gems", "Pilots",
                                      "Player leaderboard", "FAQ")] == [[]] * 5


def test_only_the_head_to_head_keeps_a_draw_and_it_opens_shut(tmp_path, snapshot_dir):
    # AC (#328): a two-subject view keeps one action, disabled until both subjects
    # are chosen, and nothing else in the app has a Draw to press. Read off the tree
    # the app builds; what a pick then does to the button is the running page's to
    # show (`tests/test_explorer_page.py`).
    import gradio as gr

    demo = _built_demo(tmp_path, snapshot_dir)
    draws = {tab.label: [b for b in _tab_blocks(demo, tab.label)
                         if isinstance(b, gr.Button) and b.value == DRAW_LABEL]
             for tab in demo.blocks.values() if isinstance(tab, gr.Tab)}
    assert {tab: len(buttons) for tab, buttons in draws.items()} == {
        "Community": 0, "Metagame": 0, "Archetypes": 0, "Cards": 0, "Hidden gems": 0,
        "Pilots": 1, "Player leaderboard": 0, "FAQ": 0,
    }
    (button,) = draws["Pilots"]
    assert button.interactive is False


def test_the_gem_view_takes_no_archetype(tmp_path, snapshot_dir):
    # Issue #184 removes the archetype dropdown: the tab draws every gem in the format
    # at once, so there is nothing to pick and nothing to wait for. The spec is
    # parameterless, no control anywhere in the app asks for a gem archetype, and the
    # view is a drawn result at build time rather than a prompt.
    import gradio as gr
    from graph7ph.app import _spec, build_app
    from graph7ph.build import build_graph
    from graph7ph.models import load_snapshot
    from graph7ph.query import HiddenGems

    assert _spec("meta_gems", {}) == HiddenGems()

    artifact = tmp_path / "graph"
    build_graph(load_snapshot(snapshot_dir), artifact)
    demo = build_app(artifact)

    guidance = " ".join(b.info for b in demo.blocks.values()
                        if isinstance(b, gr.Dropdown) and b.info)
    assert "gem" not in guidance.lower()
    surface = " ".join(b.value for b in demo.blocks.values()
                       if isinstance(b, gr.HTML) and isinstance(b.value, str))
    assert "Hidden gems" in surface  # drawn on open, not behind a Draw


def test_every_underlying_query_still_has_a_plot_heading():
    # The views collapse but the queries do not: one Draw now fans out to several
    # plots, each titled by the plot it draws rather than by the view it sits in.
    # Every graph query the two-view shape still reaches (neighbourhood, usage,
    # co-occurrence, gems) must keep a heading label, so the "all queries
    # preserved" AC cannot silently drop one. A pilot's archetypes are no graph
    # since #419: the Specialisation card states them.
    assert set(_PLOT_LABELS) == {
        "pilot_neighbourhood",
        "card_usage", "card_cooccurrence",
        "meta_gems",
    }


def test_cooccurrence_adoption_plots_both_cards_or_the_subject_alone():
    # AC (#126): the co-occurrence adoption trend plots both cards when a second is
    # chosen and the subject alone otherwise; the subject always leads (first trace),
    # and a second card equal to the subject collapses to one line rather than two.
    assert _adoption_cards("sol-ring", None) == ["sol-ring"]
    assert _adoption_cards("sol-ring", "mana-crypt") == ["sol-ring", "mana-crypt"]
    assert _adoption_cards("sol-ring", "sol-ring") == ["sol-ring"]
    # No subject, no lines: a compare card never draws on its own.
    assert _adoption_cards("", "mana-crypt") == []


def test_a_graph_caption_counts_what_the_picture_holds_and_reduces_to_the_singular():
    # "How much came back" is said in the reader's terms since #329, the events or
    # the cards drawn, not as a count of nodes. One of them is singular.
    def said(view, values, *nodes):
        (caption,) = _graph_captions(view, values, Subgraph(nodes=list(nodes), edges=[]))
        return re.sub(r"<[^>]+>", "", caption)

    pair = {"pilot": "p", "pilot2": "q"}
    # A head-to-head draws only the events both played, and says so.
    assert said("pilot_neighbourhood", pair, Node("event:a", "A", "Event")) == (
        "1 event both pilots played, with each pilot's deck and finish.")
    assert said("pilot_neighbourhood", pair, Node("event:a", "A", "Event"),
                Node("event:b", "B", "Event"), Node("deck:d", "D", "Deck")).startswith(
        "2 events both pilots played, ")


def test_a_name_in_a_graph_caption_is_escaped():
    # A second card's name is free text from the source, on a surface the app builds
    # as markup.
    values = {"card": "a", "cooccur_card2": "b", "cooccur_top_n": 5,
              "cooccur_drop_lands": False}
    (caption,) = _graph_captions("card_cooccurrence", values, Subgraph(nodes=[
        Node("card:a", "A", "Card", group="seed:a"),
        Node("card:b", "B<b>", "Card", group="seed:b"),
    ], edges=[]))

    assert "B<b>" not in caption
    assert "No deck runs it with B&lt;b&gt;." in caption


def test_the_neighbourhood_explains_a_decided_placement_only_where_one_is_drawn():
    # Issue #199: a rank this project decided now carries the app's imputed mark, and
    # the mark alone does not say what it means. One legend line for
    # the whole picture, and only when the picture actually carries a mark: the
    # head-to-head's rule (§14), applied to the graph card.
    def sub(*labels):
        return Subgraph(
            nodes=[Node(f"placement:d{i}", lbl, "Placement")
                   for i, lbl in enumerate(labels)],
            edges=[],
        )

    note = _imputed_placement_note(sub("5th", f"12th{numfmt.IMPUTED_MARK}"))
    assert note is not None and note.startswith(numfmt.IMPUTED_MARK)

    assert _imputed_placement_note(sub("5th", "12th")) is None
    assert _imputed_placement_note(Subgraph(nodes=[], edges=[])) is None

    # The line lands under the caption as a caption of its own, so the legend never
    # reads as part of what the picture is said to hold.
    marked = Subgraph(nodes=[Node("event:e", "E", "Event"),
                             *sub("5th", f"12th{numfmt.IMPUTED_MARK}").nodes], edges=[])
    held, legend = _graph_captions(
        "pilot_neighbourhood", {"pilot": "p", "pilot2": "q"}, marked)
    assert "1</span> event" in held and "worked out" not in held
    assert note in legend


# Eight events with a field of 66, each a major once its field is on record, and the
# newest the newest event of the snapshot: the recency line is twelve months before
# it, on 2025-03-01, so MajF, MajG and MajH are the recent ones.
_MAJORS = {
    "MajA": "2023-03-01", "MajB": "2023-09-01", "MajC": "2024-03-01",
    "MajD": "2024-09-01", "MajE": "2025-02-01", "MajF": "2025-09-01",
    "MajG": "2026-01-01", "MajH": "2026-03-01",
}


def _leaderboard_snapshot(tmp_path, snapshot_dir):
    """The fixture with a leaderboard to stand on, written under ``tmp_path``.

    Two pilots clear both of its gates: Ace P, 2nd at all eight majors, and Sol D,
    20th at the last five. Vet R was 10th at the first six, so holds the five and
    one recent of the two. The fixture's own pilot is given three of the old ones
    (30th, 9th and 40th), a 3rd at an event that published only its top eight of a
    field of 40, and a deck with no finish at an event of 12: seven events in all
    with their own 5th of 19 and 12th of 31.
    """
    import shutil

    from graph7ph.query import _ordinal

    snap = tmp_path / "snap"
    shutil.copytree(snapshot_dir, snap)
    decks = json.loads((snap / "decks.json").read_text())
    template = next(d for d in decks if d["pilot"] == "Jordan C")

    def entry(pilot, name, event, size, placement, day):
        rank = f"{_ordinal(placement)} " if placement else ""
        return {**template, "deckId": f"x-{pilot}-{event}",
                "name": f"{rank}{name} - Grixis - {event}", "pilot": pilot,
                "event": event, "eventId": f"evt_{event.lower()}", "eventSize": size,
                "placement": placement,
                "placementNorm": (placement - 1) / (size - 1) if placement else None,
                "createdAt": f"{day}T00:00:00+00:00"}

    majors = list(_MAJORS)
    played = (
        [("AcePilotX", "Ace P", event, 2) for event in majors]
        + [("SolPilotX", "Sol D", event, 20) for event in majors[3:]]
        + [("VetPilotX", "Vet R", event, 10) for event in majors[:6]]
        + [("Jordan C", "Jordan C", event, place)
           for event, place in zip(majors[:3], (30, 9, 40))]
    )
    decks += [entry(pilot, name, event, 66, place, _MAJORS[event])
              for pilot, name, event, place in played]
    decks.append(entry("Jordan C", "Jordan C", "NoFinish25", 12, None, "2025-05-01"))
    _write_covered(snap, decks)
    # After the fields are covered, since this one is to stay a top cut: eight
    # finishes on record of a field of 40.
    cut = [entry("Jordan C", "Jordan C", "TopCut25", 40, 3, "2025-06-01")] + [
        entry(f"Cut{place}PilotX", f"Cut{place} Z", "TopCut25", 40, place, "2025-06-01")
        for place in (1, 2, 4, 5, 6, 7, 8)]
    decks = json.loads((snap / "decks.json").read_text()) + cut
    (snap / "decks.json").write_text(json.dumps(decks))
    index = json.loads((snap / "cards_index.json").read_text())
    index["decks"].update({d["deckId"]: {"m": [], "s": []} for d in cut})
    (snap / "cards_index.json").write_text(json.dumps(index))
    return snap


def _standings_snapshot(tmp_path, snapshot_dir):
    """:func:`_leaderboard_snapshot` with what the standings' last four columns turn
    on (issue #417), each of which would move a number if it were counted wrong.

    Ace P, 2nd at all eight majors, also won an event of 80 that published only its
    top eight. Sol D's five majors are played on three archetypes: Grixis at the two
    oldest, Storm at the next two, and Lands at the newest, so two are level and the
    first by name is neither the newest nor the first a newest-first record meets.

    No pilot here has two decks at one event, and none can: the build reads two
    decks under one pilot at one event as two people (ADR 0004). That case is held
    on a record written by hand (``tests/test_app_pages.py``).
    """
    from graph7ph.query import _ordinal

    snap = _leaderboard_snapshot(tmp_path, snapshot_dir)
    decks = json.loads((snap / "decks.json").read_text())
    ace = next(d for d in decks if d["deckId"] == "x-AcePilotX-MajA")
    played = {"MajD": "Grixis", "MajE": "Grixis", "MajF": "Storm", "MajG": "Storm",
              "MajH": "Lands"}
    for deck in decks:
        if deck["pilot"] == "SolPilotX":
            name = played[deck["event"]]
            tag = f"engine:{name.lower()}"
            deck.update(engineTags=[tag], engineTagLabels={tag: name}, primaryTag=tag,
                        primaryTagWeights={tag: 100}, deckName=name,
                        name=deck["name"].replace("Grixis", name))
    extra = [
        {**ace, "deckId": f"x-{pilot}-BigCut25", "pilot": pilot, "event": "BigCut25",
         "name": f"{_ordinal(place)} {name} - Grixis - BigCut25",
         "eventId": "evt_bigcut25", "eventSize": 80, "placement": place,
         "placementNorm": (place - 1) / 79, "createdAt": "2025-06-01T00:00:00+00:00"}
        for place, (pilot, name) in enumerate(
            [("AcePilotX", "Ace P")] + [(f"Big{i}PilotX", f"Big{i} Y") for i in range(7)],
            start=1)
    ]
    (snap / "decks.json").write_text(json.dumps(decks + extra))
    index = json.loads((snap / "cards_index.json").read_text())
    index["decks"].update({d["deckId"]: {"m": [], "s": []} for d in extra})
    (snap / "cards_index.json").write_text(json.dumps(index))
    return snap


def _standings_table(demo) -> str:
    """The standings table the built app shows when it opens."""
    import gradio as gr

    (table,) = [b.value for b in demo.blocks.values()
                if isinstance(b, gr.HTML) and "class='standings'" in str(b.value)]
    return table


def _find_players(demo):
    """The app's own answer to the leaderboard's finder: the table it draws for the
    pilots found, by key."""
    return next(dep.fn for dep in demo.fns.values()
                if getattr(dep.fn, "__name__", "") == "find_players")


def test_the_standings_count_top_8s_best_finish_and_archetype_at_the_major_events(
    tmp_path, snapshot_dir
):
    # Issue #417. The last four columns are read off the major events the score
    # counts, the ones "Events" counts (ADR 0021). The event of 80 published only
    # its top eight, so it is no major event: Ace P's win there is not the best
    # finish and not a ninth top 8. A best finish reached more than once says how
    # often. Sol D's Grixis and Storm are level at two events each, and the one
    # named is the first by name.
    demo = _built_demo(tmp_path / "app", _standings_snapshot(tmp_path, snapshot_dir))
    rows = {row[1]: row for row in _standing_cells(_standings_table(demo))}

    assert list(rows) == ["Ace P", "Sol D"]
    assert rows["Ace P"][4:] == ["8", "8", "2nd \u00d78", "Grixis (8)"]
    assert rows["Sol D"][4:] == ["5", "0", "20th \u00d75", "Grixis (2)"]


def test_the_leaderboard_tab_is_its_lede_the_privacy_line_the_finder_and_one_card(
    tmp_path, snapshot_dir
):
    # Issue #417: in order, and nothing else. The finder is over every pilot on
    # record, holds six, and starts empty.
    import gradio as gr
    from graph7ph.db import open_for_reading

    demo = _built_demo(tmp_path / "app", _standings_snapshot(tmp_path, snapshot_dir))
    inside = _tab_blocks(demo, "Player leaderboard")

    def at(found) -> int:
        (index,) = [i for i, block in enumerate(inside) if found(block)]
        return index

    lede = at(lambda b: isinstance(b, gr.Markdown) and "t-lede" in (b.elem_classes or []))
    assert inside[lede].value == (
        "The leading players of the biggest events, and what each has done at them.")
    privacy = at(lambda b: isinstance(b, gr.HTML)
                 and "privacy-line" in (b.elem_classes or []))
    finder = at(lambda b: isinstance(b, gr.Dropdown))
    head = at(lambda b: isinstance(b, gr.HTML) and "t-result-title" in str(b.value))
    table = at(lambda b: isinstance(b, gr.HTML) and "class='standings'" in str(b.value))
    assert lede < privacy < finder < head < table
    assert _shown(inside[head].value).startswith("Standings How this is measured All 2 ")

    find = inside[finder]
    assert find.label == "Find players (up to six)"
    assert find.multiselect and find.max_choices == 6 and not find.value
    panel = find.parent
    while not isinstance(panel, gr.Group):
        panel = panel.parent
    assert panel.elem_classes == ["control-panel"]
    pilots = pilot_catalogue(open_for_reading(tmp_path / "app" / "graph"))
    assert sorted(key for _, key in find.choices) == sorted(key for _, key in pilots)

    # What is on show: the finder's panel and the standings' card. The card that
    # states a refusal is in the tab and down, and no chart is.
    assert [(group.elem_classes, group.visible)
            for group in inside if isinstance(group, gr.Group)] == [
        (["control-panel"], True), (["insight-card", "standings-card"], True),
        (["insight-card"], False)]
    assert not [b for b in inside if isinstance(b, gr.Plot)]


def test_a_find_draws_the_players_found_over_the_board_the_app_opened_with(
    tmp_path, snapshot_dir
):
    # Issue #417, on a known record: Ace P and Sol D are ranked, Vet R holds six
    # major events and one recent of the two, the fixture's own pilot three, and
    # its other pilot none.
    demo = _built_demo(tmp_path / "app", _standings_snapshot(tmp_path, snapshot_dir))
    opened = _standings_table(demo)
    find = _find_players(demo)
    board = _standing_rows(opened)

    # Nobody found is the table as it opened, however the finder says so.
    assert find([]) == find(None) == opened
    assert "class='found'" not in opened

    table = find(["SolPilotX", "Jordan C", "AmberTealViper", "VetPilotX"])
    assert _standing_rows(table) == board
    assert _standing_rows(table, "found") == [
        "Found",
        board[1],
        "\u2013 Jordan C Not ranked yet 3 of 5 major events",
        "\u2013 Tom S Not ranked yet 0 of 5 major events",
        "\u2013 Vet R Not ranked yet 1 of 2 in the last twelve months",
        "All 2",
    ]
    assert re.findall(r"<tr class='lit' data-at='(\d+)'", table) == ["1"]

    # Six and no seventh, and a key the record does not hold names nobody.
    seven = ["SolPilotX", "Jordan C", "AmberTealViper", "VetPilotX", "AcePilotX",
             "Big0PilotX", "Big1PilotX"]
    assert len(_standing_rows(find(seven), "found")) == 6 + 2
    assert find(["nobody-by-this-key"]) == opened


def _pilot_page(demo, pilot: str) -> tuple[str, str]:
    """A pilot's head and Finishes card, as the app's own draw hands them over."""
    draw = next(dep.fn for dep in demo.fns.values()
                if getattr(dep.fn, "__name__", "") == "draw_pilots")
    head, _, finishes, _, _ = draw("pilot_overview", pilot)
    return head["value"], finishes["value"]


def _shown(markup: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def _boxes(head: str) -> list[tuple[str, str, str]]:
    """The boxes after the leaderboard's in a pilot's head: label, value and note."""
    return [tuple(_shown(part) for part in box) for box in re.findall(
        r"<div class='tile'><div class='tile-label'>(.*?)</div>"
        r"<div class='tile-value'>(.*?)</div><div class='tile-note'>(.*?)</div></div>",
        head)]


def test_a_ranked_pilots_page_leads_with_the_rank_and_range_the_leaderboard_tab_gives_them(
    tmp_path, snapshot_dir
):
    # Issue #412. The rank and both ends of the bar are the Player leaderboard
    # tab's own row for that pilot: read here off the standings table the built
    # app shows, and off the head the app's own draw hands the page.
    demo = _built_demo(tmp_path / "app", _leaderboard_snapshot(tmp_path, snapshot_dir))
    rows = {
        key: (rank, track) for rank, key, track in re.findall(
            r"<tr[^>]*><td[^>]*>(\d+)</td><td[^>]*>.*?data-key='([^']*)'.*?"
            r"<span class='rank-track'[^>]*style='([^']*)'", _standings_table(demo))
    }
    # 2nd at eight majors outranks 20th at five, and nobody else is ranked.
    assert {key: rank for key, (rank, _) in rows.items()} == {
        "AcePilotX": "1", "SolPilotX": "2"}

    for pilot, said in (("AcePilotX", "1st"), ("SolPilotX", "2nd")):
        head, _ = _pilot_page(demo, pilot)
        assert f"<span class='tile-value'>{said}</span> of 2 ranked players" in head
        assert "style='--places:2'" in head
        (track,) = re.findall(r"<span class='rank-track'[^>]*style='([^']*)'", head)
        assert track == rows[pilot][1], pilot
        low, high = re.search(r"--low:(\d+);--high:(\d+)", track).groups()
        majors = 8 if pilot == "AcePilotX" else 5
        assert (f"aria-label='Could sit anywhere from {'1st' if low == '1' else '2nd'} "
                f"to {'1st' if high == '1' else '2nd'}, read off {majors} major events'"
                ) in head
        assert "Not ranked yet" not in head


def test_a_pilot_who_is_not_ranked_reads_what_they_hold_of_what_the_leaderboard_asks(
    tmp_path, snapshot_dir
):
    # No major event, three of the five, and the five with one recent of the two.
    demo = _built_demo(tmp_path / "app", _leaderboard_snapshot(tmp_path, snapshot_dir))

    def box(pilot: str) -> tuple[str, int]:
        head, _ = _pilot_page(demo, pilot)
        lead = head[head.index("<div class='tile lead'>"):].split("<div class='tile'>")[0]
        return _shown(lead), lead.count("class='pip on'")

    assert box("AmberTealViper") == (
        "Player leaderboard Not ranked yet 0 of 5 major events", 0)
    assert box("Jordan C") == ("Player leaderboard Not ranked yet 3 of 5 major events", 3)
    assert box("VetPilotX") == (
        "Player leaderboard Not ranked yet 1 of 2 in the last twelve months", 5)


def test_a_pilot_with_an_archetype_at_three_events_has_the_specialisation_card_and_no_graph(
    tmp_path, snapshot_dir
):
    # Issue #419: a pilot's page is the head, the Finishes card and, for a pilot
    # with some archetype at three events or more, the Specialisation card, which
    # replaces the Archetype affinity graph. The fixture's pilot here has seven
    # events, all on Grixis and all in tempo decks. Another has one event, and
    # gets no card and nothing in its place.
    demo = _built_demo(tmp_path / "app", _leaderboard_snapshot(tmp_path, snapshot_dir))
    draw = next(dep.fn for dep in demo.fns.values()
                if getattr(dep.fn, "__name__", "") == "draw_pilots")

    head, _, finishes, shown, card = draw("pilot_overview", "Jordan C")

    assert shown["visible"] is True
    said = _shown(card["value"])
    assert said.startswith(
        "Specialisation How this is measured All 7 events on Grixis. "
        "1 archetype in 1 broad class. Archetype Events Share Top 8s Wins "
        "Grixis 7 100% 2 0 By broad class 7 of 7 events in tempo decks.")
    # The head leaves the most-played archetype to the card, and the chart's key
    # counts nothing, since the table does.
    assert [label for label, _, _ in _boxes(head["value"])] == [
        "Events played", "Top 8s", "Best finish"]
    assert ">Grixis</span>" in finishes["value"] and "Grixis (7)" not in finishes["value"]
    # Nothing on the page draws a graph.
    drawn = head["value"] + finishes["value"] + card["value"]
    assert "<iframe" not in drawn and "Archetype affinity" not in drawn

    head, _, finishes, shown, card = draw("pilot_overview", "AmberTealViper")
    assert shown["visible"] is False and card["value"] == ""
    assert "<iframe" not in head["value"] + finishes["value"]


def test_a_pilots_boxes_count_the_whole_record_top_cut_only_events_included(
    tmp_path, snapshot_dir
):
    # Issue #412, the owner's ruling of 2026-12-13. Seven events of the twelve on
    # record. Two ended in a top 8: 5th of 19, and 3rd at the event that published
    # only its top eight, which every average in the app leaves out (ADR 0021) and
    # this count does not. 9th, 12th, 30th and 40th did not, and the event with no
    # finish on record counts as played. Two of seven is 28.6%.
    from graph7ph.db import open_for_reading
    from graph7ph.trends import _cut_only_events

    demo = _built_demo(tmp_path / "app", _leaderboard_snapshot(tmp_path, snapshot_dir))
    assert "TopCut25" in _cut_only_events(open_for_reading(tmp_path / "app" / "graph"))

    head, finishes = _pilot_page(demo, "Jordan C")

    # All seven on Grixis, so the Specialisation card is under the chart and the
    # head has no most-played box (issue #419).
    assert _boxes(head) == [
        ("Events played", "7 (58%)", "of 12 on record"),
        ("Top 8s", "2 (29%)", "of 7 events played"),
        ("Best finish", "3rd", "once"),
    ]
    assert head.index("tile lead") < head.index("Events played")
    # The card under it is the chart, with nothing under its title, and no average
    # of the pilot's finishes is anywhere on the page.
    assert finishes.count("class='fin-dot") == 7 and "class='caption'" not in finishes
    assert "on average" not in head + finishes


def test_a_pilot_with_one_or_two_events_gets_the_leaderboard_box_alone(
    tmp_path, snapshot_dir
):
    # Each of the four boxes would only repeat the event blocks under it.
    demo = _built_demo(tmp_path / "app", _leaderboard_snapshot(tmp_path, snapshot_dir))

    head, finishes = _pilot_page(demo, "AmberTealViper")

    assert "<div class='tiles led alone'>" in head and _boxes(head) == []
    assert "<div class='caption'>1 event.</div>" in finishes


def test_the_leaderboard_is_worked_out_when_the_app_starts_and_not_on_a_page_or_a_find(
    tmp_path, snapshot_dir, monkeypatch
):
    # A rank's range is a thousand resamples of the whole field, so it is read once:
    # a pilot's page and a find on the leaderboard (#417) both draw from it.
    from graph7ph import trends
    from graph7ph.app import build_app
    from graph7ph.build import build_graph
    from graph7ph.models import load_snapshot

    artifact = tmp_path / "graph"
    build_graph(load_snapshot(_leaderboard_snapshot(tmp_path, snapshot_dir)), artifact)
    resampled = []
    resample = trends._rank_intervals
    monkeypatch.setattr(
        trends, "_rank_intervals",
        lambda records: resampled.append(len(records)) or resample(records))

    demo = build_app(artifact)
    at_startup = list(resampled)
    assert at_startup
    for pilot in ("AcePilotX", "Jordan C", "SolPilotX"):
        _pilot_page(demo, pilot)
    find = _find_players(demo)
    for found in (["AcePilotX"], ["SolPilotX", "Jordan C"], []):
        find(found)
    assert resampled == at_startup


def test_a_drawn_pilot_page_draws_a_diamond_at_the_pilots_major_event_and_no_other(
    tmp_path, snapshot_dir
):
    # The fixture's pilot holds a field of 19 and one of 31. Given two more events,
    # one in a field of 65 and one in a field of 11, the page is a chart of four
    # dots, and the one event over the leaderboard's 64 is the diamond.
    import shutil

    snap = tmp_path / "snap"
    shutil.copytree(snapshot_dir, snap)
    decks = json.loads((snap / "decks.json").read_text())
    template = next(d for d in decks if d["pilot"] == "Jordan C")
    for event, field, month in (("Big24", 65, "04"), ("Small24", 11, "10")):
        decks.append({**template, "deckId": f"x-{event}",
                      "name": f"4th Jordan C - Grixis - {event}",
                      "event": event, "eventId": f"evt_{event.lower()}", "eventSize": field,
                      "placement": 4, "placementNorm": 3 / (field - 1),
                      "createdAt": f"2024-{month}-01T00:00:00+00:00"})
    _write_covered(snap, decks)

    demo = _built_demo(tmp_path / "app", snap)
    draw = next(dep.fn for dep in demo.fns.values()
                if getattr(dep.fn, "__name__", "") == "draw_pilots")
    card = draw("pilot_overview", "Jordan C")[2]["value"]

    dots = re.findall(r"<button[^>]*class='(fin-dot[^']*)'[^>]*aria-label='([^']*)'", card)
    assert len(dots) == 4
    assert [name for classes, name in dots if "major" in classes.split()] == [
        "Big24, 4 / 65, major event"]
    assert "Major event (1)" in card


def test_a_drawn_pilot_page_carries_the_decided_mark_and_its_legend(
    tmp_path, snapshot_dir
):
    # AC (#199): the whole path, record to rendered card, through the app's own draw
    # rather than the two halves separately: a query that marks the rank and a header
    # that explains it still leave a reader with nothing if the two are never joined.
    # The fixture is copied with one deck's source placement removed, which is the real
    # case (Pats Birthday Brawl numbers nothing though every title opens with a rank),
    # so "12th" is recovered from the title alone and the card must say so.
    decks = json.loads((snapshot_dir / "decks.json").read_text())
    for deck in decks:
        if deck["deckId"] == "pkUbzmgN3UeqaWdYQYRgRg":
            deck["placement"] = deck["placementNorm"] = None
    (tmp_path / "snapshot").mkdir()
    (tmp_path / "snapshot" / "decks.json").write_text(json.dumps(decks))
    (tmp_path / "snapshot" / "cards_index.json").write_text(
        (snapshot_dir / "cards_index.json").read_text()
    )

    demo = _built_demo(tmp_path / "app", tmp_path / "snapshot")
    draw = next(dep.fn for dep in demo.fns.values()
                if getattr(dep.fn, "__name__", "") == "draw_pilots")
    # A pilot pick draws the head and the Finishes card (#411), then the
    # Specialisation card where the pilot has one (#419); the Finishes card is the
    # third value back (head, results stack, finishes, and the other card's two).
    card = draw("pilot_overview", "Jordan C")[2]["value"]

    assert "<div class='t-result-title'>Finishes</div>" in card
    assert f"12{numfmt.IMPUTED_MARK} / 31" in card   # the rank reads as decided
    assert "a number this project worked out" in card  # and the card says what that means
    # Jordan C's other deck is the source's own 5th, and it stays unmarked, so the mark
    # separates the two rather than labelling every rank on the card.
    assert "5 / 19" in card and f"5{numfmt.IMPUTED_MARK}" not in card


def test_a_state_message_reads_in_the_app_type_not_an_inline_styled_div():
    # AC (#114): the states with nothing (or not yet) to draw share one on-theme
    # treatment. `_state_message` is that treatment for the four rendered ones (nothing
    # picked, empty result, SliceTooSmall, too-large-to-draw); the fifth, running, is the
    # framework's own progress indicator (AC2), not a message this helper renders. It
    # retires the hand-styled inline divs (`style='padding:1rem;font-family:sans-serif'`)
    # that overrode the theme font with a system sans, rendering instead in the app's own
    # body type role on the tokens, with no inline style. The message is free text, so escaped.
    from graph7ph.app import _state_message

    msg = _state_message("No decks match these filters.")
    assert "t-state" in msg  # the shared state class
    assert "t-body" in msg   # the app's own body type role, not a system sans
    assert "font-family" not in msg  # the retired inline sans-serif is gone
    assert "style=" not in msg       # the class carries the treatment, not inline style
    assert "No decks match these filters." in msg

    escaped = _state_message("A<b> matched")
    assert "A<b>" not in escaped
    assert "A&lt;b&gt;" in escaped


def test_the_too_large_state_refuses_in_one_line_through_the_shared_treatment():
    # AC (#114): the too-large-to-draw state (`_refine_alert`) speaks in one short line
    # in the app's voice through the shared on-theme treatment, not the old multi-
    # paragraph inline-styled div with a <ul> of suggestions. It states the count, the
    # kind flooding the view, and what to do (narrow the filters), and shares the
    # state class so it reads the same as every other state. What to do is to narrow
    # the filters and nothing more: since #328 a changed filter redraws by itself on
    # every view that has one, so there is no Draw to send the reader back to.
    from graph7ph.explore import RenderPlan
    from graph7ph.app import _refine_alert

    plan = RenderPlan(
        render=False, node_count=1234, threshold=250,
        by_kind={"Card": 900, "Deck": 334},
    )
    msg = _refine_alert(plan)

    assert "t-state" in msg          # the same on-theme treatment as the other states
    assert "font-family" not in msg  # not the retired inline-styled div
    assert "<ul>" not in msg and "<li>" not in msg  # one line, not a bulleted paragraph
    assert "<p>" not in msg          # no multi-paragraph body
    assert "1,234" in msg            # the count, with a thousands separator
    assert "cards" in msg            # names the kind flooding the view
    assert "250" in msg              # the draw limit
    assert "Narrow the filters" in msg  # says what to do
    assert "Draw" not in msg         # and names no button: most views have none now


def test_the_subject_is_stated_once_and_escaped():
    # AC (#132, §14): the subject is stated once for the whole result, above the cards,
    # never echoed in each plot title. The kind prefix reads in reader language and the
    # names are free-text display labels, escaped into the markup.
    one = _subject_line("Pilot", "Ada L")
    assert "subject-line" in one
    assert "Ada L" in one

    pair = _subject_line("Head-to-head", "Ada L", "Bob C")
    assert "Ada L" in pair and "Bob C" in pair and " vs " in pair

    escaped = _subject_line("Card", "A<b>")
    assert "A<b>" not in escaped
    assert "A&lt;b&gt;" in escaped


def _gems(*cards, luck=1.0):
    """A gem subgraph from ``(archetype, canon, decks, top, pilots, chance)`` tuples."""
    nodes, edges = [], []
    for tag, canon, decks, top, pilots, chance in cards:
        arch, card = f"arch:{tag}", f"card:{tag}:{canon}"
        if arch not in {n.id for n in nodes}:
            nodes.append(Node(arch, tag.title(), "Archetype", decks=100))
        nodes.append(Node(card, canon.title(), "Card", decks=decks, total_decks=100,
                          top_decks=top, pilots=pilots, gem_luck=chance))
        edges.append(Edge(arch, card, "IN"))
    nodes.append(Node("deck:d1", "p - Storm", "Deck"))
    return Subgraph(nodes=nodes, edges=edges, expected_by_luck=luck)


def test_every_gem_states_the_whole_claim_beside_its_odds():
    # Issue #184: the picture draws which best decks run which card and carries no
    # number at all, so the table is where the claim is stated. Each row is the claim
    # in the order it is built: the card, the archetype every term was measured inside,
    # how rare it is there, how much of it is in that archetype's best third, how many
    # pilots those decks belong to, and how often chance alone does that much.
    table = _gem_table(_gems(
        ("lands", "port", 21, 13, 10, 0.0039),
        ("bant", "leyline", 24, 18, 3, 0.00001),
    ))

    assert table.count("<tr") == 5  # the header row, and per archetype a line and a gem
    # The archetype heads its gems: two gems from two archetypes are two claims, and
    # the list spans the format now.
    assert ">Lands<" in table and ">Bant<" in table
    # The decks the graph draws are not rows in it.
    assert "Storm" not in table
    assert ">21<" in table and ">13<" in table and ">10<" in table
    assert numfmt.share(0.0039) in table

    # Grouped by archetype, and within one archetype the longest odds lead: a gem is
    # a claim about its own archetype, so a flat ranking would invite reading two
    # archetypes' cards against each other.
    rows = _gem_table(_gems(
        ("lands", "port", 21, 13, 10, 0.0039),
        ("bant", "leyline", 24, 18, 3, 0.00001),
        ("lands", "vault", 10, 8, 6, 0.0002),
    ))
    assert [c for c in ("Leyline", "Vault", "Port") if c in rows] == [
        "Leyline", "Vault", "Port"
    ]
    assert rows.index("Leyline") < rows.index("Vault") < rows.index("Port")


def test_each_archetype_heads_its_own_gems_so_each_block_reads_apart():
    # The rows are grouped, and a group is only useful if a reader can see where one
    # archetype's gems stop. Each archetype is named once, on a line of its own over
    # its gems (issue #329: the one table draws hairline rows only, so the band every
    # other archetype used to take is gone, and so is the column that named the
    # archetype on every row, which is most of what took the table past a phone's card).
    table = _gem_table(_gems(
        ("lands", "port", 21, 13, 10, 0.0039),
        ("lands", "vault", 10, 8, 6, 0.0002),
        ("bant", "leyline", 24, 18, 3, 0.00001),
        ("storm", "ritual", 9, 7, 5, 0.0001),
    ))
    rows = re.findall(r"<tr[^>]*>.*?</tr>", table)[1:]  # past the header

    read = [("group" if "class='group'" in row else "gem",
             re.findall(r"<t[dh](?: [^>]*)?>([^<]*)", row)[0]) for row in rows]
    assert read == [
        ("group", "Bant"), ("gem", "Leyline"),
        ("group", "Lands"), ("gem", "Vault"), ("gem", "Port"),
        ("group", "Storm"), ("gem", "Ritual"),
    ]
    assert "band" not in table
    assert table.count(">Lands<") == 1  # named once a block, not on each of its rows


def test_every_class_the_gem_table_emits_is_one_the_stylesheet_draws():
    # The table is raw markup the app builds, so a class named here and nowhere in the
    # stylesheet renders as an unstyled browser default table on a dark card: the
    # grouping would simply not be drawn.
    table = _gem_table(_gems(
        ("lands", "port", 21, 13, 10, 0.0039),
        ("lands", "vault", 10, 8, 6, 0.0002),
    ))
    css = theme.build_css()

    classes = set(re.findall(r"class='([^']+)'", table))
    for name in {c for group in classes for c in group.split()}:
        assert f".{name}" in css, name


def test_a_vanishing_chance_reads_as_below_the_smallest_share_not_as_zero():
    # The strongest gems on the built graph sit far under 0.005%, which the app's share
    # convention rounds to a flat "0%". "Chance alone would never do this" is a
    # different claim from "chance alone does this less often than we can write", and
    # only the second one is true.
    table = _gem_table(_gems(("bant", "leyline", 24, 18, 3, 1.8e-11)))

    assert ">0%<" not in table
    assert f"&lt;{numfmt.share(0.0001)}" in table

    # And only where the convention truly cannot write it: a chance it can write is
    # written, since an "under" that swallowed writable values would overstate them.
    writable = _gem_table(_gems(("lands", "vault", 10, 8, 6, 0.00007)))
    assert f">{numfmt.share(0.00007)}<" in writable
    assert "&lt;" not in writable


def test_the_gem_caption_says_what_the_list_is_and_nothing_else():
    # One clause: how many gems, and the cut they were found in. The false-positive
    # count the rule carries is real and stays on the page, but not here: it is a
    # property of the list and of no row, so raising it beside the table asks "which
    # ones?" at the one place with no room to answer. It lives in the FAQ instead,
    # inside the answer to that question (`faq-gems-certainty`).
    caption = _gem_caption(_gems(
        ("lands", "port", 21, 13, 10, 0.0039),
        ("bant", "leyline", 24, 18, 3, 0.00001),
        ("jeskai", "noon", 29, 17, 15, 0.0023),
        luck=9.45,
    ))

    # The luck value is planted with digits the caption's own numbers (the count, the
    # cut, MIN_GEM_SLICE) cannot produce, so "9" catches it under any rendering.
    assert "3 gems" in caption
    assert f"best {GEM_TOP_CUT:.0%}" in caption
    assert "chance" not in caption and "9" not in caption

def test_band_over_a_non_crossing_segment_is_one_trapezoid_tinted_by_the_upper_line():
    # a stays above b across the segment, so a single polygon carries a_above True.
    polys = list(_between_line_polys([(0, 0.8, 0.2), (1, 0.9, 0.3)]))

    assert len(polys) == 1
    xs, ys, a_above = polys[0]
    assert a_above is True
    assert xs == [0, 1, 1, 0]
    assert ys == [0.8, 0.9, 0.3, 0.2]


def test_band_splits_at_a_crossing_so_each_half_takes_the_line_above_it_there():
    # a starts below b and ends above: two halves meeting at the crossing, the first
    # tinted for b (a_above False), the second for a (a_above True).
    polys = list(_between_line_polys([(0, 0.2, 0.8), (2, 0.8, 0.2)]))

    assert len(polys) == 2
    (xs0, ys0, a_above0), (xs1, ys1, a_above1) = polys
    assert (a_above0, a_above1) == (False, True)
    # The crossing is the shared apex of both triangles: midway here, y = 0.5.
    assert xs0[1] == 1 and ys0[1] == 0.5
    assert xs1[0] == 1 and ys1[0] == 0.5


def test_a_null_end_on_either_line_breaks_the_band_over_that_segment():
    # b is unscored at the middle event, so neither adjoining segment fills.
    polys = list(_between_line_polys([(0, 0.8, 0.2), (1, 0.5, None), (2, 0.6, 0.3)]))

    assert polys == []


def test_two_lines_equal_across_a_segment_draw_no_band():
    assert list(_between_line_polys([(0, 0.5, 0.5), (1, 0.5, 0.5)])) == []


def test_every_range_control_is_one_plain_strip_with_no_instruction_and_no_tint():
    # AC (#335): under each timeline sat a 44px slab in the app's accent reading "Time
    # range filter (drag to slice)". It is a neutral strip that says nothing: about
    # half as tall, since the prototype's 12px was ruled too easy to miss and the slab
    # too much. AC (#366): the landscape kept the slab and now carries the same strip,
    # so this reads all four charts that have a range control, the three timelines and
    # the landscape, and holds them to each other as well as to the ruling: a second
    # look for one of them fails here.
    series = Series(cells=[
        _h2h_point(event="GP", date=datetime(2024, 3, 1), field_size=100,
                        placement_a=1, norm_a=0.0, placement_b=50, norm_b=0.5),
        _h2h_point(event="PT", date=datetime(2024, 6, 1), field_size=80,
                        placement_a=40, norm_a=0.5, placement_b=1, norm_b=0.0),
    ])
    neutral = _rgba(theme.TOKENS["text-dim"], 1).removesuffix(", 1)")
    timelines = (
        _head_to_head_figure("Ada L", "Bob C", series),
        _archetype_timeline_figure(
            "Storm", "Lands", _timeline_points((1, 0.2, 3, 0.4, 2), (2, 0.6, 1, 0.3, 4)),
        ),
        _archetype_timeline_figure(
            "Storm", None, _timeline_points((1, 0.2, 3), (2, 0.6, 1)),
        ),
    )
    landscape = _landscape_figure(_landscape_cells(
        ("grixis", 30, 0.45), ("storm", 20, 0.4), ("lands", 10, 0.55),
    ))
    looks = set()
    for fig in (*timelines, landscape):
        assert "245,158,11" not in fig.to_json()  # the amber retired in #85, at any opacity
        slider = fig.layout.xaxis.rangeslider
        assert slider.visible
        assert not [a.text for a in fig.layout.annotations
                    if "filter" in a.text or "drag" in a.text]
        # The neutral ink a reference line is drawn in, at whatever strength: never the
        # accent the slab wore.
        assert slider.bgcolor.startswith(neutral)
        assert slider.bordercolor.startswith(neutral)
        looks.add((slider.bgcolor, slider.bordercolor, slider.borderwidth))
        # Plotly's own rule for the band: `thickness` of the plot the margins leave.
        margin = fig.layout.margin
        band = slider.thickness * ((fig.layout.height or 450) - margin.t - margin.b)
        assert band == pytest.approx(24)
        # The preview is parked off the 0-1 score band, or the strip draws a second
        # copy of the points and reads as a broken plot rather than as a control.
        assert tuple(slider.yaxis.range) == (10, 11)
        # Nothing reserves room for the strip by hand; Plotly's autoexpand sizes the
        # bottom to the strip, the ticks and the axis title exactly. A hand-set floor
        # is added to rather than absorbed, and the one the landscape carried left
        # 55px of empty card under the axis title.
        assert fig.layout.margin.b == 8
    # One fill, one edge, one edge width between the four.
    assert len(looks) == 1
    for fig in timelines:
        # The legend takes the room above the plot while the shared styler's tight
        # bottom, read above, survives underneath, from two separate calls: a layout
        # update that replaced rather than merged would cramp the chart without
        # changing a colour this test reads.
        assert fig.layout.margin.t == 48


def test_head_to_head_gives_each_pilot_a_colour_of_their_own():
    # AC (§5-6): head-to-head is two lines, ≤8, so each pilot takes a direct colour
    # from the shared eight-hue set (slot 1, slot 2), not a position in a long
    # recycled wheel. Colour follows the entity: the pilot named first is blue.
    series = Series(cells=[
        _h2h_point(event="GP", date=datetime(2024, 3, 1), field_size=100,
                        placement_a=1, norm_a=0.0, placement_b=50, norm_b=0.5),
        _h2h_point(event="PT", date=datetime(2024, 6, 1), field_size=80,
                        placement_a=40, norm_a=0.5, placement_b=1, norm_b=0.0),
    ])
    fig = _head_to_head_figure("Ada L", "Bob C", series)
    by_name = {t.name: t for t in fig.data if t.name in ("Ada L", "Bob C")}

    assert by_name["Ada L"].marker.line.color == palette.CATEGORICAL[0]
    assert by_name["Bob C"].marker.line.color == palette.CATEGORICAL[1]


def _h2h_point(
    event, date, field_size, placement_a=3, norm_a=2 / 23,
    placement_b=5, norm_b=4 / 23, **decided,
) -> HeadToHeadPoint:
    """A shared event's point, every value the source's own unless ``decided`` says.

    The point requires a rule beside each of its three numbers, since a null there
    is the claim that the source's own value stands rather than an absence (ADR
    0016). Only the provenance tests have anything to say about them, so this
    spells the null case once for the rest.
    """
    return HeadToHeadPoint(
        event=event, date=date, field_size=field_size,
        placement_a=placement_a, norm_a=norm_a,
        placement_b=placement_b, norm_b=norm_b,
        **{"field_imputed": None, "placement_imputed_a": None,
           "norm_imputed_a": None, "placement_imputed_b": None,
           "norm_imputed_b": None, **decided},
    )


def _h2h_provenance_series() -> Series:
    # One event of each kind. At PBB the field is Rule B's floor of 24, Ada's third
    # place was read off her deck's title, and neither norm was scored by the source,
    # so all three of her numbers are the project's. SSWam's 88 is the source's own
    # count and every number on that point is the source's.
    return Series(cells=[
        _h2h_point("PBB", datetime(2024, 3, 1), 24,
                   field_imputed="B", placement_imputed_a="title-range",
                   norm_imputed_a="minted", norm_imputed_b="minted"),
        _h2h_point("SSWam", datetime(2024, 6, 1), 88),
    ])


def _caption_lines(caption: str | None) -> list[str]:
    """The caption's legends, one per rendered line.

    Reads the divs rather than the joined string, because whether the legends land on
    separate lines is the thing under test: HTML collapses the whitespace between them.
    """
    return re.findall(r"<div class='caption'>(.*?)</div>", caption or "")


def test_head_to_head_hover_marks_the_numbers_the_project_decided():
    # AC (#166): a value the project decided renders identically to a counted one, so
    # the hover asserts a domain rule as a measurement. The mark lands on each decided
    # number and only on it, PBB carrying all three and SSWam none.
    fig = _head_to_head_figure("Ada L", "Bob C", _h2h_provenance_series())
    ada = next(t for t in fig.data if t.name == "Ada L")
    bob = next(t for t in fig.data if t.name == "Bob C")

    assert list(ada.customdata[0]) == ["0.91* (1 = 1st)", "3* / 24*"]
    assert list(ada.customdata[1]) == ["0.91 (1 = 1st)", "3 / 88"]
    # Bob's placement at PBB is the source's own, so only his score and the field
    # they share carry a mark: the three numbers are decided one at a time.
    assert list(bob.customdata[0]) == ["0.83* (1 = 1st)", "5 / 24*"]


def test_head_to_head_caption_explains_the_mark_only_where_one_is_drawn():
    # One legend line for the whole plot, and only when the plot actually carries a
    # mark: a caption explaining an asterisk nobody can see is chrome (§14).
    caption = _head_to_head_caption(_h2h_provenance_series())
    assert caption is not None
    assert re.sub(r"<[^>]+>", "", caption).startswith(numfmt.IMPUTED_MARK)

    clean = Series(cells=[_h2h_point("SSWam", datetime(2024, 6, 1), 88)])
    assert _head_to_head_caption(clean) is None


def test_head_to_head_caption_ignores_a_mark_on_a_point_that_never_draws():
    # A value no rule could recover is `none` on a null norm: the point is a gap in
    # the line, so it puts no mark on screen and must not summon a legend for one.
    unscored = Series(cells=[
        HeadToHeadPoint(event="GGWAD", date=datetime(2024, 6, 1), field_size=28,
                        field_imputed="A",
                        placement_a=None, norm_a=None,
                        placement_b=None, norm_b=None,
                        placement_imputed_a="none", norm_imputed_a="none",
                        placement_imputed_b="none", norm_imputed_b="none"),
    ])
    assert _head_to_head_caption(unscored) is None


def test_adoption_colours_each_card_by_entity_from_the_shared_palette():
    # AC (§5): the cards on one adoption axis (subject first, then compares) each take
    # a direct hue from the shared set in fixed order, the subject blue.
    def one(count):
        return Series(cells=[AdoptionCell(year=2024, count=count, share=count / 1000,
                                          year_total=1000)])
    fig = _adoption_figure([("Sol Ring", one(30)), ("Mana Crypt", one(20))])
    by_name = {t.name: t for t in fig.data}

    assert by_name["Sol Ring"].marker.line.color == palette.CATEGORICAL[0]
    assert by_name["Mana Crypt"].marker.line.color == palette.CATEGORICAL[1]


def test_share_chart_ticks_and_hovers_speak_the_one_numeric_convention():
    # AC (§4): every share axis tick and every hovered share is the one convention,
    # produced by numfmt, not a second ad-hoc format. Read the tick format off the
    # axis and the share off the hover data, both against numfmt's own output, so a
    # chart that hardcoded `.2%` or a bare float trips this.
    from graph7ph import numfmt

    fig = _trend_figure(_meta_series(("aggro", 2024, 0.0673)), ["aggro"])
    trace = fig.data[0]

    assert fig.layout.yaxis.tickformat == numfmt.SHARE_TICKFORMAT
    # The hover carries the share and the count/sample-size, both via numfmt.
    assert trace.customdata[0][0] == numfmt.share(0.0673) == "7%"
    assert trace.customdata[0][1] == numfmt.count_of(67, 1000, "decks")


def test_a_chart_title_is_a_page_heading_not_plotly_font_inside_the_image():
    # AC (§6): a chart's title leaves the Plotly figure and becomes a page heading in
    # the app's own type, so a result reads as a heading on the page rather than font
    # baked into an image. The heading helper carries the result-title type role (the
    # same §3 role the graph results title in), and the figures themselves draw no
    # Plotly title.
    heading = _chart_heading("Pilot performance: Ada L")
    assert "t-result-title" in heading
    assert "Pilot performance: Ada L" in heading

    figures = [
        _trend_figure(_meta_series(("aggro", 2024, 0.3)), {"aggro"}),
        _adoption_figure([("Sol Ring", Series(cells=[
            AdoptionCell(year=2024, count=30, share=0.03, year_total=1000),
        ]))]),
    ]
    for fig in figures:
        assert not fig.layout.title.text  # no Plotly-font title baked into the image


def test_a_chart_heading_escapes_a_subject_that_carries_markup():
    # The subject in a heading is a free-text display label, so an angle bracket in a
    # name is escaped into the markup rather than injected, as the graph result header
    # already does.
    heading = _chart_heading("Card adoption over time: A<b>")
    assert "A<b>" not in heading
    assert "A&lt;b&gt;" in heading


def test_chart_gridlines_and_axes_ride_the_design_tokens_not_a_stray_grey():
    # AC (issue #112, §2/§6): the committed dark theme retires the theme-neutral
    # greys. Gridlines take the hairline border token, axis/tick text the muted
    # token, and the `#9ca3af` the theme-neutral era set the font to is gone. Read
    # off the figure the chart actually draws, so a regression to a hardcoded grey
    # trips this.
    fig = _trend_figure(_meta_series(("aggro", 2024, 0.3), ("aggro", 2025, 0.2)), {"aggro"})

    assert fig.layout.xaxis.gridcolor == theme.TOKENS["border"]
    assert fig.layout.yaxis.gridcolor == theme.TOKENS["border"]
    assert fig.layout.xaxis.linecolor == theme.TOKENS["text-mute"]
    assert fig.layout.font.color == theme.TOKENS["text-mute"]
    # The whole figure, serialised, must not carry the retired theme-neutral grey.
    assert "#9ca3af" not in fig.to_json()


def test_chart_chrome_is_set_in_the_app_face_not_plotly_default():
    # AC (#85, criterion 1): "a written design direction exists ... every surface
    # follows it". A figure that never names a font renders its axis titles, ticks,
    # legend and hovers in Plotly's own `"Open Sans", verdana, arial` -- a stack
    # nothing else on the page uses, so the charts read as embedded images rather than
    # as part of the page. Asserted on every figure the app draws, since the styling
    # they share is the only place this can be set once.
    figures = [
        _trend_figure(_meta_series(("aggro", 2024, 0.3)), {"aggro"}),
        _adoption_figure([("Sol Ring", Series(cells=[
            AdoptionCell(year=2024, count=30, share=0.03, year_total=1000),
        ]))]),
    ]
    for fig in figures:
        assert fig.layout.font.family == theme.FONT_STACK
        assert "verdana" not in fig.to_json().lower()


def test_every_charts_hover_box_is_set_in_the_app_face_and_tokens():
    # AC (#325): the box over a hovered point takes the app's body face and its
    # surface, border and text tokens. Left unstated the chart library fills it with
    # the colour of the trace under it, outlines and letters it in whichever of dark
    # grey and white contrasts with that, and sets it in Arial whatever the figure's
    # own font is. The running page holds the drawn box for the chart Meta opens on
    # (`tests/test_explorer_page.py`); this holds what all five charts ask for.
    figures = [
        _trend_figure(_meta_series(("aggro", 2024, 0.3)), {"aggro"}),
        _adoption_figure([("Sol Ring", Series(cells=[
            AdoptionCell(year=2024, count=30, share=0.03, year_total=1000),
        ]))]),
        _landscape_figure(_landscape_cells(("grixis", 30, 0.45), ("storm", 20, 0.4))),
        _head_to_head_figure("Ada L", "Bob C", Series(cells=[
            _h2h_point("SSWam", datetime(2024, 3, 1), 88),
            _h2h_point("PBB", datetime(2024, 6, 1), 24),
        ])),
        _archetype_timeline_figure(
            "Storm", "Lands", _timeline_points((1, 0.2, 3, 0.4, 2), (2, 0.6, 1, 0.3, 4)),
        ),
    ]
    for fig in figures:
        box = fig.layout.hoverlabel
        assert box.font.family == theme.FONT_STACK
        assert box.font.color == theme.TOKENS["text"]
        assert box.bgcolor == theme.TOKENS["surface"]
        assert box.bordercolor == theme.TOKENS["border"]


def test_a_wrapping_legend_costs_the_plot_no_width():
    # AC (#85, criterion 12): "graph and charts fill their space from phone width to a
    # wide monitor". Plotly's default legend sits to the right *inside the figure's
    # width*, so at a phone's 390px the meta chart's fourteen archetype names took
    # roughly half of it and crushed the lines into a strip. A figure has one layout
    # and no media queries reach inside it, so the legend has to sit where it costs no
    # width at any size: laid out horizontally, anchored below the plot.
    def _adoption(*names):
        return _adoption_figure([
            (name, Series(cells=[
                AdoptionCell(year=2024, count=30, share=0.03, year_total=1000),
            ]))
            for name in names
        ])

    many = _trend_figure(
        _meta_series(*[(t, 2024, 0.03) for t in ("aggro", "control", "combo")]),
        {"aggro", "control", "combo"},
    )
    for fig in (many, _adoption("Sol Ring", "Mana Crypt")):
        assert fig.layout.legend.orientation == "h"
        assert fig.layout.legend.y < 0  # below the plot, not overlapping it
        assert fig.layout.legend.yanchor == "top"
        # And the figure is given the height that legend needs. Told to put the legend
        # below without the room for it, Plotly lays it out past the figure's own
        # bottom edge and clips the tail of the list -- which on the meta chart is an
        # archetype the reader then cannot raise, since the legend is the control.
        assert fig.layout.height == _LEGEND_BELOW_HEIGHT

    # A chart Plotly draws no legend for (one series) keeps its natural height rather
    # than holding that room open under the plot for a legend that never arrives.
    assert _adoption("Sol Ring").layout.height is None


def test_observation_markers_carry_a_surface_ring_over_a_thin_dashed_join():
    # AC (§6): the ADR-0013 read is kept: a thin dashed line that only joins the
    # points, hollow observation markers, and the markers gain a 2px surface ring
    # so two that overlap do not muddy into each other. The ring is the surface
    # colour filling the marker; the series colour is its 2px outline.
    trace = _adoption_figure([("Sol Ring", Series(cells=[
        AdoptionCell(year=2024, count=30, share=0.03, year_total=1000),
    ]))]).data[0]

    assert trace.line.dash == "dash"  # joins points, asserts no trend (ADR 0013)
    assert trace.line.width == 1  # thin
    assert trace.marker.symbol == "circle"
    assert trace.marker.color == theme.TOKENS["surface"]  # the surface ring
    assert trace.marker.line.width == 2  # a 2px outline in the series colour
    assert trace.marker.line.color == palette.CATEGORICAL[0]


def test_the_markers_that_sit_on_a_tinted_fill_drop_their_opaque_ring():
    # AC (#172): the surface fill only reads as hollow over bare surface. The two
    # rivalry charts paint a tint under their points (the band between two lines), as
    # the solo timeline did while it was filled to the axis, and there the fill
    # punched a surface-coloured hole in it: 0 of 6 band-facing half-discs matched the band on the pilot chart, 1 of 67
    # on the archetype one, median channel delta 36. Those points go fully transparent
    # so the ring reads against what it covers. Every chart that paints nothing under
    # its points keeps the opaque fill and the occlusion it buys.
    def marker_fills(fig):
        return {t.marker.color for t in fig.data if "markers" in (t.mode or "")}

    transparent = {"rgba(0,0,0,0)"}
    assert marker_fills(_head_to_head_figure("Ada L", "Bob C", Series(cells=[
        _h2h_point("SSWam", datetime(2024, 3, 1), 88),
        _h2h_point("PBB", datetime(2024, 6, 1), 24),
    ]))) == transparent
    assert marker_fills(_archetype_timeline_figure(
        "Storm", "Lands", _timeline_points((1, 0.2, 3, 0.4, 2), (2, 0.6, 1, 0.3, 4)),
    )) == transparent

    surface = {theme.TOKENS["surface"]}
    # Solo paints nothing under its points since #335 (it filled its one line to the
    # axis), so they are back on the bare surface and keep the opaque fill.
    assert marker_fills(_archetype_timeline_figure(
        "Storm", None, _timeline_points((1, 0.4, 1), (2, 0.6, 2)),
    )) == surface
    assert marker_fills(_landscape_figure(_landscape_cells(
        ("grixis", 30, 0.45), ("storm", 20, 0.4),
    ))) == surface
    assert marker_fills(_adoption_figure([("Sol Ring", Series(cells=[
        AdoptionCell(year=2024, count=30, share=0.03, year_total=1000),
    ]))])) == surface


def test_the_app_builds_end_to_end_over_a_real_artifact(tmp_path, snapshot_dir):
    # A smoke test over the whole wiring: build_app opens a real artifact and
    # constructs every tab, which draws Metagame at build time (the list of the most
    # played and the landscape, each under its page heading, all end to end). A
    # broken heading thread or a figure that no longer builds trips here rather than
    # only in the browser.
    from graph7ph.app import build_app
    from graph7ph.build import build_graph
    from graph7ph.models import load_snapshot

    artifact = tmp_path / "graph"
    build_graph(load_snapshot(snapshot_dir), artifact)
    demo = build_app(artifact)

    import gradio as gr
    assert isinstance(demo, gr.Blocks)


class _RecordingButton:
    """A stand-in for a ``gr.Button`` that records the event chain wired onto it.

    ``click``/``then`` on a real button register with the Blocks being built and return
    a chainable handle, so a stub that records the calls and hands itself back is
    enough to read the wiring off without standing up Gradio.
    """

    def __init__(self):
        self.chain: list[tuple[str, object, dict]] = []

    def click(self, fn, **kwargs):
        self.chain.append(("click", fn, kwargs))
        return self

    def then(self, fn, **kwargs):
        self.chain.append(("then", fn, kwargs))
        return self


def test_a_draw_says_it_is_running_and_comes_back_even_when_the_query_fails():
    # AC (#85, criterion 9): "every query-running action shows progress while it runs".
    # Gradio's own indicator paints over the *output* components, and since #132/#138
    # a view's results stack is hidden until its callback fills it, so on a Draw there
    # is nothing on screen for it to sit on and the click reads as a no-op. The button
    # carries the state instead: busy before the query, back to rest after.
    button = _RecordingButton()

    def query():
        raise AssertionError("never called in this test")

    results = ["the results stack"]
    _draw_with_progress(button, query, inputs=["the subject"], outputs=results)

    # The query runs, and it is the real one: not wrapped, and still reading and writing
    # the view's own inputs and outputs.
    ran = next(s for s in button.chain if s[1] is query)
    assert ran[2]["inputs"] == ["the subject"] and ran[2]["outputs"] == results

    # Before it, the button says it is running; after it, the button comes back. Both
    # write to the button itself, which is the component the state has to land on.
    before = [s for s in button.chain if s[1] is not query][0]
    after = [s for s in button.chain if s[1] is not query][-1]
    assert button.chain.index(before) < button.chain.index(ran) < button.chain.index(after)
    assert before[2]["outputs"] is button and after[2]["outputs"] is button

    busy, idle = before[1](), after[1]("the subject")
    assert busy["value"] == DRAWING_LABEL and busy["interactive"] is False
    assert idle["value"] == DRAW_LABEL and idle["interactive"] is True
    # It comes back open only if everything it draws from is still chosen (#328): it
    # reads the query's own inputs as they stand once the answer is in, so a pilot
    # cleared while a rivalry was drawing does not leave a Draw to press with one
    # missing.
    assert after[2]["inputs"] == ["the subject"]
    still_shut = after[1]("one pilot", None)
    assert still_shut["value"] == DRAW_LABEL and still_shut["interactive"] is False
    # The two labels have to differ, or the "progress" is invisible.
    assert DRAW_LABEL != DRAWING_LABEL
    # The button comes back through `then`, not `success`: a query that raises must not
    # strand it disabled with no way back. `then` runs either way; `success` would not.
    assert after[0] == "then"


def test_every_graph_plot_shares_one_responsive_frame():
    # §12 / AC (#85, criterion 12): "graph and charts fill their space from phone width
    # to a wide monitor, with no fixed 700/760px letterbox". Every graph plot shares one
    # frame, so a dense graph and a sparse one read as one canvas across the tabs rather
    # than each scaling to its own node count -- and that frame is a share of the
    # viewport between a floor and a ceiling. Since #330 the frame is the stylesheet's:
    # the graph sits beside a panel of the same height, so the size is set once on the
    # two together and the embedded document carries none of its own.
    frame = _embed("<html></html>")
    assert "height" not in frame and "style=" not in frame

    # The frame the design settled on (#330), written out and not rebuilt from the
    # stylesheet's own constants: 78% of the window, so the panel that answers a
    # click is on screen with the graph, which a frame 90% of the window tall under
    # its own title was not. Never under 525px, where a dense graph would be
    # squeezed, nor over 840px.
    assert "height: clamp(525px, 78vh, 840px)" in theme.build_css()


def test_the_header_names_the_app_and_says_how_fresh_the_data_is():
    # AC (#327): one header row carries the short name and the data freshness, which
    # sat only in the footer, a page-length away from a reader deciding whether the
    # numbers on screen are current. The count is thousands-comma'd (§4) and the date
    # is written as a person would say it, to the day (the stamp is a UTC instant).
    html = _masthead_html(
        Coverage(events=1162, pilots=1083, decks=4591, cards=4995,
                 first_year=2023, last_year=2026),
        "2026-11-06T23:05:46.403758+00:00",
    )

    assert ">7PH Graph</h1>" in html  # the page's one heading, in the tab's own words
    assert "1,162 events, updated 6 Nov 2026" in html
    assert "<svg" in html  # the graph mark


def test_the_header_survives_an_unknown_build():
    # A bundle with no readable stamp says what it can, as the footer does.
    html = _masthead_html(
        Coverage(events=2, pilots=2, decks=3, cards=121, first_year=2025, last_year=2025),
        None,
    )

    assert "2 events" in html
    assert "updated" not in html and "None" not in html


def test_built_app_opens_under_the_header_fed_real_coverage(tmp_path, snapshot_dir):
    # Wiring: the header is on the built app, fed this graph's own count (2 events
    # for the fixture), and it is the page's only top-level heading.
    demo = _built_demo(tmp_path, snapshot_dir)
    surface = " ".join(_all_surface_text(demo))

    assert "2 events" in surface
    assert surface.count("<h1") == 1
    assert not [value for value in _markdown_values(demo) if value.startswith("# ")]


def test_provenance_surface_states_coverage_the_update_date_and_the_contact():
    # AC (#115): a coverage row names events/pilots/decks/distinct-cards and the year
    # range, thousands-comma'd (§4); below it, when the graph was last updated and who
    # to reach. Pure formatter, so the content is asserted without standing up Gradio.
    html = _provenance_html(
        Coverage(events=108, pilots=1083, decks=4591, cards=4995,
                 first_year=2023, last_year=2026),
        "2026-07-23T23:05:46.403758+00:00",
    )

    for figure in ("108", "1,083", "4,591", "4,995"):
        assert figure in html
    assert "2023" in html and "2026" in html  # the year span, both ends
    # The last update, to the day, in the words the header says it in (#327): one
    # date on the page, written one way.
    assert "Last updated 23 Jul 2026" in html
    assert "Alejandro de la Fuente" in html
    assert "mailto:alejandrofuentepinero@gmail.com" in html  # reachable, not just named
    assert "alejandrofp92" in html  # the Discord handle


def test_provenance_surface_collapses_a_single_year_and_survives_an_unknown_build():
    # A one-year graph reads as that year, not "2025–2025"; and a bundle with no
    # readable stamp (built_at is None) says so rather than printing "None".
    one_year = _provenance_html(
        Coverage(events=2, pilots=2, decks=3, cards=121,
                 first_year=2025, last_year=2025),
        None,
    )
    assert "2025" in one_year
    assert "2025 – 2025" not in one_year and "2025–2025" not in one_year
    assert "None" not in one_year


def test_built_app_shows_the_provenance_surface_fed_real_coverage(tmp_path, snapshot_dir):
    # Wiring: the built app actually renders the surface, fed this graph's own counts
    # (2 events, 2 pilots, 3 decks, 121 cards for the fixture) and the contact line, so
    # a surface left unwired or fed stale numbers trips here rather than in the browser.
    surface = " ".join(_all_surface_text(_built_demo(tmp_path, snapshot_dir)))

    assert "121" in surface  # the fixture's distinct card count
    assert "alejandrofuentepinero@gmail.com" in surface


def test_anyone_named_on_the_graph_is_offered_a_way_off_it(tmp_path, snapshot_dir):
    # The two tabs that name people to their face carry the offer above what they
    # draw: Pilots picks one person out by name, and the player leaderboard ranks them
    # against each other. One line each since #327, where the note in full stood
    # 384px tall on a phone and pushed the pilot picker to the foot of the screen.
    # Counted, so a line dropped from one of them or pasted onto all seven trips here.
    import gradio as gr

    demo = _built_demo(tmp_path, snapshot_dir)

    def lines(blocks):
        return [b for b in blocks
                if isinstance(b, gr.HTML) and "privacy-line" in (b.elem_classes or [])]

    for tab, drawn_below in (("Pilots", gr.Dropdown), ("Player leaderboard", gr.Group)):
        inside = _tab_blocks(demo, tab)
        (line,) = lines(inside)
        # One link out of it, to the note in full. That it is drawn as one line, and
        # where the link lands, is the running page's to say (test_explorer_page).
        assert line.value.count("<a ") == 1
        # Shorter, and the same promise: what goes, when, and that nobody is asked why.
        assert "identifiable records in the next update, no reason needed" in line.value
        # Above the picker on Pilots, and above the standings' card on the leaderboard.
        first_drawn = next(i for i, b in enumerate(inside) if isinstance(b, drawn_below))
        assert inside.index(line) < first_drawn
    assert len(lines(demo.blocks.values())) == 2

    # Every other tab is covered by the footer, which sits under all of them: Hidden
    # gems labels its decks by pilot, so the offer must reach a reader who never opens
    # the two tabs above.
    assert any("Just ask, no reason needed" in text for text in _all_surface_text(demo))

    # The note in full is the FAQ's answer, word for word as the two tabs used to
    # state it, and it is on the built FAQ tab whole.
    (answer,) = [a for eid, _, _, a in _FAQ_ENTRIES if eid == "faq-privacy"]
    assert answer == _PRIVACY_NOTE == (
        "Every name here comes from a public decklist. Still, seeing your own results "
        "plotted on someone else's graph is a different thing from posting a list. Some "
        "people like it, some don't, and I don't think either reaction needs "
        "justifying.\n\n"
        "Want off? Message me on Discord (alejandrofp92) or email "
        "[alejandrofuentepinero@gmail.com](mailto:alejandrofuentepinero@gmail.com). "
        "I'll pull your identifiable records in the next update, no reason needed."
    )
    assert any(_PRIVACY_NOTE in block.value for block in _tab_blocks(demo, "FAQ")
               if isinstance(block, gr.Markdown) and block.value)


def _landscape_cells(*rows, year=2026, total=100, year_events=10, half=0.1):
    """Landscape cells from ``(tag, decks, mean_norm[, events[, scored]])``, one year.

    Every scored cell carries an interval ``half`` either side of its mean (#175),
    stated flat rather than re-derived from the field's spread: what the surface owes a
    reader is the width the tool handed it, and a test that recomputed the width would
    be asserting the tool's arithmetic twice.

    ``scored`` defaults to the deck count, the case where every deck of the archetype
    was played at an event that published a field; a row states it only where the two
    populations differ (ADR 0022).
    """
    return [
        LandscapeCell(tag=row[0], archetype=row[0].title(), year=year, n=row[1],
                      share=row[1] / total, year_total=total, year_events=year_events,
                      mean_norm=row[2], events=row[3] if len(row) > 3 else row[1],
                      scored=row[4] if len(row) > 4 else row[1],
                      mean_low=None if row[2] is None else max(0.0, row[2] - half),
                      mean_high=None if row[2] is None else min(1.0, row[2] + half))
        for row in rows
    ]


def test_the_landscape_draws_the_top_archetypes_by_share_of_the_chosen_year():
    # The chart is bounded to its top N by share, recomputed for whichever year is
    # selected. Ranked strongest first, ties broken on the tag, so the same year
    # always draws the same set rather than leaving it to dict order.
    series = Series(cells=_landscape_cells(
        ("grixis", 30, 0.45), ("zoo", 20, 0.5), ("lands", 20, 0.4),
        ("storm", 10, 0.3), ("oracle", 5, 0.6),
    ))
    assert [c.tag for c in _landscape_top(series, 3)] == ["grixis", "lands", "zoo"]
    # A cut wider than the year's field draws the whole field, never pads it.
    assert len(_landscape_top(series, 25)) == 5


def test_an_archetype_the_year_never_scored_is_not_a_dot_without_a_finish():
    # A dot needs both axes. An archetype played but never scored has a share and no
    # finish, so it cannot be placed. It is dropped after the cut, not before: the cut
    # is over every archetype the year held, so the gap it leaves is a dot missing from
    # the top 2 rather than the third archetype quietly promoted into it, which would
    # make the caption's "top 2 by share" describe a set it does not describe.
    series = Series(cells=_landscape_cells(
        ("grixis", 30, None), ("zoo", 20, 0.5), ("lands", 10, 0.4), ("storm", 5, 0.3),
    ))
    assert [c.tag for c in _landscape_top(series, 2)] == ["zoo"]
    # It is still one of the archetypes the year held, which the surface counts.
    assert len(series.cells) == 4


def test_the_landscape_plots_share_against_finish_with_every_dot_named():
    # The quadrant read is the point: share on a linear x, finish on y, one named dot
    # per archetype. The finish is flipped for the eye (higher is better) while the
    # tool keeps the raw placementNorm, as the pilot charts do.
    from graph7ph import numfmt

    fig = _landscape_figure(_landscape_cells(
        ("grixis", 30, 0.45, 12, 26), ("storm", 6, 0.25),
    ))
    (trace,) = fig.data

    assert fig.layout.xaxis.type == "linear"  # not the shared styler's category axis
    assert fig.layout.xaxis.tickformat == numfmt.SHARE_TICKFORMAT
    assert list(trace.x) == [0.30, 0.06]
    assert list(trace.y) == [pytest.approx(0.55), pytest.approx(0.75)]
    # Every dot is sent with its archetype name. The page draws the ones that fit
    # (#337), so the chart still reads in a screenshot rather than only under a cursor.
    assert list(trace.text) == ["Grixis", "Storm"]
    assert "text" in trace.mode

    # The hover carries the archetype, its share as both a percent and a deck count,
    # its finish, and the decks and distinct events behind that finish, all through
    # numfmt. Both counts, because the two axes read different decks: 30 were played
    # and 26 of them at an event that published a field, so the mean is over 26 (ADR
    # 0022). Stated where a reader is already looking rather than left to be inferred,
    # and each half named, so which count belongs to which axis is not a guess.
    grixis = trace.customdata[0]
    assert list(grixis) == ["Grixis", numfmt.share(0.30),
                            numfmt.count_of(30, 100, "decks"),
                            numfmt.score(0.55, sense=False), 26, 12, ""]
    assert "share" in trace.hovertemplate and "finish" in trace.hovertemplate
    assert "scored" in trace.hovertemplate and "events" in trace.hovertemplate
    # The y axis already says which end is good, so the readout beside it does not.
    assert "1 = 1st" not in trace.hovertemplate
    assert not any("1 = 1st" in str(v) for row in trace.customdata for v in row)


def test_landscape_marker_size_carries_the_events_not_the_deck_count():
    # Share is already the x axis (within a year it is monotone in decks), so sizing
    # by decks would say the same thing twice; the marker carries the independent
    # trials instead, on the same scale the pilot chart's rings use.
    # Grixis: many decks, few events. Storm: few decks, many events.
    cells = _landscape_cells(("grixis", 30, 0.45, 4), ("storm", 6, 0.25, 30))
    sizes = _landscape_figure(cells).data[0].marker.size

    assert sizes == (_confidence_size(4), _confidence_size(30))


def test_every_landscape_dot_carries_its_interval_and_the_frame_holds_it():
    # The same claim defect as the pilot chart (#175): the dots are means of a handful
    # of decks and the caption reads which side of 0.5 each sits. Every dot carries its
    # own 90% interval, flipped with the score as the pilot chart flips it, so a reader
    # can see that most of them do not settle which side they belong on.
    cells = _landscape_cells(("grixis", 30, 0.45), ("storm", 6, 0.25), half=0.2)
    fig = _landscape_figure(cells)
    bars = fig.data[0].error_y

    assert bars.array == pytest.approx([0.2, 0.2])
    assert bars.arrayminus == pytest.approx([0.2, 0.2])
    # The frame holds the whiskers: a bar drawn past the top of the axis would show a
    # narrower interval than the dot actually carries, which is the overclaim inverted.
    low, high = fig.layout.yaxis.range
    assert low <= 0.35 and high >= 0.95


def test_the_landscape_keeps_the_half_way_reference_line_in_frame():
    # The caption explains what being above 0.5 means, so the line has to be on the
    # chart to explain. A year whose dots all beat the middle of the field would
    # autorange the line out of view, so the range covers the data and 0.5 both.
    fig = _landscape_figure(_landscape_cells(
        ("storm", 30, 0.2), ("oracle", 20, 0.25), ("grixis", 10, 0.3),
    ))
    (line,) = fig.layout.shapes

    assert (line.y0, line.y1) == (0.5, 0.5)
    low, high = fig.layout.yaxis.range
    assert low < 0.5 < high
    assert high >= 0.8  # the best finish (1 - 0.2) still sits inside the frame


def test_every_chart_that_reads_finishes_against_the_middle_draws_one_neutral_line():
    # The 0.5 line is the one thing two captions ask a reader to read a dot against,
    # and drawn in the dimmest ink in the set it was the quietest mark on the chart. It
    # moves up the neutral ramp, off the token rather than a stray hex.
    #
    # Neutral rather than the accent, and that is the load-bearing half: the rivalry
    # pair draws its second archetype in the palette's slot-2 orange, so an accent line
    # reads as a third series there, and no hue is safe because the meta chart draws all
    # eight slots at once. §5-6 spends colour on entities and refuses a ninth hue, so a
    # line that names no entity stays neutral and gets visible by brightness instead.
    figures = [
        _landscape_figure(_landscape_cells(
            ("storm", 30, 0.2), ("oracle", 20, 0.25), ("grixis", 10, 0.3),
        )),
        _archetype_timeline_figure("Storm", None, _timeline_points((1, 0.4, 1))),
    ]

    for fig in figures:
        midpoints = [s for s in fig.layout.shapes if (s.y0, s.y1) == (0.5, 0.5)]
        assert len(midpoints) == 1, "each chart draws the middle of the field once"
        colour = midpoints[0].line.color
        assert colour == _rgba(theme.TOKENS["text-dim"], 0.85)
        # Brighter than the axis ink it used to share, or the change bought nothing.
        assert colour != _rgba(theme.TOKENS["text-mute"], 0.55)
        # And on no series' hue, on any chart, at any opacity.
        for hue in palette.CATEGORICAL + (theme.TOKENS["accent-bright"],):
            assert not colour.startswith(_rgba(hue, 1).rsplit(",", 1)[0])


def test_the_landscape_carries_a_range_control_on_share_to_pull_the_crowded_end_apart():
    # A real year puts twenty of its twenty-five archetypes between 1% and 3% of share,
    # which is four or five names deep in one band, and no rule that only moves names
    # about survives that (since #337 the page leaves most of that band's names to the
    # hover). The reader gets the axis as well, as a range control on share: the
    # plain strip every range control is since #366 (its look is held over all four
    # charts above).
    fig = _landscape_figure(_landscape_cells(
        ("grixis", 30, 0.45), ("storm", 20, 0.4), ("lands", 10, 0.55),
    ))

    assert fig.layout.xaxis.rangeslider.visible
    # On the share axis, which is the one the names crowd along.
    assert fig.layout.xaxis.title.text == "Share of the year's decks"


def test_the_landscape_draws_tall_enough_that_its_furniture_does_not_own_the_frame():
    # The one chart whose chrome crowded out its own plot: at Plotly's 450px default the
    # share range filter's band, the tick labels and the axis title claimed 166px and
    # left 25 named dots and their intervals 276px, 61 percent of the frame. Stated on
    # the figure, because a Gradio plot renders at the height its figure carries.
    fig = _landscape_figure(_landscape_cells(
        ("grixis", 30, 0.45), ("storm", 20, 0.4), ("lands", 10, 0.55),
    ))
    assert fig.layout.height == _LANDSCAPE_HEIGHT
    # Taller than the default it is overriding, or the override says nothing.
    assert _LANDSCAPE_HEIGHT > 450


def test_a_range_control_keeps_its_own_depth_whatever_the_height_of_its_chart():
    # The control is furniture, so it does not grow with the chart it sits under: Plotly
    # takes its thickness as a fraction of the plot, and the flat 0.12 this passed drew
    # 44px under a 450px figure but 75 under the landscape's 640. Read off two charts
    # that draw at different heights, so a band that ignores height cannot pass twice.
    # Both are the 24px strip since #366.
    landscape = _landscape_figure(
        _landscape_cells(("grixis", 30, 0.45), ("storm", 20, 0.4)))
    timeline = _head_to_head_figure("Ada L", "Bob C", Series(cells=[
        _h2h_point(event="GP", date=datetime(2024, 3, 1), field_size=100,
                        placement_a=1, norm_a=0.0, placement_b=50, norm_b=0.5),
        _h2h_point(event="PT", date=datetime(2024, 6, 1), field_size=80,
                        placement_a=40, norm_a=0.5, placement_b=1, norm_b=0.0),
    ]))

    def band(fig):
        # Plotly's own rule for the band: `thickness` of the plot the margins leave.
        margin = fig.layout.margin
        return fig.layout.xaxis.rangeslider.thickness * (
            (fig.layout.height or 450) - margin.t - margin.b)

    assert band(landscape) == pytest.approx(24)
    assert band(timeline) == pytest.approx(24)
    # And the two charts really do draw at different heights, or one band proves nothing
    # about the other.
    assert landscape.layout.height != (timeline.layout.height or 450)


def test_the_landscape_hands_the_page_every_name_and_names_no_region():
    # Issue #337: which names are drawn is settled on the page, where a name's size
    # and its dot's place are known (`theme.chart_names_js`, held on a real browser
    # in tests/test_explorer_page.py). The figure sends every name, each to the
    # right of its dot, where the page starts from. Until #337 it alternated the
    # side along the share axis, which kept neighbours apart and nothing more; with
    # the page placing them the alternation kept no name it does not keep without
    # (measured over the four years at 390, 1440 and 1920px).
    cells = _landscape_cells(*(
        (f"deck{i:02d}", 30 - i, 0.4 + i / 100) for i in range(25)
    ))
    fig = _landscape_figure(cells)
    (trace,) = fig.data

    assert list(trace.text) == [cell.archetype for cell in cells]
    assert trace.textposition == "middle right"
    # The last field of each dot's hover is the page's: it names the archetypes
    # whose dots this one answers the pointer for, and is empty as sent.
    assert [row[-1] for row in trace.customdata] == [""] * 25
    assert trace.hovertemplate.endswith("%{customdata[6]}<extra></extra>")
    # No corner of the plot is named ("popular and winning" and so on): the caption
    # says almost no archetype is reliably above or below the middle, so a corner
    # called "winning" would claim more than the record does. The figure adds no
    # line of text of its own: its range control lost its label in #366.
    assert [note.text for note in fig.layout.annotations] == []


def test_the_landscape_caption_states_the_cut_the_season_and_the_reference_line():
    # One claim and one sample clause (§14, #156): what beating the 0.5 line means and
    # how many dots did, then which archetypes were drawn out of how many the year held
    # and how much of a season they rest on. What an error bar *is* went to the FAQ.
    series = Series(cells=_landscape_cells(
        ("grixis", 30, 0.45), ("zoo", 20, 0.5), ("lands", 20, 0.4),
        ("storm", 10, 0.3), ("oracle", 5, 0.6),
        year=2025, total=2095, year_events=51, half=0.03,
    ))
    caption = _landscape_caption(series, _landscape_top(series, 3), 3, in_progress=False)

    assert "top 3 of 5 archetypes by share" in caption
    assert "51 events" in caption
    assert "2,095 decks" in caption  # the one numeric convention, thousands-comma'd
    assert "0.5" in caption and "middle of the field" in caption
    # Counted on the drawn dots, not asserted: Grixis (.45) and Lands (.40) beat the
    # middle of the field and Zoo (.50) sits exactly on it, so two of the three are
    # above. Both of those two also settle it, their intervals (.42-.48 and .37-.43)
    # clearing the line (#175).
    sentence = re.sub(r"<[^>]+>", "", caption)
    assert "2 of 3 beat the middle of the field" in sentence
    assert "2 by more than their error bar" in sentence
    # One qualifier: the cut and the season read as one sample clause, and nothing
    # trails behind them (§14, #156).
    assert caption.count("·") == 1
    # A finished year makes no partial-season claim.
    assert "so far" not in caption


def test_the_caption_counts_the_dots_above_the_line_and_says_how_many_settle_it():
    # Two numbers, because either alone misleads. The gated count on its own read as a
    # contradiction of the picture: a reader seeing twenty dots over the line was told
    # "1 of 25", and the caption lost to the chart. The plain count on its own is the
    # overclaim #175 exists to remove. So the plain count leads, matching what the eye
    # does, and the settled count qualifies it.
    #
    # Grixis (.30, interval .20 to .40) settles it. Storm's mean beats the middle of the
    # field but its interval (.38 to .58 raw) crosses the line, so it is above and not
    # settled. An archetype the year never scored has no interval and settles nothing.
    series = Series(cells=_landscape_cells(
        ("grixis", 30, 0.30), ("storm", 20, 0.48), ("ghost", 10, None), half=0.1,
    ))
    caption = _landscape_caption(series, _landscape_top(series, 25), 25, in_progress=False)
    # Read as the sentence a reader sees, since the two numbers are set in their own
    # accent spans and the markup falls between them.
    sentence = re.sub(r"<[^>]+>", "", caption)

    assert "2 of 2 beat the middle of the field" in sentence  # both means beat it
    assert "1 by more than their error bar" in sentence       # one of the two settles it


def test_the_landscape_caption_says_when_the_year_is_still_running():
    # The latest year is partial (the newest deck is mid-year), so a reader comparing
    # it against a full season has to be told, with the counts it has so far.
    series = Series(cells=_landscape_cells(
        ("grixis", 30, 0.45), ("zoo", 20, 0.5), ("lands", 10, 0.4),
        year=2026, total=1363, year_events=32,
    ))
    caption = _landscape_caption(series, _landscape_top(series, 25), 25, in_progress=True)

    assert "2026 so far" in caption
    assert "32 events" in caption
    assert "1,363 decks" in caption
    # The year holds fewer archetypes than the cut, so nothing was cut: the caption
    # says that rather than claiming a top-25 ranking it never applied.
    assert "all 3 archetypes the year held" in caption
    assert "top 25" not in caption


def _timeline_points(*rows, bounds=None):
    """Timeline points from ``(day, mean_a, decks_a[, mean_b, decks_b])`` in one month.

    ``bounds`` maps a day to the tail bound its event carries (ADR 0024), applied to
    whichever side has no mean there, which is where the tool puts it.
    """
    bounds = bounds or {}
    return Series(cells=[
        ArchetypeTimelinePoint(
            event=f"E{row[0]}", date=datetime(2025, 3, row[0]),
            mean_norm_a=row[1], decks_a=row[2],
            mean_norm_b=row[3] if len(row) > 3 else None,
            decks_b=row[4] if len(row) > 4 else 0,
            bound_a=bounds.get(row[0]) if row[1] is None else None,
            bound_b=(bounds.get(row[0])
                     if len(row) > 3 and row[3] is None else None),
        )
        for row in rows
    ])


def test_the_timeline_caption_is_a_sentence_under_the_caption_rule():
    # Issue #332: the Archetypes page takes the caption rule the pilot and card pages
    # follow (#329). The tally and its chance check read as they did; what changed is
    # the role (ordinary text, one figure set apart) and the span, which was a clause
    # behind a middle dot and is a sentence of its own.
    pair = _archetype_timeline_caption("Storm", "Lands", _timeline_points(
        (1, 0.2, 3, 0.4, 2), (2, 0.6, 1, 0.3, 4), (3, 0.1, 2, 0.5, 1),
    ))
    assert pair == (
        "<div class='caption'>Storm finished better at <span class='figure'>2 of 3"
        "</span> shared events, a split a coin could produce. Counted over every "
        "year in the data.</div>"
    )

    solo = _archetype_timeline_caption("Storm", None, _timeline_points(
        *[(day, 0.4 if day <= 13 else 0.6, 1) for day in range(1, 15)]
    ))
    assert solo == (
        "<div class='caption'>Storm beat the middle of the field at "
        "<span class='figure'>13 of 14</span> events. Counted over every year in "
        "the data.</div>"
    )

    # The caret's legend is a caption of its own, as on the pilot head-to-head.
    bounded = _archetype_timeline_caption("Storm", "Lands", _timeline_points(
        (1, 0.2, 3, 0.4, 2), (2, None, 0, 0.3, 1), (3, 0.1, 2, 0.5, 1), bounds={2: 0.7},
    ))
    assert bounded.endswith(f"<div class='caption'>{_BOUND_LEGEND}.</div>")
    assert bounded.count("<div class='caption'>") == 2


def test_the_timeline_headline_counts_the_events_each_archetype_led():
    # AC (#151): the individual points are thin, so the countable claim across the
    # whole run is the headline. Storm's mean beats Lands's at two of the three
    # events they can be compared at; the fourth is shared but unscored on one
    # side, so it is not one of them.
    series = _timeline_points(
        (1, 0.2, 3, 0.4, 2), (2, 0.6, 1, 0.3, 4), (3, 0.1, 2, 0.5, 1), (4, 0.4, 1, None, 0),
    )
    caption = _archetype_timeline_caption("Storm", "Lands", series)

    # The headline names the shared-event denominator itself, so the restriction needs
    # no clause of its own behind it (§14, #156).
    assert "Storm" in caption and "2 of 3 shared events" in re.sub(r"<[^>]+>", "", caption)
    # One qualifier, and it is the span: the tiles over this chart are the latest
    # year's alone (#332), so a reader must be told this count is not. A sentence of
    # its own under the caption rule, where it was a clause behind a middle dot. How
    # a point is averaged is `faq-archetype-timeline`'s job now.
    assert "·" not in caption
    assert "every year in the data" in caption
    assert "1 to 3" not in caption


def test_a_headline_count_a_coin_could_produce_is_printed_with_its_discount():
    # Each point is the mean of a median of one ranked deck, so under the null each
    # event is a coin flip and the headline count is a sign test nobody ran: over the
    # 121 archetypes the dropdown offers, 102 of the counts are indistinguishable from a
    # fair coin at 90% (#175). "8 of 14" is one of them (a coin produces a split at
    # least that lopsided about 40% of the time), so the count is printed, because it
    # is a fact, and the reading is what gets discounted.
    coin = _archetype_timeline_caption("Abzan", None, _timeline_points(
        *[(day, 0.4 if day <= 8 else 0.6, 1) for day in range(1, 15)]
    ))
    assert "8 of 14" in coin
    assert "a split a coin could produce" in coin

    # 13 of 14 is a lead a coin does not produce, so it is stated without the hedge.
    lead = _archetype_timeline_caption("Abzan", None, _timeline_points(
        *[(day, 0.4 if day <= 13 else 0.6, 1) for day in range(1, 15)]
    ))
    assert "13 of 14" in lead
    assert "coin" not in lead


def test_a_pair_headline_is_gated_against_the_same_coin():
    # The pair's win count is the same sign test on the same thin points, so it carries
    # the same gate. A tie already asserts no leader, so it needs none.
    coin = _archetype_timeline_caption("Storm", "Lands", _timeline_points(
        *[(day, 0.4 if day <= 8 else 0.6, 1, 0.5, 1) for day in range(1, 15)]
    ))
    assert "8 of 14" in coin
    assert "a split a coin could produce" in coin

    tie = _archetype_timeline_caption("Storm", "Lands", _timeline_points(
        (1, 0.4, 1, 0.6, 1), (2, 0.6, 1, 0.4, 1),
    ))
    assert "each finished better at" in tie and "1" in tie
    assert "coin" not in tie


def test_a_solo_timeline_states_its_span_and_nothing_else():
    # The tiles over this chart are the record's latest year alone (#332), so the one
    # qualifier the caption keeps is the span (§14, #156: a scope is stated once).
    # What picking a second archetype does, and what a point averages, are the FAQ's.
    series = _timeline_points((1, 0.2, 3), (2, 0.6, 1), (3, 0.4, 2))
    caption = _archetype_timeline_caption("Storm", None, series)

    assert "Storm beat the middle of the field" in re.sub(r"<[^>]+>", "", caption)
    assert "·" not in caption
    assert "every year in the data" in caption
    assert "second archetype" not in caption
    assert "1 to 3" not in caption


def test_a_solo_timeline_is_its_events_as_points_against_the_middle_of_the_field():
    # AC (#335): with one archetype the plot is every event it attended as a point, read
    # against the 0.5 line. It was a dashed line filled down to zero (#151), and zero is
    # not what a finish is read against, so the fill meant nothing; the join is gone
    # with it, since each point is a mean of one to three decks and the line between
    # two of them drew a movement ADR 0013 could not tell from shuffled data. No
    # smoothed or trend line takes its place.
    fig = _archetype_timeline_figure(
        "Storm", None, _timeline_points((1, 0.2, 3), (2, 0.6, 1), (3, None, 0)),
    )
    (trace,) = fig.data

    assert trace.mode == "markers"
    assert trace.fill is None
    # The finish is flipped for the eye as on every other chart, and an event the
    # source scored none of its decks at draws no point rather than a fabricated zero.
    assert list(trace.y) == [pytest.approx(0.8), pytest.approx(0.4), None]
    assert [(s.y0, s.y1) for s in fig.layout.shapes] == [(0.5, 0.5)]
    # A registration-date x, not the shared styler's category-Year axis: this plot
    # spans the whole corpus and two events in one year must not share an x.
    assert fig.layout.xaxis.type == "date"
    assert list(trace.x) == [datetime(2025, 3, d) for d in (1, 2, 3)]

    # The decks behind each point ride in the hover, not in the marker: this plot draws
    # a point per event, so a size channel over a hundred overlapping rings would bury
    # them. Uniform rings, smaller than the shared one, which crowds at this density.
    assert trace.marker.size < _observation_marker("#000")["size"]
    # On the bare surface now, so the ring keeps the opaque fill that lets one point
    # cover another where they overlap.
    assert trace.marker.color == theme.TOKENS["surface"]
    # The count rides customdata rather than the template, so a bounded point can say
    # what it is instead of printing "0 decks" (ADR 0024).
    assert list(trace.customdata[0]) == [numfmt.score(0.8), "3 decks"]


def _pair_figures(dates):
    """Both pair charts, two archetypes' and two pilots', over shared events on
    ``dates``, handed over in the order given."""
    return (
        _archetype_timeline_figure("Storm", "Lands", Series(cells=[
            ArchetypeTimelinePoint(event=f"E{at}", date=date, mean_norm_a=0.2,
                                   decks_a=1, mean_norm_b=0.4, decks_b=1)
            for at, date in enumerate(dates)
        ])),
        _head_to_head_figure("Ada L", "Bob C", Series(cells=[
            _h2h_point(f"E{at}", date, 24) for at, date in enumerate(dates)
        ])),
    )


def test_a_pairs_events_are_spaced_evenly_in_date_order_with_each_year_named():
    # AC (#335): on a date axis the busy seasons pack their events together, and the
    # 2026 half of a long rivalry was a scribble. Both pair charts space their events
    # evenly, oldest first, so every meeting gets the same room: the date moves to
    # the hover, and the axis names each year at the middle of its run with a rule
    # where one year gives way to the next.
    # Twelve shared events: one in 2023, five in 2024, six in 2025, a month or a week
    # apart, handed over newest first.
    dates = [datetime(2023, 6, 5),
             *(datetime(2024, month, 1) for month in (2, 3, 4, 5, 6)),
             *(datetime(2025, 9, day) for day in (1, 8, 15, 22, 27, 30))]
    for fig in _pair_figures(dates[::-1]):
        lines = [t for t in fig.data if t.fill != "toself" and t.x[0] is not None]
        axis = fig.layout.xaxis
        assert axis.type == "linear"
        for line in lines:
            assert list(line.x) == list(range(12))
            assert line.text[0] == "05 Jun 2023" and line.text[-1] == "30 Sep 2025"
            assert line.hovertemplate.startswith("%{text} · ")
            # Clipped to the plot: a sliced run otherwise draws its joins out over the
            # axis title, as the prototype did at phone width.
            assert line.cliponaxis is not False
        # 2024 runs over events 1 to 5 and 2025 over 6 to 11. The one event of 2023 is
        # marked by its rule alone: with twelve events on a phone's 260px plot it has
        # under 22px, and a year's name needs 34.
        assert list(axis.tickvals) == [3, 8.5]
        assert list(axis.ticktext) == ["2024", "2025"]
        rules = sorted(s.x0 for s in fig.layout.shapes if s.x0 == s.x1)
        assert rules == [0.5, 5.5]
        assert axis.title.text == "Shared events, oldest to newest"
        # The band is drawn over the same even spacing as the lines it sits between.
        for band in (t for t in fig.data if t.fill == "toself"):
            assert all(0 <= x <= 11 for x in band.x if x is not None)


def test_a_pairs_rings_are_sized_to_how_many_events_it_draws():
    # AC (#335): the pilot chart drew the shared 12px ring whatever the pair and the
    # archetype chart a fixed 9, which at 84 events overlapped into a band over the
    # lines. Both now take one size from the count. A phone gives 260px to at most 26
    # events, and a ring takes six tenths of an event's room there: two events have
    # 130px each and keep the shared 12px ring; forty show 26 at 10px each, so 6px.
    def pair(events):
        return _pair_figures(
            [datetime(2025, 1, 1) + timedelta(days=at) for at in range(events)])

    def rings(fig):
        return {(t.marker.size, t.marker.line.width) for t in fig.data
                if "markers" in (t.mode or "")}

    for fig in pair(2):
        assert rings(fig) == {(12, 2)}
    # A 2px outline would all but fill a 6px ring, so the small ones are drawn finer.
    for fig in pair(40):
        assert rings(fig) == {(6, 1.5)}


def test_a_bound_keeps_a_mark_large_enough_to_read_apart_in_a_long_pair():
    # AC (#335): a finish the source never scored still reads apart from a scored one.
    # Its mark is a triangle beside rings (ADR 0024), and at the 6px a long pair's rings
    # shrink to, the two shapes stop reading apart. On the real record 11 of the 232
    # pairs of the 25 most played archetypes that share 26 or more events carry one. So
    # the triangle keeps 9px, the size it was drawn at on the archetype chart before,
    # while the rings beside it take the pair's own size.
    days = [datetime(2025, 1, 1) + timedelta(days=at) for at in range(40)]
    timeline = Series(cells=[
        ArchetypeTimelinePoint(
            event=f"E{at}", date=day, mean_norm_a=None if at == 3 else 0.2,
            decks_a=0 if at == 3 else 1, mean_norm_b=0.4, decks_b=1,
            bound_a=0.7 if at == 3 else None)
        for at, day in enumerate(days)
    ])
    h2h = Series(cells=[
        _h2h_point(f"E{at}", day, 24) if at != 3 else
        HeadToHeadPoint(event="E3", date=day, field_size=24, field_imputed=None,
                        placement_a=None, norm_a=None, placement_b=5, norm_b=4 / 23,
                        placement_imputed_a="none", norm_imputed_a="none",
                        placement_imputed_b=None, norm_imputed_b=None,
                        bound_a=16 / 23, bound_b=None)
        for at, day in enumerate(days)
    ])
    for fig in (_archetype_timeline_figure("Storm", "Lands", timeline),
                _head_to_head_figure("Ada L", "Bob C", h2h)):
        bounded, scored = (t for t in fig.data if "markers" in (t.mode or ""))
        assert bounded.marker.symbol[3] == _BOUND_SYMBOL
        assert list(bounded.marker.size) == [6, 6, 6, 9, *[6] * 36]
        assert scored.marker.size == 6


def test_a_pair_draws_both_lines_with_the_band_shaded_toward_whoever_leads():
    # AC (#151): with two archetypes both lines are drawn and the band between them is
    # tinted with the colour of whichever is ahead, matching the pilot head-to-head.
    # Storm leads at the first point, Lands at the second, so the band splits.
    series = _timeline_points((1, 0.2, 3, 0.4, 2), (2, 0.6, 1, 0.3, 4))
    fig = _archetype_timeline_figure("Storm", "Lands", series)

    lines = [t for t in fig.data if t.fill != "toself"]
    bands = [t for t in fig.data if t.fill == "toself"]
    assert [t.name for t in lines] == ["Storm", "Lands"]
    # Neither line fills to the axis: the filled region is the gap between them.
    assert {t.fill for t in lines} == {None}
    assert [list(t.y) for t in lines] == [
        [pytest.approx(0.8), pytest.approx(0.4)], [pytest.approx(0.6), pytest.approx(0.7)],
    ]

    # One band trace per leader, each in that archetype's own colour at the shared
    # translucency, the same two hues the head-to-head takes by position.
    assert {t.fillcolor for t in bands} == {
        _rgba(palette.CATEGORICAL[0], 0.18), _rgba(palette.CATEGORICAL[1], 0.18),
    }

    # AC: the hover gives the deck count per side, so a point resting on one deck is
    # readable as such on the side it is thin on.
    assert [list(t.customdata[0]) for t in lines] == [
        [numfmt.score(0.8), "3 decks"], [numfmt.score(0.6), "2 decks"],
    ]
    # ... and only in the hover: both lines draw uniform rings, so the eye follows the
    # lines and the band rather than a field of differently sized markers.
    assert len({t.marker.size for t in lines}) == 1


def test_a_side_with_no_finish_draws_at_its_bound_so_the_line_and_band_carry_through():
    # ADR 0024. At E2 the source scored none of Storm's decks, but it published down
    # far enough to bound the tail: Storm finished no better than 0.7 (a score of 0.3),
    # so the point is drawn there rather than left as a hole the line breaks over.
    series = _timeline_points(
        (1, 0.2, 3, 0.4, 2), (2, None, 0, 0.3, 1), (3, 0.1, 2, 0.5, 1),
        bounds={2: 0.7},
    )
    fig = _archetype_timeline_figure("Storm", "Lands", series)
    lines = [t for t in fig.data if t.fill != "toself"]
    storm, lands = lines

    # The line runs through all three points rather than breaking at the middle one.
    assert list(storm.y) == [pytest.approx(0.8), pytest.approx(0.3), pytest.approx(0.9)]
    assert None not in list(storm.y)

    # The band spans the bounded point too, so the gap reads across the whole run. At
    # the bound it is the smallest gap the record allows: Storm is at or below it.
    bands = [t for t in fig.data if t.fill == "toself"]
    assert any(pytest.approx(0.3) in [v for v in t.y if v is not None] for t in bands)

    # The bounded point is a caret, not a ring, so it never reads as an observation.
    assert list(storm.marker.symbol) == ["circle", _BOUND_SYMBOL, "circle"]
    # The side that was scored is untouched: rings throughout, and its own value.
    assert list(lands.marker.symbol) == ["circle"] * 3
    assert list(lands.y) == [pytest.approx(0.6), pytest.approx(0.7), pytest.approx(0.5)]

    # The hover states the inequality in the readout itself, and says what sits where
    # a deck count would: a bounded point rests on no scored deck to count.
    assert list(storm.customdata[1]) == [f"≤ {numfmt.score(0.3)}", "no finish published"]
    assert list(storm.customdata[0]) == [numfmt.score(0.8), "3 decks"]


def test_the_bound_caret_is_drawn_by_the_hollow_mechanism_the_rings_use():
    # Regression: the caret shipped as `triangle-down-open`, and rendered nothing. An
    # `-open` symbol draws no fill and strokes itself in `marker.color`, ignoring
    # `marker.line`; both rivalry charts set `marker.color` fully transparent so their
    # rings read hollow over the band, so the caret stroked in transparent. The point
    # had a y, the line joined through it, and there was no mark on screen, which is
    # invisible to every assertion about y and symbol.
    #
    # The invariant is the pairing, not the glyph: a symbol that takes its stroke from
    # the fill cannot sit on a transparent fill. Asserted on both charts, since both
    # set that fill and both read the one constant.
    timeline = _timeline_points(
        (1, 0.2, 3, 0.4, 2), (2, None, 0, 0.3, 1), bounds={2: 0.7},
    )
    h2h = Series(cells=[
        _h2h_point("E1", datetime(2024, 3, 1), 12, placement_a=1, norm_a=0.0,
                   placement_b=2, norm_b=1 / 11),
        HeadToHeadPoint(event="E2", date=datetime(2024, 6, 1), field_size=12,
                        field_imputed=None,
                        placement_a=None, norm_a=None,
                        placement_b=3, norm_b=2 / 11,
                        placement_imputed_a="none", norm_imputed_a="none",
                        placement_imputed_b=None, norm_imputed_b=None,
                        bound_a=9 / 11, bound_b=None),
    ])
    figures = (
        _archetype_timeline_figure("Storm", "Lands", timeline),
        _head_to_head_figure("Ada L", "Bob C", h2h),
    )
    for fig in figures:
        drawn = next(t for t in fig.data
                     if t.fill != "toself" and _BOUND_SYMBOL in list(t.marker.symbol or []))
        # The fill really is transparent, so the pairing below is the live case rather
        # than a rule about a configuration nothing uses.
        assert drawn.marker.color == "rgba(0,0,0,0)"
        assert not any(str(s).endswith("-open") for s in drawn.marker.symbol)
        # What the caret is actually outlined by, the same 2px the rings carry.
        assert drawn.marker.line.width == 2


def test_a_bounded_first_point_keeps_the_ring_on_the_legend_swatch():
    # Issue #216: the legend swatch copies `marker.symbol[0]`, so a pair whose first
    # shared event bounds one side captioned that whole line as "no finish published"
    # when only one point is. The drawn trace keeps its per-point symbols but cedes
    # its legend entry to a data-less pin whose scalar circle the swatch cannot
    # misread, grouped with the drawn trace so one legend item still toggles both.
    timeline = _timeline_points(
        (1, None, 0, 0.3, 1), (2, 0.2, 3, 0.4, 2), bounds={1: 0.7},
    )
    h2h = Series(cells=[
        _h2h_point("E1", datetime(2024, 3, 1), 12, placement_a=None, norm_a=None,
                   placement_imputed_a="none", norm_imputed_a="none", bound_a=9 / 11),
        _h2h_point("E2", datetime(2024, 6, 1), 12),
    ])
    for fig in (_archetype_timeline_figure("Storm", "Lands", timeline),
                _head_to_head_figure("Ada L", "Bob C", h2h)):
        drawn = next(t for t in fig.data
                     if t.fill != "toself" and _BOUND_SYMBOL in list(t.marker.symbol or []))
        assert drawn.marker.symbol[0] == _BOUND_SYMBOL
        assert drawn.showlegend is False

        pin = next(t for t in fig.data if t.name == drawn.name and t is not drawn)
        assert pin.marker.symbol == "circle"
        assert pin.showlegend is not False
        assert list(pin.x) == [None] and list(pin.y) == [None]
        # The swatch it draws must look like the line it stands for.
        # The line states a size per point where it carries a bound (#335), so the
        # swatch is held to its ring, the second point here.
        assert drawn.marker.symbol[1] == "circle"
        assert pin.marker.size == drawn.marker.size[1]
        assert pin.line.color == drawn.line.color
        # One legend item, not two: clicking it toggles the pin and the line together.
        assert pin.legendgroup == drawn.legendgroup
        assert drawn.legendgroup is not None

        # The scored side is untouched: its first symbol is the ring the swatch
        # copies correctly, so it keeps its own legend entry and gains no pin.
        others = [t for t in fig.data
                  if t.fill != "toself" and t is not drawn and t is not pin]
        assert len(others) == 1 and others[0].showlegend is not False


def test_a_bounded_point_never_outranks_the_side_that_was_actually_scored():
    # The guarantee that makes the bound safe to draw (ADR 0024): it is the first slot
    # below the last one the event published, so a mean over published finishes can
    # never sit below it. Drawn at its best case, the bounded side still loses, so the
    # band can understate the gap and can never point the wrong way.
    series = _timeline_points((1, 0.1, 1, 0.2, 1), (2, None, 0, 0.5, 1), bounds={2: 0.7})
    fig = _archetype_timeline_figure("Storm", "Lands", series)
    storm, lands = [t for t in fig.data if t.fill != "toself"]

    assert storm.y[1] < lands.y[1]


def test_a_point_nothing_bounds_still_breaks_the_line():
    # ADR 0024's gate, at the drawing end. A bracket bounds its unscored decks only by
    # "not the winner", so the tool hands the point no bound and the line keeps ADR
    # 0013's break rather than drawing a value nothing supports.
    series = _timeline_points((1, 0.2, 3, 0.4, 2), (2, None, 0, 0.3, 1), (3, 0.1, 2, 0.5, 1))
    fig = _archetype_timeline_figure("Storm", "Lands", series)
    storm = next(t for t in fig.data if t.name == "Storm")

    assert list(storm.y) == [pytest.approx(0.8), None, pytest.approx(0.9)]
    assert list(storm.marker.symbol) == ["circle"] * 3


def test_a_shared_event_neither_side_was_scored_at_bounds_neither():
    # Two sides drawn at one bound would assert a tie the record does not hold: their
    # two decks have distinct real finishes somewhere in one interval, and which is
    # better is exactly what is missing. So both keep the break.
    series = _timeline_points(
        (1, 0.2, 3, 0.4, 2), (2, None, 0, None, 0), (3, 0.1, 2, 0.5, 1), bounds={2: 0.7},
    )
    fig = _archetype_timeline_figure("Storm", "Lands", series)
    storm, lands = [t for t in fig.data if t.fill != "toself"]

    assert storm.y[1] is None and lands.y[1] is None


def test_a_solo_timeline_keeps_its_break_rather_than_bounding_the_gap():
    # Out of scope by decision (ADR 0024): the guarantee above is about a comparison,
    # and a solo timeline has none to get wrong. The picker's count already states the
    # evidence behind it, so the attendance draws no point.
    series = _timeline_points((1, 0.2, 3), (2, None, 0), (3, 0.1, 2), bounds={2: 0.7})
    (trace,) = _archetype_timeline_figure("Storm", None, series).data

    assert list(trace.y) == [pytest.approx(0.8), None, pytest.approx(0.9)]
    # The bound is carried on the a side here and simply has no counterpart to be drawn
    # against, so no caret reaches the plot and the caption owes no legend. It offered
    # one on 12 of the 121 real solo timelines while the phantom b side took a bound too.
    assert trace.marker.symbol == "circle"
    assert _BOUND_LEGEND not in _archetype_timeline_caption("Storm", None, series)


def test_the_timeline_caption_explains_the_caret_only_where_one_is_drawn():
    # The rule `_head_to_head_caption` follows for the asterisk: a legend line only
    # where the plot carries the mark it explains (§14).
    bounded = _timeline_points(
        (1, 0.2, 3, 0.4, 2), (2, None, 0, 0.3, 1), (3, 0.1, 2, 0.5, 1), bounds={2: 0.7},
    )
    assert _BOUND_LEGEND in _archetype_timeline_caption("Storm", "Lands", bounded)

    # A bound the figure does not draw summons no legend: at E2 neither side was
    # scored, so no caret reaches the plot.
    undrawn = _timeline_points(
        (1, 0.2, 3, 0.4, 2), (2, None, 0, None, 0), (3, 0.1, 2, 0.5, 1), bounds={2: 0.7},
    )
    assert _BOUND_LEGEND not in _archetype_timeline_caption("Storm", "Lands", undrawn)

    clean = _timeline_points((1, 0.2, 3, 0.4, 2), (2, 0.1, 2, 0.5, 1))
    assert _BOUND_LEGEND not in _archetype_timeline_caption("Storm", "Lands", clean)


def test_the_bounded_meeting_is_counted_to_the_side_that_was_scored():
    # The headline counts what the record settles, so it counts the bounded meeting and
    # awards it to the scored side. ADR 0024 shipped without this and the caption then
    # argued with the plot beside it: three points drawn, "of 2 shared events" printed.
    #
    # Storm has no mean at E2 and is bounded at 0.7; Lands scored 0.3 there, and 0.3 is
    # better than any finish that event can have left Storm, so Lands took the meeting.
    series = _timeline_points(
        (1, 0.2, 3, 0.4, 2), (2, None, 0, 0.3, 1), (3, 0.1, 2, 0.5, 1), bounds={2: 0.7},
    )
    caption = re.sub(r"<[^>]+>", "", _archetype_timeline_caption("Storm", "Lands", series))
    fig = _archetype_timeline_figure("Storm", "Lands", series)
    storm = next(t for t in fig.data if t.name == "Storm")

    # Storm leads E1 and E3, Lands takes E2: 2 of 3, not 2 of 2.
    assert "Storm finished better at 2 of 3 shared events" in caption
    # And the denominator is now exactly what the chart draws, which is the property
    # that was broken rather than the number: every drawn comparison is counted.
    assert len([y for y in storm.y if y is not None]) == 3


def test_a_meeting_neither_side_was_scored_at_is_drawn_by_nobody_and_counted_by_nobody():
    # The other half of the same rule. A bound settles a meeting only against a side
    # that has a finish; with neither scored there is no comparison to count and the
    # chart breaks over it, so the denominator drops it exactly as the plot does.
    series = _timeline_points(
        (1, 0.2, 3, 0.4, 2), (2, None, 0, None, 0), (3, 0.1, 2, 0.5, 1), bounds={2: 0.7},
    )
    caption = re.sub(r"<[^>]+>", "", _archetype_timeline_caption("Storm", "Lands", series))

    assert "of 2 shared events" in caption


def test_the_coin_gate_reads_the_denominator_the_headline_prints():
    # The gate and the headline stand on one count, the settled meetings. Five straight
    # wins clear the coin over 5 trials (|5 - 2.5| - 0.5 = 2.0 > 1.645*sqrt(5)/2 = 1.84)
    # and fail it over 6 (1.5 against 2.01), so a gate that counted the unsettled
    # break-point at E4 would re-hedge this certified lead.
    series = _timeline_points(
        (1, 0.1, 1, 0.4, 1), (2, 0.1, 1, 0.4, 1), (3, 0.1, 1, 0.4, 1),
        (4, None, 0, None, 0),
        (5, 0.1, 1, 0.4, 1), (6, 0.1, 1, 0.4, 1),
    )
    caption = re.sub(r"<[^>]+>", "", _archetype_timeline_caption("Storm", "Lands", series))

    assert "Storm finished better at 5 of 5 shared events" in caption
    assert "a split a coin could produce" not in caption


def test_a_pilot_with_no_finish_at_a_bounded_meeting_draws_at_the_bound():
    # The same rule on the pilot chart, off the same helper, so the two rivalry charts
    # cannot drift apart in when a line breaks (ADR 0024).
    series = Series(cells=[
        _h2h_point("E1", datetime(2024, 3, 1), 12, placement_a=1, norm_a=0.0,
                   placement_b=2, norm_b=1 / 11),
        HeadToHeadPoint(event="E2", date=datetime(2024, 6, 1), field_size=12,
                        field_imputed=None,
                        placement_a=None, norm_a=None,
                        placement_b=3, norm_b=2 / 11,
                        placement_imputed_a="none", norm_imputed_a="none",
                        placement_imputed_b=None, norm_imputed_b=None,
                        bound_a=9 / 11, bound_b=None),
    ])
    fig = _head_to_head_figure("Ada L", "Bob C", series)
    ada = next(t for t in fig.data if t.name == "Ada L")

    assert list(ada.y) == [pytest.approx(1.0), pytest.approx(2 / 11)]
    assert list(ada.marker.symbol) == ["circle", _BOUND_SYMBOL]
    assert list(ada.customdata[1]) == [f"≤ {numfmt.score(2 / 11)}", "no finish published"]
    # And the caption owes the caret its line, beside nothing else here: no number on
    # this series is one the project decided.
    assert _caption_lines(_head_to_head_caption(series)) == [f"{_BOUND_LEGEND}."]


def test_a_bound_off_a_decided_field_is_marked_like_every_other_decided_number():
    # A bound is `last published slot / (fieldSize - 1)`, so where the field is the
    # project's the bound is too. GGWAD's 28 is Rule A's, which is why the scored side
    # of that meeting hovers "9 / 28*", and the bounded side hovered a bare "≤ 0.41"
    # directly beneath a legend saying marked numbers are ours (ADR 0016, issue #166).
    #
    # Not the ADR 0024 distinction returning: ▽ and ≤ say "this is a bound", and * says
    # where the number inside it came from. Different claims, both earned here.
    decided = Series(cells=[
        _h2h_point("E1", datetime(2024, 3, 1), 12, placement_a=1, norm_a=0.0,
                   placement_b=2, norm_b=1 / 11),
        HeadToHeadPoint(event="E2", date=datetime(2024, 6, 1), field_size=12,
                        field_imputed="A",
                        placement_a=None, norm_a=None,
                        placement_b=3, norm_b=2 / 11,
                        placement_imputed_a="none", norm_imputed_a="none",
                        placement_imputed_b=None, norm_imputed_b=None,
                        bound_a=9 / 11, bound_b=None),
    ])
    ada = next(t for t in _head_to_head_figure("Ada L", "Bob C", decided).data
               if t.name == "Ada L")

    assert list(ada.customdata[1]) == [
        f"≤ {numfmt.score(2 / 11, imputed=True)}", "no finish published",
    ]
    assert numfmt.IMPUTED_MARK in ada.customdata[1][0]

    # And a field the source counted leaves the bound unmarked: the mark tracks the
    # field's provenance, not the mere fact of being a bound.
    counted = Series(cells=[
        decided.cells[0],
        replace(decided.cells[1], field_imputed=None),
    ])
    bare = next(t for t in _head_to_head_figure("Ada L", "Bob C", counted).data
                if t.name == "Ada L")

    assert numfmt.IMPUTED_MARK not in bare.customdata[1][0]


def test_an_archetype_bound_off_a_decided_field_is_marked_too():
    # The same provenance rule on the archetype chart, which shipped without it: every
    # archetype caret is drawn off GGWAD, whose 28 is Rule A's, so a bare "≤ 0.41"
    # there made the same false claim the pilot chart just stopped making.
    series = _timeline_points(
        (1, 0.2, 3, 0.4, 2), (2, None, 0, 0.3, 1), bounds={2: 0.7},
    )
    decided = Series(cells=[series.cells[0],
                            replace(series.cells[1], field_imputed="A")])
    storm = next(t for t in _archetype_timeline_figure("Storm", "Lands", decided).data
                 if t.name == "Storm")

    assert list(storm.customdata[1]) == [
        f"≤ {numfmt.score(0.3, imputed=True)}", "no finish published",
    ]

    # And a field the source counted leaves the bound bare, as on the pilot chart.
    bare = next(t for t in _archetype_timeline_figure("Storm", "Lands", series).data
                if t.name == "Storm")
    assert numfmt.IMPUTED_MARK not in bare.customdata[1][0]


def test_the_two_head_to_head_legends_stand_on_their_own_lines():
    # Regression: the caption joined its legends with two spaces into one escaped div,
    # and HTML collapses that to a single space, so the asterisk's sentence ran straight
    # into the caret's and the pair read as one legend about the asterisk. Reported on
    # Sophie P vs Brandon O, whose 06 Dec 2024 meeting carries both marks at once.
    #
    # Asserted as whole lines rather than substrings: "the legend is in the caption
    # somewhere" is exactly what was true while the bug was on screen.
    series = Series(cells=[
        _h2h_point("PBB", datetime(2024, 3, 1), 24, field_imputed="B"),
        HeadToHeadPoint(event="GGWAD", date=datetime(2024, 6, 1), field_size=28,
                        field_imputed=None,
                        placement_a=None, norm_a=None,
                        placement_b=3, norm_b=2 / 27,
                        placement_imputed_a="none", norm_imputed_a="none",
                        placement_imputed_b=None, norm_imputed_b=None,
                        bound_a=16 / 27, bound_b=None),
    ])
    lines = _caption_lines(_head_to_head_caption(series))

    assert len(lines) == 2
    assert lines[0].startswith(numfmt.IMPUTED_MARK)
    assert lines[1] == f"{_BOUND_LEGEND}."


def _drawn_head_to_head(tmp_path, snapshot_dir) -> tuple:
    """What the built app's own head-to-head handler hands the page for two pilots who
    met twice, one meeting of them bounded: Ann finished ahead of Bob at both."""
    import shutil

    from graph7ph.app import build_app
    from graph7ph.build import build_graph
    from graph7ph.models import load_snapshot

    snap = tmp_path / "snap"
    shutil.copytree(snapshot_dir, snap)
    decks = json.loads((snap / "decks.json").read_text())
    template = decks[0]

    def entry(deck_id, title, pilot, event, size, placement, created):
        return {**template, "deckId": deck_id, "name": title, "deckName": "Storm",
                "pilot": pilot, "event": event, "eventId": f"evt_{event.lower()}",
                "placement": placement,
                "placementNorm": None if placement is None
                else (placement - 1) / (size - 1),
                "eventSize": size, "createdAt": created}

    # TestOpen: both scored. TestCut: a field of 12 that published slots 1..8 (0.67
    # coverage, so not cut by ADR 0022, and exactly `_cover_fields`' 0.6 target so it
    # pads no deep-end filler that would push the last published slot to the field's
    # end and erase the bound), with Bob attending unscored: his finish is bounded at
    # slot 8 and the chart owes the caret its legend. A field this size is also one
    # Rule B leaves alone, where a toy field of 5 was floored to 24 and cut.
    decks += [
        entry("d-ann-1", "1st Ann Q - Storm - TestOpen", "AnnQPilotX",
              "TestOpen", 12, 1, "2025-03-01T10:00:00+00:00"),
        entry("d-bob-1", "2nd Bob R - Storm - TestOpen", "BobRPilotX",
              "TestOpen", 12, 2, "2025-03-01T11:00:00+00:00"),
        entry("d-ann-2", "1st Ann Q - Storm - TestCut", "AnnQPilotX",
              "TestCut", 12, 1, "2025-04-01T10:00:00+00:00"),
        *[entry(f"d-fil-{p}", f"{p}th Fil{p} TestCut - Storm - TestCut",
                f"Fil{p}TestCutPilot", "TestCut", 12, p,
                f"2025-04-01T1{p}:00:00+00:00")
          for p in range(2, 9)],
        entry("d-bob-2", "Bob R - Storm - TestCut", "BobRPilotX",
              "TestCut", 12, None, "2025-04-01T10:30:00+00:00"),
    ]
    _write_covered(snap, decks)
    artifact = tmp_path / "graph"
    build_graph(load_snapshot(snap), artifact)
    demo = build_app(artifact)

    handler = next(f.fn for f in demo.fns.values()
                   if getattr(f.fn, "__name__", "") == "draw_head_to_head_view")
    return handler("AnnQPilotX", "BobRPilotX")


def test_the_head_to_head_caption_reaches_the_page_as_markup_not_text(tmp_path, snapshot_dir):
    # The other half of the legends fix. `_head_to_head_caption` returns real divs, and
    # they render as lines only if the call site hands them to `_chart_heading` as
    # `caption_html`; passed positionally they are escaped, and the page shows literal
    # "<div class='caption'>" text over the plot while every unit test above stays
    # green. So this drives the built app's own handler, over a snapshot holding a
    # bounded meeting, and asserts on the value the page is handed.
    _subject, _stack, _nb, heading, plot, note, _card = _drawn_head_to_head(
        tmp_path, snapshot_dir)

    assert heading["visible"] and plot["visible"] and not note["visible"]
    assert "<div class='caption'>" in heading["value"]
    assert _BOUND_LEGEND in heading["value"]
    assert "&lt;div" not in heading["value"]


def test_the_pilot_head_to_head_states_no_tally(tmp_path, snapshot_dir):
    # AC (#332): the archetype comparison counts who finished better and the pilot
    # one does not. ADR 0013 keeps this view as individual events, since two pilots
    # usually share one or two a year, and a count would be a scoreboard between two
    # named people. Ann finished ahead of Bob at both of their meetings, and nothing
    # the view hands the page says "2 of 2" or who finished better.
    subject, _stack, neighbourhood, heading, plot, _note, _card = _drawn_head_to_head(
        tmp_path, snapshot_dir)

    assert plot["visible"]
    # All the view says in words: who the two are, and what the chart's one mark
    # means. A sentence counting meetings would be a third thing.
    assert re.sub(r"<[^>]+>", "", subject["value"]) == "Head-to-head Ann Q vs Bob R"
    assert _caption_lines(heading["value"].split("</div>", 1)[1]) == [f"{_BOUND_LEGEND}."]
    # And the panel beside the graph lists each meeting with each finish, no count.
    said = re.sub(r"<[^>]+>", " ", html.unescape(neighbourhood["value"]))
    assert "Ann Q" in said and "Bob R" in said
    assert not re.search(r"\b\d+ of \d+\b", said)
    assert not re.search(r"finished better|finished ahead|beat ", said)


def _tab_blocks(demo, label):
    """The blocks created inside one tab: from that tab up to the next one."""
    import gradio as gr

    blocks = list(demo.blocks.values())
    start = next(i for i, b in enumerate(blocks)
                 if isinstance(b, gr.Tab) and b.label == label)
    ends = [i for i, b in enumerate(blocks) if isinstance(b, gr.Tab) and i > start]
    return blocks[start:ends[0]] if ends else blocks[start:]


def _share_lists(blocks) -> list:
    """The blocks among ``blocks`` that hold Metagame's list of the most played."""
    import gradio as gr

    return [b for b in blocks
            if isinstance(b, gr.HTML) and b.value and "share-list" in b.value]


def _cover_fields(decks: list[dict]) -> list[dict]:
    """Fill every event's declared field with finishes, so none of them reads as a cut.

    These demos declare a 31- and a 19-player event holding a handful of decks each,
    which is the shape of an event that published its top cut and nothing else, and the
    archetype surfaces read no finish from one (:data:`trends.MIN_FIELD_COVERAGE`, ADR
    0022). Rather than weaken the rule to admit a fixture, the fixture is made a
    possible tournament, as ``test_trends``'s own ``_cover_fields`` does for the trend
    fixtures.

    Each filler names its own pilot, finishes at the deep end of the field it covers,
    and carries a ``primaryTag`` that is no engine of its own, the real shape of a deck
    the source left unclassified. Every archetype surface reads the primary tag alone,
    so a filler joins no archetype and the only number it moves is a share's
    denominator.

    The event is part of the **title** and not only of the pilot key, which is what
    keeps a filler one-off: a name is recovered from the title and identical names are
    one pilot (ADR 0007), so a bare "Filler 0" at two events reached the graph as one
    pilot with a two-event career, which is exactly the shape :data:`MIN_PILOT_YEAR_EVENTS`
    reads. Padding must never enter a pilot surface.
    """
    padded = list(decks)
    held: dict[str, list[dict]] = {}
    for deck in decks:
        held.setdefault(deck["event"], []).append(deck)
    for event, entries in held.items():
        template = entries[0]
        size = template["eventSize"]
        ranked = sum(1 for d in entries if d["placementNorm"] is not None)
        # Comfortably clear of the coverage line rather than exactly on it, so a demo
        # never turns on which side of `>=` the threshold is read at.
        for i in range(math.ceil(size * 0.6) - ranked):
            placement = size - i
            padded.append({**template,
                           "deckId": f"filler-{event}-{i}",
                           "name": f"{placement}th filler-{event}-{i} - Deck - {event}",
                           "deckName": "Deck",
                           "pilot": f"filler-{event}-{i}",
                           "placement": placement,
                           "placementNorm": (placement - 1) / (size - 1),
                           "primaryTag": "engine:__none__"})
    return padded


def _write_covered(snap, decks: list[dict]) -> None:
    """Cover every event's field (:func:`_cover_fields`) and write the snapshot back.

    The card index is filled for the decks it does not already hold, so a filler reaches
    the graph with an empty list rather than overwriting what the shared fixture says
    about the decks it does hold.
    """
    decks = _cover_fields(decks)
    (snap / "decks.json").write_text(json.dumps(decks))
    index = json.loads((snap / "cards_index.json").read_text())
    index["decks"].update({d["deckId"]: {"m": [], "s": []} for d in decks
                           if d["deckId"] not in index["decks"]})
    (snap / "cards_index.json").write_text(json.dumps(index))


def _landscape_demo(tmp_path, snapshot_dir):
    """A built app over a snapshot fat enough for a landscape to draw.

    The shared fixture holds two archetypes, one short of
    :data:`MIN_LANDSCAPE_ARCHETYPES`, so it is copied and three more decks are added
    to its 31-player event (distinct pilots, placements it cannot contradict, norms
    ranked against that field), and both its events are given the field they declare
    (:func:`_cover_fields`). The fixture itself is left alone: a hundred other tests
    count its decks.
    """
    import json
    import shutil

    from graph7ph.app import build_app
    from graph7ph.build import build_graph
    from graph7ph.models import load_snapshot

    snap = tmp_path / "snap"
    shutil.copytree(snapshot_dir, snap)
    decks = json.loads((snap / "decks.json").read_text())
    template = decks[0]
    for i, (archetype, placement) in enumerate(
        [("lands", 5), ("oracle", 10), ("jund", 15)]
    ):
        tag = f"engine:{archetype}"
        decks.append({
            **template,
            "deckId": f"extra-{i}",
            "name": f"{placement}th Extra {i} - {archetype.title()} - PogNov25",
            "deckName": archetype.title(),
            "pilot": f"ExtraPilot{i}",
            "placement": placement,
            "placementNorm": (placement - 1) / (template["eventSize"] - 1),
            "engineTags": [tag],
            "engineTagLabels": {tag: archetype.title()},
            "primaryTag": tag,
            "primaryTagWeights": {tag: 100},
        })
    _write_covered(snap, decks)

    artifact = tmp_path / "graph"
    build_graph(load_snapshot(snap), artifact)
    return build_app(artifact)


def test_metagame_shows_the_field_and_archetypes_opens_on_a_picker(tmp_path, snapshot_dir):
    # AC (#332): the two tabs are cut by level. Metagame (the Meta tab until now) is
    # the whole field: the most played archetypes, then the metagame landscape, each
    # drawn on open. The first is a list since #334, where it was a chart under a cut
    # control and a focus picker: the landscape's is the tab's one plot, and its year
    # the tab's one control, directly over the landscape's card. Archetypes is one
    # archetype's page, and opens on its picker.
    import gradio as gr

    demo = _landscape_demo(tmp_path, snapshot_dir)
    tabs = [b.label for b in demo.blocks.values() if isinstance(b, gr.Tab)]
    assert tabs == ["Community", "Pilots", "Player leaderboard", "Metagame", "Archetypes",
                    "Cards", "Hidden gems", "FAQ"]

    field = _tab_blocks(demo, "Metagame")
    titles = re.findall(r"<div class='t-result-title'>(.*?)</div>", "".join(
        b.value for b in field if isinstance(b, gr.HTML) and b.value))
    assert titles == ["Meta share", "Metagame landscape"]
    (share_list,) = _share_lists(field)
    assert "data-opens='archetype'" in share_list.value
    (landscape_plot,) = [b for b in field if isinstance(b, gr.Plot)]
    assert landscape_plot.value is not None

    (year,) = [b for b in field if isinstance(b, gr.Radio)]
    assert year.label == "Year"
    assert not [b for b in field if isinstance(b, gr.Dropdown)]
    assert field.index(share_list) < field.index(year) < field.index(landscape_plot)
    # Nothing but the landscape's own card stands between the year and its plot.
    between = field[field.index(year) + 1:field.index(landscape_plot)]
    assert not [b for b in between if isinstance(b, (gr.Plot, gr.Radio, gr.Dropdown))]
    assert [fn for fn in demo.fns.values()
            if year in fn.inputs and landscape_plot in fn.outputs]

    page = _tab_blocks(demo, "Archetypes")
    assert [b.label for b in page if isinstance(b, gr.Dropdown)] == [
        "Archetype", "Second archetype (optional)"]
    assert not [b for b in page if isinstance(b, gr.Radio)]
    assert not [b for b in page if isinstance(b, gr.Plot) and b.value is not None]
    # Its page is there to be drawn into, and hidden until a pick.
    assert not [b for b in page if isinstance(b, gr.HTML) and b.visible and b.value
                and "page-head" in b.value]


def test_the_year_selector_offers_every_year_and_opens_on_the_latest(tmp_path, snapshot_dir):
    # AC (#145): the year is a selector over every year in the data, defaulting to the
    # latest, read from the graph rather than pinned. The fixture holds 2025 alone, so
    # the assertion is against the years the graph actually has. A row of chips since
    # #328, where it was a dropdown.
    import gradio as gr

    demo = _landscape_demo(tmp_path, snapshot_dir)
    (year,) = [b for b in _tab_blocks(demo, "Metagame")
               if isinstance(b, gr.Radio) and b.label == "Year"]

    offered = [value for _, value in year.choices]
    assert offered == sorted(offered, reverse=True)  # newest first, the reader's default
    assert set(offered) == {2025}
    assert year.value == max(offered)


def test_a_year_too_thin_for_a_landscape_refuses_on_the_surface(tmp_path, snapshot_dir):
    # AC (#145): a year too thin refuses with a readable state rather than a
    # misleading plot. The shared fixture holds two archetypes in its only year, one
    # short of a field, so the landscape opens on the refusal: a note, no figure. The
    # list of the most played over it on the same tab (#334) draws regardless.
    import gradio as gr

    demo = _built_demo(tmp_path, snapshot_dir)
    inside = _tab_blocks(demo, "Metagame")

    (landscape,) = [b for b in inside if isinstance(b, gr.Plot)]
    assert landscape.value is None
    assert _share_lists(inside)
    (note,) = [b for b in inside
               if isinstance(b, gr.Markdown) and b.visible and b.value
               and "t-lede" not in (b.elem_classes or [])
               and not b.value.lstrip().startswith("## ")]
    assert "2025" in note.value


def test_changing_the_year_redraws_the_scatter(tmp_path, snapshot_dir):
    # AC (#145): with no Draw button, the year selector is what re-draws the chart, so
    # the wiring is the feature. Asserted on the built app's own event table: some
    # event takes the year selector as its input and writes the landscape's plot.
    import gradio as gr

    demo = _landscape_demo(tmp_path, snapshot_dir)
    inside = _tab_blocks(demo, "Metagame")
    (year,) = [b for b in inside if isinstance(b, gr.Radio) and b.label == "Year"]
    # The scatter is the tab's one plot. The list of the most played over it (#334)
    # spans every year and is deliberately not wired to the year.
    (plot,) = [b for b in inside if isinstance(b, gr.Plot)]
    (share,) = _share_lists(inside)

    redraws = [fn for fn in demo.fns.values()
               if year in fn.inputs and plot in fn.outputs]
    assert len(redraws) == 1
    assert not [fn for fn in demo.fns.values()
                if year in fn.inputs and share in fn.outputs]

    # AC (#85, criterion 9): "every query-running action shows progress while it runs".
    # Changing the year runs a query and this view has no Draw button, so a step ahead
    # of the redraw puts the card into the shared running state: the stale figure taken
    # down (a plot from the old year beside the new year in the control reads as the
    # answer to the new one) and the note reading the same word the Draw buttons show.
    writers = [fn.fn for fn in demo.fns.values() if plot in fn.outputs]
    busy = next(f for f in writers if f.__name__ == "landscape_drawing")
    _heading, busy_plot, note = busy()
    assert not busy_plot["visible"]
    assert note["value"] == DRAWING_LABEL and note["visible"]


def test_each_archetype_picker_has_a_clear_button_that_names_itself(tmp_path, snapshot_dir):
    # A picked archetype has to be un-pickable, or a comparison is a one-way door: each
    # data filter carries a button wired to write the empty value back to its dropdown.
    # The button is labelled with a word, not the bare "×" it wears: a Gradio button's
    # text is its whole accessible name, so a glyph would reach a screen reader as
    # "multiplication sign" and name neither the action nor the field. The stylesheet is
    # what turns the word into the glyph, so the two must agree.
    import gradio as gr

    demo = _timeline_demo(tmp_path, snapshot_dir)
    inside = _tab_blocks(demo, "Archetypes")
    picks = [b for b in inside if isinstance(b, gr.Dropdown) and b.label != "Year"]
    # The archetypes to try are buttons too (issue #340), and set a picker rather
    # than clear it.
    buttons = [b for b in inside if isinstance(b, gr.Button)
               and "example-chip" not in (b.elem_classes or [])]

    assert [b.value for b in buttons] == [CLEAR_LABEL] * len(picks)
    for pick in picks:
        clears = [fn for fn in demo.fns.values()
                  if list(fn.outputs) == [pick]
                  and any((b._id, "click") in fn.targets for b in buttons)]
        assert len(clears) == 1
    assert ".clear-btn::before" in theme.build_css()


def test_the_subject_controls_ship_their_choices_without_the_api_schema(tmp_path, snapshot_dir):
    # Gradio writes a dropdown's whole choice list into the config three more times as
    # API schema, so the real card list's 4,995 values travel four times over: 316 KB of
    # one control, and 46% of the entire config across the four subject pickers. The app
    # retires the "Use via API" footer, so nothing reads it. The subject controls opt out.
    #
    # What must survive is everything the reader touches, so both halves are held here:
    # the schema is gone, and the choices the control renders from are byte-for-byte the
    # ones the component holds. A dropped `choices` would shrink the config far more and
    # would pass a size check, which is why this asserts the list rather than the bytes.
    import gradio as gr

    demo = _built_demo(tmp_path, snapshot_dir)
    config = demo.get_config_file()
    by_id = {c["id"]: c for c in config["components"]}
    quiet = [b for b in demo.blocks.values() if isinstance(b, gr.Dropdown)]
    documented = [b for b in demo.blocks.values() if isinstance(b, gr.Radio)]

    # The opt-out is the narrow one it claims to be: the data pickers, not every
    # control with choices. Since #328 the data pickers are the only dropdowns left
    # (the six searches, and since #417 the leaderboard's finder over every pilot),
    # and the small options are chip selectors, which keep their schema. Were the
    # opt-out silently off, or a switch on more than the dropdowns, one of the two
    # halves below would fail.
    assert len(quiet) == 7 and all(b.skip_api for b in quiet)
    assert documented and not any(b.skip_api for b in documented)

    for b in quiet:
        entry = by_id[b._id]
        assert not [k for k in entry if k.startswith("api_info")], b.label
        assert "example_inputs" not in entry, b.label
        assert entry["props"]["choices"] == b.choices, b.label

    for b in documented:
        assert "api_info" in by_id[b._id], b.label

    # And each quieted control is still wired to its handlers: dropping a component from
    # the API surface must not drop it from the app.
    wired = {i for d in config["dependencies"] for i in [*d["inputs"], *d["outputs"]]}
    for b in quiet:
        assert b._id in wired, b.label


def _timeline_demo(tmp_path, snapshot_dir, more=()):
    """A built app whose graph holds archetypes the timeline can and cannot compare.

    The shared fixture's two events (PogNov25 and CFWAT25) already give ``grixis`` two
    ranked events and ``storm`` one, so Grixis is the only archetype in it that can
    draw a line. Two more are added without touching the fixture: ``jund`` at both of
    those events, so Grixis and Jund share a run to compare, and ``lands`` at two events
    of its own, so Grixis and Lands are a drawable pair that never met. ``storm`` is
    left as it is, the archetype too thin for the catalogue to offer at all.

    Every event is then given the field it declares (:func:`_cover_fields`), since the
    timeline draws no point at an event that published only its cut (ADR 0022).

    ``more`` adds decks of further archetypes, as ``(deck id, archetype, event, field
    size, placement, day)``; an underscore in an archetype's key reads as a space in
    its name.
    """
    import json
    import shutil

    from graph7ph.app import build_app
    from graph7ph.build import build_graph
    from graph7ph.models import load_snapshot

    snap = tmp_path / "snap"
    shutil.copytree(snapshot_dir, snap)
    decks = json.loads((snap / "decks.json").read_text())
    by_event = {d["event"]: d for d in decks}
    extras = [
        # (deck id, archetype, event template, event, field size, placement, day)
        ("x-j1", "jund", by_event["PogNov25"], "PogNov25", 31, 8, None),
        ("x-j2", "jund", by_event["CFWAT25"], "CFWAT25", 19, 9, None),
        ("x-l1", "lands", by_event["PogNov25"], "LandsCupA", 10, 3, 2),
        ("x-l2", "lands", by_event["PogNov25"], "LandsCupB", 10, 4, 3),
    ]
    for deck_id, archetype, event, size, placement, day in more:
        extras.append((deck_id, archetype, by_event["PogNov25"], event, size, placement, day))
    for deck_id, archetype, template, event, size, placement, day in extras:
        tag = f"engine:{archetype}"
        name = archetype.replace("_", " ").title()
        decks.append({
            **template,
            "deckId": deck_id,
            "name": f"{placement}th {deck_id} - {name} - {event}",
            "deckName": name,
            "pilot": f"Pilot{deck_id}",
            "event": event,
            "eventId": f"evt_{event}",
            "eventSize": size,
            "placement": placement,
            "placementNorm": (placement - 1) / (size - 1),
            **({"createdAt": f"2025-12-0{day}T00:00:00+00:00"} if day else {}),
            "engineTags": [tag],
            "engineTagLabels": {tag: name},
            "primaryTag": tag,
            "primaryTagWeights": {tag: 100},
        })
    _write_covered(snap, decks)

    artifact = tmp_path / "graph"
    build_graph(load_snapshot(snap), artifact)
    return build_app(artifact)


def _archetype_page(demo, a, b=None) -> list[dict]:
    """What the Archetypes tab's own callback hands the page for a pick: the head,
    the results stack, then the share card's heading and plot and the finishes
    card's heading, plot and note."""
    draw = next(fn.fn for fn in demo.fns.values()
                if getattr(fn.fn, "__name__", "") == "draw_archetype_page")
    return draw(a, b)


def _tiles_of(markup: str) -> list[tuple[str, str]]:
    return list(zip(re.findall(r"<div class='tile-label'>(.*?)</div>", markup),
                    re.findall(r"<div class='tile-value'>(.*?)</div>", markup)))


def _legend_names(figure) -> list[str]:
    """The lines a chart names in its legend, in order."""
    return [trace.name for trace in figure.data
            if trace.showlegend is not False and trace.name]


def test_picking_an_archetype_draws_its_page(tmp_path, snapshot_dir):
    # AC (#332): Archetypes is a page for one archetype, working like Cards and
    # Pilots. Picking one draws its name, a descriptor and four tiles, then its share
    # over time and its finishes over time.
    #
    # Off the fixture, by hand: Grixis is 2 of 2025's 43 decks, 4.65%. Jund and Lands
    # have two decks each as well and Storm one, so it is 1st of four, level with two.
    # Its two finishes are 12th of 31 and 5th of 19, norms 11/30 and 4/18, mean
    # 0.2944 from the top: a finish of 0.71, over two events.
    #
    # The mean's 90% interval is the landscape's (ADR 0013): 1.645 standard errors
    # on the year's pooled within-archetype spread. Each of the three archetypes with
    # two scored decks sits a half-gap either side of its own mean: Grixis 0.0722,
    # Jund (7/30 and 8/18) 0.1056, Lands (2/9 and 3/9) 0.0556. Squared, doubled and
    # summed that is 0.03889 over three degrees of freedom, a spread of 0.1139, so
    # over two events the half-width is 1.645 * 0.1139 / sqrt(2) = 0.1324. The mean
    # runs 0.1620 to 0.4269 from the top, which flipped is 0.57 to 0.84.
    #
    # And it was played at two of 2025's four events (PogNov25 and CFWAT25, of
    # those two and LandsCupA and LandsCupB): 50% (issue #340).
    demo = _timeline_demo(tmp_path, snapshot_dir)
    head, results, share_heading, share_plot, heading, plot, note = _archetype_page(
        demo, "grixis")

    assert head["visible"] and results["visible"]
    markup = head["value"]
    assert (markup.index("page-name") < markup.index("Grixis")
            < markup.index("Archetype, on record in 2025.") < markup.index("tile-label"))
    assert _tiles_of(markup) == [
        ("Share in 2025", "5%"), ("Rank in 2025", "1st"),
        ("Mean finish in 2025", "0.71"), ("Events played in 2025", "2 (50%)"),
    ]
    assert re.findall(r"<div class='tile-note'>(.*?)</div>", markup) == [
        "2 / 43 decks", "of 4 archetypes by share, level with 2 others",
        "90% range 0.57 to 0.84, 1 = first", "of 4 events",
    ]

    # Its share over time: one line, whose last point is the share tile. Drawn once
    # and plainly: the field chart on Metagame draws every line twice, faded and
    # raised, with a legend that says to click, which is how a reader finds one line
    # among thirty and is nothing to do to the one line they asked for.
    assert "Share over time" in share_heading["value"]
    assert "caption" not in share_heading["value"]  # title and axis say it (#425)
    (line,) = share_plot["value"].data
    assert line.name == "Grixis" and line.visible is not False
    assert list(line.y) == [pytest.approx(2 / 43)]
    assert share_plot["value"].layout.legend.title.text == "Archetype"
    # Its finishes over time: a point per event, flipped so higher is better.
    assert "Finishes over time" in heading["value"]
    assert plot["visible"] and not note["visible"]
    (finishes,) = plot["value"].data
    assert list(finishes.y) == [pytest.approx(1 - 11 / 30), pytest.approx(1 - 4 / 18)]


def _line_colours(figure) -> dict[str, str]:
    """Each named line's colour, by the name its legend carries."""
    return {trace.name: trace.line.color for trace in figure.data
            if trace.showlegend is not False and trace.name}


def test_a_second_archetype_makes_the_page_the_comparison(tmp_path, snapshot_dir):
    # AC (#332): an optional second archetype compares, and both charts then draw
    # both. Since issue #340 the head is the comparison too, as two cards' is: it is
    # named for the pair, and each tile states both archetypes' value, the first
    # picked first. One archetype's head is its own, as it was.
    #
    # Grixis and Jund met twice: at PogNov25 Jund's 8th of 31 beat Grixis's 12th,
    # and at CFWAT25 Grixis's 5th of 19 beat Jund's 9th. One each. Grixis was at a
    # third event without Jund (GrixisCup, the year's fifth), so the year's events
    # played read three against two, and each finished better at one of the two
    # they shared: level. Each tile says only what it is (the maintainer's ruling).
    demo = _timeline_demo(
        tmp_path, snapshot_dir, more=[("x-g3", "grixis", "GrixisCup", 10, 2, 4)])
    solo_head = _archetype_page(demo, "grixis")[0]["value"]
    jund_head = _archetype_page(demo, "jund")[0]["value"]
    head, _, _, share_plot, heading, plot, note = _archetype_page(demo, "grixis", "jund")

    assert "<h2 class='page-name'>Grixis</h2>" in solo_head
    assert "Archetype, on record in 2025." in solo_head
    assert "<h2 class='page-name'>Grixis vs Jund</h2>" in head["value"]
    assert ("Two archetypes, compared in 2025 and over the events both were placed "
            "at.") in head["value"]
    grixis, jund = dict(_tiles_of(solo_head)), dict(_tiles_of(jund_head))
    assert grixis["Events played in 2025"] == "3 (60%)"
    assert jund["Events played in 2025"] == "2 (40%)"
    assert _tiles_of(head["value"]) == [
        ("Share in 2025", f"{grixis['Share in 2025']} vs {jund['Share in 2025']}"),
        ("Mean finish in 2025",
         f"{grixis['Mean finish in 2025']} vs {jund['Mean finish in 2025']}"),
        ("Events played in 2025", "3 vs 2"),
        ("Finished better", "Level"),
    ]
    assert re.findall(r"<div class='tile-note'>(.*?)</div>", head["value"]) == [
        "First place = 1", "Each ahead at 1 of 2 shared events"]
    assert _legend_names(share_plot["value"]) == ["Grixis", "Jund"]
    assert plot["visible"] and not note["visible"]
    # The title, its link to how the chart is measured (#333), then the caption.
    assert re.sub(r"<[^>]+>", "", heading["value"]).startswith(
        "Finishes over timeHow this is measured"
        "Grixis and Jund each finished better at 1 of 2 shared events.")
    # An archetype is one colour down the page, and the two are told apart.
    shares, finishes = _line_colours(share_plot["value"]), _line_colours(plot["value"])
    assert shares == finishes and shares["Grixis"] != shares["Jund"]
    # And the first keeps the colour it had alone.
    alone = _archetype_page(demo, "grixis")
    assert _line_colours(alone[3]["value"]) == {"Grixis": shares["Grixis"]}

    # The same archetype twice is that archetype alone, not a line drawn twice.
    twice = _archetype_page(demo, "grixis", "grixis")
    assert twice[0]["value"] == solo_head
    assert _legend_names(twice[3]["value"]) == ["Grixis"]


def test_a_pair_that_never_met_refuses_in_the_finishes_card_alone(tmp_path, snapshot_dir):
    # Refusal is a common answer for a pair (the median pair of the best-covered
    # archetypes shares four events), so it reads as a line about the two archetypes
    # where their finishes would be, and the rest of the page still draws: the
    # head, and both lines of the share chart, which needs no shared event.
    demo = _timeline_demo(tmp_path, snapshot_dir)
    head, results, _, share_plot, heading, plot, note = _archetype_page(
        demo, "grixis", "lands")

    assert head["visible"] and results["visible"]
    assert "<h2 class='page-name'>Grixis vs Lands</h2>" in head["value"]
    assert ("Finished better", "n/a") in _tiles_of(head["value"])
    assert "Never both placed at one event" in head["value"]
    assert _legend_names(share_plot["value"]) == ["Grixis", "Lands"]
    assert not heading["visible"] and not plot["visible"]
    assert note["visible"] and note["value"] == (
        "Grixis and Lands were never both placed at the same event, so there is no "
        "run to compare.")

    # Nothing picked draws nothing: the head and the stack stay away.
    head, results, *_ = _archetype_page(demo, None, "lands")
    assert not head["visible"] and not results["visible"]


def test_every_caption_on_an_archetypes_page_follows_the_caption_rule(tmp_path, snapshot_dir):
    # AC (#332): the page uses the caption rule the pilot and card pages follow
    # (#329). A sentence in the text colour, at most one figure set apart, no
    # fragments strung on middle dots, and neither of the earlier roles a card set in
    # the accent. Over a page alone and a page compared.
    demo = _timeline_demo(tmp_path, snapshot_dir)
    pages = "".join(
        out["value"]
        for picked in (("grixis", None), ("grixis", "jund"))
        for out in _archetype_page(demo, *picked)
        if isinstance(out.get("value"), str)
    )

    captions = re.findall(r"<div class='caption'>(.*?)</div>", pages)
    # Each page: one under the finishes. The share chart has none since #425.
    assert len(captions) == 2
    for caption in captions:
        said = re.sub(r"<[^>]+>", "", caption)
        assert caption.count("class='figure'") <= 1, said
        assert "·" not in said and said.endswith("."), said
    assert "t-caption" not in pages and "t-fieldstat" not in pages


def test_an_archetype_pick_says_drawing_where_its_page_will_land(tmp_path, snapshot_dir):
    # AC (#85, criterion 9): every query-running action shows progress while it runs.
    # A pick has no button to carry it, so as on Cards and Pilots a step ahead of the
    # draw puts up the running line and takes the drawn page down, so a page drawn
    # for another archetype never sits under the new pick. Both pickers go through it.
    import gradio as gr

    demo = _timeline_demo(tmp_path, snapshot_dir)
    picks = [b for b in _tab_blocks(demo, "Archetypes") if isinstance(b, gr.Dropdown)]
    busy = [fn for fn in demo.fns.values()
            if getattr(fn.fn, "__name__", "") == "archetypes_drawing"]
    assert {target for fn in busy for target in fn.targets} == {
        (pick._id, "change") for pick in picks}

    # Nothing is preselected in either slot, so the page waits rather than opening
    # on an arbitrary archetype, and the draw reads the two pickers and nothing else.
    assert [pick.value for pick in picks] == [None, None]
    draws = [fn for fn in demo.fns.values()
             if getattr(fn.fn, "__name__", "") == "draw_archetype_page"]
    assert {tuple(fn.inputs) for fn in draws} == {tuple(picks)}

    running, examples, head, results = busy[0].fn("grixis")
    assert running["visible"] and not head["visible"] and not results["visible"]
    assert DRAWING_LABEL in busy[0].outputs[0].value
    # The archetypes to try are an invitation to a first pick (issue #340): they
    # leave once there is one.
    assert not examples["visible"]
    # With nothing picked there is nothing to wait for, and the examples are back.
    waiting, examples, *_ = busy[0].fn(None)
    assert not waiting["visible"] and examples["visible"]


def test_both_selectors_offer_the_archetypes_that_draw_with_their_event_count(
    tmp_path, snapshot_dir
):
    # AC (#151): both selectors offer every archetype with at least two ranked events,
    # each label carrying its count so a reader sees how thin one is before picking it
    # rather than hitting a refusal after. The fixture's Grixis is ranked at both of
    # its events; every other archetype in it turned up once, so it is the only one
    # that can draw a line.
    import gradio as gr

    demo = _timeline_demo(tmp_path, snapshot_dir)
    picks = [b for b in _tab_blocks(demo, "Archetypes")
             if isinstance(b, gr.Dropdown) and b.label != "Year"]

    offered = [("Grixis (2 events)", "grixis"), ("Jund (2 events)", "jund"),
               ("Lands (2 events)", "lands")]
    assert [p.choices for p in picks] == [offered] * 2


def test_the_landscape_never_ranges_past_the_ends_of_the_score():
    # The finish is bounded at 0 and 1, so headroom above a near-perfect year would be
    # axis that no dot could ever occupy. 2023's best archetype finishes at 0.93, and
    # the padding used to carry the axis to 1.09.
    high = _landscape_figure(_landscape_cells(
        ("storm", 30, 0.07), ("oracle", 20, 0.25), ("grixis", 10, 0.45),
    )).layout.yaxis.range[1]
    low = _landscape_figure(_landscape_cells(
        ("storm", 30, 0.95), ("oracle", 20, 0.9), ("grixis", 10, 0.55),
    )).layout.yaxis.range[0]

    assert 0.93 <= high <= 1.0
    assert 0.0 <= low <= 0.05


def test_a_graph_with_no_archetype_still_builds_the_landscape(tmp_path, snapshot_dir):
    # The landscape reads its year selector off the meta-share matrix, which is
    # empty for a graph holding no Archetype node at all (a snapshot whose decks carry
    # no engine tag builds into exactly that). It has no year to open on, so it
    # opens on a refusal rather than taking the whole app down at construction, the way
    # `latest_deck_year` already returns None for the list on the same series.
    import gradio as gr
    import json
    import shutil

    from graph7ph.app import build_app
    from graph7ph.build import build_graph
    from graph7ph.models import load_snapshot

    snap = tmp_path / "snap"
    shutil.copytree(snapshot_dir, snap)
    decks = [{**d, "engineTags": [], "engineTagLabels": {}, "primaryTag": "",
              "primaryTagWeights": {}}
             for d in json.loads((snap / "decks.json").read_text())]
    (snap / "decks.json").write_text(json.dumps(decks))
    artifact = tmp_path / "graph"
    build_graph(load_snapshot(snap), artifact)

    inside = _tab_blocks(build_app(artifact), "Metagame")
    *_, landscape = [b for b in inside if isinstance(b, gr.Plot)]
    assert landscape.value is None
    assert [b for b in inside if isinstance(b, gr.Markdown) and b.visible and b.value
            and "landscape" in b.value]


# The five sample dates of a race: the tool still returns a running score at each
# (ADR 0017), though no chart draws them since #396.
_RACE_ENDS = [datetime(2024, 7, 1), datetime(2025, 1, 1), datetime(2025, 7, 1),
              datetime(2026, 1, 1), datetime(2026, 7, 1)]


def _race_cells(*records, major_events=21, spread=2):
    """Race cells from ``(pilot, score, majors, [(as_of_score, as_of_majors)...])``.

    An as-of score of ``None`` is a date under the floor. Ranks are dealt inside each
    date by score, best first, the way the tool deals them, so a hover test reads a rank
    that means what it says. Records are given best first, the standing order the tool
    returns. ``spread`` is how far the rank interval reaches either side of the rank, so
    a display test has bounds to render without a bootstrap behind it.
    """
    scored = [
        {r[0]: r[3][at][0] for r in records if r[3][at][0] is not None}
        for at in range(len(_RACE_ENDS))
    ]
    ranks = [
        {pilot: place for place, (pilot, _) in enumerate(
            sorted(step.items(), key=lambda kv: -kv[1]), start=1)}
        for step in scored
    ]
    places = {
        pilot: place
        for place, (pilot, *_) in enumerate(records, start=1)
    }
    return [
        RaceCell(
            pilot=pilot, rank=places[pilot], score=score, majors=majors,
            major_events=major_events,
            rank_low=max(1, places[pilot] - spread),
            rank_high=min(len(records), places[pilot] + spread),
            as_of=at_date,
            as_of_score=point[0], as_of_majors=point[1],
            as_of_rank=ranks[at].get(pilot) if point[0] is not None else None,
            as_of_contenders=len(ranks[at]),
        )
        for pilot, score, majors, trajectory in records
        for at, (at_date, point) in enumerate(zip(_RACE_ENDS, trajectory))
    ]


def _flat(score, majors=6):
    """One contender's five sample dates, all scored, all the same."""
    return [(score, majors)] * len(_RACE_ENDS)


def _race_names(*pilots):
    return {p: p.title() for p in pilots}


def _did(top8s=0, best=9, times=1, imputed=False, archetype="Grixis", archetype_events=3):
    """What a contender did at the major events, for a race built by hand."""
    return AtMajors(top8s, best, times, imputed, archetype, archetype_events)


def _standings(*records, rows=100, did=None, names=None, spread=2, **kwargs):
    """The standings table of a race built by hand, each record as `_race_cells`
    takes it and each pilot with `_did`'s record at the major events unless ``did``
    gives another."""
    standing = {cell.pilot: cell for cell in _race_cells(*records, spread=spread)}
    return _leaderboard_html(
        standing, names or {pilot: pilot.title() for pilot in standing},
        {pilot: _did() for pilot in standing} | (did or {}), rows, **kwargs)


def _standing_cells(table: str, body: str = "board") -> list[list[str]]:
    """What each cell of each row of one body of the standings reads, as text: the
    board, or the rows ``found`` over it."""
    opening = {"board": "<tbody>", "found": "<tbody class='found'>"}[body]
    (inside,) = re.findall(rf"{opening}(.*?)</tbody>", table, re.S)
    return [[_shown(cell) for cell in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]
            for row in re.findall(r"<tr[^>]*>(.*?)</tr>", inside, re.S)]


def _standing_rows(table: str, body: str = "board") -> list[str]:
    """What each row of one body of the standings reads, as text."""
    return [" ".join(cells) for cells in _standing_cells(table, body)]


def test_a_standings_row_reads_its_eight_columns_with_the_score_at_two_decimals():
    # Issue #417, the owner's pick of 2026-12-14. The score was written to three
    # decimals so that close ranks would not print as a tie. It is on the app's own
    # scale now, two decimals as `numfmt.score` writes every other finish, and close
    # ranks do print as ties, beside the range that says how little parts them.
    table = _standings(
        ("ace", 0.787, 17, _flat(0.787, 9)),
        ("rival", 0.785, 9, _flat(0.785, 8)),
        did={"ace": _did(top8s=7, best=1, archetype="Esper", archetype_events=5),
             "rival": _did(top8s=2, best=3, times=2, archetype="Lands",
                           archetype_events=4)},
    )

    assert _standing_rows(table) == [
        # A field of two: either rank could be the other.
        "1 Ace 0.79 1\u20132 17 7 1st Esper (5)",
        "2 Rival 0.79 1\u20132 9 2 3rd \u00d72 Lands (4)",
    ]
    assert "0.787" not in table and "0.785" not in table


def test_the_standings_list_the_top_of_the_board_and_never_the_field():
    # The owner's ruling of 2026-12-14 (#417): "I dont think i want all 169 players
    # because then it can become toxic (people pointing to the last players)". The
    # table is the first rows of the standing order, and a player past the cut is
    # not in the markup at all, hidden or otherwise. No row is tied to a line of a
    # chart: the chart is gone (#396), and a hue with no line to find names nothing.
    table = _standings(*[
        (f"p{i}", 0.9 - i / 100, 20 - i, _flat(0.7)) for i in range(12)
    ], rows=5, names={f"p{i}": f"Pilot {i}" for i in range(12)})

    assert [row.split()[:3] for row in _standing_rows(table)] == [
        [str(i + 1), "Pilot", str(i)] for i in range(5)]
    assert "Pilot 5" not in table and "p5" not in table
    assert "swatch" not in table
    assert not [hue for hue in palette.CATEGORICAL if hue in table]


def test_a_ranked_player_found_is_a_row_of_their_own_and_lit_where_listed():
    # Issue #417: the board is its top, so a player is found by name. A ranked
    # player found is a row under "Found", above the board, with the eight values
    # their row in the board has, and that row is lit where the board lists them.
    # They are shown alone: nobody a place above or below them is added, since
    # near the foot that would name the last players.
    records = [(f"p{i}", 0.9 - i / 100, 20 - i, _flat(0.7)) for i in range(12)]
    names = {f"p{i}": f"Pilot {i}" for i in range(12)}
    plain = _standings(*records, rows=5, names=names)
    table = _standings(*records, rows=5, names=names, found=["p2", "p9"])

    board = _standing_rows(plain)
    assert _standing_rows(table) == board
    assert _standing_rows(table, "found") == [
        "Found",
        board[2],
        # Past the cut: here, and in no other row.
        "10 Pilot 9 0.81 8\u201312 11 0 9th Grixis (3)",
        "Top 5",
    ]
    assert re.findall(r"<tr class='lit' data-at='(\d+)'", table) == ["2"]
    assert table.count("Pilot 9") == 1
    assert "Pilot 8" not in table and "Pilot 10" not in table

    # With nobody found there is no block, no heading over the board and no lit row.
    assert "class='found'" not in plain and "Top 5" not in plain
    assert "class='lit'" not in plain
    # A field the table holds whole is headed as its caption counts it, and a field
    # of exactly the table's size is held whole.
    for rows in (100, 12):
        whole = _standings(*records, rows=rows, names=names, found=["p2"])
        assert _standing_rows(whole, "found")[-1] == "All 12"


def test_a_best_finish_the_project_worked_out_wears_the_mark_and_the_table_says_what_it_means():
    # Issue #417: a best finish the project decided wears the app's mark, and the
    # line that says what the mark means is under the table only while a mark is on
    # screen. A marked finish past the cut is not on screen until its player is found.
    records = [(f"p{i}", 0.9 - i / 100, 20 - i, _flat(0.7)) for i in range(6)]
    legend = f"<div class='facts-note'>{_IMPUTED_LEGEND}.</div>"
    marked = f"3rd{numfmt.IMPUTED_MARK}"

    def drawn(pilot=None, **kwargs):
        did = {pilot: _did(best=3, imputed=True)} if pilot else None
        return _standings(*records, rows=3, did=did, **kwargs)

    plain = drawn()
    assert numfmt.IMPUTED_MARK not in plain and "facts-note" not in plain
    listed = drawn("p1")
    assert _standing_cells(listed)[1][6] == marked and listed.count(legend) == 1
    past = drawn("p5")
    assert numfmt.IMPUTED_MARK not in past and "facts-note" not in past
    found = drawn("p5", found=["p5"])
    assert _standing_cells(found, "found")[1][6] == marked and found.count(legend) == 1


def test_a_pilot_found_who_is_not_ranked_reads_what_they_hold_of_what_the_board_asks():
    # A pilot the leaderboard does not rank has no place to show, so their row says
    # what the board asks and how much of it they hold, as their own page does
    # (#412): a pip for each major event of the five, and once they hold five, how
    # many of the two recent ones.
    table = _standings(
        ("p", 0.8, 9, _flat(0.7)), ("q", 0.7, 9, _flat(0.6)),
        names={"p": "P", "q": "Q", "new": "Nova N", "mid": "Mid M", "vet": "Vet V"},
        found=["new", "mid", "vet"], held={"mid": (3, 0), "vet": (6, 1)},
    )

    assert _standing_rows(table, "found") == [
        "Found",
        "\u2013 Nova N Not ranked yet 0 of 5 major events",
        "\u2013 Mid M Not ranked yet 3 of 5 major events",
        "\u2013 Vet V Not ranked yet 1 of 2 in the last twelve months",
        "All 2",
    ]
    (found,) = re.findall(r"<tbody class='found'>(.*?)</tbody>", table, re.S)
    assert [row.count("class='pip on'") for row in found.split("</tr>")[1:4]] == [0, 3, 5]
    assert len(re.findall(r"class='pip(?: on)?'", found)) == 15


def test_the_race_faq_says_the_majors_cut_is_unique_to_this_view():
    # The race is the only surface in the app that leaves events out for being small;
    # every other one counts every scored event (maintainer's call, #135). That has to be
    # said where the scoring is explained, because the two populations genuinely
    # disagree: the same estimator over all events moves the median contender 10 places
    # of 139, and 26 of them by more than 20. A reader who takes this ranking as "the
    # app's view of a pilot" will otherwise find the pilot tab contradicting it and have
    # nothing to tell them why. Asserted on the claim, not the phrasing of the rest of
    # the answer, which the FAQ tab's own test deliberately leaves free to be re-edited.
    (answer,) = [a for eid, _, _, a in _FAQ_ENTRIES if eid == "faq-race"]

    assert "only view here that drops events for being small" in answer
    assert "different questions" in answer


def test_the_leaderboard_faq_reads_the_table_the_tab_draws():
    # Issue #417. The entry on how the board is scored gains what the four columns
    # under "At major events" count, and how the score is written. The entry on how
    # settled the order is described a "Rank CI" column and "three-decimal scores",
    # and the table has neither: it says what "Could be" and the bar are, that the
    # table is the top of the board, and how anyone else is found.
    answers = {eid: a for eid, _, _, a in _FAQ_ENTRIES}
    scored, settled = answers["faq-race"], answers["faq-race-certainty"]

    assert 'under "At major events"' in scored
    for column in ("Events", "Top 8s", "Best finish", "Most-played archetype"):
        assert f'"{column}"' in scored, column
    assert "written to two decimals" in scored
    # The two surfaces count top 8s over different events, and the entry says so.
    assert "A pilot's own page counts every event" in scored

    assert '"Could be"' in settled and "Rank CI" not in settled
    assert "with a tick at the pilot's own rank" in settled
    assert f"lists the top {_LEADERBOARD_ROWS}" in settled
    assert '"Find players"' in settled
    assert f"of the {_words(MIN_CAREER_MAJORS)} it takes" in settled
    assert "900 of those thousand" in settled

    # And no answer writes the score to three decimals or names the old column.
    for eid, answer in answers.items():
        assert not re.search(r"three[- ]decimal|Rank CI", answer), eid


def test_nothing_on_the_leaderboard_describes_the_chart_it_no_longer_draws(
    tmp_path, snapshot_dir
):
    # Issue #396: "Score over time" was removed from the tab, since what it drew was a
    # record filling in and not a pilot rising or falling (ADR 0017). The words that
    # read it out go with it: the FAQ's paragraph on what a point and a climbing line
    # mean, the "chart" the entry called the leaderboard, the half of the tab's lede
    # that promised "how long the record took to say so", and the heading's way to how
    # the chart is measured.
    import gradio as gr

    answers = {eid: a for eid, _, _, a in _FAQ_ENTRIES}
    assert not re.findall(r"\b(?:charts?|lines?|points?)\b", answers["faq-race"])
    # The finish entry lists the leaderboard among what leaves bracket-only events
    # out. It called that list charts, and the leaderboard is a table now.
    assert "Everything that averages finishes leaves those events out" in (
        answers["faq-finish"])

    assert "measured" not in _chart_heading("Score over time", "eight pilots")

    (lede,) = [b.value for b in _tab_blocks(_built_demo(tmp_path, snapshot_dir),
                                            "Player leaderboard")
               if isinstance(b, gr.Markdown) and "t-lede" in (b.elem_classes or [])]
    assert not re.search(r"rose|fell|took to say", lede)


def test_the_bracket_only_rule_is_defined_once_and_pointed_at():
    # One quantity, one description (§14, #156). Four charts drop the events that
    # published a top-eight bracket instead of standings, and each used to explain the
    # rule in its own words: the landscape called them "events that published only their
    # top eight", the race spent a paragraph on them, and the pilot performance caption
    # said the opposite outright ("every event with a recorded finish counts here"),
    # which stopped being true when #191 dropped them from that mean too. The rule is
    # defined once, in `faq-finish`, which names every surface that applies it; the rest
    # point at it rather than re-deriving it.
    answers = {eid: a for eid, _, _, a in _FAQ_ENTRIES}

    finish = answers["faq-finish"]
    assert "top eight" in finish
    for surface in ("landscape", "archetype timeline", "player leaderboard"):
        assert surface in finish, surface
    # A pilot's page states no average since #412, so it is no longer one of them.
    assert "average on a pilot's page" not in finish
    # And the three that keep those events are named as keeping them, since "every
    # chart" would be wrong: a pilot's Finishes and the head-to-head plot single
    # placements (the Finishes chart since #411) and the gems compare within one event.
    assert "Three charts keep them" in finish
    assert "Finishes chart" in finish and "head-to-head" in finish and "hidden gems" in finish

    for eid in ("faq-landscape", "faq-archetype-timeline", "faq-pilot-page",
                "faq-race"):
        assert "see the finish question above" in answers[eid], eid


def test_the_faq_says_what_each_surfaces_interval_covers_and_what_it_leaves_unsettled():
    # The three surfaces that draw a mean placementNorm all present it more honestly
    # than their captions have room to explain (#175), so the FAQ carries the method:
    # what the bar is, why the year-to-year movement on a career is not a story, what an
    # unsettled dot on the landscape means, and that a timeline headline is only a lead
    # when it clears chance. Asserted on the claims, not on the phrasing around them.
    answers = {eid: a for eid, _, _, a in _FAQ_ENTRIES}

    # The pilot page draws no yearly mean and states no average (#411, #412), so its
    # entry says nothing of an average's bar or of a line's shape. The one range on
    # the page is the rank's, and the entry points at the answer that explains it.
    pilot_page = answers["faq-pilot-page"]
    assert "error bar" not in pilot_page and "slump" not in pilot_page
    assert "the range that rank could sit in" in pilot_page

    # The landscape's "how settled is it" half is its own sibling entry (#142), the shape
    # `faq-race-certainty` and `faq-gems-certainty` already had, so `faq-landscape` is
    # left to say how a dot is placed and the reading of the bars lives next door.
    landscape = answers["faq-landscape-certainty"]
    assert "90%" in landscape
    assert "cross the 0.5 line" in landscape

    timeline = answers["faq-archetype-timeline"]
    assert "coin" in timeline


def test_the_faq_says_how_a_pilots_boxes_are_counted_and_how_to_read_the_rank_and_a_dot():
    # Issue #412: the average left the pilot page and a player card took the head,
    # so the entry in `faq-performance`'s place is about what is on the page: the
    # boxes, the bar on the rank, what the leaderboard asks, what a major event is,
    # and a dot's height. Asserted on the claims, not on the phrasing around them.
    entries = {eid: (q, a) for eid, _, q, a in _FAQ_ENTRIES}
    assert "faq-performance" not in entries
    assert _HOW_MEASURED["Finishes"] == "faq-pilot-page"
    question, answer = entries["faq-pilot-page"]

    assert "pilot's page" in question and "Finishes" in question
    # No average is on the page, and the entry explains none.
    assert "none of them is an average" in answer
    assert "on average" not in answer and "{rank_gap}" not in answer
    # Above all: the top 8 share is of every event played, the events that
    # published only their top eight included, and what that does to it.
    assert "the share is of every event they played" in answer
    assert "published only their top eight" in answer and "reads higher" in answer
    assert "counts as played and not as a top 8" in answer
    # The other three boxes, and who gets the four.
    for box in ('"Events played"', '"Best finish"', '"Most-played archetype"'):
        assert box in answer, box
    assert "three or more events" in answer
    # What the bar on the rank is, with the answer that says how it is made.
    assert "the range that rank could sit in" in answer and "tick" in answer
    assert "how settled the order is" in answer
    # What the leaderboard asks of a pilot, which the box no longer says, tied to
    # the rule's own constants, and how many pilots it ranks.
    assert (f"{_words(MIN_CAREER_MAJORS)} major events, {_words(MIN_RECENT_MAJORS)} of "
            f"them in the last {_words(RACE_RECENCY_MONTHS)} months") in answer
    assert "{leaderboard_pilots} of the {pilots_offered} pilots" in answer
    # What makes an event major, by the leaderboard's own bar.
    assert (f"A major event is one with a field over {MAJOR_FIELD_SIZE} that "
            "published full standings") in answer
    # How to read a dot: one event, as high as the share of the field it beat, a
    # single placement, a diamond at a major event, and never placed where no
    # finish is on record.
    assert "share of the field" in answer and "one real placement" in answer
    assert "A diamond is a major event" in answer and "no finish on record" in answer
    # The leaderboard's own answer points back at this one by what it is now called.
    assert "see the pilot's page question above" in dict(
        (eid, a) for eid, _, _, a in _FAQ_ENTRIES)["faq-race"]
    order = [eid for eid, *_ in _FAQ_ENTRIES]
    assert order.index("faq-finish") < order.index("faq-pilot-page") < order.index("faq-race")


def test_the_app_names_archetype_affinity_nowhere(tmp_path, snapshot_dir):
    # Issue #419: the card and its graph are gone, so nothing a visit is sent names
    # them: no heading, no FAQ line, no view a request could ask for. Read off the
    # whole page as it is served, every component's value and the stylesheet.
    demo = _built_demo(tmp_path, snapshot_dir)
    served = json.dumps(demo.get_config_file(), default=str) + theme.build_css()

    assert "Specialisation" in served
    assert "archetype affinity" not in served.lower()
    assert "affinity graph" not in served.lower() and "pilot_affinity" not in served


def test_the_faq_says_what_the_specialisation_card_counts_and_its_title_opens_it():
    # Issue #419: the entry that explained the affinity graph's dot sizes is about
    # the card that replaced it, under the same id, and the card's title opens it.
    category, question, answer = next(
        (cat, q, a) for eid, cat, q, a in _FAQ_ENTRIES if eid == "faq-affinity")

    assert _HOW_MEASURED["Specialisation"] == "faq-affinity"
    assert category == "Pilots" and '"Specialisation"' in question
    assert "dot" not in question and "affinity" not in (question + answer).lower()
    # Who gets the card.
    assert "three or more events" in answer
    # What is kept of the old entry: events and not decks, a deck under its main
    # archetype alone, with the entry's own example and figures.
    assert "separate events rather than decks" in answer
    assert "({decks_multi_archetype} of {decks})" in answer
    assert "a deck counts only under its main one" in answer
    assert "a Grixis deck with a little Storm in it" in answer
    assert "decks there, events here" in answer
    # What each column counts.
    for column in ('"Events"', '"Share"', '"Top 8s"', '"Wins"'):
        assert column in answer, column
    assert "out of all the pilot's events" in answer and "8th or better" in answer
    # A broad class is the deck's, so one archetype can sit in two. Never "Macro".
    assert "A broad class belongs to the deck, not to the archetype" in answer
    assert "one archetype can sit in two classes" in answer
    assert "macro" not in answer.lower()
    # The strip, the rows and the chart answer each other.
    assert 'The strip, the table and the "Finishes" chart above answer each other' in answer
    assert "A click or a tap holds it" in answer
    # The pilot's page entry says where the head's fourth box went.
    boxes = next(a for eid, _, _, a in _FAQ_ENTRIES if eid == "faq-pilot-page")
    assert ('It is left out where the "Specialisation" card is on the page' in boxes
            and "These four boxes" not in boxes)


def test_the_faq_states_the_gem_rule_the_luck_in_it_and_why_nothing_is_filtered():
    # AC (#184). Three entries, because the tab now raises three questions and the old
    # pair answers none of them: what the rule is now that the performance bar is gone,
    # how much of the list is coincidence (the honesty requirement the design rests on,
    # since it has no validation route), and why a tab that used to demand an archetype
    # now offers nothing to pick.
    entries = {eid: (cat, q, a) for eid, cat, q, a in _FAQ_ENTRIES}

    _, _, rule = entries["faq-gems"]
    # Measured inside one archetype, against that archetype's own best decks; the
    # absolute top-third-of-the-format bar it replaces must not survive in the copy.
    assert "archetype" in rule
    assert "top third of the format" not in rule
    # The cut is named off the constant, never spelled out in prose: the sweep moved it
    # from a third to a fifth, and copy that restates a swept number drifts silently
    # the next time it moves.
    assert f"best {GEM_TOP_CUT:.0%}" in rule
    assert "third" not in rule
    # The picture draws every top-cut deck, so the copy promises the reader they can
    # count the deck nodes against the column rather than warning that they cannot.
    assert "every one of the best decks" in rule
    # One quantity, one name (§14, #156): the cut is "best decks" throughout the prose,
    # never "top decks" in one sentence and "best decks" in the next.
    assert "top decks" not in rule

    category, question, certainty = entries["faq-gems-certainty"]
    assert category == "Cards"
    assert "settled" in question.lower()
    # The count, and that nothing says which cards it applies to. This is its only
    # home now that the caption states the list and stops, so it states the bar itself
    # rather than pointing at a line that no longer carries it.
    assert "chance" in certainty and "which" in certainty
    assert "caption" not in certainty
    assert f"{MAX_GEM_LUCK:.0%}" in certainty

    _, question, unfiltered = entries["faq-gems-unfiltered"]
    assert "filter" in (question + unfiltered).lower()


def test_the_two_answers_the_review_pass_found_wrong_state_what_was_measured():
    # #142 found two answers that were not thin but wrong, so both are pinned on the
    # claim rather than the phrasing around it.
    #
    # The landscape blamed its above-the-line skew on the source ("a quirk of the source,
    # which records top finishers more completely than the rest of the field"). Measured
    # on the artifact: the drawn top 25 average 0.4405 / 0.4756 / 0.4764 / 0.4762 raw for
    # 2023-2026 against 0.5408 / 0.5652 / 0.5812 / 0.5613 for the archetypes the cut
    # leaves out, and the whole field sits 0.007 off the middle once `_cut_only_events` is
    # dropped. So the skew is a property of the display cut, and the old wording told a
    # reader to discount a real signal as a data artefact.
    #
    # And the gem odds described the per-pilot count ADR 0020 measured and rejected,
    # which overstated the app's own rigour: the code ships a proportional discount
    # (`query.PILOT_ICC`), charging seven decks by three pilots as about five and a half
    # independent results rather than three.
    answers = {eid: a for eid, _, _, a in _FAQ_ENTRIES}
    corpus = " ".join(answers.values())

    assert "quirk of the source" not in corpus
    certainty = answers["faq-landscape-certainty"]
    assert "most-played" in certainty and "the cut leaves out" in certainty

    gems = answers["faq-gems-certainty"]
    assert "three pieces of evidence" not in gems
    assert "five and a half" in gems


def test_the_quantities_with_no_description_anywhere_got_one():
    # The coverage half of #142. Four quantities were on a surface and in no answer: the
    # year every axis reads, the rates on the two card graph views and on the archetype
    # affinity map, and that the race score is nearly blind to winning, which ADR 0017
    # assigned to the FAQ outright ("the metric stands and the FAQ carries the caveat").
    # Pilot identity and the gem board question were the same shape: on the surface,
    # nowhere in the corpus.
    answers = {eid: a for eid, _, _, a in _FAQ_ENTRIES}
    assert {"faq-year", "faq-usage", "faq-cooccurrence", "faq-affinity",
            "faq-race-winning", "faq-pilot-identity", "faq-gems-board"} <= set(answers)

    # The year is a shared primitive like the finish, so the two entries with a date axis
    # point at it rather than half-stating the proxy twice.
    for eid in ("faq-archetype-timeline", "faq-head-to-head"):
        assert "see the year question above" in answers[eid], eid


# The figures file of the 2026-11-04 bundle, as the build sealed it, copied here
# rather than read from disk so the prose can be graded without the bundle present
# (issue #265). It is the bundle PR #263 wrote the FAQ against, which is what makes
# the committed prose the independent reading of these numbers.
_FIGURES_2026_11_04 = {
    "events": 159, "settled_fields": 24, "settled_at_floor": 21, "teams_events": 4,
    "decks": 6065, "decks_multi_archetype": 3399,
    "golgari_tagged": 236, "golgari_primary": 15,
    "pilots_offered": 1310, "pilots_numbered": 58, "pilots_paired": 232,
    "mean_finish_cut_only": 0.904, "mean_finish_full": 0.51,
    "tail_bounds": [{"event": "GGWAD", "published": 16, "field": 28, "bound": 0.593}],
    "archetypes_offered": 133, "archetypes_coin_close": 107,
    "archetype_pairs_drawn": 5824, "archetype_pairs_bounded": 68,
    "leaderboard_pilots": 144,
    "gems_listed": 3, "gems_expected_by_luck": 0.83,
    "h2h_pairs_drawn": 46155, "h2h_pairs_bounded": 164, "h2h_pairs_break": 55,
    "h2h_pairs_affected": 219,
}


def _answers(figures):
    """The rendered FAQ by entry id."""
    return {eid: a for eid, _, _, a in faq_entries(figures)}


def test_the_faq_rendered_from_the_figures_reads_as_the_prose_it_replaced():
    # AC (#265): on the bundle PR #263 wrote the answers against, the rendered FAQ
    # is the committed prose word for word (the settled count at 24, as #264 ruled).
    # Each sentence below is quoted from that prose, not rebuilt from the figures,
    # so a template that drops a comma, a word form or a sentence shape fails here.
    answers = _answers(_FIGURES_2026_11_04)

    finish = answers["faq-finish"]
    assert ("Twenty-four of the 159 events on record carry a field this project "
            "settled instead, twenty-one of those at a floor of 24 that nobody "
            "counted. At the four teams events the field counts teams") in finish
    assert ("misleadingly high: 0.90, against 0.51 at an event that published its "
            "whole field.") in finish

    timeline = answers["faq-archetype-timeline"]
    assert "and 107 of the 133 archetypes the picker offers are that close" in timeline
    assert "one event published just 16 of its 28 finishes" in timeline
    assert "68 of the 5,824 pairs the chart will draw carry one." in timeline

    identity = answers["faq-pilot-identity"]
    assert "58 of the 1,310 names offered are one of these" in identity
    assert "232 of the names offered are currently paired" in identity

    assert ("Most pilots are not ranked: the leaderboard ranks 144 of the 1,310 "
            "pilots on record.") in answers["faq-pilot-page"]

    h2h = answers["faq-head-to-head"]
    assert ("At the one event that published 16 of its 28 finishes, the missing pilot "
            "finished below all 16") in h2h
    assert ("Of the 219 pairs affected out of the 46,155 the chart will draw, 164 are "
            "drawn and 55 keep the break.") in h2h

    assert "(3,399 of 6,065)" in answers["faq-affinity"]
    assert "tagged on 236 decks and is the engine of 15." in answers["faq-usage"]
    assert ("lets some cards through on luck alone: about one of the three on the "
            "list today, and nothing says which ones.") in answers["faq-gems-certainty"]


def test_the_sentences_whose_wording_depends_on_the_number_choose_it_themselves():
    # AC (#265). The gem luck count is rounded into words against the list's length.
    # Expected wordings written by hand. (The other such sentence, the rank gap
    # beside a pilot's average, left with the average: issue #412.)
    def gems(expected, listed):
        return _answers({**_FIGURES_2026_11_04, "gems_expected_by_luck": expected,
                         "gems_listed": listed})["faq-gems-certainty"]

    assert "about two of the five on the list today" in gems(1.6, 5)
    assert "about none of the four on the list today" in gems(0.3, 4)


def test_every_placeholder_is_filled_whatever_the_bundle_holds():
    # AC (#265): no placeholder reaches a reader. Rendering is strict, so a template
    # slot the fills do not know fails at app start rather than printing a brace,
    # and the fixture bundles, too thin for any trend tool, still render: the
    # figures file of one says so with zeros, nulls and no bounded event, and the
    # fills have a word for each.
    thin = {key: 0 for key in _FIGURES_2026_11_04} | {
        "mean_finish_cut_only": None, "mean_finish_full": None,
        "tail_bounds": [], "gems_expected_by_luck": 0.0,
    }
    for eid, _, _, answer in faq_entries(thin):
        assert "{" not in answer and "}" not in answer, eid

    with pytest.raises(KeyError):
        faq_entries({k: v for k, v in _FIGURES_2026_11_04.items() if k != "events"})


def test_no_surface_calls_an_archetype_a_family(live_graph):
    # The site serves archetype families everywhere and still says "archetype"
    # (issue #381), the way the Macro is shown as a "broad class": not in a FAQ
    # question or answer, not on the Community page, not as an archetype's name.
    from graph7ph import community
    from graph7ph.db import artifact_path, rows
    from graph7ph.figures import figures_path

    figures = json.loads(figures_path(artifact_path()).read_text())
    said = ([q for _, _, q, _ in faq_entries(figures)]
            + [a for _, _, _, a in faq_entries(figures)]
            + [community.page(figures["community"])]
            + [name for (name,) in rows(live_graph.execute("MATCH (a:Archetype) RETURN a.name"))])

    assert [text for text in said if "famil" in text.lower()] == []


def test_no_corpus_figure_is_typed_into_the_faq_templates():
    # AC (#265): every number the templates still carry is design or illustration,
    # listed here with its reason, so a corpus figure typed back into the prose
    # (the stale-FAQ failure #264 and #265 exist to retire) fails this test. The
    # rule constants are allowed by the issue; the rest are the worked examples the
    # answers teach with.
    allowed = {
        "5", "200", "12", "1", "0", "0.5", "0.62", "62",  # the finish's worked example
        "24",  # the cut floor, and the "3 / 24" hover example
        "90",  # every interval is a 90% one
        "25", "50", "75",  # the meta share cuts, and the landscape's display cut
        "2",  # "Dan S 2", "fewer than two"
        "3",  # the hover example, "1-2-3"
        "64",  # the majors cut
        "8",  # the "Top 8s" box, by its name
        "900",  # the band of a thousand resamples
        str(_LEADERBOARD_ROWS),  # the standings' display cut
        "92",  # the privacy note's contact handle
        f"{GEM_TOP_CUT:.0%}"[:-1], f"{MAX_GEM_SHARE:.0%}"[:-1],
        f"{MAX_GEM_LUCK:.0%}"[:-1], str(MIN_GEM_DECKS), str(MIN_GEM_SLICE),
    }
    for eid, _, _, template in _FAQ_ENTRIES:
        literals = set(re.findall(r"\d[\d,]*(?:\.\d+)?(?<!,)", template))
        assert literals <= allowed, (eid, literals - allowed)

    # And every figure in the file reaches the prose: move one on its own and some
    # answer changes. A figure typed back in words beside its slot ("the four teams
    # events") leaves its slot dead, which this catches and the digit scan cannot.
    rendered = _answers(_FIGURES_2026_11_04)
    for key, value in _FIGURES_2026_11_04.items():
        moved = ([{"event": "X", "published": 9, "field": 99, "bound": 0.5}]
                 if key == "tail_bounds" else value + 7)
        assert _answers({**_FIGURES_2026_11_04, key: moved}) != rendered, key


def test_the_faq_tab_reads_its_figures_from_the_bundle_it_is_built_over(
    tmp_path, snapshot_dir
):
    # AC (#265): the answers the tab shows are the templates filled from the figures
    # file sealed beside the graph the app opened, so an ingest round is fetch,
    # build, deploy and the FAQ cannot lag the data. The fixture bundle's figures
    # are nothing like the live corpus's, which is what makes this a test of the
    # wiring rather than of the prose.
    import gradio as gr

    from graph7ph.figures import figures_path

    demo = _built_demo(tmp_path, snapshot_dir)
    figures = json.loads(figures_path(tmp_path / "graph").read_text())
    expected = [f"### {q}\n\n{a}" for _, _, q, a in faq_entries(figures)]

    shown = [b.value for b in demo.blocks.values()
             if isinstance(b, gr.Markdown) and "faq" in (b.elem_classes or [])]
    assert shown == expected
    assert f"of the {figures['events']} events on record" in shown[0]


def test_the_pilot_identity_answer_counts_what_the_graph_holds(live_graph):
    # The answer quotes two figures about the pilots, read from the figures file the
    # build sealed beside the graph (issues #264, #265). Graded against the real
    # record all the same: what a reader sees is the rendered answer, so a figures
    # file that drifted from the graph it sits beside would fail here, not only in
    # the figures' own tests.
    #
    # The two are opposite failures, and the answer owes a reader both. The numbered
    # careers are one id the project read as several people; the paired names are
    # several ids it has not yet read as one person, which is the error a reader is
    # likeliest to find about themselves (issue #142's review pass said "the one
    # place", which was only ever true of the first).
    from graph7ph.db import artifact_path, rows
    from graph7ph.figures import figures_path

    figures = json.loads(figures_path(artifact_path()).read_text())
    identity = _answers(figures)["faq-pilot-identity"]

    def count(cypher):
        return list(rows(live_graph.execute(cypher)))[0][0]

    numbered = count("MATCH (p:Pilot) WHERE p.pilot =~ '.*#[0-9]+' RETURN count(*)")
    stems = count("MATCH (p:Pilot) WHERE p.displayName =~ '.* 1' RETURN count(*)")
    assert f"{numbered + stems} of the" in identity

    # The pairs the rules left watching (issue #273): several ids the project has
    # not read as one person, which are two nodes until the evidence says
    # otherwise. A pair merged or separated by rule is no longer a question, so
    # both names are not offered apart any more, or are offered apart for good.
    report = json.loads((artifact_path() / "reconciliation.json").read_text())
    watching = [e for e in report["ruled_pairs"] if e["state"] == "watching"]
    paired = len({pid for e in watching for pid in e["pilots"]})
    assert f"{paired} of the names offered" in identity


def test_the_bounded_event_the_answers_describe_is_still_the_only_one(live_graph):
    # Two answers say "the one event that published 16 of its 28 finishes", and the
    # renderer fills that sentence from the first bounded event in the figures file
    # (issue #265): the count itself is prose, because the wording around it (the
    # ▽, "below all 16") is ADR 0024's reading of a single partially published
    # event, which the development doc marks as corpus-bound. A second such event,
    # or none, reopens the ADR and the sentences with it, so the suite says so here
    # rather than letting the tab describe an event the bundle no longer singles out.
    from graph7ph.db import artifact_path
    from graph7ph.figures import figures_path

    figures = json.loads(figures_path(artifact_path()).read_text())
    assert len(figures["tail_bounds"]) == 1


def test_every_leaderboard_row_qualifies_its_rank_with_the_interval_behind_it():
    # The column that stops the table overclaiming (ADR 0017). A rank over a median
    # eight majors reads as a settled order and is not one, so every row carries the
    # range its rank actually landed in across resamples, beside the rank rather
    # than in a footnote: rank 4 that could be 17 is a different claim from rank 4,
    # and the reader has to see the two together to make it. The column was headed
    # "Rank CI", which named an interval to a reader who had to look the letters up.
    # It says what the range is now: where the rank could be (#417).
    table = _standings(*[
        (f"p{i}", 0.9 - i / 100, 10, _flat(0.7)) for i in range(12)
    ], spread=3)

    assert ">Could be</span>" in table
    assert "Rank CI" not in table
    # Rank 1's interval is clamped at the top of the field, rank 5's reaches both ways.
    said = [row.split()[3] for row in _standing_rows(table)]
    assert said[0] == "1\u20134" and said[4] == "2\u20138"
    # One interval per standing row, never fewer: a row without one is a rank presented
    # as a fact.
    assert len(said) == 12 and all(re.fullmatch(r"\d+\u2013\d+", one) for one in said)


def test_every_leaderboard_row_draws_the_rank_range_it_states_on_one_scale():
    # Issue #336: the range was only written, "1 to 24", and fifty of them down a
    # column do not show that the top ranks overlap. Each row draws its range as a bar
    # now, with the numbers still beside it, and the two cannot disagree: the bar is
    # placed by the same two ranks the row states. Every bar is on one scale, first
    # place to last of the whole field, not of the rows the table happens to show, so
    # two rows' bars can be compared.
    table = _standings(*[
        (f"p{i}", 0.9 - i / 100, 10, _flat(0.7)) for i in range(12)
    ], spread=3, rows=5)

    drawn = [(int(low), int(high))
             for low, high in re.findall(r"--low:(\d+);--high:(\d+)", table)]
    stated = [(int(low), int(high))
              for low, high in re.findall(r"(\d+)&ndash;(\d+)", table)]
    # Three places either side of each rank, cut off at first place.
    assert drawn == stated == [(1, 4), (1, 5), (1, 6), (1, 7), (2, 8)]
    # One scale for every row: the twelve places of the field, with five rows shown.
    assert re.findall(r"--places:(\d+)", table) == ["12"]
    # A bar alone is a length with nothing to read it against (the maintainer's look:
    # "not intuitive"). So the column's header names the two ends of the track, over
    # the tracks themselves, and each row marks the pilot's own rank on its track:
    # the mark is where they stand and the bar is how far that could move.
    assert "<span>1st</span><span>12th</span>" in table
    marked = [int(rank) for rank in re.findall(r"--rank:(\d+)", table)]
    assert marked == [1, 2, 3, 4, 5]
    assert table.count("class='rank-mark'") == 5


def test_a_leaderboard_name_carrying_markup_is_escaped():
    # Pilot display names come from the source, and so do archetype names: free text
    # on a surface the app builds as raw HTML.
    table = _standings(("p", 0.8, 9, _flat(0.7)), names={"p": "<b>Ada</b>"},
                       did={"p": _did(archetype="<i>Lands</i>")})

    assert "<b>Ada</b>" not in table and "<i>Lands</i>" not in table
    assert "&lt;b&gt;Ada&lt;/b&gt;" in table and "&lt;i&gt;Lands&lt;/i&gt;" in table
    # Nor in what a column is sorted by, which is an attribute.
    assert "data-v='&lt;b&gt;ada&lt;/b&gt;'" in table


def test_every_class_the_leaderboard_emits_is_one_the_stylesheet_draws():
    # The table is raw markup the app builds, so nothing in the theme forces it to be
    # styled: a class named here and nowhere in the stylesheet renders as an unstyled
    # browser default table on a dark card.
    # Every kind of row the table draws: listed, found, lit, and not ranked.
    table = _standings(
        ("p", 0.8, 9, _flat(0.7)), ("q", 0.7, 9, _flat(0.6)),
        names={"p": "P", "q": "Q", "r": "R"},
        did={"p": _did(times=2, imputed=True)}, found=["q", "r"], held={"r": (3, 1)})
    css = theme.build_css()

    classes = set(re.findall(r"class='([^']+)'", table))
    for name in {c for group in classes for c in group.split()}:
        assert f".{name}" in css, name


def test_the_race_is_its_own_tab_after_pilots_drawn_on_open(tmp_path, snapshot_dir):
    # AC (#135): a new top-level tab after Pilots. It asks a question about the whole
    # field rather than about a subject, so it takes the Archetypes tab's shape and not
    # the Pilots one: no subject picker and no Draw button, drawn at build time.
    import gradio as gr

    demo = _built_demo(tmp_path, snapshot_dir)
    tabs = [b.label for b in demo.blocks.values() if isinstance(b, gr.Tab)]
    assert tabs == ["Community", "Pilots", "Player leaderboard", "Metagame", "Archetypes",
                    "Cards", "Hidden gems", "FAQ"]

    # The fixture graph holds three decks at one small event, so nobody is a contender
    # and the tab draws the refusal rather than an empty chart or a crash. Refused with
    # the count it found, in the app's own voice.
    race_tab = _tab_blocks(demo, "Player leaderboard")
    (note,) = [b for b in race_tab
               if isinstance(b, gr.Markdown) and b.value and "major events" in b.value]
    assert note.value == "No pilot has enough major events to rank here yet."
    # The refusal is all the tab shows there, in a card of its own: the finder and
    # the standings' card are not shown (#417: with nobody ranked there is no board
    # to be found on), and the tab holds no chart, drawn or waiting (#396 took out
    # "Score over time", whose card the refusal used to sit in).
    assert [card.visible for card in race_tab if isinstance(card, gr.Group)] == [
        False, False, True]
    assert note.parent.visible
    assert not [b for b in race_tab if isinstance(b, gr.Plot)]


def test_the_race_tab_draws_its_standings_and_no_chart_over_the_real_record(tmp_path):
    # The tab's own wiring, which no hand-built Series reaches: over a graph that really
    # holds a race, the tab is the standings card and the refusal note stays down.
    # Graded on the real record because that is the only graph in the repo with
    # contenders in it; skipped, not failed, when it is absent or built from other
    # sources, exactly as `live_graph` is.
    import gradio as gr
    from graph7ph.app import build_app
    from graph7ph.db import artifact_path, database_path
    from graph7ph.provenance import staleness

    artifact = artifact_path()
    if not database_path(artifact).exists():
        pytest.skip(f"no graph artifact at {artifact}; build one with `graph7ph build`")
    if staleness(artifact):
        pytest.skip(f"cannot grade the real record: {staleness(artifact)}")
    demo = build_app(artifact)

    # Found by the standings' own wrapper, not by the shared table class: the gem
    # table wears that class too and is drawn at build time since #184.
    table = _standings_table(demo)
    # Capped at the display cut, and on this tab.
    assert len(_standing_rows(table)) == _LEADERBOARD_ROWS == 100
    race_tab = _tab_blocks(demo, "Player leaderboard")
    assert [b for b in race_tab if isinstance(b, gr.HTML) and b.value == table]

    # And no chart (#396). The "Score over time" card drew the leading eight's running
    # scores under the standings: movement ADR 0017 had measured as a record filling
    # in, not a finding. It is on no tab now, found by the axis title only it carried.
    assert not [b for b in race_tab if isinstance(b, gr.Plot)]
    plots = [json.loads(b.value["plot"]) for b in demo.blocks.values()
             if isinstance(b, gr.Plot) and b.value]
    assert not [f for f in plots
                if "played up to" in str(f["layout"]["xaxis"].get("title"))]
    # Nothing on the tab says the race was refused.
    notes = [b.value for b in demo.blocks.values()
             if isinstance(b, gr.Markdown) and "major events to rank" in (b.value or "")]
    assert notes == []


def _pilot_keys(markup: str) -> list[str]:
    """The pilots a piece of markup names as the way to their page, by key."""
    return re.findall(r"data-opens='pilot' data-key='([^']*)'", html.unescape(markup))


def test_each_standings_row_is_the_leaderboards_own_cell_on_the_real_record(tmp_path):
    # Issue #417, on the real record and skipped where it is absent or built from
    # other sources, as `live_graph` is. The table is the first hundred of the
    # leaderboard the tool returns, in its order, and each row's rank, score, range
    # and major events are that pilot's own cell of it. The last four columns are
    # held against the graph's raw rows, read here and not through the record query
    # the app builds them from.
    import gradio as gr
    from graph7ph.app import build_app
    from graph7ph.db import artifact_path, database_path, open_for_reading, rows
    from graph7ph.provenance import staleness
    from graph7ph.query import _ordinal
    from graph7ph.trends import major_events, player_leaderboard

    artifact = artifact_path()
    if not database_path(artifact).exists():
        pytest.skip(f"no graph artifact at {artifact}; build one with `graph7ph build`")
    if staleness(artifact):
        pytest.skip(f"cannot grade the real record: {staleness(artifact)}")
    conn = open_for_reading(artifact)
    cells = list({cell.pilot: cell for cell in player_leaderboard(conn).cells}.values())
    assert len(cells) > 100
    majors = major_events(conn)
    at_majors: dict[str, dict[str, list]] = {}
    for pilot, event, place, archetype in rows(conn.execute(
        """MATCH (p:Pilot)<-[:PILOTED_BY]-(d:Deck)-[:PLAYED_AT]->(e:Event)
           WHERE d.placement IS NOT NULL
           OPTIONAL MATCH (d)-[:HAS_ARCHETYPE {isPrimary: true}]->(a:Archetype)
           RETURN p.pilot, e.event, d.placement, a.name"""
    )):
        if event in majors:
            at_majors.setdefault(pilot, {}).setdefault(event, []).append((place, archetype))

    def expected(cell) -> list[str]:
        events = at_majors[cell.pilot]
        places = sorted(min(place for place, _ in decks) for decks in events.values())
        times = places.count(places[0])
        played = Counter(name for decks in events.values()
                         for name in {name for _, name in decks if name})
        most = max(played.values())
        name = sorted(name for name, count in played.items() if count == most)[0]
        return [
            str(cell.rank), None, f"{cell.score:.2f}",
            f"{cell.rank_low}\u2013{cell.rank_high}", str(cell.majors),
            str(sum(place <= 8 for place in places)),
            _ordinal(places[0]) + (f" \u00d7{times}" if times > 1 else ""),
            f"{name} ({most})",
        ]

    def held_to_the_cells(drawn: list[list[str]], listed: list) -> None:
        assert len(drawn) == len(listed)
        for row, cell in zip(drawn, listed):
            want = expected(cell)
            assert row[:1] + row[2:] == want[:1] + want[2:], cell.rank
            # The events the columns count are the ones the score does.
            assert len(at_majors[cell.pilot]) == cell.majors, cell.rank

    demo = build_app(artifact)
    table = _standings_table(demo)
    assert _pilot_keys(table) == [cell.pilot for cell in cells[:100]]
    held_to_the_cells(_standing_cells(table), cells[:100])
    # The bar is drawn from the two ranks the row states, and the tick from its rank.
    assert re.findall(r"--low:(\d+);--high:(\d+);--rank:(\d+)", table) == [
        (str(cell.rank_low), str(cell.rank_high), str(cell.rank)) for cell in cells[:100]]
    assert re.findall(r"--places:(\d+)", table) == [str(len(cells))]

    # The head counts what the table and the record hold.
    (head,) = [_shown(b.value) for b in _tab_blocks(demo, "Player leaderboard")
               if isinstance(b, gr.HTML) and "t-result-title" in str(b.value)]
    pilots = len(pilot_catalogue(conn))
    assert f"The top 100 of {len(cells)} ranked players." in head
    assert f"{len(cells)} players are ranked: five major events or more" in head
    assert f"{pilots - len(cells):,} other pilots are not ranked yet." in head

    # Nobody past the cut is in the page as it opens, in this tab or any block.
    past = {cell.pilot for cell in cells[100:]}
    opened = [str(b.value) for b in demo.blocks.values() if isinstance(b, gr.HTML)]
    assert not past & {key for markup in opened for key in _pilot_keys(markup)}

    # Found, a player past the cut is the one row added, with their own cell's
    # values, and the board under it is unchanged.
    find = _find_players(demo)
    one = cells[len(cells) - 20]
    found = find([one.pilot])
    assert _standing_rows(found) == _standing_rows(table)
    assert past & set(_pilot_keys(found)) == {one.pilot}
    heading, row, over = _standing_cells(found, "found")
    assert (heading, over) == (["Found"], ["Top 100"])
    held_to_the_cells([row], [one])
    assert "class='lit'" not in found
    # And one inside it is lit where the board lists them.
    inside = find([cells[11].pilot])
    assert re.findall(r"<tr class='lit' data-at='(\d+)'", inside) == ["11"]
    assert _standing_cells(inside, "found")[1] == _standing_cells(table)[11]


def test_the_standings_head_states_what_the_table_holds_and_who_is_ranked():
    # The table is capped, so its head cannot claim to hold every ranked player; and
    # on a field smaller than the cap nothing is cut, so it must not claim a top 100
    # it never applied. Then what the drawing is, and the one reading of it the page
    # asks for. A second caption, set back, says who is ranked at all, what a major
    # event is, and how many pilots are not on the board (#417): every number in it
    # is the record's or a constant of `trends`.
    big = _shown(_standings_head(ranked=12, rows=5, pilots=40))
    small = _shown(_standings_head(ranked=3, rows=5, pilots=40))

    assert big == (
        "Standings How this is measured "
        "The top 5 of 12 ranked players. The tick is a player's rank and the bar is "
        "where it could sit, so read the leading group as a group, not as a 1-2-3. "
        "12 players are ranked: five major events or more, two of them in the last "
        "twelve months. A major event has a field over 64 and published its "
        "standings. 28 other pilots are not ranked yet.")
    assert "All 3 ranked players. The tick is a player's rank" in small
    assert "The top" not in small
    # The way to how the score and the range are worked out, at the title's end.
    assert ("<a class='measured' href='#faq-race'>How this is measured</a>"
            in _standings_head(ranked=12, rows=5, pilots=40))


# --- Typing a full name and pressing Enter selects that name (issue #326) ---


def _first_match(choices: list[tuple[str, str]], typed: str) -> str:
    """The value Enter lands on once ``typed`` is in a picker.

    Gradio 6.32's dropdown keeps every choice whose label holds the typed text
    anywhere, case ignored, in list order, and Enter takes the first one kept (read in
    its shipped bundle, and held on a real browser in ``tests/test_explorer_page.py``).
    """
    return next(value for label, value in choices if typed.lower() in label.lower())


def _picker_choices(demo, tab: str, label: str) -> list[tuple[str, str]]:
    import gradio as gr

    (picker,) = [b for b in _tab_blocks(demo, tab)
                 if isinstance(b, gr.Dropdown) and b.label == label]
    return picker.choices


def test_typing_a_cards_full_name_finds_that_card_first(tmp_path, snapshot_dir):
    # The suite's snapshot holds the hazard itself: "Swamp" is part of "Snow-Covered
    # Swamp", which sorts ahead of it by name and is in more decks, so "Swamp" then
    # Enter picked the wrong card whichever of those two orders the list was in.
    demo = _built_demo(tmp_path, snapshot_dir)

    for label in ("Card", "Second card (optional)"):
        cards = _picker_choices(demo, "Cards", label)
        assert ("Swamp", "swamp") in cards and ("Snow-Covered Swamp", "snow-covered swamp") in cards
        assert [_first_match(cards, name) for name, _ in cards] == [canon for _, canon in cards]


def test_the_card_picker_lists_the_most_run_cards_first(tmp_path, snapshot_dir):
    # Most run first, by name within a count, so the open list leads with the cards a
    # reader is likeliest to want. Counted off the snapshot's own lists, not the graph.
    index = json.loads((snapshot_dir / "cards_index.json").read_text())
    names = [card["name"] for card in index["cards"]]
    running = {name: sum(i in deck["m"] + deck["s"] for deck in index["decks"].values())
               for i, name in enumerate(names)}
    expected = sorted(names, key=lambda name: (-running[name], name))
    # The one name the order alone leaves unreachable: "Swamp" is in one deck and
    # "Snow-Covered Swamp" in two, so it is listed just ahead of the name that holds it.
    assert expected.index("Snow-Covered Swamp") < expected.index("Swamp")
    expected.remove("Swamp")
    expected.insert(expected.index("Snow-Covered Swamp"), "Swamp")

    demo = _built_demo(tmp_path, snapshot_dir)

    for label in ("Card", "Second card (optional)"):
        assert [name for name, _ in _picker_choices(demo, "Cards", label)] == expected


def _demo_with_pilots(tmp_path, snapshot_dir, *names):
    """A built app over the suite's snapshot plus one deck for each pilot in ``names``.

    All at the fixture's event of 31, at placements it leaves free, so each name
    is a person of their own: two names registered at one event are never merged
    (ADR 0028).
    """
    import shutil

    from graph7ph.app import build_app
    from graph7ph.build import build_graph
    from graph7ph.models import load_snapshot

    snap = tmp_path / "snap"
    shutil.copytree(snapshot_dir, snap)
    decks = json.loads((snap / "decks.json").read_text())
    template = next(d for d in decks if d["event"] == "PogNov25")
    index = json.loads((snap / "cards_index.json").read_text())
    for placement, name in enumerate(names, start=22):
        deck_id = f"x-{placement}"
        decks.append({**template, "deckId": deck_id, "pilot": name,
                      "name": f"{placement}th {name} - Storm - PogNov25",
                      "placement": placement, "placementNorm": (placement - 1) / 30})
        index["decks"][deck_id] = {"m": [], "s": []}
    (snap / "decks.json").write_text(json.dumps(decks))
    (snap / "cards_index.json").write_text(json.dumps(index))

    artifact = tmp_path / "graph"
    build_graph(load_snapshot(snap), artifact)
    return build_app(artifact)


def test_the_pilot_picker_stays_by_name_and_moves_only_a_name_held_in_a_longer_one(
    tmp_path, snapshot_dir
):
    # By name, the list read Ashlee B, Ashlee P, Jordan C, Lee, Lee P, Tom S, and
    # "Lee" then Enter picked Ashlee B. Lee and Lee P each move to just ahead of the
    # first longer name that holds theirs, and nobody else moves.
    demo = _demo_with_pilots(tmp_path, snapshot_dir, "Lee P", "Ashlee P", "Lee", "Ashlee B")

    for label in ("Pilot", "Second pilot (required)"):
        pilots = _picker_choices(demo, "Pilots", label)
        assert [name for name, _ in pilots] == [
            "Lee", "Ashlee B", "Lee P", "Ashlee P", "Jordan C", "Tom S",
        ]
        assert [_first_match(pilots, name) for name, _ in pilots] == [key for _, key in pilots]


# Two archetypes for `_timeline_demo`, one's name part of the other's: Blue Tron at
# three events and Tron at two, with a third event for Lands so the order by count
# differs from the order by name somewhere other than at Tron.
_TRON_AND_BLUE_TRON = (
    # (deck id, archetype, event, field size, placement, day)
    ("x-t1", "tron", "PogNov25", 31, 15, None),
    ("x-t2", "tron", "CFWAT25", 19, 12, None),
    ("x-b1", "blue_tron", "PogNov25", 31, 16, None),
    ("x-b2", "blue_tron", "CFWAT25", 19, 13, None),
    ("x-b3", "blue_tron", "LandsCupA", 10, 5, 2),
    ("x-l3", "lands", "PogNov25", 31, 17, None),
)


def test_the_archetype_pickers_list_the_most_played_first_and_a_held_name_ahead(
    tmp_path, snapshot_dir
):
    # By the count each label carries, most events first and by name within a count:
    # Blue Tron and Lands (3), then Grixis, Jund and Tron (2). That alone leaves
    # "Tron" then Enter picking Blue Tron, so Tron is listed just ahead of it.
    demo = _timeline_demo(tmp_path, snapshot_dir, more=_TRON_AND_BLUE_TRON)

    offered = [("Tron (2 events)", "tron"), ("Blue Tron (3 events)", "blue_tron"),
               ("Lands (3 events)", "lands"), ("Grixis (2 events)", "grixis"),
               ("Jund (2 events)", "jund")]
    for label in ("Archetype", "Second archetype (optional)"):
        assert _picker_choices(demo, "Archetypes", label) == offered


def test_a_name_is_held_in_a_longer_one_whatever_its_case():
    # The dropdown ignores case when it matches, so the order has to as well.
    assert _own_name_first([("Snapper", "s"), ("NAP", "n")]) == [("NAP", "n"), ("Snapper", "s")]


# --- The same, over the real record: every name in every picker (issue #326) ---


class _Entry(NamedTuple):
    """One entry of a real picker: its choice, what a reader types for it, and the
    count the list is ruled to be in order of (``None`` for the pilots, by name)."""

    label: str
    value: str
    name: str
    count: int | None


@pytest.fixture(scope="module")
def real_pickers(live_graph):
    """Each of the real record's three picker lists, as :class:`_Entry` rows.

    Nothing here comes from the functions that order the lists. An archetype's name
    and its decks, and a card's decks, are read off the graph's raw rows. A card's or
    a pilot's name is its label, which is the whole of what a reader can type. The
    Archetypes picker's count is the one its own label shows, since that is the count
    a reader sees the list ordered by; whether the label's count is right is
    ``test_trends``'s to hold, not this fixture's. Skipped where the record is absent
    or built from other sources, as ``live_graph`` is.
    """
    from graph7ph.app import build_app
    from graph7ph.db import artifact_path, rows

    def read(cypher):
        return list(rows(live_graph.execute(cypher)))

    demo = build_app(artifact_path())
    archetype_names = dict(read("MATCH (a:Archetype) RETURN a.tag, a.name"))
    card_decks = Counter(canon for canon, _ in set(map(tuple, read(
        "MATCH (d:Deck)-[:CONTAINS]->(c:Card) RETURN c.canon, d.deckId"
    ))))

    pickers = {}
    for tab, label, name_of, count_of in (
        # The count the label itself shows the reader is the one the list is read by.
        ("Archetypes", "Archetype",
         lambda label, tag: archetype_names[tag],
         lambda label, tag: int(re.fullmatch(r".* \((\d+) events\)", label).group(1))),
        ("Cards", "Card", lambda label, canon: label, lambda label, canon: card_decks[canon]),
        ("Pilots", "Pilot", lambda label, key: label, lambda label, key: None),
    ):
        pickers[label] = [_Entry(choice, value, name_of(choice, value), count_of(choice, value))
                          for choice, value in _picker_choices(demo, tab, label)]
    # The second picker on a tab offers the list the first one does.
    for tab, first, second in (
        ("Archetypes", "Archetype", "Second archetype (optional)"),
        ("Cards", "Card", "Second card (optional)"),
        ("Pilots", "Pilot", "Second pilot (required)"),
    ):
        assert _picker_choices(demo, tab, second) == _picker_choices(demo, tab, first)
    return pickers


# The first picker of each list, by its label: the second on a tab offers the same list.
_REAL_PICKERS = ["Archetype", "Card", "Pilot"]


def _listed_before_the_names_were_moved(entries):
    """A real picker's entries in the order it is ruled to have before any name moves:
    most played first and by name within a count, or by name alone for the pilots."""
    return sorted(entries, key=lambda e: (-(e.count or 0), e.label, e.value))


def _held_in_a_longer_name_listed_ahead(entries) -> set[str]:
    """The values of the entries the ruled order leaves unreachable by typing."""
    base = _listed_before_the_names_were_moved(entries)
    return {e.value for i, e in enumerate(base)
            if any(e.name.lower() in ahead.label.lower() for ahead in base[:i])}


@pytest.mark.parametrize("picker", _REAL_PICKERS)
def test_typing_any_full_name_on_the_real_record_finds_that_name_first(real_pickers, picker):
    entries = real_pickers[picker]
    choices = [(e.label, e.value) for e in entries]

    # The record holds the hazard in every list, or this would grade nothing.
    assert _held_in_a_longer_name_listed_ahead(entries)
    assert [_first_match(choices, e.name) for e in entries] == [e.value for e in entries]


@pytest.mark.parametrize("picker", _REAL_PICKERS)
def test_a_real_picker_keeps_its_order_apart_from_the_names_that_had_to_move(
    real_pickers, picker
):
    # Most played first for the archetypes and the cards, by name for the pilots, and
    # the only entries out of that order are the ones it left unreachable. Each of
    # those sits no further up than it has to: what follows it, past any other moved
    # name, is a label that holds its name.
    entries = real_pickers[picker]
    moved = _held_in_a_longer_name_listed_ahead(entries)

    # Some names moved, and most of the list did not, so the order below is graded
    # over the bulk of it and not over a remnant.
    assert 0 < len(moved) < len(entries) / 2
    assert ([e for e in entries if e.value not in moved]
            == [e for e in _listed_before_the_names_were_moved(entries) if e.value not in moved])
    for i, entry in enumerate(entries):
        if entry.value in moved:
            holder = next(e.label for e in entries[i + 1:] if e.value not in moved)
            assert entry.name.lower() in holder.lower()


# --- A name opens its page (issue #333) ---


def _opened(markup: str) -> list[tuple[str, str, str]]:
    """Every name in ``markup`` that opens a page: its kind, its key and the name."""
    return [(kind, html.unescape(key), html.unescape(name)) for kind, key, name in re.findall(
        r"<a href='#' data-opens='([^']*)' data-key='([^']*)'>([^<]*)</a>", markup)]


def test_a_gem_and_the_archetype_it_was_found_in_are_each_the_way_to_a_page():
    # From a gem to its card meant opening Cards and typing the name. The card is a
    # link to its page by its canon, which the gem's node id carries after the
    # archetype it was found in, and the archetype heading its gems is one by its tag.
    table = _gem_table(
        _gems(("lands", "rishadan port", 21, 13, 10, 0.0039),
              ("bant", "leyline", 24, 18, 3, 0.00001)),
        Pages(cards={"rishadan port": "Rishadan Port", "leyline": "Leyline"},
              archetypes={"lands": "Lands"}),
    )

    assert _opened(table) == [
        ("card", "leyline", "Leyline"),
        ("archetype", "lands", "Lands"), ("card", "rishadan port", "Rishadan Port"),
    ]
    # An archetype with no page still heads its gems, as text in the muted ink that
    # says it has none (#340).
    assert "scope='rowgroup'><span class='no-page'>Bant</span></th>" in table


def test_every_pilot_in_the_standings_is_the_way_to_their_page():
    # The standings rows held no clickable name: from the board to a pilot's page
    # was a tab and a typed name. The name is the link, by the pilot's key, and all
    # its cell holds since #396 (a swatch stood before it, for the line on a chart
    # that is gone).
    names = _race_names("ace", "rival")

    table = _standings(
        ("ace", 0.762, 12, _flat(0.762, 9)),
        ("rival", 0.761, 9, _flat(0.761, 8)),
        names=names, pages=Pages(pilots=names, archetypes={"grixis": "Grixis"}),
        did={"rival": _did(archetype="Storm")},
    )

    # Each name, and after it the archetype where that has a page (#417): Storm
    # has none here, and stays text in the ink that says so.
    assert _opened(table) == [("pilot", "ace", "Ace"), ("archetype", "grixis", "Grixis"),
                              ("pilot", "rival", "Rival")]
    assert "<span class='no-page'>Storm</span>" in table


def test_a_clicked_name_sets_its_own_tabs_picker_and_nothing_elses():
    import gradio as gr

    # What the click's answer sets, for the six controls a subject's page is drawn
    # from: pilot and Pilots view, card and Cards view, archetype and second
    # archetype. A subject's page is its tab's first view with nothing compared, so
    # a pilot opens on the overview whatever the view was, and an archetype alone
    # whatever it was last compared with. The other two tabs are not touched.
    pages = Pages(pilots={"ada": "Ada L"}, cards={"port": "Rishadan Port"},
                  archetypes={"lands": "Lands"})
    same = gr.update()

    assert _open_page(pages, "pilot", "ada") == ["ada", "pilot_overview", same, same, same, same]
    assert _open_page(pages, "card", "port") == [same, same, "port", "card_overview", same, same]
    assert _open_page(pages, "archetype", "lands") == [same, same, same, same, "lands", None]


@pytest.mark.parametrize("kind, key", [
    ("pilot", "nobody"), ("archetype", "soul_sisters"), ("card", "ada"), ("deck", "d1"),
])
def test_a_click_naming_no_page_sets_nothing(kind, key):
    import gradio as gr

    # The kind and the key arrive from the browser. A picker set to a value it does
    # not hold fails in whatever draws from it, so a key with no page (an archetype
    # the picker does not offer, a key of another kind, a kind with no pages) is
    # answered by leaving every control as it is.
    pages = Pages(pilots={"ada": "Ada L"}, cards={"port": "Rishadan Port"},
                  archetypes={"lands": "Lands"})

    assert _open_page(pages, kind, key) == [gr.update()] * 6


def test_each_chart_is_headed_with_the_way_to_how_it_is_measured():
    # Issue #333: the FAQ says how each chart is worked out, a tab away from the
    # chart. Each chart's heading carries a small link to its own entry, by the id
    # the entry's box already has. The charts by their titles, each against the
    # entry whose question is about it; the two share cards are one calculation.
    charts = {
        "Meta share": "faq-meta",
        "Share over time": "faq-meta",
        "Metagame landscape": "faq-landscape",
        "Finishes over time": "faq-archetype-timeline",
        "Adoption over time": "faq-adoption",
        "Finishes": "faq-pilot-page",
        "Head-to-head timeline": "faq-head-to-head",
        # No chart, and the one table whose numbers take an entry to explain (#417).
        "Standings": "faq-race",
    }
    entries = {eid for eid, *_ in _FAQ_ENTRIES}

    for title, entry in charts.items():
        assert entry in entries, title
        heading = _chart_heading(title, caption_html="<div class='caption'>x</div>")
        assert f"<a class='measured' href='#{entry}'>How this is measured</a>" in heading
        # The title is still the heading's own element, read as it was.
        assert f"<div class='t-result-title'>{title}</div>" in heading
        assert heading.index("measured") < heading.index("class='caption'")

    # A heading with no entry of its own takes no link.
    assert "measured" not in _chart_heading("Colour key", "x")
