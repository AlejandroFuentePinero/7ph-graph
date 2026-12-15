"""What the explorer draws round its results, measured on a real browser.

Issue #324: Gradio draws a group as a surface of its own, filled with the border
colour so the gaps between its children read as dividers. Inside a card or the
control panel the app answers for that surface. The groups that only hold a view's
results did not, so on Cards and Pilots the border colour showed as a strip behind
the subject line, between the cards and under the last one. Which element carries
the fill is Gradio's markup and not the app's, so no test that reads the stylesheet
or the component tree can see it. These ask the running page.

The explorer itself, over the suite's small snapshot, since the groups under test
are the ones it nests and shows on a pick. It is driven with the acceptance
screenshot script's own steps (``scripts/acceptance_shots.py``), so the script's
reading of Gradio's controls is held here too: on the move to Gradio 6 it stopped at
its first dropdown, and nothing said so until someone next ran it.

Skipped where playwright or its browser is missing, as ``tests/test_page_style.py`` is.
"""

import importlib.util
import json
import re
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
from pathlib import Path

import gradio as gr
import pytest

from graph7ph import community, numfmt, palette, parts
from graph7ph.app import (
    _FAQ_ENTRIES,
    _FIT_EVENTS_JS,
    _LANDSCAPE_NAMES_JS,
    Pages,
    _archetype_timeline_figure,
    _distinguish,
    _finishes_card,
    _head_to_head,
    _landscape_figure,
    _leaderboard_box,
    _pilot_tiles,
    _running_count_card,
    _shared_events,
    _specialisation_card,
    _usage_card,
    build_app,
    launch_kwargs,
)
from graph7ph.build import build_graph
from graph7ph.db import artifact_path, database_path, open_for_reading, rows
from graph7ph.figures import figures_path
from graph7ph.models import load_snapshot
from graph7ph.provenance import staleness
from graph7ph.query import (
    DeckExample,
    Edge,
    Node,
    PilotDeck,
    Subgraph,
    card_deck_counts,
    deck_examples,
    pilot_catalogue,
)
from graph7ph.theme import (
    FINISHES_JS,
    FONTS,
    HEAD_TO_HEAD_JS,
    HEADER_ONE_ROW_PX,
    STANDINGS_JS,
    TOKENS,
    contrast_ratio,
    specialisation_js,
)
from graph7ph.trends import ArchetypeTimelinePoint, LandscapeCell, RaceCell, Series

sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright


def _acceptance_script():
    """``scripts/acceptance_shots.py`` as a module: ``scripts`` is not a package."""
    path = Path(__file__).resolve().parents[1] / "scripts" / "acceptance_shots.py"
    spec = importlib.util.spec_from_file_location("acceptance_shots", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


shots = _acceptance_script()

# A card of the suite's snapshot and its two pilots, who met at one event, so every
# view has something to draw.
CARD = "Brainstorm"
PILOT = "Jordan C"
PILOT_B = "Tom S"


def _rgb(hex_: str) -> str:
    """A ``#rrggbb`` token as the browser reports a computed colour."""
    value = hex_.lstrip("#")
    return "rgb({}, {}, {})".format(*(int(value[i:i + 2], 16) for i in (0, 2, 4)))


@pytest.fixture(scope="module")
def chromium():
    """A Chromium to load the explorer in, or a skip naming what is missing."""
    with sync_playwright() as play:
        try:
            engine = play.chromium.launch()
        except Exception as missing:  # noqa: BLE001 - any launch failure is the same skip
            pytest.skip(f"no Chromium to load the explorer in: {missing}")
        yield engine
        engine.close()


@contextmanager
def _explorer_over(artifact: Path):
    """The address of the explorer over ``artifact``, launched as every real launch is."""
    demo = build_app(artifact)
    _, url, _ = demo.launch(prevent_thread_lock=True, **launch_kwargs())
    try:
        yield url
    finally:
        demo.close()


def _loaded(chromium, url: str, width: str = "desktop", on: str | None = "Metagame"):
    """The explorer freshly loaded at one of the acceptance script's three widths,
    with the tab ``on`` opened.

    A visit opens on Community (issue #346). Almost every test here is about a tab
    behind it and was written when a visit opened on Metagame, so that is the tab
    opened unless a test asks for another, or for the page as a visit finds it
    (``on=None``).
    """
    tab = chromium.new_page(**shots.VIEWPORTS[width])
    tab.goto(url, wait_until="networkidle")
    tab.get_by_role("tab", name="Metagame", exact=True).wait_for()
    if on:
        shots.tab(tab, on)
    return tab


@pytest.fixture(scope="module")
def suite_bundle(tmp_path_factory, snapshot_dir) -> Path:
    """The suite's snapshot, built: the bundle the explorer below is over."""
    artifact = tmp_path_factory.mktemp("explorer") / "graph"
    build_graph(load_snapshot(snapshot_dir), artifact)
    return artifact


@pytest.fixture(scope="module")
def explorer(suite_bundle):
    """The explorer over the suite's snapshot."""
    with _explorer_over(suite_bundle) as url:
        yield url


@pytest.fixture(scope="module")
def record():
    """The explorer over the real record, for what the suite's snapshot cannot draw.

    Skipped where the record is absent or built from other sources, as
    `conftest.live_graph` is.
    """
    artifact = artifact_path()
    if not database_path(artifact).exists():
        pytest.skip(f"no graph artifact at {artifact}; build one with `uv run graph7ph build`")
    if staleness(artifact):
        pytest.skip(f"cannot grade the real record: {staleness(artifact)}")
    with _explorer_over(artifact) as url:
        yield url


@pytest.fixture
def page(chromium, explorer):
    """A fresh load for each test, so none inherits a Draw, with Metagame open."""
    tab = _loaded(chromium, explorer)
    yield tab
    tab.close()


@pytest.fixture
def landing(chromium, explorer):
    """A fresh load left as a visit finds it: on the Community page, drawn."""
    tab = _loaded(chromium, explorer, on=None)
    tab.locator("circle.cm-event").first.wait_for()
    yield tab
    tab.close()


# The tab on screen, as a JavaScript expression: every tab's content stays in the
# document, and only the open one takes any room.
_OPEN_TAB = (
    "[...document.querySelectorAll('.tabitem')]"
    ".find(tab => tab.getBoundingClientRect().height > 0)"
)


def _filled_with_the_border_colour(page) -> list[str]:
    """Every box on the open tab painted in the border colour, outside a card or the
    control panel, as ``tag.classes WxH``."""
    return page.evaluate(
        "(border) => { const open = " + _OPEN_TAB + """;
             return [...open.querySelectorAll('*')].filter(el => {
               const box = el.getBoundingClientRect();
               return box.width > 0 && box.height > 0
                 && getComputedStyle(el).backgroundColor === border
                 && !el.closest('.insight-card, .control-panel');
             }).map(el => {
               const box = el.getBoundingClientRect();
               return el.tagName.toLowerCase() + '.' + [...el.classList].join('.')
                 + ' ' + Math.round(box.width) + 'x' + Math.round(box.height);
             });
           }""",
        _rgb(TOKENS["border"]),
    )


@pytest.mark.parametrize(
    ("tab", "view", "picks"),
    [
        ("Cards", None, [("Card", CARD)]),
        ("Cards", "Co-occurrence", [("Card", CARD)]),
        ("Pilots", None, [("Pilot", PILOT)]),
        ("Pilots", "Head-to-head", [("Pilot", PILOT), ("Second pilot (required)", PILOT_B)]),
    ],
    ids=["card overview", "card co-occurrence", "pilot overview", "pilot head-to-head"],
)
def test_only_a_card_or_the_control_panel_is_filled_with_the_border_colour(
    page, tab, view, picks
):
    shots.tab(page, tab)
    if view:
        shots.chip(page, "View", view)

    # Before a pick the view's group is empty, and should be no more than that.
    assert _filled_with_the_border_colour(page) == []

    for label, name in picks:
        shots.pick(page, label, name)
    # A pick draws; the head-to-head alone waits for its Draw.
    if page.get_by_role("button", name="Draw", exact=True).locator("visible=true").count():
        shots.draw(page, settle=500)
    # The results are on the page, so the second reading is of a drawn view.
    page.locator(".results-stack .insight-card").locator("visible=true").first.wait_for()
    page.wait_for_timeout(500)
    assert _filled_with_the_border_colour(page) == []


def test_the_hidden_gems_are_drawn_as_one_card(page):
    # The gem view was the one result set as a card by classing the HTML block itself.
    # Gradio gives a block's classes to the block and to the content inside it, so it
    # drew a bordered card inset in a padded surface of the same fill.
    shots.tab(page, "Hidden gems")

    padded_surfaces_round_each_card = page.evaluate(
        "([border, surface]) => { const open = " + _OPEN_TAB + """;
             const cards = [...open.querySelectorAll('*')].filter(el => {
               const style = getComputedStyle(el);
               return el.getBoundingClientRect().height > 0
                 && style.borderTopWidth === '1px' && style.borderTopColor === border
                 && style.borderTopLeftRadius === '12px';
             });
             return cards.map(card => {
               const round = [];
               for (let el = card.parentElement; el !== open; el = el.parentElement) {
                 const style = getComputedStyle(el);
                 if (style.backgroundColor === surface && parseFloat(style.paddingLeft) > 0)
                   round.push(el.tagName.toLowerCase() + '.' + [...el.classList].join('.'));
               }
               return round;
             });
           }""",
        [_rgb(TOKENS["border"]), _rgb(TOKENS["surface"])],
    )

    # One card on the tab, and no surface of its own fill padded round it.
    assert padded_surfaces_round_each_card == [[]]


def test_the_standings_and_the_gems_draw_no_table_frame_on_the_real_record(chromium):
    # The app's own two tables, where they are drawn: the suite's snapshot has no
    # race and no gem, so its explorer draws neither. What the stylesheet makes of
    # the table's markup is held everywhere on a stand-in
    # (`tests/test_page_style.py`); this holds the tables the app really builds and
    # the blocks it really sets them in. Graded on the real record and skipped where
    # it is absent or built from other sources, as `conftest.live_graph` is.
    artifact = artifact_path()
    if not database_path(artifact).exists():
        pytest.skip(f"no graph artifact at {artifact}; build one with `uv run graph7ph build`")
    if staleness(artifact):
        pytest.skip(f"cannot grade the real record: {staleness(artifact)}")

    with _explorer_over(artifact) as url:
        page = _loaded(chromium, url)
        for tab in ("Player leaderboard", "Hidden gems"):
            shots.tab(page, tab)
            table = page.evaluate(
                "() => { const table = " + _OPEN_TAB + """.querySelector('table.data-table');
                     const cells = [...table.querySelectorAll('th, td')];
                     const width = (el, side) => getComputedStyle(el)['border' + side + 'Width'];
                     return {
                       cells: cells.length,
                       // No line either side of a cell or over it, and none round a
                       // row or the table: all that is left is the hairline under a cell.
                       lines: [...new Set([
                         ...cells.flatMap(el => ['Top', 'Right', 'Left'].map(s => width(el, s))),
                         ...[table, ...table.querySelectorAll('tr')].flatMap(
                           el => ['Top', 'Right', 'Bottom', 'Left'].map(s => width(el, s))),
                       ])],
                     }; }"""
            )
            assert table["cells"] > 0, tab
            assert table["lines"] == ["0px"], tab


# The standings on the open tab: where the table starts, the cards and the charts
# the tab shows with it, the two ends the header names over the tracks, and for each
# row its rank, the track its rank range is drawn on, the bar and the tick drawn on
# it, and the range written beside it.
_STANDINGS = "() => { const open = " + _OPEN_TAB + """;
    const box = el => { const r = el.getBoundingClientRect();
                        return {left: r.left, right: r.right, top: r.top, bottom: r.bottom,
                                width: r.width}; };
    const shown = el => el.getBoundingClientRect().height > 0;
    const table = open.querySelector('table.data-table');
    return {
      // Gradio draws a group as two nested elements and gives both its class;
      // the outer one is the card.
      cards: [...open.querySelectorAll('.insight-card')].filter(shown)
        .filter(card => !card.parentElement.closest('.insight-card'))
        .map(card => card.contains(table)),
      table: box(table),
      charts: open.querySelectorAll('.js-plotly-plot').length,
      ends: [...table.querySelectorAll('thead .rank-ends span')].map(box),
      named: table.querySelector('thead .rank-ends').textContent,
      rows: [...table.querySelectorAll('tbody tr')].map(row => ({
        rank: row.querySelector('td').innerText,
        track: box(row.querySelector('.rank-track')),
        bar: box(row.querySelector('.rank-bar')),
        mark: box(row.querySelector('.rank-mark')),
        said: row.querySelector('.rank-numbers').innerText,
        ink: getComputedStyle(row.querySelector('.rank-numbers')).color,
      })),
    }; }"""


def test_the_standings_are_all_the_leaderboard_draws_on_the_real_record(
    chromium, record
):
    # Issue #336: the tab opened on its chart and the standings started a screen
    # down (985px at 1440 by 900), so they were put first. Issue #396 then took the
    # chart out: "Score over time" drew a record filling in, which is no finding
    # (ADR 0017). The tab is one card now, the standings, under the finder (#417)
    # and still on the first screen, and the card that states a refusal is not shown
    # beside it. The suite's snapshot has no race, so this is the real record's.
    page = _loaded(chromium, record)
    try:
        assert page.viewport_size == {"width": 1440, "height": 900}
        shots.tab(page, "Player leaderboard")
        read = page.evaluate(_STANDINGS)
    finally:
        page.close()

    assert read["cards"] == [True]
    assert _in_view(page, read["table"]["top"])
    assert read["charts"] == 0


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_each_standings_row_draws_the_rank_range_it_states_on_the_real_record(
    chromium, record, width
):
    # Issue #336: a row's rank range is drawn as a bar beside the numbers that state
    # it. Where the bar lands is the stylesheet's arithmetic on what the markup
    # carries, so only the drawn page can say the two agree: each bar is measured
    # against its track, read back as ranks, and held to the numbers beside it. A
    # track is every place in the field, so its scale is the count of ranked players
    # the card's own caption states. On a phone most tracks are outside the table's
    # box until it is scrolled (#417), and are placed and measured all the same.
    page = _loaded(chromium, record, width)
    try:
        shots.tab(page, "Player leaderboard")
        caption = _card_titled(page, "Standings").inner_text()
        read = page.evaluate(_STANDINGS)
    finally:
        page.close()

    places = int(re.search(r"of (\d+) ranked players", caption).group(1))
    rows = read["rows"]
    assert len(rows) == 100
    # One scale: every row's track starts at the same point and is the same length.
    assert len({(round(row["track"]["left"], 1), round(row["track"]["width"], 1))
                for row in rows}) == 1
    for row in rows:
        place = row["track"]["width"] / places
        assert place > 0
        drawn = (round((row["bar"]["left"] - row["track"]["left"]) / place) + 1,
                 round((row["bar"]["right"] - row["track"]["left"]) / place))
        stated = tuple(int(rank) for rank in re.findall(r"\d+", row["said"]))
        assert drawn == stated, row
        # The tick is the pilot's own rank: it stands at the middle of that place.
        middle = (row["mark"]["left"] + row["mark"]["right"]) / 2 - row["track"]["left"]
        assert round(middle / place + 0.5) == int(row["rank"]), row
    # The header names the track's two ends, first place and last, and each name sits
    # over the end it names: the first starts where a track starts, the last ends
    # where a track ends, and the two do not meet.
    assert re.findall(r"\d+", read["named"]) == ["1", str(places)]
    first, last = read["ends"]
    assert first["left"] == pytest.approx(rows[0]["track"]["left"], abs=0.5)
    assert last["right"] == pytest.approx(rows[0]["track"]["right"], abs=0.5)
    assert first["right"] < last["left"]
    # The numbers are still set back, as the column was before it drew anything:
    # Gradio colours every element inside an HTML block, so a figure wrapped in an
    # element of its own takes the main ink unless the stylesheet hands it its cell's.
    assert {row["ink"] for row in rows} == {_rgb(TOKENS["text-mute"])}


# Metagame's list of the most played, read off the open tab: the two years the
# header names over the history, and for each row the share it states, the exact share
# its markup carries (`--share`), its bar on its track, and each year's column in the
# frame it stands in.
_SHARE_LIST = "() => { const open = " + _OPEN_TAB + """;
    const box = el => { const r = el.getBoundingClientRect();
                        return {left: r.left, right: r.right, top: r.top, bottom: r.bottom,
                                width: r.width, height: r.height}; };
    const exact = el => 100 * parseFloat(getComputedStyle(el).getPropertyValue('--share'));
    const table = open.querySelector('.share-list table.data-table');
    const ends = [...table.querySelector('thead .share-years').children];
    return {
      ends: ends.map(box), named: ends.map(el => el.innerText),
      rows: [...table.querySelectorAll('tbody tr')].map(row => ({
        said: row.querySelector('.share-now').innerText,
        exact: exact(row.querySelector('.share-track')),
        track: box(row.querySelector('.share-track')),
        bar: box(row.querySelector('.share-bar')),
        frame: box(row.querySelector('.share-history')),
        years: [...row.querySelectorAll('.share-year')].map(column => ({
          said: column.title, exact: exact(column), box: box(column),
          colour: getComputedStyle(column).backgroundColor,
        })),
      })),
    }; }"""


def _percent(said: str) -> float:
    return float(re.search(r"([\d.]+)%", said).group(1))


def _assert_said_rounds(said: str, exact: float) -> None:
    """The share written is the exact one rounded to the step it is written in: a
    whole percent, or two decimals within a point of either end (issue #399)."""
    written = re.search(r"([\d.]+)%", said).group(1)
    half_step = 0.005 if "." in written else 0.5
    assert abs(float(written) - exact) <= half_step + 1e-9, (said, exact)


def _assert_the_list_draws_the_shares_it_states(page, width: str) -> None:
    """Metagame's list, as drawn: every bar and every year's column is as long as the
    share written beside it says, on one scale down the list, and the table is inside
    its card."""
    _card_titled(page, "Meta share").wait_for(timeout=30_000)
    read = page.evaluate(_SHARE_LIST)
    _assert_tables_fit_and_are_plain(page, f"Metagame at {width}")

    rows = read["rows"]
    assert rows
    shares = [_percent(row["said"]) for row in rows]
    assert shares == sorted(shares, reverse=True)
    # One scale for the bars: every track starts at one point and is one length, and
    # the leader's bar fills it. A bar is read back as the exact share its markup
    # carries, to within a pixel, and the share written beside it is that one rounded.
    assert len({(round(row["track"]["left"], 1), round(row["track"]["width"], 1))
                for row in rows}) == 1
    for row in rows:
        a_pixel = rows[0]["exact"] / row["track"]["width"]
        assert abs(row["bar"]["left"] - row["track"]["left"]) <= 0.5, row
        assert abs(row["bar"]["width"] * a_pixel - row["exact"]) <= a_pixel, row
        _assert_said_rounds(row["said"], row["exact"])
    # And one for the years: the tallest column on the list fills its frame, each
    # stands on the frame's foot, and each is read back as the share its year carries,
    # which its title writes rounded.
    tallest = max(year["exact"] for row in rows for year in row["years"])
    assert len({round(row["frame"]["height"], 1) for row in rows}) == 1
    for row in rows:
        a_pixel = tallest / row["frame"]["height"]
        assert [year["said"][:4] for year in row["years"]] == sorted(
            year["said"][:4] for year in row["years"]), row
        for year in row["years"]:
            assert abs(year["box"]["bottom"] - row["frame"]["bottom"]) <= 0.5, row
            assert abs(year["box"]["height"] * a_pixel - year["exact"]) <= a_pixel, row
            _assert_said_rounds(year["said"], year["exact"])
        # The latest year is in the charts' blue and the years before it are set back.
        *before, now = (year["colour"] for year in row["years"])
        assert now == _rgb(palette.CATEGORICAL[0]), row
        assert set(before) <= {_rgb(TOKENS["text-mute"])}, row
        # The row's share is its latest year's.
        assert _percent(row["years"][-1]["said"]) == _percent(row["said"]), row
    # The header names the first and the last year over the history, each over its own
    # end, and the two do not meet: at 390px they ran into each other at four digits,
    # so a narrow screen leaves the century out.
    first_year, last_year = rows[0]["years"][0]["said"][:4], rows[0]["years"][-1]["said"][:4]
    digits = slice(2, 4) if width == "phone" else slice(0, 4)
    assert read["named"] == [first_year[digits], last_year[digits]]
    first, last = read["ends"]
    frame = rows[0]["frame"]
    assert first["left"] >= frame["left"] - 0.5 and last["right"] <= frame["right"] + 0.5
    if first_year != last_year:
        assert first["right"] <= last["left"]


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_metagame_lists_the_most_played_with_every_share_drawn_as_stated(
    chromium, explorer, width
):
    # Issue #334: who is played is a list, where it was a chart of dashed lines. How
    # long a bar or a column is drawn is the stylesheet's arithmetic on what the markup
    # carries, so only the drawn page can say the picture agrees with its numbers.
    page = _loaded(chromium, explorer, width)
    try:
        _assert_the_list_draws_the_shares_it_states(page, width)
    finally:
        page.close()


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_the_list_draws_every_share_as_stated_on_the_real_record(chromium, record, width):
    # The real record's list: some thirty rows over four years, with names long enough
    # to wrap on a phone. Nothing in it is cut off at 390px, which the chart's legend
    # was (#314: 20 of its 35 entries fell outside the figure at the widest cut).
    page = _loaded(chromium, record, width)
    try:
        _assert_the_list_draws_the_shares_it_states(page, width)
        assert page.locator(".share-list tbody tr").count() > 20
    finally:
        page.close()


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_an_archetype_in_the_list_opens_its_page_on_the_real_record(chromium, record, width):
    # Issues #333 and #334: an archetype's own share over the years was the focus
    # picker's to draw, and is its page's now. A name in the list is the way there.
    # The suite's snapshot has no archetype with a page, so this is the real record's,
    # and whichever archetype stands tenth in it.
    page = _loaded(chromium, record, width)
    try:
        _card_titled(page, "Meta share").wait_for(timeout=30_000)
        address = _marked(page)
        name = _names_on_show(page, "archetype", ".share-list").nth(9)
        archetype = name.inner_text()
        name.scroll_into_view_if_needed()

        (name.tap if width == "phone" else name.click)()

        _assert_opened(page, "Archetypes", archetype, address)
        _card_titled(page, "Share over time").wait_for(timeout=30_000)
    finally:
        page.close()


# Every tab, the picks that put its charts on screen, and how many charts that is.
# Cards is walked twice, since its two views each draw a chart of their own. The
# suite's snapshot draws a card's adoption in both views; it has no year with a
# landscape, no archetype with a timeline, no rivalry to chart, and no race. A
# pilot's page draws none on any record (#411). Metagame's share card is a list since #334.
SUITE_WALK = [
    ("Metagame", [], 0),
    ("Archetypes", [], 0),
    ("Cards", [("Card", CARD)], 1),
    ("Cards", [("View", "Co-occurrence"), ("Card", CARD)], 1),
    ("Hidden gems", [], 0),
    ("Pilots", [("Pilot", PILOT)], 0),
    ("Player leaderboard", [], 0),
    ("FAQ", [], 0),
]


def _toolbar_buttons_on_show(page) -> list[list[int]]:
    """For each chart on the open tab, how many of the chart library's toolbar buttons
    a reader can see, with the pointer off the chart and then on it."""
    seen = []
    drawn = page.locator(".js-plotly-plot").locator("visible=true")
    for i in range(drawn.count()):
        chart = drawn.nth(i)

        def on_show():
            return chart.evaluate(
                "chart => [...chart.querySelectorAll('.modebar-btn')].filter(button =>"
                " button.checkVisibility({opacityProperty: true, visibilityProperty: true})"
                ").length"
            )

        page.mouse.move(0, 0)
        off = on_show()
        chart.hover()
        # The library fades its toolbar in over 300ms once the pointer is on the chart.
        page.wait_for_timeout(500)
        seen.append([off, on_show()])
    return seen


def _walked(page, walk) -> list:
    """Each tab of ``walk`` in turn with its charts drawn, and the toolbar buttons on
    show on each chart."""
    found = []
    for name, picks, charts in walk:
        shots.tab(page, name)
        for label, text in picks:
            # The view is a row of chips; everything else picked here is a search.
            (shots.chip if label == "View" else shots.pick)(page, label, text)
        if picks and page.get_by_role("button", name="Draw", exact=True).locator(
                "visible=true").count():
            shots.draw(page, settle=500)
        if charts:
            page.locator(".js-plotly-plot").locator("visible=true").nth(charts - 1).wait_for(
                timeout=60_000)
            page.wait_for_timeout(500)
        found.append((name, _toolbar_buttons_on_show(page)))
    return found


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_no_chart_shows_the_chart_librarys_toolbar(chromium, explorer, width):
    # Issue #325: the chart library draws a row of its own icons (camera, zoom, pan,
    # select, reset) over the top right of every chart, 272 by 24px. On a desktop it
    # fades in under the pointer; on a phone it is always there and covers the top
    # axis label. Nothing on it is needed to read a chart.
    page = _loaded(chromium, explorer, width)
    try:
        found = _walked(page, SUITE_WALK)
    finally:
        page.close()

    assert found == [(name, [[0, 0]] * charts) for name, _, charts in SUITE_WALK]


# The same walk over the real record, which draws the charts the suite's snapshot
# cannot: the landscape, an archetype's share and its timeline. Pilots is walked
# twice as Cards is, though neither of its views draws a plot of the library's: a
# pilot's page none since #411, the head-to-head none since #422, and the
# leaderboard none since #396. The picks are the acceptance script's own.
RECORD_WALK = [
    # The landscape, under the list of the most played.
    ("Metagame", [], 1),
    ("Archetypes", [("Archetype", shots.ARCHETYPE)], 2),
    ("Cards", [("Card", shots.CARD)], 1),
    ("Cards", [("View", "Co-occurrence"), ("Card", shots.CARD),
               ("Second card (optional)", shots.CARD_B)], 1),
    ("Hidden gems", [], 0),
    ("Pilots", [("Pilot", shots.PILOT)], 0),
    ("Pilots", [("View", "Head-to-head"), ("Pilot", shots.PILOT_RIVAL),
                ("Second pilot (required)", shots.PILOT_B)], 0),
    ("Player leaderboard", [], 0),
    ("FAQ", [], 0),
]


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_no_chart_shows_the_chart_librarys_toolbar_on_the_real_record(chromium, record, width):
    page = _loaded(chromium, record, width)
    try:
        found = _walked(page, RECORD_WALK)
    finally:
        page.close()

    assert found == [(name, [[0, 0]] * charts) for name, _, charts in RECORD_WALK]


def test_the_box_over_a_data_point_is_set_in_the_apps_face_and_tokens(page):
    # Issue #325: the box the chart library draws over a hovered point was never
    # styled, so it took the library's own: Arial, on a fill taken from the trace
    # under the pointer, outlined and lettered in whichever of dark grey and white
    # contrasts with it. Read off the box as the browser drew it, over a real point
    # of a card's adoption chart: the chart Meta opened on, which this was first read
    # over, is a list since #334.
    shots.tab(page, "Cards")
    shots.pick(page, "Card", CARD)
    mark = page.locator(".js-plotly-plot .scatterlayer path.point").locator(
        "visible=true").first
    # The chart is under the card's graph: brought on screen, and left to settle
    # there, since the pick is still bringing its own result into view.
    mark.wait_for(timeout=30_000)
    shots.wait(page, 1500)
    mark.scroll_into_view_if_needed()
    shots.wait(page, 500)
    point = mark.bounding_box()
    x, y = point["x"] + point["width"] / 2, point["y"] + point["height"] / 2
    # Moved onto the point rather than placed on it: the library answers movement.
    page.mouse.move(x - 40, y - 40)
    page.mouse.move(x, y, steps=5)
    box = page.locator(".js-plotly-plot .hoverlayer .hovertext")
    box.wait_for()

    drawn = box.evaluate(
        """box => { const frame = getComputedStyle(box.querySelector('path'));
             const text = getComputedStyle(box.querySelector('text'));
             return {
               says: box.textContent,
               face: text.fontFamily.split(',')[0].replaceAll(/['"]/g, '').trim(),
               text: text.fill, surface: frame.fill, border: frame.stroke,
             }; }"""
    )

    assert CARD in drawn.pop("says")
    assert drawn == {
        "face": FONTS["body"]["family"],
        "text": _rgb(TOKENS["text"]),
        "surface": _rgb(TOKENS["surface"]),
        "border": _rgb(TOKENS["border"]),
    }


def _picked_by_typing(page, tab: str, label: str, text: str) -> str:
    """What a picker holds once ``text`` is typed into it and Enter is pressed.

    Keystrokes, as ``shots.pick`` types them, and then Enter where the script clicks
    an option. The picker shows its pick as the field's text.
    """
    shots.tab(page, tab)
    box = shots.field(page, label)
    box.click()
    box.press("ControlOrMeta+a")
    box.press_sequentially(text)
    shots.wait(page, 500)
    box.press("Enter")
    shots.wait(page, 400)
    return box.input_value()


def test_typing_a_full_name_and_pressing_enter_picks_that_name(page):
    # Issue #326: a picker keeps every option that holds the typed text anywhere and
    # Enter takes the first one kept, so "Swamp" then Enter picked "Snow-Covered
    # Swamp", which the suite's snapshot lists ahead of it by name and by decks alike.
    # Which option Enter lands on is Gradio's, so only a real page can say.
    assert _picked_by_typing(page, "Cards", "Card", "Swamp") == "Swamp"


@pytest.mark.parametrize("name", ["Grixis", "Oracle"])
def test_typing_an_archetype_and_pressing_enter_picks_it_on_the_real_record(
    chromium, record, name
):
    # The two the issue measured: "Grixis" picked "Bus Stop Grixis" and "Oracle"
    # picked "Noracle". The Meta focus list they were also measured in went with #334.
    page = _loaded(chromium, record)
    try:
        timeline = _picked_by_typing(page, "Archetypes", "Archetype", name)
    finally:
        page.close()

    assert re.fullmatch(rf"{name} \(\d+ events\)", timeline)


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_a_first_visit_fetches_the_page_once_and_ends_dark(chromium, explorer, scheme):
    # Issue #327: every visit downloaded the page twice. It arrived, found no dark
    # marker in its address, and sent itself to the same address with one, with a
    # blank flash between: about 1.5s more from the live site. The page is counted
    # as the browser fetches it, under each setting an operating system can hand it,
    # at an address that carries a query of the visitor's own.
    context = chromium.new_context(color_scheme=scheme)
    page = context.new_page()
    documents = []
    page.on("request", lambda request: request.resource_type == "document"
            and documents.append(request.url))
    try:
        page.goto(explorer + "?from=a-link&year=2025", wait_until="networkidle")
        page.get_by_role("tab", name="Metagame", exact=True).wait_for()
        # Long enough for a page that means to send itself elsewhere to have done so.
        page.wait_for_timeout(1000)
        dark, ground, query = page.evaluate(
            "() => [document.body.classList.contains('dark'),"
            " getComputedStyle(document.body).backgroundColor, location.search]"
        )
    finally:
        context.close()

    assert len(documents) == 1
    # Gradio's own dark rules are the ones in force, on the app's ground.
    assert dark
    assert ground == _rgb(TOKENS["bg"])
    # And the address is the one the visitor arrived at.
    assert query == "?from=a-link&year=2025"


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_page_as_served_is_dark_before_any_script_runs(chromium, explorer, scheme):
    # Issue #327: the stylesheet arrives with the page's script, so until that runs
    # the page is whatever the document itself paints, which was nothing: a white
    # screen ahead of a dark app. Loaded with scripts off, so what is measured is
    # the document as served and nothing a script did to it.
    context = chromium.new_context(color_scheme=scheme, java_script_enabled=False)
    page = context.new_page()
    try:
        page.goto(explorer, wait_until="load")
        painted = page.evaluate(
            """() => { for (const el of [document.body, document.documentElement]) {
                 const fill = getComputedStyle(el).backgroundColor;
                 if (fill !== 'rgba(0, 0, 0, 0)') return fill;
               } return 'nothing'; }"""
        )
    finally:
        context.close()

    assert painted == _rgb(TOKENS["bg"])


def test_the_page_is_one_capped_column_centred_on_a_wide_screen(chromium, explorer):
    # Issue #327: the page ran the width of the window, 1,856px of content at 1920,
    # and an FAQ answer ran the width of it. It is held to the column a 1440 window
    # already gave it, and that column sits in the middle.
    page = _loaded(chromium, explorer, "wide")
    try:
        left, right, window = page.evaluate(
            "() => { const box = " + _OPEN_TAB + ".getBoundingClientRect();"
            " return [box.left, box.right, document.documentElement.clientWidth]; }"
        )
    finally:
        page.close()

    assert window == 1920
    assert 1200 <= right - left <= 1280
    assert abs(left - (window - right)) <= 1


def _header_parts(page) -> dict[str, dict]:
    """The box of each part of the header, as the browser laid it out."""
    return page.evaluate(
        """() => Object.fromEntries(Object.entries({
             mark: '.brand-mark svg', name: '.brand-name',
             tabs: '[role=tablist]', freshness: '.freshness',
           }).map(([part, selector]) => {
             const box = document.querySelector(selector).getBoundingClientRect();
             return [part, {left: box.left, right: box.right, top: box.top,
                            bottom: box.bottom}];
           }))"""
    )


def test_one_slim_row_carries_the_mark_the_name_the_tabs_and_the_freshness(page):
    # Issue #327: the title, the tab strip and a heading repeating the open tab took
    # three rows, and the first result on Meta started 454px down a 900px window.
    # Where each part lands is the browser's answer to Gradio's markup and the
    # stylesheet together, so it is read off the running page.
    parts = _header_parts(page)
    order = [parts[part] for part in ("mark", "name", "tabs", "freshness")]

    # One row: there is a line across the page that passes through all four.
    assert max(box["top"] for box in order) < min(box["bottom"] for box in order)
    # Side by side in reading order, none over another.
    for before, after in zip(order, order[1:]):
        assert before["right"] <= after["left"]
    # And slim: from the top of the tallest part to the foot of the lowest.
    assert max(b["bottom"] for b in order) - min(b["top"] for b in order) <= 48

    assert page.locator(".brand-name").inner_text() == "7PH Graph"
    assert re.fullmatch(r"\d+ events(, updated \d{1,2} [A-Z][a-z]{2} \d{4})?",
                        page.locator(".freshness").inner_text())
    # Every tab is on the strip, with none scrolled out of it at this width: eight
    # since #346 put Community first.
    strip = page.locator("[role=tablist]")
    assert strip.get_by_role("tab").count() == 8
    assert strip.evaluate("strip => strip.scrollWidth <= strip.clientWidth")


def test_the_narrowest_one_row_header_holds_every_tab(chromium, record):
    # Issue #332: "Metagame" is 33px wider than "Meta", and the header went to one
    # row at a window 5px too narrow for seven tabs: from 1100 to 1105px the strip
    # was clipped by up to 5px beside the freshness line, with nothing saying it
    # scrolled. At the narrowest window whose header is one row, every tab is on the
    # strip. On the real record, whose freshness line is the width the row is
    # measured against. An eighth tab (#346) moved that window from 1140 to 1240px:
    # at 1140 the eight were clipped by 69px.
    page = chromium.new_page(viewport={"width": HEADER_ONE_ROW_PX, "height": 900})
    try:
        page.goto(record, wait_until="networkidle")
        page.get_by_role("tab", name="Metagame", exact=True).wait_for()
        parts = _header_parts(page)
        strip = page.locator("[role=tablist]").evaluate(
            "strip => [strip.scrollWidth, strip.clientWidth]")
    finally:
        page.close()

    order = [parts[part] for part in ("mark", "name", "tabs", "freshness")]
    assert max(box["top"] for box in order) < min(box["bottom"] for box in order)
    assert strip[0] <= strip[1]


def test_the_first_result_on_meta_starts_high_on_a_desktop(page):
    # AC (#328): at 1440 the first result card on Meta starts at or above 240px.
    # Under the three-row header it was 454px; the slim header (#327) brought it to
    # 363px; the rest was the control panel, a stack of full-width rows 205px tall,
    # now one row of 89px.
    #
    # The same AC asks for 320px at 390, or the position it does reach and what
    # holds it lower. It reaches 372px (from 477px), which the design doc records
    # with the reason, and which is not pinned here: a bound read off the page is
    # the page grading itself.
    top = page.evaluate(
        "() => " + _OPEN_TAB + ".querySelector('.insight-card').getBoundingClientRect().top"
    )

    assert top <= 240


@pytest.mark.parametrize("tab", ["Pilots", "Player leaderboard"])
def test_the_privacy_line_is_one_line_whose_link_opens_the_note_in_full(page, tab):
    # Issue #327: the note in full stood above the picker on the two tabs that name
    # people, 384px of a phone's 844. It is one line there now, and the note is the
    # FAQ's answer, on another tab: so the line's link has to open that tab and bring
    # the answer into view, which only a click on the running page can show.
    shots.tab(page, tab)
    line = page.locator(".privacy-line .t-body").locator("visible=true")

    height, one_line, drawn_below = line.evaluate(
        "line => [line.getBoundingClientRect().height,"
        " parseFloat(getComputedStyle(line).lineHeight),"
        " " + _OPEN_TAB + ".querySelector('.control-panel, .insight-card')"
        ".getBoundingClientRect().top - line.getBoundingClientRect().bottom]"
    )
    assert height == pytest.approx(one_line, abs=1)
    # Above the picker on Pilots, and above the standings' card on the leaderboard.
    assert drawn_below >= 0

    line.get_by_role("link").click()
    # Gradio draws a group as two nested elements and gives both its id; the outer
    # one is the box.
    note = page.locator("#faq-privacy").first
    note.wait_for()
    assert page.get_by_role("tab", name="FAQ", exact=True).get_attribute(
        "aria-selected") == "true"
    assert "I'll pull your identifiable records in the next update" in note.inner_text()
    # In view, not merely on the open tab: the FAQ is several screens long.
    assert 0 <= note.bounding_box()["y"] < page.viewport_size["height"] / 2
    # And the address is as it was, since nothing here is reached by one.
    assert page.evaluate("() => location.hash") == ""


# The FAQ's list of questions and its boxes as the browser laid them out (issue
# #338): the list's own box and the text of each link in it, each answer box in
# turn, the tab's own edges, how many columns the list is set in, how far the page
# has scrolled, and the button back to the list where it is on show.
_FAQ_LAYOUT = "() => { const open = " + _OPEN_TAB + """;
    const rect = el => { const box = el.getBoundingClientRect();
      return {left: box.left, right: box.right, top: box.top, bottom: box.bottom}; };
    const list = open.querySelector('.faq-index nav');
    const back = open.querySelector('.faq-index a.faq-up');
    return {list: rect(list), tab: rect(open), scrolled: window.scrollY,
            links: [...list.querySelectorAll('a')].map(a => a.innerText),
            columns: new Set([...list.querySelectorAll('a')]
              .map(a => Math.round(a.getBoundingClientRect().left))).size,
            boxes: [...open.querySelectorAll('.faq-card')]
              .filter(box => box.parentElement.closest('.faq-card') === null)
              .map(rect),
            back: back.getBoundingClientRect().height > 0 ? rect(back) : null}; }"""


@pytest.mark.parametrize("width, columns", [("phone", 1), ("desktop", 3), ("wide", 3)])
def test_the_faq_opens_on_a_list_of_its_questions_over_full_width_boxes(
    chromium, explorer, width, columns
):
    # Issue #338: 21 boxes down one column, several screens of them, and no way to
    # find a question. The tab opens on the questions as a list, over the boxes,
    # which are laid out as they were: one to a row, each the width of the tab.
    # A list beside narrow boxes was tried first and turned down on 2026-11-18,
    # for what it did to the reading.
    page = _loaded(chromium, explorer, width, on="FAQ")
    try:
        laid = page.evaluate(_FAQ_LAYOUT)
    finally:
        page.close()

    assert laid["links"] == [q for _, _, q, _ in _FAQ_ENTRIES]
    # Side by side where there is room, so the list is a short block over the first
    # answer and not a screen of its own.
    assert laid["columns"] == columns
    boxes = laid["boxes"]
    assert len(boxes) == len(_FAQ_ENTRIES)
    assert 0 < laid["list"]["top"] < laid["list"]["bottom"] <= boxes[0]["top"]
    for box in boxes:
        assert (box["left"], box["right"]) == (laid["tab"]["left"], laid["tab"]["right"])
    assert all(above["bottom"] <= below["top"] for above, below in zip(boxes, boxes[1:]))
    # With the list on screen there is nothing to go back to.
    assert laid["back"] is None


# The first question is the one whose box sits right under the list, so a jump to it
# leaves the list only just out of view: at 1100px wide its foot came to rest within
# half a pixel of the window's edge, still counted as on screen, and no button showed.
@pytest.mark.parametrize("window, entry", [
    (shots.VIEWPORTS["phone"], "faq-race"),
    (shots.VIEWPORTS["desktop"], "faq-race"),
    ({"viewport": {"width": 1100, "height": 800}}, "faq-finish"),
], ids=["phone", "desktop", "the first question"])
def test_a_question_opens_its_answer_and_a_button_goes_back_to_the_list(
    chromium, explorer, window, entry
):
    # Issue #338: the list is the way to a question, so a click on one puts its box
    # on screen. From there the list is screens away, so a button stays in the
    # corner of the window for as long as the list is out of view, and brings the
    # tab back to its top.
    page = chromium.new_page(**window)
    window = page.viewport_size
    try:
        page.goto(explorer, wait_until="networkidle")
        shots.tab(page, "FAQ")
        address = _marked(page)
        page.locator(f".faq-index a[href='#{entry}']").click()
        # The page moves on the frame after the click.
        page.locator(".faq-index a.faq-up").wait_for()
        _assert_in_view_on_the_faq(page, entry, address)
        away = page.evaluate(_FAQ_LAYOUT)

        page.locator(".faq-index a.faq-up").click()
        page.locator(".faq-index a.faq-up").wait_for(state="hidden")
        back = page.evaluate(_FAQ_LAYOUT)
        _assert_same_document(page, address)
    finally:
        page.close()

    # At the foot of the window, whole, its edge on the edge of the boxes.
    button = away["back"]
    assert button["right"] == pytest.approx(away["boxes"][0]["right"], abs=1)
    assert window["height"] / 2 < button["top"] < button["bottom"] <= window["height"]
    # The tab as it opened, with the button gone.
    assert back["scrolled"] == 0
    assert back["back"] is None


def test_a_phone_gets_tabs_a_finger_can_hit_and_a_chart_with_room(chromium, explorer):
    # Issue #327, the phone floor. Tab buttons were 31px tall, under the 44px a
    # finger needs. And of a 390px screen a chart's plot area had 217px, the rest
    # going to the page's margin, the card's and the axis labels: the first two are
    # tightened, which is worth 48px to the chart.
    page = _loaded(chromium, explorer, "phone")
    try:
        parts = _header_parts(page)
        tabs = page.evaluate(
            "() => [...document.querySelectorAll('[role=tablist] [role=tab]')]"
            ".map(tab => tab.getBoundingClientRect().height)"
        )
        # A card's adoption: Metagame, the tab this opens on, draws no chart on the
        # suite's snapshot since its share chart became a list (#334). This chart's
        # plot area is 259px here, where the share chart's was 265px; without the
        # 48px the tighter margins gave, it would be 211px.
        shots.tab(page, "Cards")
        shots.pick(page, "Card", CARD)
        page.locator(".js-plotly-plot .nsewdrag").locator("visible=true").first.wait_for(
            timeout=30_000)
        plot_area = page.evaluate(
            "() => " + _OPEN_TAB + ".querySelector('.js-plotly-plot .nsewdrag')"
            ".getBoundingClientRect().width"
        )
    finally:
        page.close()

    assert len(tabs) == 8 and min(tabs) >= 44
    # No room for one row here: the name and the freshness share a line, clear of
    # each other, and the strip has the full width of the line below.
    assert parts["name"]["right"] < parts["freshness"]["left"]
    assert parts["tabs"]["top"] >= max(parts["name"]["bottom"], parts["freshness"]["bottom"])
    assert plot_area >= 255


def test_a_phone_shows_the_pilots_tabs_whole_and_cuts_the_next_at_the_edge(
    chromium, explorer
):
    # Issue #394: pilots are the priority reader, and their two tabs came sixth and
    # seventh of eight, both off a 390px screen until the strip was swiped.
    # They sit straight after Community now, whole on the strip as a visit finds it.
    # The other tabs keep the order they had, with FAQ last.
    page = _loaded(chromium, explorer, "phone", on=None)
    try:
        strip = page.evaluate(
            """() => { const strip = document.querySelector('[role=tablist]');
               const edge = Math.min(strip.getBoundingClientRect().right, innerWidth);
               return {scrolled: strip.scrollLeft,
                 tabs: [...strip.querySelectorAll('[role=tab]')].map(tab => {
                   const box = tab.getBoundingClientRect();
                   const text = document.createRange(); text.selectNodeContents(tab);
                   const label = text.getBoundingClientRect();
                   return {name: tab.textContent.trim(),
                           whole: box.left >= 0 && box.right <= edge,
                           showing: label.left < edge && label.right > edge
                             ? edge - label.left : 0};
                 })}; }"""
        )
    finally:
        page.close()

    tabs = strip["tabs"]
    assert strip["scrolled"] == 0
    assert [tab["name"] for tab in tabs] == [
        "Community", "Pilots", "Player leaderboard", "Metagame", "Archetypes", "Cards",
        "Hidden gems", "FAQ"]
    assert [tab["name"] for tab in tabs if tab["whole"]] == [
        "Community", "Pilots", "Player leaderboard"]
    # The strip scrolls sideways (#172), and what says so is a tab cut at its edge:
    # its label starts inside the strip and ends outside, with enough of it on screen
    # to read as one. Read as a visit finds the strip, since opening a tab off its
    # edge scrolls it. The next tab is "Metagame", cut with a tab's own 16px a side:
    # 19.7px of it shows in Chromium on macOS and 13px on the Linux the checks run
    # on, which sets the same labels about 7px wider. At the 9px a side a phone's
    # tabs took until now, the edge fell in the gap after that label and nothing was
    # cut.
    cut = {tab["name"]: tab["showing"] for tab in tabs if tab["showing"]}
    assert list(cut) == ["Metagame"] and cut["Metagame"] >= 10


def _results_on_show(page):
    """The cards of a drawn view on the open tab."""
    return page.locator(".results-stack .insight-card").locator("visible=true")


def _draw_buttons(page) -> int:
    """How many Draw buttons the open tab shows."""
    return page.get_by_role("button", name="Draw", exact=True).locator("visible=true").count()


def test_picking_a_card_draws_it_with_no_button_press(page):
    # Issue #328: on Meta and Archetypes a pick redrew at once, and on Cards nothing
    # happened until a full-width Draw was pressed. The pick is the whole gesture
    # now, so there is no button on the tab to press.
    shots.tab(page, "Cards")
    assert _draw_buttons(page) == 0

    shots.pick(page, "Card", CARD)

    _results_on_show(page).first.wait_for(timeout=20_000)
    assert page.locator(".page-name").locator("visible=true").inner_text() == CARD


def test_picking_a_pilot_draws_it_with_no_button_press(page):
    # Issue #328, the other tab that waited on a Draw. One pilot is one subject, so
    # the overview has no button either.
    shots.tab(page, "Pilots")
    assert _draw_buttons(page) == 0

    shots.pick(page, "Pilot", PILOT)

    _results_on_show(page).first.wait_for(timeout=20_000)
    assert page.locator(".page-name").locator("visible=true").inner_text() == PILOT


def _chips(page) -> dict[str, list[str]]:
    """Each chip selector the open tab shows: its label, and the chips it offers."""
    return page.evaluate(
        "() => Object.fromEntries([..." + _OPEN_TAB + """.querySelectorAll('fieldset')]
             .filter(group => group.getBoundingClientRect().height > 0
                              && group.querySelector('input[type=radio]'))
             .map(group => [
               group.querySelector('[data-testid=block-info]').textContent.trim(),
               [...group.querySelectorAll('label')].map(chip => chip.textContent.trim()),
             ]))"""
    )


def _dropdown_labels(page) -> list[str]:
    """The label of every dropdown the open tab shows."""
    return page.evaluate(
        "() => [..." + _OPEN_TAB + """.querySelectorAll('input[role=combobox]')]
             .filter(box => box.getBoundingClientRect().height > 0)
             .map(box => box.closest('.block').querySelector('[data-testid=block-info]')
                            .textContent.trim())"""
    )


def test_the_small_options_are_chips_and_a_chip_redraws(page):
    # Issue #328: View, Board, Year and Cards to show were each a dropdown on a row of
    # its own, two clicks to change one of three values. Each is a row of chips, and
    # only a search is left as a dropdown. Metagame carries one control, the year
    # beside the landscape it governs (#332): the cut and the focus search over the
    # share chart went with the chart (#334).
    ((year, years),) = _chips(page).items()
    assert year == "Year" and years and all(y.isdigit() for y in years)
    assert _dropdown_labels(page) == []

    shots.tab(page, "Archetypes")
    assert _chips(page) == {}
    assert _dropdown_labels(page) == ["Archetype", "Second archetype (optional)"]

    shots.tab(page, "Pilots")
    assert _chips(page) == {"View": ["Pilot overview", "Head-to-head"]}
    assert _dropdown_labels(page) == ["Pilot"]

    shots.tab(page, "Cards")
    assert _chips(page) == {
        "View": ["Card overview", "Co-occurrence"],
        "Board": ["Main or side", "Main", "Side"],
    }
    assert _dropdown_labels(page) == ["Card"]

    # With no button, a chip has to redraw what it changes: a filter, then the view.
    captions = page.locator(".results-stack .caption").locator("visible=true")
    shots.pick(page, "Card", CARD)
    _results_on_show(page).first.wait_for(timeout=20_000)
    shots.chip(page, "Board", "Side")
    # The board is said once, in the page head (#425).
    page.locator(".page-descriptor", has_text="on the side board").locator(
        "visible=true").first.wait_for(timeout=20_000)
    shots.chip(page, "View", "Co-occurrence")
    page.locator(".results-stack .t-result-title", has_text="Co-occurrence").locator(
        "visible=true").wait_for(timeout=20_000)
    shots.chip(page, "Cards to show", "5")
    captions.filter(has_text="The 5 cards").wait_for(timeout=20_000)
    assert _chips(page) == {
        "View": ["Card overview", "Co-occurrence"],
        "Cards to show": ["5", "15", "25"],
    }
    assert _dropdown_labels(page) == ["Card", "Second card (optional)"]


def test_the_head_to_head_keeps_one_draw_that_waits_for_both_pilots(page):
    # Issue #328: a rivalry needs two pilots, so the first pick cannot draw it and
    # this is the one view that keeps a Draw. It used to take a press with a pilot
    # missing, and answered with nothing; now it takes none until both are chosen.
    shots.tab(page, "Pilots")
    shots.chip(page, "View", "Head-to-head")
    button = page.get_by_role("button", name="Draw", exact=True).locator("visible=true")
    assert button.count() == 1 and button.is_disabled()

    shots.pick(page, "Pilot", PILOT)
    shots.wait(page, 1500)
    assert button.is_disabled()
    assert _results_on_show(page).count() == 0

    shots.pick(page, "Second pilot (required)", PILOT_B)
    shots.wait(page, 500)
    assert button.is_enabled()
    button.click()
    _results_on_show(page).first.wait_for(timeout=20_000)
    assert page.locator(".subject-line").locator("visible=true").inner_text() == (
        f"Head-to-head {PILOT} vs {PILOT_B}"
    )

    # Taking a pilot away takes the rivalry down and closes the Draw again.
    page.locator("button.clear-btn").locator("visible=true").last.click()
    shots.wait(page, 1000)
    assert button.is_disabled()
    assert _results_on_show(page).count() == 0


def _placeholders(page) -> dict[str, str]:
    """The placeholder of every search the open tab shows, by the search's label."""
    return page.evaluate(
        "() => Object.fromEntries([..." + _OPEN_TAB + """.querySelectorAll('input[role=combobox]')]
             .filter(box => box.getBoundingClientRect().height > 0)
             .map(box => [box.closest('.block').querySelector('[data-testid=block-info]')
                             .textContent.trim(), box.placeholder]))"""
    )


# Every search in the app: its tab, the chip that brings it on screen where it is
# not there on open, its label, and what it searches.
SEARCHES = [
    ("Archetypes", None, "Archetype", "archetypes with 2+ events"),
    ("Archetypes", None, "Second archetype (optional)", "archetypes with 2+ events"),
    ("Cards", None, "Card", "cards"),
    ("Cards", "Co-occurrence", "Second card (optional)", "cards"),
    ("Pilots", None, "Pilot", "pilots"),
    ("Pilots", "Head-to-head", "Second pilot (required)", "pilots"),
]


def test_every_search_says_what_it_searches_and_how_many(page):
    # Issue #328: no search field said anything, so an empty box was all that
    # invited a first pick. Each says what it holds and how many. The count is
    # graded against what the field itself offers, read off the page's own
    # description of its controls. And the words are all there is: no placeholder
    # names a pilot, since nobody should open the page to find themselves on it.
    offered = page.evaluate(
        "() => Object.fromEntries(window.gradio_config.components"
        ".filter(control => control.type === 'dropdown')"
        ".map(control => [control.props.label, control.props.choices.length]))"
    )

    found = {}
    for tab, view, label, _ in SEARCHES:
        shots.tab(page, tab)
        if view:
            shots.chip(page, "View", view)
        found[label] = _placeholders(page)[label]

    assert found == {
        label: f"Search {offered[label]:,} {things}" for _, _, label, things in SEARCHES
    }


# A page's name line as it reads without the deck example beside an archetype's
# name (#430), so "Grixis (Deck example ↗) vs Jund (Deck example ↗)" reads
# "Grixis vs Jund".
_NAME_ALONE = """el => { const name = el.cloneNode(true);
    name.querySelectorAll('.deck-example').forEach(link => link.remove());
    return name.textContent.replace(/\\s+/g, ' ').trim(); }"""


def _name_of(locator) -> str:
    """What a ``.page-name`` names, its deck example left out."""
    return locator.evaluate(_NAME_ALONE)


def _named_pair(page, first: str, second: str) -> None:
    """Wait for the visible page head to name the pair ``first`` and ``second``."""
    page.wait_for_function(
        "(want) => [...document.querySelectorAll('.page-name')].some(el =>"
        " el.getBoundingClientRect().height > 0 && (" + _NAME_ALONE + ")(el) === want)",
        arg=f"{first} vs {second}", timeout=30_000)


def _example_chips(page):
    """The example chips the open tab offers."""
    return page.locator(".examples button").locator("visible=true")


def test_cards_opens_on_examples_that_draw_in_one_click_and_pilots_offers_none(page):
    # Issue #328: Cards opened as an empty box over empty ground. It offers two or
    # three cards to try, and one click on a chip is a pick like any other. Pilots
    # offers none, because an example there is a person put on show unasked.
    shots.tab(page, "Cards")
    names = _example_chips(page).all_inner_texts()
    assert 2 <= len(names) <= 3

    _example_chips(page).first.click()
    _results_on_show(page).first.wait_for(timeout=20_000)
    assert page.locator(".page-name").locator("visible=true").inner_text() == names[0]
    assert shots.field(page, "Card").input_value() == names[0]
    # An invitation to a first pick, so it leaves once there is one, and is back
    # when the card is cleared.
    assert _example_chips(page).count() == 0
    page.locator("button.clear-btn").locator("visible=true").first.click()
    _example_chips(page).first.wait_for()
    assert _example_chips(page).all_inner_texts() == names

    shots.tab(page, "Pilots")
    assert _example_chips(page).count() == 0
    assert page.locator(".examples").locator("visible=true").count() == 0


def test_archetypes_offers_the_most_played_to_try_and_two_picked_are_the_comparison(
    chromium, record
):
    # Issue #340, on the real record, since no archetype of the suite's snapshot has
    # a page. Archetypes opened as two empty boxes: it offers the five most played
    # archetypes to try, read here a second way, off the first five rows of
    # Metagame's list. A chip is a pick like any other. With a second archetype the
    # head is the comparison: named for the pair, every tile both sides' value.
    page = _loaded(chromium, record)
    try:
        listed = page.locator(".share-list a[data-opens=archetype]").locator(
            "visible=true").all_inner_texts()[:5]
        shots.tab(page, "Archetypes")
        names = _example_chips(page).all_inner_texts()
        assert len(listed) == 5 and names == listed

        _example_chips(page).first.click()
        _card_titled(page, "Finishes over time").wait_for(timeout=30_000)
        head = page.locator("#archetype-page .page-head").locator("visible=true")
        assert _name_of(head.locator(".page-name")) == names[0]
        assert shots.field(page, "Archetype").input_value().startswith(names[0] + " (")
        assert _example_chips(page).count() == 0
        alone = head.locator(".tile-label").all_inner_texts()

        shots.pick(page, "Second archetype (optional)", names[1])
        _named_pair(page, names[0], names[1])
        _card_titled(page, "Finishes over time").wait_for(timeout=30_000)
        labels = head.locator(".tile-label").all_inner_texts()
        values = head.locator(".tile-value").all_inner_texts()
        assert [label.upper() for label in labels] == [
            alone[0].upper(), alone[2].upper(), alone[3].upper(), "FINISHED BETTER"]
        assert all(re.fullmatch(r"\S+ vs \S+", value) for value in values[:3]), values
        assert values[3] in (names[0], names[1], "Level"), values
        # No tile runs out of the head, at this width or a phone's.
        for width in (1440, 390):
            page.set_viewport_size({"width": width, "height": 900})
            page.wait_for_timeout(400)
            box = head.bounding_box()
            for tile in head.locator(".tile-value").all():
                at = tile.bounding_box()
                assert at["x"] >= box["x"] - 1, width
                assert at["x"] + at["width"] <= box["x"] + box["width"] + 1, width
        assert page.evaluate("document.documentElement.scrollWidth") <= 390

        # The chips are back when the first archetype is cleared.
        page.set_viewport_size({"width": 1440, "height": 900})
        page.locator("button.clear-btn").locator("visible=true").first.click()
        _example_chips(page).first.wait_for()
        assert _example_chips(page).all_inner_texts() == names
    finally:
        page.close()


def _controls(page) -> list[dict]:
    """The box of every control in the open tab's control panel, in page order: a
    field with its label, or a button that acts. A field's clear button is part of
    the field."""
    return page.evaluate(
        "() => [..." + _OPEN_TAB + """.querySelector('.control-panel')
               .querySelectorAll('.block, button.primary')]
             .filter(control => control.getBoundingClientRect().height > 0)
             .map(control => { const box = control.getBoundingClientRect();
               const label = control.querySelector('[data-testid=block-info]');
               return {name: (label || control).textContent.trim(),
                       search: !!control.querySelector('input[role=combobox]'),
                       label: label ? label.getBoundingClientRect().top : null,
                       top: box.top, bottom: box.bottom, left: box.left,
                       right: box.right, width: box.width}; })"""
    )


def _panel(page) -> dict:
    """The open tab's control panel: its height, and how far short of the row's far
    edge its last control stops."""
    return page.evaluate(
        "() => { const panel = " + _OPEN_TAB + """.querySelector('.control-panel');
            const row = panel.querySelector('.styler').getBoundingClientRect();
            const ends = [...panel.querySelectorAll('.block, button')]
              .map(control => control.getBoundingClientRect())
              .filter(box => box.height > 0).map(box => box.right);
            return {height: panel.getBoundingClientRect().height,
                    short: row.right - Math.max(...ends)}; }"""
    )


def _label_lines(controls: list[dict]) -> set[float]:
    """The lines the controls' labels are set on, as tops to a tenth of a pixel. A
    button and the one checkbox carry no label."""
    return {round(c["label"], 1) for c in controls if c["label"] is not None}


# Every state of every tab's control panel: the tab, and the chip that turns it to
# its other view. Metagame's one panel is the year's own, over the landscape
# (#332): it holds one control and is no row to grade.
PANELS = [
    ("Archetypes", None),
    ("Cards", None), ("Cards", "Co-occurrence"),
    ("Pilots", None), ("Pilots", "Head-to-head"),
]


def _assert_every_panel_is_one_row(page) -> None:
    """Every state of every control panel, as one row: side by side on one line,
    the subject's search the widest thing in it, a button the width of its label."""
    for tab, view in PANELS:
        shots.tab(page, tab)
        if view:
            shots.chip(page, "View", view)
        controls = _controls(page)
        state = f"{tab} {view or ''}"

        assert len(controls) >= 2, state
        # One row: a line across the page passes through every control.
        assert max(c["top"] for c in controls) < min(c["bottom"] for c in controls), state
        # Side by side, none over another.
        for before, after in zip(controls, controls[1:]):
            assert before["right"] <= after["left"], state
        # To within half a pixel: two searches on even shares come out a sixty-fourth
        # of a pixel apart where the browser's layout rounds them so.
        subject = next(c for c in controls if c["search"])
        assert subject["width"] == pytest.approx(
            max(c["width"] for c in controls), abs=0.5), state
        # The labels on one line, and the row run out to the panel's far edge: a
        # search takes the room that is left, so no row stops short of it.
        assert len(_label_lines(controls)) == 1, state
        assert _panel(page)["short"] <= 1, state
        for button in (c for c in controls if c["name"] == "Draw"):
            assert button["width"] <= 120, state


@pytest.mark.parametrize("width", ["desktop", "wide"])
def test_each_tabs_controls_are_one_row_on_a_desktop(chromium, explorer, width):
    # Issue #328: the control panel was a stack of full-width rows, 334px tall on
    # Cards, with a Draw 1,174px wide at 1440. Each tab's controls are one row: the
    # subject's search the widest thing in it, chips at the width of their words,
    # and a button the width of its label.
    page = _loaded(chromium, explorer, width)
    try:
        _assert_every_panel_is_one_row(page)
    finally:
        page.close()


@pytest.mark.parametrize("width", ["desktop", "wide"])
def test_each_tabs_controls_are_one_row_on_the_real_record(chromium, record, width):
    # The same row with the record's own words in it: four years of chips, and a
    # cut that names its year.
    page = _loaded(chromium, record, width)
    try:
        _assert_every_panel_is_one_row(page)
    finally:
        page.close()


def test_a_head_to_head_searches_its_two_pilots_in_fields_of_one_size(page):
    # The maintainer's look at #328: the first pilot's search was 448px and the
    # second's 266px. The two pilots of a rivalry are peers, and between them they
    # still take the room the row has left.
    shots.tab(page, "Pilots")
    shots.chip(page, "View", "Head-to-head")

    first, second = (c["width"] for c in _controls(page) if c["search"])
    assert first == pytest.approx(second, abs=0.5)


def test_each_tabs_controls_stack_on_a_phone(chromium, explorer):
    # The same row at 390px, where there is no room for it: one control under
    # another, each the width of the panel.
    page = _loaded(chromium, explorer, "phone")
    try:
        for tab, view in PANELS:
            shots.tab(page, tab)
            if view:
                shots.chip(page, "View", view)
            controls = _controls(page)
            state = f"{tab} {view or ''}"

            assert len(controls) >= 2, state
            for before, after in zip(controls, controls[1:]):
                assert before["bottom"] <= after["top"], state
            assert max(c["right"] for c in controls) <= 390, state
    finally:
        page.close()


def _settled_top(page, result) -> float:
    """Where the top of ``result`` comes to rest in the window, once it is drawn
    and the page has stopped moving."""
    result.wait_for(timeout=30_000)
    last = None
    for _ in range(40):
        page.wait_for_timeout(150)
        top = result.bounding_box()["y"]
        if top == last:
            return top
        last = top
    raise AssertionError("the page never came to rest")


def _card_titled(page, title: str):
    """The card on show whose title is ``title``. Gradio draws a group as two nested
    elements; the outer one is the card."""
    return page.locator(".insight-card", has=page.locator(
        ".t-result-title", has_text=title)).locator("visible=true").first


def _in_view(page, top: float) -> bool:
    """No lower than the middle of the window, give or take a pixel of rounding: a
    result whose first pixel is at the window's foot is on screen and shows nothing."""
    return 0 <= top <= page.viewport_size["height"] / 2 + 1


def test_a_pick_brings_its_result_into_view(page):
    # Issue #328, at 1440 by 900: a pick drew its answer below the window (a focus
    # archetype on Meta, until #334 took that picker away, drew its chart 965px down
    # a 900px one), so the pick looked like it had done nothing. The page brings
    # what a pick drew into view.
    assert page.viewport_size == {"width": 1440, "height": 900}

    subject = page.locator(".view-body", has=page.locator(".page-head")).locator(
        "visible=true").first
    shots.tab(page, "Cards")
    shots.pick(page, "Card", CARD)
    assert _in_view(page, _settled_top(page, subject))

    shots.tab(page, "Pilots")
    shots.pick(page, "Pilot", PILOT)
    assert _in_view(page, _settled_top(page, subject))


def test_a_pick_brings_its_result_into_view_on_the_real_record(chromium, record):
    # The picks the suite's snapshot cannot draw: an archetype's page, whose
    # timeline landed 1,330px down a 900px window before #328, and a rivalry. Since
    # #332 the pick draws a whole page, and its head is what comes into view.
    page = _loaded(chromium, record)
    try:
        shots.tab(page, "Archetypes")
        shots.pick(page, "Archetype", shots.ARCHETYPE)
        _card_titled(page, "Finishes over time").wait_for(timeout=30_000)
        archetype = _settled_top(page, page.locator(
            ".view-body", has=page.locator(".page-head")).locator("visible=true").first)

        shots.tab(page, "Pilots")
        shots.chip(page, "View", "Head-to-head")
        shots.pick(page, "Pilot", shots.PILOT_RIVAL)
        shots.pick(page, "Second pilot (required)", shots.PILOT_B)
        page.get_by_role("button", name="Draw", exact=True).locator("visible=true").click()
        rivalry = _settled_top(page, page.locator(
            ".view-body", has=page.locator(".subject-line")).locator("visible=true").first)
        in_view = [_in_view(page, archetype), _in_view(page, rivalry)]
    finally:
        page.close()

    assert in_view == [True, True]


def test_a_result_brought_into_view_on_a_phone_leaves_its_controls_on_screen(
    chromium, explorer
):
    # Issue #328: at 390px the controls stack, so a card's result starts below the
    # middle of the window and the page moves to show it. It moves the least that
    # does: put at the top of the window, the result took the controls off the
    # screen while the reader was still using them.
    page = _loaded(chromium, explorer, "phone")
    try:
        shots.tab(page, "Cards")
        shots.pick(page, "Card", CARD)
        result = page.locator(".view-body", has=page.locator(".page-head")).locator(
            "visible=true").first
        top = _settled_top(page, result)
        in_view, moved = _in_view(page, top), page.evaluate("() => window.scrollY")
        controls = _controls(page)
    finally:
        page.close()

    # The page did move, and the result and every control are on the screen.
    assert moved > 0
    assert in_view
    assert min(c["top"] for c in controls) >= 0


def test_a_pick_says_it_is_drawing_while_its_query_runs(page):
    # Issue #328: the Draw button used to say "Drawing…" while its query ran, and a
    # pick has no button. The results are hidden until they are ready, so the word
    # is a line of its own where they will land. Held open with a second of latency
    # on the page's requests, as the acceptance script's mid-query shot is: a local
    # query answers faster than the line can be seen.
    shots.tab(page, "Pilots")
    line = page.locator(".t-state", has_text="Drawing…").locator("visible=true")
    assert line.count() == 0

    shots.throttle(page, 1000)
    try:
        shots.pick(page, "Pilot", PILOT)
        line.wait_for(timeout=10_000)
        assert _results_on_show(page).count() == 0
    finally:
        shots.throttle(page, 0)

    _results_on_show(page).first.wait_for(timeout=20_000)
    line.wait_for(state="hidden", timeout=10_000)


def _channels(colour: str) -> list[float]:
    """A computed ``rgb()`` or ``rgba()`` colour as its numbers."""
    return [float(n) for n in re.findall(r"[\d.]+", colour)]


def _over(colour: str, ground: str) -> str:
    """``colour`` as it is seen on an opaque ``ground``, as ``#rrggbb``."""
    red, green, blue, *alpha = _channels(colour)
    alpha = alpha[0] if alpha else 1.0
    return "#" + "".join(
        f"{round(top * alpha + under * (1 - alpha)):02x}"
        for top, under in zip((red, green, blue), _channels(ground))
    )


@pytest.mark.parametrize("tab", ["Archetypes", "Cards", "Pilots"])
def test_what_sits_on_the_control_panel_is_legible_there(page, tab):
    # Issue #328: a control used to carry a surface of its own, and its label and
    # its clear button were read against that. In the row they sit on the panel,
    # which is a step lighter: the label's muted ink measured 4.23 there and the
    # clear button's 4.29, both under the 4.5 of WCAG AA. Read off the running page,
    # since the ground a text ends up on is Gradio's markup as much as the app's.
    shots.tab(page, tab)
    panel, label, clear, clear_fill = page.evaluate(
        "() => { const panel = " + _OPEN_TAB + """.querySelector('.control-panel');
             const style = selector => getComputedStyle(panel.querySelector(selector));
             return [getComputedStyle(panel).backgroundColor,
                     style('[data-testid=block-info]').color,
                     style('.clear-btn').color, style('.clear-btn').backgroundColor]; }"""
    )

    assert panel == _rgb(TOKENS["surface-2"])
    assert contrast_ratio(_over(label, panel), _over(panel, panel)) >= 4.5
    # The clear button's fill is a tint, so its ground is that tint over the panel.
    assert contrast_ratio(_over(clear, panel), _over(clear_fill, panel)) >= 4.5


# --- The pilot and card pages (issue #329) ---


# What the open tab draws from the top down: the page head's three parts, then each
# card by its title.
_PAGE_FROM_THE_TOP = "() => { const open = " + _OPEN_TAB + """;
    const shown = el => el.getBoundingClientRect().height > 0;
    const parts = [...open.querySelectorAll(
      '.page-name, .page-descriptor, .tiles, .insight-card .t-result-title')].filter(shown);
    const finishes = [...open.querySelectorAll('.finishes')].find(shown);
    return {
      order: parts.sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top)
        .map(el => el.classList.contains('t-result-title') ? el.innerText : el.className),
      tiles: [...open.querySelectorAll('.tile')].filter(shown).length,
      boxes: [...open.querySelectorAll('.tile')].filter(shown).map(tile => {
        const box = tile.getBoundingClientRect();
        return {label: tile.querySelector('.tile-label').innerText,
                left: box.left, top: box.top, width: box.width, bottom: box.bottom}; }),
      head: (([head]) => head && head.getBoundingClientRect().width)(
        [...open.querySelectorAll('.tiles')].filter(shown)),
      face: getComputedStyle(open.querySelector('.page-name')).fontFamily,
      rows: [...open.querySelectorAll('table.data-table')].filter(shown)
        .map(table => table.querySelectorAll('tbody tr').length),
      finishes: finishes && {
        said: (finishes.closest('.insight-card').querySelector('.caption') || {}).innerText || '',
        short: (([plot, panel]) => plot && panel
          && panel.getBoundingClientRect().left - plot.getBoundingClientRect().right)(
          [finishes.querySelector('.fin-plot'), finishes.querySelector('.fin-panel')]),
        dots: finishes.querySelectorAll('.fin-dot').length,
        facts: [...finishes.querySelectorAll('.fin-facts')].filter(shown).length,
      },
      sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    }; }"""

_HEAD = ["page-name", "page-descriptor", "tiles"]


def _display_face(read: dict) -> bool:
    return read["face"].strip("'\"").startswith(FONTS["display"]["family"])


def _pilot_with(events: int | None = None) -> tuple[str, int]:
    """A pilot of the real record by how many events they played, as the picker
    names them, and that count: the first by key at that size (or at the next size
    up, once a refresh leaves nobody at exactly that one), or of the longest record
    there is. Picked by count and never by name (issue #411)."""
    conn = open_for_reading(artifact_path())
    played = sorted((count, key) for key, count in rows(conn.execute(
        """MATCH (p:Pilot)<-[:PILOTED_BY]-(:Deck)-[:PLAYED_AT]->(e:Event)
           RETURN p.pilot, count(DISTINCT e)""")))
    events = min(count for count, _ in played if count >= (events or played[-1][0]))
    key = next(key for count, key in played if count == events)
    return _picker_label(conn, key), events


def _picker_label(conn, key: str) -> str:
    return {key: label for label, key in _distinguish(pilot_catalogue(conn))}[key]


def _archetypes_of_each_pilot() -> dict[str, list[int]]:
    """For every pilot of the real record, the events they played each of their
    archetypes at, most first, by the deck's primary tag (ADR 0023): the first
    figure is what the Specialisation card is given on (three or more, #419)."""
    conn = open_for_reading(artifact_path())
    played: dict[str, list[int]] = {}
    for key, _, events in rows(conn.execute(
        """MATCH (p:Pilot)<-[:PILOTED_BY]-(d:Deck)-[:PLAYED_AT]->(e:Event),
                 (d)-[:HAS_ARCHETYPE {isPrimary: true}]->(a:Archetype)
           RETURN p.pilot, a.tag, count(DISTINCT e)""")):
        played.setdefault(key, []).append(events)
    return {key: sorted(counts, reverse=True) for key, counts in played.items()}


def _carded(pilot: str) -> bool:
    """Whether the pilot the picker names ``pilot`` has the Specialisation card."""
    conn = open_for_reading(artifact_path())
    key = dict(_distinguish(pilot_catalogue(conn)))[pilot]
    return _archetypes_of_each_pilot().get(key, [0])[0] >= 3


_BOXES = ["PLAYER LEADERBOARD", "EVENTS PLAYED", "TOP 8S", "BEST FINISH",
          "MOST-PLAYED ARCHETYPE"]


def _pilot_page(charted: bool, carded: bool = False) -> list[str]:
    """A pilot's page from the top: the head's boxes say whether the leaderboard's
    stands alone (issue #412), and the Specialisation card is under the Finishes
    card where the pilot has one (issue #419)."""
    return ["page-name", "page-descriptor", "tiles led" + ("" if charted else " alone"),
            "Finishes", *(["Specialisation"] if carded else [])]


def test_a_drawn_pilot_page_runs_head_then_finishes_and_no_graph(page):
    # Issues #411 and #412: a pilot's page is its name in the display face and a
    # descriptor, then the player card, then the Finishes card. The suite's pilot
    # played two events, which are no chart: the leaderboard's box alone in the
    # head, and the facts of each event. And no archetype at three events, so no
    # Specialisation card and nothing in its place (#419): the graph is gone.
    asked = []
    page.on("request", lambda request: "/queue/join" in request.url
            and asked.append(request.post_data_json["data"]))
    shots.tab(page, "Pilots")
    shots.pick(page, "Pilot", PILOT)
    _results_on_show(page).first.wait_for(timeout=20_000)
    shots.wait(page, 1000)

    read = page.evaluate(_PAGE_FROM_THE_TOP)

    # The pick is one draw request, the view's key and the pilot, as it was with
    # four cards to draw: the usage record counts a pilot looked up by that key.
    assert [data[0] for data in asked if len(data) == 2] == ["pilot_overview"]
    assert read["order"] == _pilot_page(charted=False)
    assert [box["label"] for box in read["boxes"]] == _BOXES[:1] and _display_face(read)
    assert read["finishes"]["said"] == "2 events."
    assert (read["finishes"]["dots"], read["finishes"]["facts"]) == (0, 2)
    assert read["rows"] == [] and page.locator("iframe").locator("visible=true").count() == 0


def _assert_the_boxes_are_set_for(width: str, read: dict, charted: bool,
                                  carded: bool = False) -> None:
    """The head's boxes at one width. With a chart there are five: across one row
    on a desktop, the leaderboard's wider than the rest, and on a phone the
    leaderboard's the full width with the four two by two under it. Where the
    Specialisation card is on the page there are four, the most-played archetype
    being the card's to say (#419): on a phone two side by side and the third the
    full width under them. Alone, the leaderboard's box is no wider than its text
    needs on a desktop."""
    boxes = read["boxes"]
    lead, rest = boxes[0], boxes[1:]
    if not charted:
        assert rest == []
        assert lead["width"] == pytest.approx(
            read["head"] if width == "phone" else 544, abs=1)
        return
    assert [box["label"] for box in boxes] == (_BOXES[:4] if carded else _BOXES)
    if width == "phone":
        assert lead["width"] == pytest.approx(read["head"], abs=1)
        assert all(box["top"] >= lead["bottom"] for box in rest)
        assert rest[0]["left"] < rest[1]["left"]
        assert round(rest[0]["width"]) == round(rest[1]["width"])
        assert round(rest[0]["top"]) == round(rest[1]["top"]) < round(rest[2]["top"])
        assert round(rest[2]["left"]) == round(rest[0]["left"])
        if carded:
            assert rest[2]["width"] == pytest.approx(read["head"], abs=1)
        else:
            assert round(rest[2]["top"]) == round(rest[3]["top"])
            assert round(rest[3]["left"]) == round(rest[1]["left"])
            assert len({round(box["width"]) for box in rest}) == 1
    else:
        assert len({round(box["width"]) for box in rest}) == 1
        assert len({round(box["top"]) for box in boxes}) == 1
        assert [box["left"] for box in boxes] == sorted(box["left"] for box in boxes)
        assert lead["width"] > 1.5 * rest[0]["width"]


@pytest.mark.parametrize("events", [1, 2, 3, 33, None])
@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_a_pilots_page_is_in_that_order_at_every_size_of_record_on_the_real_record(
    chromium, record, width, events
):
    # One event, the median two, the three a chart starts at, 33 and the longest
    # record there is: the same parts in the same order at every width, the boxes
    # and a chart from three events up with a dot an event and the facts of one,
    # the Specialisation card under it where the pilot has an archetype at three
    # events and no other part (#419), and nothing wider than its window.
    pilot, events = _pilot_with(events)
    carded = _carded(pilot)
    page = _loaded(chromium, record, width)
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    try:
        shots.tab(page, "Pilots")
        shots.pick(page, "Pilot", pilot)
        _card_titled(page, "Specialisation" if carded else "Finishes").wait_for(timeout=30_000)
        shots.wait(page, 300)
        read = page.evaluate(_PAGE_FROM_THE_TOP)
        graphs = page.locator("iframe").locator("visible=true").count()
    finally:
        page.close()

    assert not errors and graphs == 0
    charted = events >= 3
    assert read["order"] == _pilot_page(charted, carded)
    # The one table on the page is the card's.
    assert len(read["rows"]) == (1 if carded else 0)
    _assert_the_boxes_are_set_for(width, read, charted, carded)
    # The event count is a box for a pilot with a chart, so the card states it only
    # for one or two events. No average is stated for anybody (issue #412).
    counted = "" if charted else "1 event." if events == 1 else f"{events} events."
    assert read["finishes"]["said"] == counted
    assert read["finishes"]["dots"] == (events if charted else 0)
    assert read["finishes"]["facts"] == (1 if charted else events)
    # The plot takes its whole side of the card, up to the panel beside it, with
    # three events as with the longest record (the owner's look of 2026-12-13).
    if charted and width != "phone":
        assert 0 < read["finishes"]["short"] < 40
    assert read["sideways"] <= 0


@contextmanager
def _head_of(chromium, head: str, width: str = "desktop"):
    """A page holding one page head, set as the app sets a pilot's."""
    with gr.Blocks() as demo:
        gr.HTML(head, padding=False)
    _, url, _ = demo.launch(prevent_thread_lock=True, **launch_kwargs())
    tab = chromium.new_page(**shots.VIEWPORTS[width])
    try:
        tab.goto(url, wait_until="networkidle")
        tab.locator(".page-head").first.wait_for(timeout=30_000)
        yield tab
    finally:
        tab.close()
        demo.close()


def _standing(rank: int, low: int, high: int, majors: int) -> RaceCell:
    return RaceCell(pilot="p", rank=rank, score=0.6, majors=majors, major_events=25,
                    rank_low=low, rank_high=high, as_of=datetime(2026, 12, 1),
                    as_of_score=0.6, as_of_majors=majors, as_of_rank=rank,
                    as_of_contenders=169)


# Where the leaderboard box draws its bar and its tick, as shares of its track, and
# what is written in the box.
_TRACK = """() => {
    const track = document.querySelector('.lead .rank-track').getBoundingClientRect();
    const along = el => { const box = el.getBoundingClientRect();
      return [(box.left - track.left) / track.width, box.width / track.width]; };
    const [tick, wide] = along(document.querySelector('.lead .rank-mark'));
    return {
      track: track.width, bar: along(document.querySelector('.lead .rank-bar')),
      tick: tick + wide / 2,
      said: document.querySelector('.lead').innerText.split(/\\s*\\n\\s*/),
      rank: getComputedStyle(document.querySelector('.lead .tile-value')).fontFamily,
    }; }"""


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_a_rank_is_drawn_on_the_leaderboards_track_with_its_range_as_a_bar(chromium, width):
    # Worked by hand. 94th of 169, anywhere from 29th to 151st. A place is one 169th
    # of the track: the bar starts 28 places in and covers 123, and the tick is at
    # the middle of the 94th place, 93.5 places in.
    head = parts.page_head(
        "A pilot", "Pilot, on record from 2022 to 2026.",
        _pilot_tiles([_finish(i, i + 1, 30) for i in range(3)], 170),
        _leaderboard_box(_standing(94, 29, 151, majors=19), 169, (19, 4)))
    said = "Could sit anywhere from 29th to 151st, read off 19 major events"
    with _head_of(chromium, head, width) as page:
        read = page.evaluate(_TRACK)
        named = page.get_by_role("img", name=said).count()
        hover = page.locator(".lead [title]").get_attribute("title")

    assert read["track"] > 100
    assert read["bar"] == pytest.approx([28 / 169, 123 / 169], abs=0.005)
    assert read["tick"] == pytest.approx(93.5 / 169, abs=0.005)
    # The rank in the display face, of how many, the track's two ends, and no
    # sentence: the range in numbers is the track's name and its hover text.
    assert read["said"] == ["PLAYER LEADERBOARD", "94th of 169 ranked players",
                            "1st", "169th"]
    assert read["rank"].strip("'\"").startswith(FONTS["display"]["family"])
    assert named == 1 and hover == said


# A box of a pilot who is not ranked: each pip's fill, and what is written.
_PIPS = """() => ({
    pips: [...document.querySelectorAll('.lead .pip')].map(pip => {
      const box = pip.getBoundingClientRect(), style = getComputedStyle(pip);
      return [style.backgroundColor, style.borderTopColor, Math.round(box.width)]; }),
    said: document.querySelector('.lead').innerText.split(/\\s*\\n\\s*/),
  })"""


def test_a_pilot_who_is_not_ranked_is_drawn_a_pip_for_each_major_event_of_the_five(chromium):
    # Three of the five held: three pips filled in the text ink, two ringed in the
    # muted ink and empty.
    head = parts.page_head("A pilot", "Pilot, on record in 2026.",
                           lead=_leaderboard_box(None, 169, (3, 1)))
    with _head_of(chromium, head) as page:
        read = page.evaluate(_PIPS)

    ink, mute, clear = _rgb(TOKENS["text"]), _rgb(TOKENS["text-mute"]), "rgba(0, 0, 0, 0)"
    assert read["pips"] == [[ink, ink, 10]] * 3 + [[clear, mute, 10]] * 2
    assert read["said"] == ["PLAYER LEADERBOARD", "Not ranked yet", "3 of 5 major events"]


def test_a_drawn_archetype_page_runs_head_then_share_then_finishes(chromium, record):
    # Issue #332: everything about one archetype was split across two tabs, two picks
    # and no numbers. One pick draws its page: the name in the display face, a
    # descriptor and four tiles, then its share over time and its finishes over
    # time, with the page's top brought into view. A second archetype is compared
    # on both charts and named in the descriptor. The suite's snapshot has no
    # archetype with a timeline, so this is the real record's.
    page = _loaded(chromium, record)
    try:
        shots.tab(page, "Archetypes")
        opened_on = page.evaluate(
            "() => [..." + _OPEN_TAB + """.querySelectorAll('.page-head, .insight-card')]
                 .filter(part => part.getBoundingClientRect().height > 0).length"""
        )
        shots.pick(page, "Archetype", shots.ARCHETYPE)
        _card_titled(page, "Finishes over time").wait_for(timeout=30_000)
        read = page.evaluate(_PAGE_FROM_THE_TOP)
        name = _name_of(page.locator(".page-name").locator("visible=true"))
        alone = _lines_named(page)

        shots.pick(page, "Second archetype (optional)", shots.ARCHETYPE_B)
        _named_pair(page, shots.ARCHETYPE, shots.ARCHETYPE_B)
        _card_titled(page, "Finishes over time").wait_for(timeout=30_000)
        compared = _lines_named(page)
    finally:
        page.close()

    # It opens on its picker and nothing else: no head and no card.
    assert opened_on == 0
    assert read["order"] == [*_HEAD, "Share over time", "Finishes over time"]
    assert read["tiles"] == 4 and _display_face(read) and name == shots.ARCHETYPE
    assert alone == [[shots.ARCHETYPE]] * 2
    assert compared == [[shots.ARCHETYPE, shots.ARCHETYPE_B]] * 2


def _lines_named(page) -> list[list[str]]:
    """For each chart the open tab shows, the lines it draws by name, in order. Read
    off the chart's own traces, since the chart library draws no legend for a line
    on its own."""
    return page.evaluate(
        "() => [..." + _OPEN_TAB + """.querySelectorAll('.js-plotly-plot')]
             .filter(chart => chart.getBoundingClientRect().height > 0)
             .map(chart => chart.data
                .filter(trace => trace.name && trace.showlegend !== false)
                .map(trace => trace.name))"""
    )


def test_the_acceptance_scripts_refused_state_is_a_refusal_on_the_real_record(
    chromium, record
):
    # Issue #408: the script named the pair it expected the app to refuse, a ruling
    # grouped one of the two names under a family (#382), and the pass stopped at its
    # sixth state with no such archetype to pick. The state is driven here as the
    # script drives it. It ends on a pair the page names in its head, the sentence
    # saying the two cannot be compared, and one chart, their share: the finishes
    # card draws none.
    refused = next(shot for shot in shots.recipes() if shot.name == "archetypes-refused")
    page = _loaded(chromium, record, on=None)
    try:
        refused.steps(page)
        head = _name_of(page.locator(".page-name").locator("visible=true"))
        said = page.locator("#archetype-page").get_by_text(
            "so there is no run to compare").locator("visible=true").all_inner_texts()
        charts = _lines_named(page)
        finishes = _card_titled(page, "Finishes over time").count()
    finally:
        page.close()

    first, second = head.split(" vs ")
    assert len(said) == 1 and re.fullmatch(
        re.escape(f"{first} and {second} ") + "were (never both placed at the same event"
        "|both placed at only 1 event), so there is no run to compare.", said[0]), said
    assert charts == [[first, second]] and finishes == 0


def test_the_acceptance_script_says_when_a_build_has_no_pair_to_refuse(suite_bundle):
    # The suite's snapshot has no archetype with a page, so no two for the page to
    # refuse. The script stops on a line saying so, where it would otherwise go on to
    # the picker with nothing to type.
    with pytest.raises(SystemExit, match="no two archetypes .* refuses to compare"):
        shots.refused_pair(suite_bundle)


def test_metagame_draws_the_landscape_under_the_share_list_with_its_year_beside_it(
    chromium, record
):
    # Issue #332: Metagame is the whole field, so the landscape is drawn on it, under
    # the list of the most played (a share chart until #334), when the app opens. The
    # year governs the landscape alone and sits between the two cards, directly over
    # the one it redraws. The landscape
    # is drawn at the width of its card: on Archetypes it was drawn before its tab
    # was ever shown and came up at the chart library's fallback width until the
    # tab was opened. Read off the running page, at each of the three widths.
    found = {}
    for width in shots.VIEWPORTS:
        page = _loaded(chromium, record, width)
        try:
            _card_titled(page, "Metagame landscape").wait_for(timeout=30_000)
            page.wait_for_timeout(1500)
            found[width] = page.evaluate(
                "() => { const open = " + _OPEN_TAB + """;
                    const box = el => el.getBoundingClientRect();
                    // Gradio sets a group as two boxes of one class, one in the other.
                    const cards = [...open.querySelectorAll('.insight-card')]
                      .filter(card => box(card).height > 0
                                      && !card.parentElement.closest('.insight-card'));
                    const year = [...open.querySelectorAll('fieldset')]
                      .find(group => group.querySelector('[data-testid=block-info]')
                                          .textContent.trim() === 'Year');
                    const landscape = cards[cards.length - 1];
                    const plot = landscape.querySelector('.js-plotly-plot .main-svg');
                    return {
                      titles: cards.map(card =>
                        card.querySelector('.t-result-title').innerText),
                      year_under_share: box(year).top >= box(cards[0]).bottom,
                      year_over_landscape: box(year).bottom <= box(landscape).top,
                      fills: box(plot).width / landscape.clientWidth,
                    }; }"""
            )
        finally:
            page.close()

    for width, read in found.items():
        assert read["titles"] == ["Meta share", "Metagame landscape"], width
        # Under the share list and over the landscape, with no card between: the
        # two titles above are every card on show.
        assert read["year_under_share"] and read["year_over_landscape"], width
        assert read["fills"] >= 0.9, width


# What a card's overview holds besides its cards: anything that draws a graph, and
# the name of the list the usage graph's panel had.
_OVERVIEW_GRAPHS = """() => {
    const overview = document.querySelector('#card-overview');
    return {
      graphs: overview.querySelectorAll('.graph-split, iframe, canvas').length,
      named: document.body.innerHTML.includes('Archetypes by share'),
    }; }"""


def test_a_drawn_card_page_opens_with_its_head_and_carries_a_list_on_each_view(page):
    # Issue #432: a card's overview is its head, the Usage card and the adoption
    # card, and nothing else. The Usage card is a table beside a box and draws no
    # graph (it was a node-link graph with a list of ten beside it, and the same
    # archetypes again in a table under the adoption chart). On the co-occurrence
    # view the cards drawn beside the subject are the panel beside its graph (#330).
    shots.tab(page, "Cards")
    shots.pick(page, "Card", CARD)
    _card_titled(page, "Adoption over time").wait_for(timeout=20_000)
    overview = page.evaluate(_PAGE_FROM_THE_TOP)
    drawn = page.evaluate(_OVERVIEW_GRAPHS)
    _card_titled(page, "Usage").locator("th button", has_text="Archetype").click()
    by_name = page.evaluate(_USAGE_TABLE)["sorted"]

    shots.chip(page, "View", "Co-occurrence")
    _card_titled(page, "Co-occurrence").wait_for(timeout=20_000)
    cooccurrence = page.evaluate(_PAGE_FROM_THE_TOP)

    assert overview["order"] == [*_HEAD, "Usage", "Adoption over time"]
    assert overview["tiles"] == 4 and _display_face(overview)
    # Brainstorm is in all three decks: its two archetypes are the table's two rows.
    assert overview["rows"] == [2]
    assert drawn == {"graphs": 0, "named": False}
    # A heading sorts it on the page the app serves: the script is on this card.
    assert by_name == [["Archetype", "ascending", "↑"]]
    assert cooccurrence["order"] == [*_HEAD, "Co-occurrence", "Adoption over time"]
    assert cooccurrence["tiles"] == 4 and cooccurrence["rows"] == [15]


# Every table on show on the open tab: how far it runs past the inside of its card
# (in CSS pixels, 0 where it fits), and how its rows and numbers are set.
_TABLES = "(accent) => { const open = " + _OPEN_TAB + """;
    return [...open.querySelectorAll('table.data-table')]
      .filter(table => table.getBoundingClientRect().height > 0).map(table => {
        const card = table.closest('.insight-card');
        const box = card.getBoundingClientRect(), style = getComputedStyle(card);
        const inside = {
          left: box.left + parseFloat(style.paddingLeft) + parseFloat(style.borderLeftWidth),
          right: box.right - parseFloat(style.paddingRight) - parseFloat(style.borderRightWidth),
        };
        const rect = table.getBoundingClientRect();
        const set = (els, property) => [...new Set(els.map(el => getComputedStyle(el)[property]))];
        const numbers = [...table.querySelectorAll('.num')];
        return {
          past: Math.max(0, rect.right - inside.right, inside.left - rect.left),
          fills: set([...table.querySelectorAll('tr, th, td')], 'backgroundColor'),
          numbers: numbers.length,
          aligned: set(numbers, 'textAlign'),
          figures: set(numbers, 'fontVariantNumeric'),
          // What is drawn in the accent, by tag: only a link may be.
          accented: [...new Set([...table.querySelectorAll('*')]
            .filter(el => accent.includes(getComputedStyle(el).color))
            .map(el => el.tagName.toLowerCase()))],
        }; }); }"""

_ACCENTS = [_rgb(TOKENS["accent"]), _rgb(TOKENS["accent-bright"])]


def _sideways_scroll(page) -> int:
    return page.evaluate(
        "() => document.documentElement.scrollWidth - document.documentElement.clientWidth")


def _assert_tables_fit_and_are_plain(page, where: str) -> None:
    tables = page.evaluate(_TABLES, _ACCENTS)
    assert tables, where
    for table in tables:
        assert table["past"] <= 0.5, (where, table)
        # Hairline rows only: no row, header or cell is filled.
        assert table["fills"] == ["rgba(0, 0, 0, 0)"], (where, table)
        assert table["numbers"] > 0, where
        assert table["aligned"] == ["right"], (where, table)
        assert table["figures"] == ["tabular-nums"], (where, table)
        assert set(table["accented"]) <= {"a"}, (where, table)
    assert _sideways_scroll(page) <= 0, where


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_no_table_runs_past_its_card_and_each_is_hairline_rows_and_set_numbers(
    chromium, explorer, width
):
    # Issue #329: one table for every page, which fits a phone. Text breaks wherever
    # it must and a number never does, so a table is as wide as its card and no wider.
    page = _loaded(chromium, explorer, width)
    try:
        # A pilot's page has no table in the suite's snapshot since #419: the
        # Specialisation card's is the real record's, in the test after this one.
        shots.tab(page, "Cards")
        shots.pick(page, "Card", CARD)
        _card_titled(page, "Adoption over time").wait_for(timeout=20_000)
        _assert_tables_fit_and_are_plain(page, "Cards, overview")
        shots.chip(page, "View", "Co-occurrence")
        _card_titled(page, "Co-occurrence").wait_for(timeout=20_000)
        _assert_tables_fit_and_are_plain(page, "Cards, co-occurrence")
    finally:
        page.close()


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_no_table_runs_past_its_card_on_any_tab_of_the_real_record(chromium, record, width):
    # The tables the suite's snapshot cannot fill or draw at all. At 390px the gems
    # table ran 125 to 157px past its card (#314); a pilot's archetypes here run to a
    # dozen and more in the Specialisation card's five columns (#419), and a staple
    # card's to over a hundred rows. The standings are
    # the one table wider than a phone by design, and scroll inside a box of their
    # own (#417): the test after this one is theirs.
    page = _loaded(chromium, record, width)
    try:
        shots.tab(page, "Hidden gems")
        shots.wait(page, 500)
        _assert_tables_fit_and_are_plain(page, "Hidden gems")

        shots.tab(page, "Pilots")
        shots.pick(page, "Pilot", shots.PILOT)
        _card_titled(page, "Specialisation").wait_for(timeout=30_000)
        _assert_tables_fit_and_are_plain(page, "Pilots")

        shots.tab(page, "Cards")
        shots.pick(page, "Card", shots.CARD_B)
        _card_titled(page, "Adoption over time").wait_for(timeout=30_000)
        _assert_tables_fit_and_are_plain(page, "Cards, overview")
        shots.chip(page, "View", "Co-occurrence")
        _card_titled(page, "Co-occurrence").wait_for(timeout=30_000)
        _assert_tables_fit_and_are_plain(page, "Cards, co-occurrence")
    finally:
        page.close()


# The standings' box on the open tab (#417): how far it runs past the inside of its
# card, whether the table inside it is wider than it, and where the first three
# cells of the headings and of a row are, before and after the box is scrolled
# sideways by ``by``. And the fill of the two held cells, and each row's height.
_HELD = "(by) => { const open = " + _OPEN_TAB + """;
    const box = open.querySelector('.standings-box');
    const card = box.closest('.insight-card');
    const edge = card.getBoundingClientRect(), style = getComputedStyle(card);
    const inside = {
      left: edge.left + parseFloat(style.paddingLeft) + parseFloat(style.borderLeftWidth),
      right: edge.right - parseFloat(style.paddingRight) - parseFloat(style.borderRightWidth),
    };
    const at = el => { const r = el.getBoundingClientRect(); return [r.left, r.right]; };
    const row = box.querySelector('table').tBodies[0].rows[5];
    const cells = () => ({
      head: [...box.querySelectorAll('thead tr:last-child th')].slice(0, 3).map(at),
      row: [...row.cells].slice(0, 3).map(at),
    });
    const rect = box.getBoundingClientRect();
    const before = cells();
    box.scrollLeft = by;
    return {
      past: Math.max(0, rect.right - inside.right, inside.left - rect.left),
      box: [rect.left, rect.right], wider: box.scrollWidth - box.clientWidth,
      scrolled: box.scrollLeft, before, after: cells(),
      fills: [...row.cells].slice(0, 2).map(cell => getComputedStyle(cell).backgroundColor),
      heights: [...row.parentNode.rows].map(each => each.getBoundingClientRect().height),
    }; }"""


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_the_standings_scroll_inside_their_own_box_and_the_page_never_does_on_the_real_record(
    chromium, record, width
):
    # Issue #417: eight columns do not fit a phone, and at 390px the old five were
    # already 306px in a 284px card (#314). The table is as wide as its columns need,
    # each row on one line, and scrolls sideways inside a box of its own, which fits
    # its card, so the page
    # itself never scrolls sideways. The rank and the name stay at the box's left
    # edge as the other six columns pass under them, in the headings and in a row
    # alike. On a desktop the table fits and nothing scrolls.
    page = _loaded(chromium, record, width)
    try:
        shots.tab(page, "Player leaderboard")
        (table,) = page.evaluate(_TABLES, _ACCENTS)
        read = page.evaluate(_HELD, 240)
        sideways = _sideways_scroll(page)
    finally:
        page.close()

    assert read["past"] <= 0.5 and sideways <= 0
    # Set as the one table is: numbers to the right in tabular figures, and nothing
    # in the accent but a link. A held cell is painted in the card's own surface, or
    # the columns passing under it would show through, and no other cell is filled.
    assert table["numbers"] > 0 and table["aligned"] == ["right"]
    assert table["figures"] == ["tabular-nums"] and set(table["accented"]) <= {"a"}
    assert set(table["fills"]) == {"rgba(0, 0, 0, 0)", _rgb(TOKENS["surface"])}
    assert read["fills"] == [_rgb(TOKENS["surface"])] * 2
    # A row is one line at any width: left to wrap, 78 of the 100 took two at 390px.
    assert len(read["heights"]) == 100
    assert max(read["heights"]) < 1.5 * min(read["heights"])

    if width != "phone":
        assert read["wider"] <= 0 and read["scrolled"] == 0
        return
    assert read["wider"] > 240 and read["scrolled"] == 240
    for cells in ("head", "row"):
        before, after = read["before"][cells], read["after"][cells]
        # The rank is at the box's left edge and the name starts where it ends.
        assert after[0][0] == pytest.approx(read["box"][0], abs=0.5), cells
        assert after[1][0] == pytest.approx(after[0][1], abs=0.5), cells
        for held in (0, 1):
            assert after[held] == pytest.approx(before[held], abs=0.5), cells
        # The third column went under them, by as far as the box was scrolled.
        assert after[2][0] == pytest.approx(before[2][0] - 240, abs=0.5), cells


# The standings on the open tab (#417): the heading the board is sorted by, as its
# place in the row and which way, each row of the board as what its cells read,
# which of those rows are lit, and the rows found over the board, or null.
_BOARD = "() => { const open = " + _OPEN_TAB + """;
    const table = open.querySelector('.standings table');
    const read = row => [...row.cells].map(
      cell => cell.innerText.replace(/\\s+/g, ' ').trim());
    const bodies = [...table.tBodies], board = bodies[bodies.length - 1];
    return {
      sorted: [...table.querySelectorAll('thead tr:last-child th')]
        .map((heading, at) => [at, heading.getAttribute('aria-sort')])
        .filter(([, way]) => way),
      rows: [...board.rows].map(read),
      lit: [...board.rows].flatMap((row, at) => row.classList.contains('lit') ? [at] : []),
      found: bodies.length > 1 ? [...bodies[0].rows].map(read) : null,
    }; }"""


def _best_finish(cell: str) -> tuple[int, int]:
    """What a "Best finish" cell sorts by: the place, and of two alike the one
    reached at more events first. ``1st ×3`` is first place, three times."""
    place, *times = (int(n) for n in re.findall(r"\d+", cell))
    return place, -(times[0] if times else 1)


# The four headings the test presses: the column's place in a row, the order a
# first press gives, and what a cell sorts by, read off what the cell prints.
_SORTS = {
    "Score": (2, "descending", lambda cell: -float(cell)),
    "Events": (4, "descending", lambda cell: -int(cell)),
    "Top 8s": (5, "descending", lambda cell: -int(cell)),
    "Best finish": (6, "ascending", _best_finish),
}


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_a_heading_sorts_the_standings_and_level_rows_keep_their_standing_on_the_real_record(
    chromium, record, width
):
    # Issue #417: a press on a heading sorts the listed rows by its column, Score,
    # Events and Top 8s from the highest and Best finish from the best, and a second
    # press turns the order round. Rows level on the column keep their standing
    # order both ways. The table opens sorted by rank and the sorted heading says
    # which way. The order expected is worked out here from what the rows print as
    # the tab opens, with a sort that keeps level rows as they came. And it happens
    # in the page: no press asks the server for anything.
    page = _loaded(chromium, record, width)
    try:
        shots.tab(page, "Player leaderboard")
        opened = page.evaluate(_BOARD)
        standing = opened["rows"]
        assert opened["sorted"] == [[0, "ascending"]]
        assert len(standing) == 100
        assert [int(row[0]) for row in standing] == sorted(int(row[0]) for row in standing)

        asked = []
        page.on("request", lambda request: asked.append(request.url))
        headings = page.locator(".standings thead tr").last.locator("button")
        for name, (at, first, key) in _SORTS.items():
            heading = headings.nth(at)
            assert heading.text_content().startswith(name)
            keys = [key(row[at]) for row in standing]
            assert len(set(keys)) < len(keys), name  # some rows are level on it
            for way in (first, "ascending" if first == "descending" else "descending"):
                (heading.tap if width == "phone" else heading.click)()
                read = page.evaluate(_BOARD)
                assert read["sorted"] == [[at, way]], name
                assert read["rows"] == sorted(
                    standing, key=lambda row: key(row[at]), reverse=way != first
                ), (name, way)
        # And the rank's own heading puts the board back as it opened.
        (headings.first.tap if width == "phone" else headings.first.click)()
        assert page.evaluate(_BOARD) == opened
        assert asked == []
    finally:
        page.close()


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_a_player_found_is_a_row_over_the_board_and_lit_where_listed_on_the_real_record(
    chromium, record, width
):
    # Issue #417: the board is its top hundred, so anyone is found by name. Whoever
    # stands 12th is listed: found, their row is over the board under "Found" with
    # the same eight values, and their row in the board is lit. Whoever stands 20th
    # from the foot is not listed: found, theirs is the one row added, with the rank
    # and the range the leaderboard gives them, and the board is as it was. The
    # finder says what it searches and names nobody.
    from graph7ph.trends import player_leaderboard

    conn = open_for_reading(artifact_path())
    labels = {key: label for label, key in _distinguish(pilot_catalogue(conn))}
    cells = list({cell.pilot: cell for cell in player_leaderboard(conn).cells}.values())
    past = cells[len(cells) - 20]
    assert past.rank > 100
    finder = "Find players (up to six)"

    page = _loaded(chromium, record, width)
    try:
        shots.tab(page, "Player leaderboard")
        opened = page.evaluate(_BOARD)
        standing = opened["rows"]
        assert opened["found"] is None and opened["lit"] == []
        assert _placeholders(page)[finder] == f"Search {len(labels):,} pilots"

        def find(name: str, rows: int) -> dict:
            shots.pick(page, finder, name)
            page.keyboard.press("Escape")
            page.wait_for_function(
                "(rows) => document.querySelectorAll('.standings tr.found').length === rows",
                arg=rows, timeout=30_000)
            return page.evaluate(_BOARD)

        assert standing[11][1] == labels[cells[11].pilot]
        read = find(standing[11][1], 1)
        assert read["found"] == [["Found"], standing[11], ["Top 100"]]
        assert read["lit"] == [11] and read["rows"] == standing
        # Lit is the accent at 15% over the card's surface, on every cell of the
        # found row and of the listed one: one solid colour, so a held cell hides
        # what passes under it.
        tints = page.evaluate(
            "() => [...document.querySelectorAll('.standings tr.found, .standings tr.lit')]"
            ".map(row => [...new Set([...row.cells].map("
            "cell => getComputedStyle(cell).backgroundColor))])")
        assert tints == [["rgb(58, 37, 26)"]] * 2

        read = find(labels[past.pilot], 2)
        added = read["found"][2]
        assert read["found"][:2] + read["found"][3:] == [["Found"], standing[11], ["Top 100"]]
        assert added[:5] == [
            str(past.rank), labels[past.pilot], f"{past.score:.2f}",
            f"{past.rank_low}\u2013{past.rank_high}", str(past.majors)]
        # And the three columns after them, as any row of the board has.
        assert len(added) == 8 and all(added)
        assert read["lit"] == [11] and read["rows"] == standing

        # A sort leaves the rows found where they are, and a find draws the board
        # again as it opens: in standing order, with the heading saying so.
        events = page.locator(".standings thead tr").last.locator("button").nth(4)
        (events.tap if width == "phone" else events.click)()
        sorted_ = page.evaluate(_BOARD)
        assert sorted_["sorted"] == [[4, "descending"]] and sorted_["rows"] != standing
        assert sorted_["found"] == read["found"]
        read = find(standing[0][1], 3)
        assert read["sorted"] == [[0, "ascending"]] and read["rows"] == standing
        assert read["lit"] == [0, 11]
        assert _sideways_scroll(page) <= 0
    finally:
        page.close()


def test_the_standings_open_an_archetypes_page_and_how_they_are_measured_on_the_real_record(
    chromium, record
):
    # Issue #417: an archetype named in the standings is the way to its page, as a
    # player's name is to theirs (the test above the gems' holds that one), and the
    # card's "How this is measured" opens the entry on how the leaderboard is scored.
    page = _loaded(chromium, record)
    try:
        shots.tab(page, "Player leaderboard")
        address = _marked(page)
        _card_titled(page, "Standings").locator("a.measured").click()
        _assert_in_view_on_the_faq(page, "faq-race", address)

        shots.tab(page, "Player leaderboard")
        link = _names_on_show(page, "archetype", ".standings").first
        archetype = link.inner_text()
        link.click()
        _assert_opened(page, "Archetypes", archetype, address)
        _card_titled(page, "Finishes over time").wait_for(timeout=30_000)
    finally:
        page.close()


def _two_cards_drawn(page, first: str, second: str):
    """The Co-occurrence view drawn for two cards, down to its last card."""
    shots.tab(page, "Cards")
    shots.chip(page, "View", "Co-occurrence")
    shots.pick(page, "Card", first)
    shots.pick(page, "Second card (optional)", second)
    _card_titled(page, "Co-occurrence by year").wait_for(timeout=30_000)


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_two_cards_year_by_year_table_is_under_the_chart_and_fits_its_card(
    chromium, explorer, width
):
    # Issue #351: each card's share of its own decks that also run the other, a row
    # per year, as the last card of the two-card page. A cell is a share with its two
    # counts, which a number's cell never breaks, in three columns.
    page = _loaded(chromium, explorer, width)
    try:
        _two_cards_drawn(page, CARD, "Daze")
        read = page.evaluate(_PAGE_FROM_THE_TOP)
        assert read["order"] == [*_HEAD, "Co-occurrence", "Adoption over time",
                                 "Co-occurrence by year"]
        # The played-with list beside the graph, then the one year on record.
        assert read["rows"][-1] == 1
        _assert_tables_fit_and_are_plain(page, f"two cards, {width}")
    finally:
        page.close()


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_two_cards_year_by_year_table_fits_its_card_on_the_real_record(
    chromium, record, width
):
    # The same table where it is widest: the two cards in the most decks, whose
    # counts run to four digits on both sides of the slash in the record's fuller
    # years. Measured at 390px on the record of November 2026, the table needs 305px
    # of the 332 its card has.
    conn = open_for_reading(artifact_path())
    names = dict(rows(conn.execute("MATCH (c:Card) RETURN c.canon, c.name")))
    first, second = (names[canon] for canon, _ in sorted(
        card_deck_counts(conn).items(), key=lambda kv: (-kv[1], kv[0]))[:2])
    page = _loaded(chromium, record, width)
    try:
        _two_cards_drawn(page, first, second)
        _assert_tables_fit_and_are_plain(page, f"two cards of the record, {width}")
    finally:
        page.close()


# Every caption on show on the open tab: its colour, how many figures it sets apart,
# and whether any card still carries a caption in one of the two older roles.
_CAPTIONS = "() => { const open = " + _OPEN_TAB + """;
    const shown = el => el.getBoundingClientRect().height > 0;
    return {
      captions: [...open.querySelectorAll('.caption')].filter(shown).map(el => ({
        said: el.innerText, colour: getComputedStyle(el).color,
        figures: el.querySelectorAll('.figure').length,
      })),
      older: [...open.querySelectorAll('.insight-card .t-caption, .insight-card .t-fieldstat')]
        .filter(shown).map(el => el.innerText),
    }; }"""


def test_a_caption_on_the_pilot_and_card_pages_is_text_with_at_most_one_figure(page):
    # The caption rule (#329): a caption was set in the accent, the colour of what can
    # be clicked. It is ordinary text in the text colour, with at most one figure
    # set apart, on every card of both tabs.
    read = []
    shots.tab(page, "Pilots")
    shots.pick(page, "Pilot", PILOT)
    _card_titled(page, "Finishes").wait_for(timeout=20_000)
    read.append(page.evaluate(_CAPTIONS))
    shots.tab(page, "Cards")
    shots.pick(page, "Card", CARD)
    _card_titled(page, "Adoption over time").wait_for(timeout=20_000)
    read.append(page.evaluate(_CAPTIONS))
    shots.chip(page, "View", "Co-occurrence")
    _card_titled(page, "Co-occurrence").wait_for(timeout=20_000)
    read.append(page.evaluate(_CAPTIONS))

    # A pilot's page states one, the Finishes card's, with the graph gone (#419),
    # and a card's overview one, the sentence of its box of broad classes (#432).
    for view, least in zip(read, (1, 1, 2), strict=True):
        assert len(view["captions"]) >= least
        assert view["older"] == []
        for caption in view["captions"]:
            assert caption["colour"] == _rgb(TOKENS["text"]), caption
            assert caption["figures"] <= 1, caption
            assert "·" not in caption["said"] and "node" not in caption["said"], caption


# How far the first card of a drawn page starts below the last of its head (its
# tiles, or its descriptor where it has none), and how a table's group heading is
# set beside the rows under it.
_HEAD_GAP = "() => { const open = " + _OPEN_TAB + """;
    const shown = el => el.getBoundingClientRect().height > 0;
    const last = [...open.querySelectorAll('.page-descriptor, .tiles')].filter(shown).pop();
    const card = [...open.querySelectorAll('.results-stack .insight-card')].find(shown);
    return card.getBoundingClientRect().top - last.getBoundingClientRect().bottom; }"""


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_the_head_stands_clear_of_the_first_card(chromium, explorer, width):
    # After the maintainer's look (#329): the tiles sat 2px over the first graph's
    # card, as one block. A head stands apart from the first card by at least the
    # space that parts one card from the next, under four tiles as under a pilot's
    # leaderboard box.
    page = _loaded(chromium, explorer, width)
    try:
        gaps = {}
        shots.tab(page, "Pilots")
        shots.pick(page, "Pilot", PILOT)
        _card_titled(page, "Finishes").wait_for(timeout=20_000)
        gaps["Pilots"] = page.evaluate(_HEAD_GAP)
        shots.tab(page, "Cards")
        shots.pick(page, "Card", CARD)
        _card_titled(page, "Adoption over time").wait_for(timeout=20_000)
        gaps["Cards"] = page.evaluate(_HEAD_GAP)
    finally:
        page.close()

    assert all(gap >= 20 for gap in gaps.values()), gaps


@contextmanager
def _card_of(chromium, markup: str, width: str = "desktop", script: str | None = None):
    """A page holding one card of ``markup``, set as the app sets a card, with the
    script the app gives its block."""
    with gr.Blocks() as demo:
        with gr.Group(elem_classes="insight-card"):
            gr.HTML(markup, padding=False, js_on_load=script)
    _, url, _ = demo.launch(prevent_thread_lock=True, **launch_kwargs())
    tab = chromium.new_page(**shots.VIEWPORTS[width])
    try:
        tab.goto(url, wait_until="networkidle")
        tab.locator(".insight-card table").first.wait_for(timeout=30_000)
        yield tab
    finally:
        tab.close()
        demo.close()


def test_a_tables_group_heading_reads_as_a_heading_not_as_a_row(chromium):
    # After the maintainer's look (#329): a heading over the rows it groups, an
    # archetype over its gems, was set like the rows under it and read as one more
    # row. It takes the display face the app's titles are in, a size up from a row.
    # On a table of its own: the suite's snapshot has no gem, and a card's broad
    # classes head no rows since #432.
    table = parts.table(
        [parts.Column("Card"), parts.Column("Decks running it", numeric=True)],
        [parts.Group("Grixis"), ["Brainstorm", "3"]])
    with _card_of(chromium, table) as page:
        set_as = page.evaluate(
            """() => {
                 const of = sel => { const s = getComputedStyle(document.querySelector(sel));
                   return [s.fontFamily.split(',')[0].replace(/['"]/g, ''),
                           parseFloat(s.fontSize)]; };
                 return { heading: of('table.data-table .group th'),
                          row: of('table.data-table tr:not(.group) td') }; }"""
        )

    assert set_as["heading"][0] == FONTS["display"]["family"]
    assert set_as["row"][0] == FONTS["body"]["family"]
    assert set_as["heading"][1] > set_as["row"][1]


# --- A graph beside the panel that answers it (issue #330) ---


# Every graph on show on the open tab: its card's title, and where its frame and the
# three parts of its panel sit. The panel's own box is read too, which is empty on a
# narrow screen, where the parts take their places round the graph.
_GRAPHS = "() => { const open = " + _OPEN_TAB + """;
    const box = el => { const r = el.getBoundingClientRect();
      return {left: r.left, right: r.right, top: r.top, bottom: r.bottom,
              width: r.width, height: r.height}; };
    return [...open.querySelectorAll('.graph-split')]
      .filter(split => split.getBoundingClientRect().height > 0).map(split => ({
        title: split.closest('.insight-card').querySelector('.t-result-title').innerText,
        frame: box(split.querySelector('iframe')),
        panel: box(split.querySelector('.graph-panel')),
        key: box(split.querySelector('.panel-key')),
        answer: box(split.querySelector('.panel-answer')),
        list: box(split.querySelector('.panel-list')),
        listed: split.querySelectorAll('.panel-list tr[data-node]').length,
        window: [innerWidth, innerHeight],
      })); }"""


def _assert_each_graph_sits_beside_its_panel(page, titles: list[str]) -> None:
    graphs = page.evaluate(_GRAPHS)
    assert [graph["title"] for graph in graphs] == titles
    for graph in graphs:
        frame, panel = graph["frame"], graph["panel"]
        # Side by side at one height: the graph on the left, about two thirds.
        assert frame["right"] <= panel["left"] + 0.5, graph
        assert frame["top"] == pytest.approx(panel["top"], abs=0.5), graph
        assert frame["height"] == pytest.approx(panel["height"], abs=0.5), graph
        assert 1.8 * panel["width"] <= frame["width"] <= 2.6 * panel["width"], graph
        assert panel["width"] >= 300, graph
        # A frame fitted to the window: all of it fits on screen under the header.
        assert frame["height"] <= 0.8 * graph["window"][1] + 0.5, graph
        # And no shorter than the canvas the graph had with the card to itself, which
        # on a 1440 by 900 window was 697px under its key (measured on main at
        # c25481e): a graph is fitted by its height, so the drawing is no smaller.
        if graph["window"] == [1440, 900]:
            assert frame["height"] >= 697, graph
        assert graph["listed"] > 0, graph
    assert _sideways_scroll(page) <= 0


@pytest.mark.parametrize("width", ["desktop", "wide"])
def test_every_graph_sits_beside_its_panel_on_a_desktop(chromium, explorer, width):
    # The graph sat alone in a frame 90% of the window tall, with its key over it and
    # the answer to a click at its far edge. Each graph now has a panel beside it at
    # its own height, holding the key, the answer and the page's list.
    page = _loaded(chromium, explorer, width)
    try:
        # A card's overview draws no graph since #432: its co-occurrence view does.
        shots.tab(page, "Cards")
        shots.pick(page, "Card", CARD)
        shots.chip(page, "View", "Co-occurrence")
        _card_titled(page, "Co-occurrence").wait_for(timeout=20_000)
        _assert_each_graph_sits_beside_its_panel(page, ["Co-occurrence"])
    finally:
        page.close()


@pytest.mark.parametrize("width", ["desktop", "wide"])
def test_the_gems_table_is_the_panel_beside_the_gems_graph_on_the_real_record(
    chromium, record, width
):
    # The suite's snapshot has no gem. On the real record the table sat over the
    # graph, the full width of the card; it is the graph's panel now, every gem a row
    # that names its node. A phone's table is held to its card with every other
    # table's, in `test_no_table_runs_past_its_card_on_any_tab_of_the_real_record`.
    page = _loaded(chromium, record, width)
    try:
        shots.tab(page, "Hidden gems")
        shots.wait(page, 500)
        _assert_each_graph_sits_beside_its_panel(page, ["Hidden gems"])
        tables = page.evaluate(
            "() => [...(" + _OPEN_TAB + ").querySelectorAll('table.data-table')]"
            ".map(table => [!!table.closest('.panel-list'),"
            " [...table.querySelectorAll('thead th')].map(th => th.innerText.toLowerCase())])")
    finally:
        page.close()

    assert tables == [[True, [
        "card", "decks running it", "in top 20%", "pilots", "odds it is luck"]]]


# What the panel beside the first graph on show says, and where: the facts of the
# node it is answering for, the row it marks, and what the graph itself has selected.
_ANSWERED = "() => { const open = " + _OPEN_TAB + """;
    const split = [...open.querySelectorAll('.graph-split')]
      .find(el => el.getBoundingClientRect().height > 0);
    const shown = [...split.querySelectorAll('.node-facts')].filter(el => !el.hidden);
    const inside = split.querySelector('iframe').contentWindow;
    const box = shown.length ? shown[0].getBoundingClientRect() : null;
    return {
      answering: shown.map(el => el.dataset.node),
      said: shown.length ? shown[0].innerText : '',
      top: box && box.top, bottom: box && box.bottom, window: innerHeight,
      prompt: getComputedStyle(split.querySelector('.panel-prompt')).display !== 'none',
      marked: [...split.querySelectorAll('tr.picked')].map(row => row.dataset.node),
      selected: inside.network.getSelectedNodes(),
      faces: [...inside.document.fonts].filter(face => face.status === 'loaded')
        .map(face => face.family.replace(/['"]/g, '')),
      labelled: inside.network.nodesHandler.options.font.face,
    }; }"""


def _assert_a_clicked_node_is_answered_in_the_window(page, deck: bool = True) -> dict:
    before = page.evaluate(_ANSWERED)
    assert before["answering"] == [] and before["prompt"]

    shots.click_a_node(page)

    read = page.evaluate(_ANSWERED)
    # One node answered for, the one the graph has selected, and the prompt gone.
    assert read["answering"] == read["selected"] and len(read["selected"]) == 1
    assert not read["prompt"]
    # A deck says what a reader asks of it next, with its list one click away.
    if deck:
        assert read["selected"][0].startswith("deck:")
        for fact in ("EVENT", "FINISH", "REGISTERED", "Open the decklist on Moxfield"):
            assert fact in read["said"], read["said"]
    # All of it inside the window as the click left it, to within half a pixel (a
    # page scrolls to a fraction of one): the reader has not scrolled.
    assert -0.5 <= read["top"] and read["bottom"] <= read["window"] + 0.5, read
    # And the graph's labels are in the app's face, which its own document loaded.
    assert read["faces"] == [FONTS["body"]["family"]]
    assert read["labelled"].strip("'\"").startswith(FONTS["body"]["family"])
    return read


def _played_with(page) -> None:
    """A card's co-occurrence graph, drawn: the one graph the suite's snapshot draws
    from a pick, since a card's overview stopped drawing its usage (#432). The decks
    of a graph are the gems' alone since the head-to-head's went (#422), and the
    snapshot has no gem."""
    shots.tab(page, "Cards")
    shots.chip(page, "View", "Co-occurrence")
    shots.pick(page, "Card", CARD)
    shots.drawn(page, settle=3000)


def test_a_click_on_a_node_is_answered_in_the_panel_inside_the_window(page):
    # The answer was a line at the foot of a frame taller than most windows, in view
    # only with the page scrolled exactly into place, and it read "Kind: Deck, Name:
    # Grixis". It is in the panel beside the graph, at the top, the moment of the click.
    _played_with(page)

    _assert_a_clicked_node_is_answered_in_the_window(page, deck=False)

    # A card played with the subject is a row of the list, and a click on its node
    # marks its row.
    listed = page.locator(".graph-split").locator("visible=true").first.locator(
        ".panel-list tr[data-node]").first.get_attribute("data-node")
    frame = page.locator("iframe").locator("visible=true").first.element_handle()
    point = frame.content_frame().evaluate(
        "(id) => network.canvasToDOM(network.getPositions([id])[id])", listed)
    page.frame_locator("iframe >> visible=true").first.locator(
        "#mynetwork canvas").click(position=point)
    shots.wait(page, 400)
    read = page.evaluate(_ANSWERED)
    assert read["marked"] == read["selected"] == read["answering"] == [listed]


def test_a_click_on_a_deck_is_answered_inside_the_window_on_the_real_record(
    chromium, record
):
    # The gems' graph, the one that draws decks: a deck's answer is at the top of
    # the panel, with its list.
    page = _loaded(chromium, record)
    try:
        shots.tab(page, "Hidden gems")
        shots.wait(page, 3000)
        _assert_a_clicked_node_is_answered_in_the_window(page)
    finally:
        page.close()


def test_an_answer_is_brought_into_the_window_when_the_panels_top_is_off_screen(page):
    # The frame is most of a window tall, so a reader part way down the graph has
    # the top of the panel, where the answer is, above the top of the window. A
    # click on a node they can see brings the answer to them.
    _played_with(page)
    frame = page.locator("iframe").locator("visible=true").first.element_handle()
    page.evaluate("frame => window.scrollBy(0, frame.getBoundingClientRect().top + 200)", frame)
    # The lowest node drawn, well inside what is left of the frame on screen.
    point = frame.content_frame().evaluate(
        """() => { const at = network.getPositions();
             const lowest = Object.keys(at).reduce((a, b) => (at[b].y > at[a].y ? b : a));
             return network.canvasToDOM(at[lowest]); }""")
    assert point["y"] > 260
    assert page.evaluate(_GRAPHS)[0]["answer"]["top"] < 0  # the answer's place is off screen

    page.frame_locator("iframe >> visible=true").first.locator(
        "#mynetwork canvas").click(position=point)
    shots.wait(page, 400)

    read = page.evaluate(_ANSWERED)
    assert len(read["answering"]) == 1
    assert -0.5 <= read["top"] and read["bottom"] <= read["window"] + 0.5, read


def test_a_row_of_the_list_selects_its_node(page):
    # The panel works the other way too: a row of the list is the node it is about.
    _played_with(page)
    panel = page.locator(".graph-split").locator("visible=true").first

    row = panel.locator(".panel-list tr[data-node]").first
    named = row.get_attribute("data-node")
    row.click()
    shots.wait(page, 300)
    by_row = page.evaluate(_ANSWERED)

    assert named.startswith("card:")
    assert by_row["selected"] == by_row["answering"] == by_row["marked"] == [named]


def test_a_neighbour_named_under_a_nodes_facts_selects_its_node_on_the_real_record(
    chromium, record
):
    # So is a neighbour named under a node's facts. On the gems' graph, the one left
    # that names them (a co-occurrence graph's list is those neighbours in full, and
    # a card's usage graph, where a broad class named its archetypes, went in #432):
    # a gem is a row of the table, and its facts name the decks that ran it, each
    # the way to that deck, which is no row.
    page = _loaded(chromium, record)
    try:
        shots.tab(page, "Hidden gems")
        shots.wait(page, 3000)
        panel = page.locator(".graph-split").locator("visible=true").first
        gem = panel.locator(".panel-list tr[data-node]").first.get_attribute("data-node")
        frame = page.locator("iframe").locator("visible=true").first.element_handle()
        point = frame.content_frame().evaluate(
            "(id) => network.canvasToDOM(network.getPositions([id])[id])", gem)
        page.frame_locator("iframe >> visible=true").first.locator(
            "#mynetwork canvas").click(position=point)
        shots.wait(page, 400)
        by_node = page.evaluate(_ANSWERED)
        neighbour = panel.locator(".node-facts:not([hidden]) li[data-node^='deck:']").first
        deck = neighbour.get_attribute("data-node")
        neighbour.click()
        shots.wait(page, 300)
        by_neighbour = page.evaluate(_ANSWERED)
    finally:
        page.close()

    assert by_node["selected"] == by_node["answering"] == by_node["marked"] == [gem]
    assert by_neighbour["selected"] == by_neighbour["answering"] == [deck]
    assert by_neighbour["marked"] == []


# The fill the widget would paint each of these nodes with right now.
_FILLS = "(ids) => ids.map((id) => network.body.nodes[id].getFormattingValues().color)"

# Another card played with the subject than the one named, and where it is drawn.
# Each hangs off the subject alone, so neither is a neighbour of the other, and the
# subject is no node to read a focus off: its dot is lit wherever the focus is.
_ANOTHER_CARD = """(named) => {
    const subject = network.getConnectedNodes(named)[0];
    const id = network.getConnectedNodes(subject).find((id) => id !== named);
    const at = network.canvasToDOM(network.getPositions([id])[id]);
    return {id, x: at.x, y: at.y}; }"""


def test_a_row_takes_the_focus_from_a_node_the_pointer_has_left(page):
    # Issue #331: the node under the pointer is the graph's focus. A pointer that
    # leaves the graph for the panel is over no node, and vis.js is never told it
    # left, so the last node it crossed kept the focus: a row clicked next selected
    # its node and lit the other one's neighbourhood. Read on a card's co-occurrence
    # graph (its overview draws none since #432).
    _played_with(page)
    split = page.locator(".graph-split").locator("visible=true").first
    frame = split.locator("iframe").element_handle()
    row = split.locator(".panel-list tr[data-node]").first
    named = row.get_attribute("data-node")
    frame.scroll_into_view_if_needed()
    shots.wait(page, 500)
    # Another card, which the row's card is no neighbour of.
    crossed = frame.content_frame().evaluate(_ANOTHER_CARD, named)
    box = frame.bounding_box()
    inside = frame.content_frame()
    at_rest = inside.evaluate(_FILLS, [crossed["id"], named])

    page.mouse.move(box["x"] + crossed["x"], box["y"] + crossed["y"])
    shots.wait(page, 300)
    under_the_pointer = inside.evaluate(_FILLS, [crossed["id"], named])
    assert under_the_pointer[0] == at_rest[0] and under_the_pointer[1] != at_rest[1], (
        "the pointer never took the focus, so nothing is being held here")
    row.click()
    shots.wait(page, 300)

    assert inside.evaluate("() => network.getSelectedNodes()") == [named]
    row_clicked = inside.evaluate(_FILLS, [crossed["id"], named])
    # A selected node is drawn in its highlight, so lit is not the dim fill it had.
    assert row_clicked[1] != under_the_pointer[1], "the row's card is still dimmed"
    assert row_clicked[0] != at_rest[0], "the node the pointer left is still lit"


def test_on_a_phone_a_row_takes_the_focus_from_a_node_tapped_before_it(chromium, explorer):
    # A phone has no pointer to hover with, so there the focus is the selection and
    # nothing else. A tap is followed by the mouse events a browser makes up for it,
    # and a node tapped on the graph must not be left holding the focus as a hovered
    # one when a row is tapped next.
    page = _loaded(chromium, explorer, "phone")
    try:
        _played_with(page)
        split = page.locator(".graph-split").locator("visible=true").first
        frame = split.locator("iframe").element_handle()
        row = split.locator(".panel-list tr[data-node]").first
        named = row.get_attribute("data-node")
        frame.scroll_into_view_if_needed()
        shots.wait(page, 500)
        tapped = frame.content_frame().evaluate(_ANOTHER_CARD, named)
        box = frame.bounding_box()
        inside = frame.content_frame()
        at_rest = inside.evaluate(_FILLS, [tapped["id"], named])

        page.touchscreen.tap(box["x"] + tapped["x"], box["y"] + tapped["y"])
        shots.wait(page, 400)
        assert inside.evaluate("() => network.getSelectedNodes()") == [tapped["id"]]
        dimmed = inside.evaluate(_FILLS, [tapped["id"], named])[1]
        assert dimmed != at_rest[1], "the tap took no focus"
        # Those made-up mouse events land where the finger was, and by then the
        # tapped node's row has scrolled the page under it, onto another node 1 load
        # in 5. So one over the row's card takes nothing.
        other = inside.evaluate(
            "(id) => network.canvasToDOM(network.getPositions([id])[id])", named)
        box = frame.bounding_box()
        page.mouse.move(box["x"] + other["x"], box["y"] + other["y"])
        shots.wait(page, 300)
        assert inside.evaluate(_FILLS, [tapped["id"], named])[1] == dimmed, (
            "a mouse event took the focus from the tapped node")
        row.scroll_into_view_if_needed()
        row.tap()
        shots.wait(page, 400)

        assert inside.evaluate("() => network.getSelectedNodes()") == [named]
        row_tapped = inside.evaluate(_FILLS, [tapped["id"], named])
        # A selected node is drawn in its highlight, so lit is not the dim fill.
        assert row_tapped[1] != dimmed, "the row's card is still dimmed"
        assert row_tapped[0] != at_rest[0], "the node tapped before the row is still lit"
    finally:
        page.close()


def test_a_selected_or_hovered_row_keeps_every_word_legible(page):
    # A row answers the pointer and the selection with a tint, which lightens the
    # ground under it. The quiet figure in a row is 4.57:1 on the card and would be
    # 3.76:1 on the selected tint, so in a tinted row it steps up a tone. Read on a
    # card's co-occurrence list, whose rows hold a quiet figure.
    _played_with(page)
    rows = page.locator(".graph-split").locator("visible=true").first.locator(
        ".panel-list tr[data-node]")
    read = ("row => [...row.querySelectorAll('td, td .sub')].map(el => ["
            "getComputedStyle(el).color, getComputedStyle(el.closest('td')).backgroundColor])")

    rows.nth(0).click()
    shots.wait(page, 300)
    selected = rows.nth(0).evaluate(read)
    rows.nth(1).hover()
    shots.wait(page, 300)
    hovered = rows.nth(1).evaluate(read)

    surface = _rgb(TOKENS["surface"])
    for state, cells in (("selected", selected), ("hovered", hovered)):
        assert len(cells) == 3, state
        for ink, tint in cells:
            assert _channels(tint)[3:] not in ([], [0.0]), (state, "the row is not tinted")
            ground = _over(tint, surface)
            assert contrast_ratio(_over(ink, _rgb(ground)), ground) >= 4.5, (
                state, ink, ground)


def test_on_a_phone_the_list_comes_before_the_graph(chromium, explorer):
    # A graph is not the readable thing on a phone (ADR 0018), so the list leads.
    # The key stays over the graph and a clicked node's facts under it, as near to
    # the graph as they were when they lived inside its frame.
    page = _loaded(chromium, explorer, "phone")
    try:
        _played_with(page)
        graphs = page.evaluate(_GRAPHS)
        sideways = _sideways_scroll(page)
    finally:
        page.close()

    assert [graph["title"] for graph in graphs] == ["Co-occurrence"]
    for graph in graphs:
        assert graph["listed"] > 0
        assert (graph["list"]["bottom"] <= graph["key"]["top"] + 0.5
                and graph["key"]["bottom"] <= graph["frame"]["top"] + 0.5
                and graph["frame"]["bottom"] <= graph["answer"]["top"] + 0.5), graph
        # Each part the width of the card, one under another.
        assert graph["list"]["width"] == pytest.approx(graph["frame"]["width"], abs=0.5)
    assert sideways <= 0


# --- A name opens its page (issue #333) ---

# The page head on show on the open tab: the name it opens with.
_PAGE_NAME = ("() => { const head = [...(" + _OPEN_TAB + ").querySelectorAll('.page-name')]"
              ".find(el => el.getBoundingClientRect().height > 0);"
              " return head ? (" + _NAME_ALONE + ")(head) : null; }")


def _marked(page) -> str:
    """Mark the document, and hand back its address: what a jump must leave as it is.

    A mark on the window does not survive a reload, so finding it after a click says
    the click loaded nothing.
    """
    return page.evaluate("() => { window.__same_document = true; return location.href; }")


def _assert_same_document(page, address: str) -> None:
    """The mark :func:`_marked` left is still on the window, and the address is the
    one it handed back."""
    assert page.evaluate("() => [window.__same_document === true, location.href]") == [
        True, address]


def _assert_opened(page, tab: str, name: str, address: str) -> None:
    """``name``'s page is drawn on ``tab``, in the document and at the address the
    click was made in."""
    page.wait_for_function(
        "(name) => (" + _PAGE_NAME + ")() === name", arg=name, timeout=30_000)
    _results_on_show(page).first.wait_for(timeout=30_000)
    assert page.get_by_role("tab", name=tab, exact=True).get_attribute(
        "aria-selected") == "true"
    _assert_same_document(page, address)


def _names_on_show(page, kind: str, within: str = ""):
    """The names on the open tab that open a ``kind``'s page, inside ``within``."""
    return page.locator(f"{within} a[data-opens={kind}]").locator("visible=true")


def test_a_card_named_beside_a_card_opens_that_cards_page(page):
    # Issue #333: a name was plain text everywhere, so going from a card to one it is
    # played with meant typing the second card's name into the picker. The name in the
    # list is the way there: its own page, the overview, drawn by the click.
    shots.tab(page, "Cards")
    shots.chip(page, "View", "Co-occurrence")
    shots.pick(page, "Card", CARD)
    _card_titled(page, "Co-occurrence").wait_for(timeout=20_000)
    address = _marked(page)

    name = page.locator(".panel-list a[data-opens=card]").locator("visible=true").first
    beside = name.inner_text()
    assert beside != CARD
    # The name is the link, and only the name: the rest of its row still selects the
    # card's node in the graph beside it (#330).
    row = page.locator(".panel-list tr[data-node]").locator("visible=true").first
    row.locator("td.num").last.click()
    shots.wait(page, 300)
    assert page.evaluate(_ANSWERED)["selected"] == [row.get_attribute("data-node")]
    assert page.evaluate(_PAGE_NAME) == CARD  # and it opened nothing
    name.click()

    _assert_opened(page, "Cards", beside, address)
    # The card's own page is its overview, and the picker holds the card now.
    _card_titled(page, "Adoption over time").wait_for(timeout=20_000)
    assert shots.field(page, "Card").input_value() == beside


def _assert_in_view_on_the_faq(page, entry: str, address: str) -> None:
    """``entry``'s box is on screen on the FAQ tab, in the same document and at the
    same address."""
    # Gradio draws a group as two nested elements and gives both its id; the outer
    # one is the box.
    box = page.locator(f"#{entry}").first
    box.wait_for()
    assert page.get_by_role("tab", name="FAQ", exact=True).get_attribute(
        "aria-selected") == "true"
    assert 0 <= box.bounding_box()["y"] < page.viewport_size["height"] / 2
    _assert_same_document(page, address)


# Each chart on show on the open tab: its card's title, and the FAQ entry the
# "How this is measured" link in that card's head names, or null where it has none.
_MEASURED = "() => { const open = " + _OPEN_TAB + """;
    return [...open.querySelectorAll(
        '.js-plotly-plot, .share-list, .finishes, .specialisation, .count-chart, .usage')]
      .filter(chart => chart.getBoundingClientRect().height > 0).map(chart => {
        const card = chart.closest('.insight-card');
        const link = card.querySelector('a.measured');
        return [card.querySelector('.t-result-title').innerText,
                link && link.getBoundingClientRect().height > 0
                  ? link.getAttribute('href') : null];
      }); }"""


def _assert_each_chart_opens_its_entry(page, walk, entries: dict) -> None:
    """Walk every chart of ``walk`` and follow its link to the FAQ and back."""
    address = _marked(page)
    seen = {}
    for name, picks, charts in walk:
        # Metagame's list of the most played is headed as the chart it replaced was
        # (#334), so its card carries the link too, beside the charts of the walk.
        # So does a pilot's Finishes card, which is no chart of the chart library's,
        # and the Specialisation card under it where the pilot has one (#419), and
        # the head-to-head's card of finishes at shared events (#422) and, for a
        # pair with three or more, its running count (#433). And a card's Usage
        # card, a table beside a box (#432).
        finishes = name == "Pilots" and [label for label, _ in picks] == ["Pilot"]
        carded = finishes and "Specialisation" in entries
        shared = name == "Pilots" and ("View", "Head-to-head") in picks
        counted = shared and "Running count at shared events" in entries
        usage = name == "Cards" and [label for label, _ in picks] == ["Card"]
        linked = (charts + (name == "Metagame") + finishes + carded + shared + counted
                  + usage)
        if not linked:
            continue
        _walked(page, [(name, picks, charts)])
        if finishes or shared:
            _card_titled(page, "Specialisation" if carded else "Finishes" if finishes
                         else "Running count at shared events" if counted
                         else "Finishes at shared events").wait_for(
                timeout=30_000)
        on_show = page.evaluate(_MEASURED)
        assert len(on_show) == linked, (name, on_show)
        for title, href in on_show:
            assert href == "#" + entries[title], (name, title, href)
            seen[title] = href
            _card_titled(page, title).locator("a.measured").click()
            _assert_in_view_on_the_faq(page, href[1:], address)
            shots.tab(page, name)
    assert set(seen) == set(entries)


def test_each_chart_carries_a_link_that_opens_how_it_is_measured(page):
    # Issue #333: how a chart is worked out is the FAQ's to say, a tab away. Each
    # chart's head has a small link that opens the FAQ on that chart's own entry.
    # The suite's snapshot draws one kind of chart, Metagame's list, a pilot's
    # Finishes and a card's Usage card.
    _assert_each_chart_opens_its_entry(page, SUITE_WALK, {
        "Meta share": "faq-meta", "Adoption over time": "faq-adoption",
        "Finishes": "faq-pilot-page", "Usage": "faq-usage",
    })


def test_each_chart_opens_how_it_is_measured_on_the_real_record(chromium, record):
    # All five charts, which only the real record draws, Metagame's list, a pilot's
    # Finishes and their Specialisation card, which the suite's pilot has none of,
    # and a head-to-head's card.
    assert _carded(shots.PILOT)
    page = _loaded(chromium, record)
    try:
        _assert_each_chart_opens_its_entry(page, RECORD_WALK, {
            "Meta share": "faq-meta",
            "Metagame landscape": "faq-landscape", "Share over time": "faq-meta",
            "Finishes over time": "faq-archetype-timeline",
            "Adoption over time": "faq-adoption", "Usage": "faq-usage",
            "Finishes": "faq-pilot-page", "Specialisation": "faq-affinity",
            "Finishes at shared events": "faq-head-to-head",
            "Running count at shared events": "faq-head-to-head",
        })
    finally:
        page.close()


def test_a_pilot_named_in_a_head_to_head_opens_their_own_page(page):
    # The one pilot's name the suite's snapshot can click: a head-to-head names two
    # pilots over their boxes, and neither's own page is the one on show. The name is
    # the way to it, and the click turns the view back to the overview, which a pick
    # alone would not draw on the view it was made from.
    shots.tab(page, "Pilots")
    shots.chip(page, "View", "Head-to-head")
    shots.pick(page, "Pilot", PILOT)
    shots.pick(page, "Second pilot (required)", PILOT_B)
    shots.draw(page, settle=1000)
    address = _marked(page)

    name = _names_on_show(page, "pilot", ".h2h-head").last
    pilot = name.inner_text()
    assert pilot == PILOT_B
    name.click()

    _assert_opened(page, "Pilots", pilot, address)
    _card_titled(page, "Finishes").wait_for(timeout=20_000)
    assert shots.field(page, "Pilot").input_value() == pilot


def test_a_name_is_reached_by_keyboard_with_a_ring_and_opens_on_enter(page):
    # Issue #333: a name is a link, so the Tab key reaches it like any other, it
    # shows the app's focus ring while it has the focus, and Enter follows it.
    shots.tab(page, "Cards")
    shots.chip(page, "View", "Co-occurrence")
    shots.pick(page, "Card", CARD)
    _card_titled(page, "Co-occurrence").wait_for(timeout=20_000)
    address = _marked(page)

    # From the card's own picker, by the Tab key alone, to the first name after it.
    shots.field(page, "Card").focus()
    for _ in range(40):
        page.keyboard.press("Tab")
        if page.evaluate("() => document.activeElement.matches('a[data-opens]')"):
            break
    name, ring = page.evaluate(
        "() => { const el = document.activeElement, style = getComputedStyle(el);"
        " return [el.matches('a[data-opens]:focus-visible') ? el.textContent : null,"
        " [style.outlineStyle, parseFloat(style.outlineWidth) >= 2, style.outlineColor]]; }")
    assert name and name != CARD
    assert ring == ["solid", True, _rgb(TOKENS["accent-bright"])]

    page.keyboard.press("Enter")

    _assert_opened(page, "Cards", name, address)


# What is in the accent on the open tab, where it should not be: text inside a
# table or a caption (the caption rule's, and the two older roles a chart's head
# still uses) that is no link, and a name that opens a page that is not in it.
_ACCENTED = "(accent) => { const open = " + _OPEN_TAB + """;
    const shown = el => el.getBoundingClientRect().height > 0;
    const inked = el => [...el.childNodes].some(
      node => node.nodeType === Node.TEXT_NODE && node.textContent.trim());
    const said = [...open.querySelectorAll(
      'table.data-table, .caption, .t-caption, .t-fieldstat')].filter(shown);
    const names = [...open.querySelectorAll('a[data-opens]')].filter(shown);
    return {
      read: said.length,
      names: names.length,
      strays: said.flatMap(box => [box, ...box.querySelectorAll('*')]
        .filter(el => inked(el) && accent.includes(getComputedStyle(el).color)
                      && !el.closest('a'))
        .map(el => el.innerText.slice(0, 60))),
      plain: names.filter(el => !accent.includes(getComputedStyle(el).color))
        .map(el => el.innerText),
    }; }"""


def _accented_on(page, walk) -> dict:
    """:data:`_ACCENTED` for each stop of ``walk``, by tab and the picks made on it."""
    read = {}
    for name, picks, charts in walk:
        _walked(page, [(name, picks, charts)])
        if picks:
            shots.drawn(page, settle=1500)
        read[(name, *(text for _, text in picks))] = page.evaluate(_ACCENTED, _ACCENTS)
    return read


def _assert_the_accent_is_kept_for_links(read: dict) -> int:
    """Nothing in a table or a caption is in the accent but a link, and every name
    that opens a page is in it. Hands back how many such names were read."""
    for where, found in read.items():
        assert found["strays"] == [], where
        assert found["plain"] == [], where
    assert sum(found["read"] for found in read.values()) > 0
    return sum(found["names"] for found in read.values())


def test_in_tables_and_captions_only_a_link_is_in_the_accent(page):
    # Issue #333: the accent is the colour of what can be clicked, and a name that
    # opens a page is in it. So nothing else in a table or a caption may be, or a
    # reader cannot tell a name from a figure. The chart heads on Metagame set their
    # subtitle in the accent until now.
    read = _accented_on(page, SUITE_WALK)

    assert _assert_the_accent_is_kept_for_links(read) > 0
    assert read[("Metagame",)]["read"] > 0


def test_only_a_link_is_in_the_accent_on_any_tab_of_the_real_record(chromium, record):
    # The tabs the suite's snapshot cannot fill: the landscape states a reading
    # under its title, the gems a count, and the standings name a hundred pilots.
    page = _loaded(chromium, record)
    try:
        read = _accented_on(page, RECORD_WALK)
    finally:
        page.close()

    assert _assert_the_accent_is_kept_for_links(read) > 50
    for tab in ("Hidden gems", "Player leaderboard"):
        assert read[(tab,)]["names"] > 0 and read[(tab,)]["read"] > 1, tab


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_a_pilot_in_the_standings_opens_their_page_on_the_real_record(
    chromium, record, width
):
    # Issue #333: the standings rows held no clickable name, so from the board to
    # a pilot's page was the Pilots tab and the name typed in. The suite's snapshot
    # has no race, so this is the real record's, and whoever stands 30th there.
    page = _loaded(chromium, record, width)
    try:
        # Left on the head-to-head, where a pick alone draws nothing: a pilot's page
        # is the overview, so the click has to turn the view back as well.
        shots.tab(page, "Pilots")
        shots.chip(page, "View", "Head-to-head")
        shots.tab(page, "Player leaderboard")
        address = _marked(page)
        names = _names_on_show(page, "pilot", ".data-table")
        assert names.count() == 100
        name = names.nth(29)
        pilot = name.inner_text()
        name.scroll_into_view_if_needed()
        assert page.evaluate("() => window.scrollY") > 0

        (name.tap if width == "phone" else name.click)()

        _assert_opened(page, "Pilots", pilot, address)
        _card_titled(page, "Finishes").wait_for(timeout=30_000)
        assert shots.field(page, "Pilot").input_value() == pilot
        # A page opened from far down another one starts at its top.
        assert page.evaluate("() => window.scrollY") < page.viewport_size["height"] / 2

        # The same name again, with the page it opens already drawn: nothing is
        # redrawn, so nothing brings the window back up but the jump itself.
        shots.tab(page, "Player leaderboard")
        name = _names_on_show(page, "pilot", ".data-table").nth(29)
        name.scroll_into_view_if_needed()
        assert page.evaluate("() => window.scrollY") > page.viewport_size["height"] / 2
        (name.tap if width == "phone" else name.click)()
        _assert_opened(page, "Pilots", pilot, address)
        assert page.evaluate("() => window.scrollY") == 0
    finally:
        page.close()


def test_a_gem_its_archetype_and_who_played_it_each_open_a_page_on_the_real_record(
    chromium, record
):
    # From a gem to its card was the Cards tab and the name typed in. The gems tab
    # names three kinds of subject, and each name is the way to its page: the card
    # in the table, the archetype heading its gems, and, in the details of a deck
    # that ran the gem, the pilot who played it.
    page = _loaded(chromium, record)
    try:
        shots.tab(page, "Hidden gems")
        address = _marked(page)

        gem = _names_on_show(page, "card", ".panel-list").first
        card = gem.inner_text()
        gem.click()
        _assert_opened(page, "Cards", card, address)
        _card_titled(page, "Adoption over time").wait_for(timeout=30_000)

        shots.tab(page, "Hidden gems")
        heading = _names_on_show(page, "archetype", ".panel-list .group").first
        archetype = heading.inner_text()
        heading.click()
        _assert_opened(page, "Archetypes", archetype, address)
        _card_titled(page, "Finishes over time").wait_for(timeout=30_000)

        shots.tab(page, "Hidden gems")
        shots.wait(page, 1500)
        # A deck the graph draws, selected as a click on its node selects it.
        page.evaluate(
            "() => { const split = [...(" + _OPEN_TAB + ").querySelectorAll('.graph-split')]"
            ".find(el => el.getBoundingClientRect().height > 0);"
            " const inside = split.querySelector('iframe').contentWindow;"
            " const id = inside.network.body.data.nodes.getIds().find(id => id.startsWith('deck:'));"
            " inside.network.selectNodes([id]);"
            " inside.network.body.emitter.emit('selectNode', {nodes: [id]}); }")
        played_by = _names_on_show(page, "pilot", ".node-facts:not([hidden]) dd").first
        pilot = played_by.inner_text()
        played_by.click()
        _assert_opened(page, "Pilots", pilot, address)
        _card_titled(page, "Finishes").wait_for(timeout=30_000)
    finally:
        page.close()


# --- A pilot's Finishes card (issue #411) ---

# What the card on show has selected: the dot, the facts on show, the count between
# the two steps, and which step can be taken.
_SELECTED = """card => {
    const dots = [...card.querySelectorAll('.fin-dot')];
    const picked = dots.filter(dot => dot.classList.contains('picked'));
    const shown = [...card.querySelectorAll('.fin-panel .fin-facts')]
      .filter(facts => facts.getBoundingClientRect().height > 0);
    const [older, newer] = card.querySelectorAll('.fin-step button');
    return {
      picked: picked.map(dot => dots.indexOf(dot)),
      named: picked.map(dot => dot.getAttribute('aria-label')),
      decks: picked.map(dot => dot.dataset.deck),
      shown: shown.map(facts => facts.dataset.deck),
      events: shown.map(facts => facts.querySelector('.node-name').innerText),
      legends: shown.filter(facts => facts.querySelector('.facts-note')).length,
      at: card.querySelector('.fin-at').innerText,
      older: !older.disabled, newer: !newer.disabled,
    }; }"""


def _assert_selected(card, at: int, events: int) -> dict:
    """The card has its event number ``at`` (oldest 0) selected, and says so in
    every place: the one ringed dot, the facts on show and the count."""
    read = card.evaluate(_SELECTED)
    assert read["picked"] == [at], read
    assert read["shown"] == read["decks"] and len(read["shown"]) == 1, read
    assert read["named"][0].startswith(read["events"][0] + ", "), read
    assert read["at"] == f"{at + 1} of {events}", read
    assert (read["older"], read["newer"]) == (at > 0, at < events - 1), read
    return read


def _finish(event: int, place: int | None, field: int, **changed) -> PilotDeck:
    base = dict(event=f"Event {event}", date=datetime(2025, 1, 1) + timedelta(weeks=event),
                archetype="Grixis", placement=place, placement_imputed=None,
                field_size=field, field_imputed=None, deck_id=f"d{event}")
    return PilotDeck(**{**base, **changed})


@contextmanager
def _finishes_of(chromium, record: list[PilotDeck], width: str = "desktop",
                 majors: frozenset[str] = frozenset()):
    """A page holding the Finishes card of ``record`` (newest first, as the record
    is read) in the card and with the script the app draws it with."""
    with gr.Blocks() as demo:
        with gr.Group(elem_classes="insight-card"):
            gr.HTML(_finishes_card(record, majors=majors), padding=False,
                    js_on_load=FINISHES_JS)
    _, url, _ = demo.launch(prevent_thread_lock=True, **launch_kwargs())
    tab = chromium.new_page(**shots.VIEWPORTS[width])
    try:
        tab.goto(url, wait_until="networkidle")
        tab.locator(".fin-dot").first.wait_for(timeout=30_000)
        yield tab
    finally:
        tab.close()
        demo.close()


# Where the plot draws each dot and each named line, measured from the plot's own
# inside edge: a dot's middle as a share of the width and in pixels down. And how
# far the plot stops short of the panel beside it.
_PLOTTED = """() => {
    const plot = document.querySelector('.fin-plot'), box = plot.getBoundingClientRect();
    const left = box.left + plot.clientLeft, top = box.top + plot.clientTop;
    const middle = el => { const r = el.getBoundingClientRect();
      return [(r.left + r.width / 2 - left) / plot.clientWidth, r.top + r.height / 2 - top]; };
    return {
      height: plot.clientHeight,
      short: document.querySelector('.fin-panel').getBoundingClientRect().left - box.right,
      dots: [...plot.querySelectorAll('.fin-dot')].map(middle),
      lines: Object.fromEntries([...plot.querySelectorAll('.fin-grid')]
        .filter(line => line.innerText).map(line => [line.innerText, middle(line)[1]])),
    }; }"""


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_a_dot_is_drawn_in_its_turn_and_as_high_as_the_field_it_beat(chromium, width):
    # Worked by hand. Four events, oldest first: 1st of 9, 5th of 9, 9th of 9 and a
    # deck with no finish. Each dot is in the middle of its quarter of the axis. The
    # winner sits on the line named 1st and the last on the line named Last, both
    # inside the plot; 5th of 9 beat half the field and is on the line half way
    # between them; the deck with no finish is on its own row, under the axis.
    record = [_finish(3, None, 9), _finish(2, 9, 9), _finish(1, 5, 9), _finish(0, 1, 9)]
    with _finishes_of(chromium, record, width) as page:
        read = page.evaluate(_PLOTTED)

    first, mid, last, none = (
        read["lines"][name] for name in ("1st", "Mid field", "Last", "No finish"))
    assert 0 < first < mid < last < read["height"] < none
    assert mid == pytest.approx((first + last) / 2, abs=1)
    assert [x for x, _ in read["dots"]] == pytest.approx([0.125, 0.375, 0.625, 0.875], abs=0.005)
    assert [down for _, down in read["dots"]] == pytest.approx([first, mid, last, none], abs=1.5)
    # Four events take the plot's whole side of the card, up to the panel beside it
    # (the owner's look of 2026-12-13): capped by its dots it sat in a third of it.
    if width == "desktop":
        assert 0 < read["short"] < 40


def test_a_dot_is_a_button_named_with_its_event_and_finish_and_a_click_selects_it(chromium):
    # The mark's legend is under the facts on show only while they carry the mark:
    # here the oldest event's place is one this project worked out.
    mark = numfmt.IMPUTED_MARK
    record = [_finish(2, 4, 20), _finish(1, 7, 31),
              _finish(0, 3, 24, placement_imputed="title")]
    with _finishes_of(chromium, record) as page:
        card = page.locator(".insight-card").first
        opened = _assert_selected(card, 2, 3)
        page.get_by_role("button", name="Event 1, 7 / 31").click()
        middle = _assert_selected(card, 1, 3)
        page.get_by_role("button", name=f"Event 0, 3{mark} / 24").click()
        oldest = _assert_selected(card, 0, 3)
        said = card.locator(".fin-facts").locator("visible=true").inner_text()

    assert (opened["events"], middle["events"], oldest["events"]) == (
        ["Event 2"], ["Event 1"], ["Event 0"])
    assert (opened["legends"], middle["legends"], oldest["legends"]) == (0, 0, 1)
    assert f"3{mark} / 24" in said and "a number this project worked out" in said


# The selected dot as drawn: whether its own middle and the point 6.5px over it are
# its own, the fill of the dot and of the part that draws a diamond, which of the
# two the selection's ring is drawn round, and how wide the key's diamond stands.
# Read once the ring has come in: a button eases into its shadow.
_SHAPE = """async card => {
    const dot = card.querySelector('.fin-dot.picked'), box = dot.getBoundingClientRect();
    await Promise.all(dot.getAnimations().map(running => running.finished));
    const x = box.left + box.width / 2, y = box.top + box.height / 2;
    const key = card.querySelector('.key-dot.major');
    return {
      middle: document.elementFromPoint(x, y) === dot,
      over: document.elementFromPoint(x, y - 6.5) === dot,
      fill: getComputedStyle(dot).backgroundColor,
      part: getComputedStyle(dot, '::before').backgroundColor,
      ring: getComputedStyle(dot).boxShadow,
      turned: getComputedStyle(dot, '::before').boxShadow,
      key: key.getBoundingClientRect().width,
    }; }"""


def test_a_major_event_is_drawn_as_a_diamond_in_its_archetypes_colour(chromium):
    # An 11px dot reaches 5.5px from its middle and the same square on its corner
    # 7.4px (7.8px less its rounded tip), so the point 6.5px over the middle is the
    # diamond's and not the round dot's. Read on the selected dot, which has no
    # wider area for a pointer. The selection's ring, in the text ink, goes round
    # the shape that is drawn: the dot, or the turned part of a diamond. The key's
    # 8px swatch, turned the same way, stands 11.3px wide.
    hue, clear = _rgb(palette.CATEGORICAL[0]), "rgba(0, 0, 0, 0)"
    record = [_finish(3, 2, 11), _finish(2, 5, 11), _finish(1, 2, 11), _finish(0, 5, 11)]
    with _finishes_of(chromium, record, majors=frozenset({"Event 0", "Event 2"})) as page:
        card = page.locator(".insight-card").first
        drawn = []
        for at in range(4):
            card.locator(".fin-dot").nth(at).click()
            _assert_selected(card, at, 4)
            drawn.append(card.evaluate(_SHAPE))
        key = card.locator(".fin-key").inner_text()

    assert all(dot["middle"] for dot in drawn)
    assert [dot["over"] for dot in drawn] == [True, False, True, False]
    assert [(dot["fill"], dot["part"]) for dot in drawn] == [
        (clear, hue), (hue, clear), (clear, hue), (hue, clear)]
    ink = _rgb(TOKENS["text"])
    for dot, diamond in zip(drawn, [True, False, True, False]):
        round_it, turned = (dot["turned"], dot["ring"]) if diamond else (
            dot["ring"], dot["turned"])
        assert ink in round_it and turned == "none", dot
    assert drawn[0]["key"] == pytest.approx(11.3, abs=0.2)
    assert "Major event (2)" in key


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_the_steps_walk_the_longest_real_record_from_newest_to_oldest_and_back(
    chromium, record, width
):
    # The longest record there is, at 1440px and at 390px, where its dots stand
    # closer than a finger is wide and the steps are how each event is reached.
    pilot, events = _pilot_with()
    other, fewer = _pilot_with(33)
    page = _loaded(chromium, record, width)
    try:
        shots.tab(page, "Pilots")
        shots.pick(page, "Pilot", pilot)
        card = _card_titled(page, "Finishes")
        card.wait_for(timeout=30_000)
        press = (lambda target: target.tap()) if width == "phone" else (
            lambda target: target.click())
        older = card.get_by_role("button", name="Older")
        newer = card.get_by_role("button", name="Newer")

        # It opens on the newest event.
        _assert_selected(card, events - 1, events)
        # A dot selects its event: the first one that its own middle answers for,
        # since on a phone a few of this many lie under a later dot. The plot is
        # brought on screen to be asked: on a phone it starts under the head's
        # boxes, below the first screen (issue #412).
        card.locator(".fin-plot").scroll_into_view_if_needed()
        own = card.evaluate(
            """card => [...card.querySelectorAll('.fin-dot')].map(dot => {
                 const box = dot.getBoundingClientRect();
                 return document.elementFromPoint(
                   box.left + box.width / 2, box.top + box.height / 2) === dot; })""")
        clear = own.index(True)
        assert clear < events - 1
        # At 1440px no dot of the 61 lies under another, so each answers at its own
        # middle: the wider area a pointer is given is under every dot, not over it.
        assert width == "phone" or all(own)
        press(card.locator(".fin-dot").nth(clear))
        _assert_selected(card, clear, events)
        # Newer, back to the newest; then Older to the oldest, and Newer back again.
        for at in range(clear + 1, events):
            press(newer)
            _assert_selected(card, at, events)
        for at in range(events - 2, -1, -1):
            press(older)
            _assert_selected(card, at, events)
        for at in range(1, events):
            press(newer)
            _assert_selected(card, at, events)

        # Another pilot's card opens on its own newest event, whatever was selected
        # on the card it is drawn over: here an event both records are long enough
        # to hold, so the two cards differ in nothing but what the reader selected.
        press(card.locator(".fin-dot").nth(clear))
        _assert_selected(card, clear, events)
        shots.pick(page, "Pilot", other)
        page.wait_for_function(
            "count => [...document.querySelectorAll('.fin-dot')]"
            ".filter(dot => dot.getBoundingClientRect().height > 0).length === count",
            arg=fewer, timeout=30_000)
        _assert_selected(card, fewer - 1, fewer)
        assert _sideways_scroll(page) <= 0
    finally:
        page.close()


def test_a_finishes_archetype_and_its_decklist_each_open_on_the_real_record(
    chromium, record
):
    # The card names an archetype per event and links its list. No archetype of the
    # suite's snapshot has a page (none has the events for a finishes line), so this
    # is the real record's. The archetype is opened alone, whatever it was last
    # compared with, and the list opens beside the app, not over it.
    page = _loaded(chromium, record)
    try:
        page.context.route("https://moxfield.com/**",
                           lambda route: route.fulfill(body="a decklist"))
        shots.tab(page, "Archetypes")
        shots.pick(page, "Archetype", shots.ARCHETYPE)
        shots.pick(page, "Second archetype (optional)", shots.ARCHETYPE_B)
        shots.tab(page, "Pilots")
        shots.pick(page, "Pilot", _pilot_with(33)[0])
        card = _card_titled(page, "Finishes")
        card.wait_for(timeout=30_000)
        address = _marked(page)
        on_show = card.locator(".fin-facts").locator("visible=true")

        deck = on_show.get_attribute("data-deck")
        with page.expect_popup() as beside:
            on_show.get_by_role("link", name="Open").click()
        assert beside.value.url == f"https://moxfield.com/decks/{deck}"
        beside.value.close()

        # The newest event whose archetype has a page: a thin one is named in text.
        name = on_show.locator("a[data-opens=archetype]")
        for _ in range(33):
            if name.count():
                break
            card.get_by_role("button", name="Older").click()
        archetype = name.inner_text()
        name.click()

        _assert_opened(page, "Archetypes", archetype, address)
        _card_titled(page, "Finishes over time").wait_for(timeout=30_000)
        assert shots.field(page, "Archetype").input_value().startswith(archetype + " (")
        assert shots.field(page, "Second archetype (optional)").input_value() == ""
        assert _name_of(page.locator("#archetype-page .page-name").locator(
            "visible=true")) == archetype
    finally:
        page.close()


# --- Two pilots' head-to-head (issue #422) ---


def _meetings(*places: tuple[int | None, int | None], field: int = 9,
              majors: frozenset[str] = frozenset()) -> tuple[list[PilotDeck], list[PilotDeck]]:
    """Two pilots' records over the same events, a week apart, newest first as a
    record is read: each of ``places`` is one event, oldest first, the first pilot's
    place there and then the second's, in a field of ``field``."""
    def record(side: int) -> list[PilotDeck]:
        return [_finish(i, pair[side], field, deck_id=f"{'ab'[side]}{i}",
                        archetype="Grixis" if side == 0 else "Lands")
                for i, pair in enumerate(places)][::-1]
    return record(0), record(1)


_FIRST, _SECOND = ("ann", "Ann Q"), ("bob", "Bob R")


@contextmanager
def _head_to_head_of(chromium, records, width: str = "desktop", boxes=None,
                     pilots=(_FIRST, _SECOND)):
    """A page holding a head-to-head's head and cards, built and scripted as the app
    builds them, over ``records`` (from :func:`_meetings`): the Finishes card and,
    from three shared events, the running count's (#433)."""
    boxes = boxes or (_leaderboard_box(_standing(4, 2, 9, majors=12), 169, (12, 3)),
                      _leaderboard_box(None, 169, (2, 0)))
    head, card = _head_to_head(pilots, records, boxes)
    count = _running_count_card(_shared_events(records), (pilots[0][1], pilots[1][1]))
    with gr.Blocks() as demo:
        gr.HTML(head, padding=False)
        with gr.Group(elem_classes="insight-card"):
            gr.HTML(card, padding=False, js_on_load=HEAD_TO_HEAD_JS)
        if count:
            with gr.Group(elem_classes="insight-card"):
                gr.HTML(count, padding=False)
    _, url, _ = demo.launch(prevent_thread_lock=True, **launch_kwargs())
    tab = chromium.new_page(**shots.VIEWPORTS[width])
    try:
        tab.goto(url, wait_until="networkidle")
        tab.locator(".fin-dot, .fin-facts").first.wait_for(state="attached", timeout=30_000)
        yield tab
    finally:
        tab.close()
        demo.close()


# Each dot's middle across the page and down it, its fill and its event, and which
# dot is drawn at a point a little left and right of each middle.
_PAIR_DOTS = """() => [...document.querySelectorAll('.fin-dot')].map(dot => {
    const r = dot.getBoundingClientRect(), x = r.left + r.width / 2, y = r.top + r.height / 2;
    const unplaced = dot.classList.contains('unplaced'), style = getComputedStyle(dot);
    return {at: Number(dot.dataset.at), x, y,
            fill: unplaced ? style.borderTopColor : style.backgroundColor,
            name: dot.getAttribute('aria-label'),
            left: document.elementFromPoint(x - 2, y) === dot,
            right: document.elementFromPoint(x + 2, y) === dot}; })"""


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_an_events_two_dots_stand_on_one_vertical_line_in_the_pilots_two_hues(chromium, width):
    # Worked by hand: six events, the first pilot ahead, behind, level, close, far
    # and one with no finish of the second's. Each event's two dots share an x to
    # the pixel, the first pilot's in the first hue and the second's in the second.
    # Two finishes level are two halves of one dot, the first pilot's on the left;
    # so are two closer than the dots can part (5th and 6th of 99 are 0.0102 apart).
    # A dot with no finish is a ring, in its pilot's hue as a dot is filled with it.
    places = [(1, 5), (5, 1), (3, 3), (5, 6), (1, 9), (2, None)]
    field = [9, 9, 9, 99, 9, 9]
    a, b = _meetings(*places)
    for record in (a, b):  # each event its own field
        record[:] = [deck if int(deck.event[-1]) != 3 else _finish(
            3, deck.placement, 99, deck_id=deck.deck_id, archetype=deck.archetype)
            for deck in record]
    assert [deck.field_size for deck in a[::-1]] == field
    with _head_to_head_of(chromium, (a, b), width) as page:
        page.locator(".fin-plot").scroll_into_view_if_needed()
        dots = page.evaluate(_PAIR_DOTS)

    hues = [_rgb(palette.CATEGORICAL[0]), _rgb(palette.CATEGORICAL[1])]
    by_event = {at: [dot for dot in dots if dot["at"] == at] for at in range(6)}
    assert all(len(pair) == 2 for pair in by_event.values())
    for at, (first, second) in by_event.items():
        assert abs(first["x"] - second["x"]) <= 1, (at, first, second)
        assert (first["fill"], second["fill"]) == tuple(hues), at
        assert first["name"].startswith("Ann Q at ") and second["name"].startswith("Bob R at ")
    # Whole dots, apart, where the finishes are: the first pilot's above where ahead.
    for at in (0, 1, 4):
        first, second = by_event[at]
        assert first["left"] and first["right"] and second["left"] and second["right"], at
    assert by_event[0][0]["y"] < by_event[0][1]["y"] and by_event[1][0]["y"] > by_event[1][1]["y"]
    # Half dots: the left half the first pilot's, the right half the second's.
    for at in (2, 3):
        first, second = by_event[at]
        assert (first["left"], first["right"], second["left"], second["right"]) == (
            True, False, False, True), at
    # No finish for the second pilot: their dot is on the row under the plot.
    assert by_event[5][1]["y"] > max(dot["y"] for dot in dots if dot["at"] != 5)
    assert by_event[5][1]["name"] == "Bob R at Event 5, no finish"


# What the head-to-head's card has selected: the dots ringed, the facts on show, the
# count between the steps, which step can be taken and where the band stands.
_PAIR_SELECTED = """() => {
    const card = document.querySelector('.finishes');
    const dots = [...card.querySelectorAll('.fin-dot')];
    const picked = dots.filter(dot => dot.classList.contains('picked'));
    const shown = [...card.querySelectorAll('.fin-panel .fin-facts')]
      .filter(facts => facts.getBoundingClientRect().height > 0);
    const [older, newer] = card.querySelectorAll('.fin-step button');
    const band = card.querySelector('.h2h-band').getBoundingClientRect();
    const middle = el => { const r = el.getBoundingClientRect(); return r.left + r.width / 2; };
    return {
      picked: [...new Set(picked.map(dot => Number(dot.dataset.at)))],
      ringed: picked.length,
      shown: shown.map(facts => Number(facts.dataset.at)),
      said: shown.map(facts => facts.innerText),
      decklists: shown.flatMap(facts => [...facts.querySelectorAll('a[href^="https://moxfield"]')]
        .map(link => link.getAttribute('href'))),
      at: card.querySelector('.fin-at').innerText,
      older: !older.disabled, newer: !newer.disabled,
      band: middle(card.querySelector('.h2h-band')), width: band.width,
      dot: picked.length ? middle(picked[0]) : null,
    }; }"""


def _assert_pair_selected(page, at: int, events: int) -> dict:
    """The card has its event number ``at`` (oldest 0) selected in every place: its
    two dots, the facts on show, the count, the steps and the band."""
    read = page.evaluate(_PAIR_SELECTED)
    assert (read["picked"], read["ringed"], read["shown"]) == ([at], 2, [at]), read
    assert read["at"] == f"{at + 1} of {events}", read
    assert (read["older"], read["newer"]) == (at > 0, at < events - 1), read
    assert abs(read["band"] - read["dot"]) <= 1, read
    return read


def test_the_card_opens_on_the_newest_shared_event_and_a_dot_or_a_step_selects_another(
    chromium
):
    a, b = _meetings((1, 4), (6, 2), (3, None), (2, 5))
    with _head_to_head_of(chromium, (a, b)) as page:
        opened = _assert_pair_selected(page, 3, 4)
        page.get_by_role("button", name="Older").click()
        stepped = _assert_pair_selected(page, 2, 4)
        page.get_by_role("button", name="Bob R at Event 0, 4 / 9").click()
        clicked = _assert_pair_selected(page, 0, 4)
        page.get_by_role("button", name="Ann Q at Event 1, 6 / 9").click()
        _assert_pair_selected(page, 1, 4)

    # The panel names the event and, under each pilot, their archetype, finish and list.
    said = opened["said"][0]
    assert said.startswith("Event 3\nRegistered ")
    assert said.index("Ann Q") < said.index("Grixis") < said.index("2 / 9") < said.index(
        "Bob R") < said.index("Lands") < said.index("5 / 9")
    assert opened["decklists"] == ["https://moxfield.com/decks/a3",
                                   "https://moxfield.com/decks/b3"]
    assert "No finish on record" in stepped["said"][0]
    assert stepped["decklists"] == ["https://moxfield.com/decks/a2",
                                    "https://moxfield.com/decks/b2"]
    assert clicked["said"][0].startswith("Event 0\n")


# Each box of the head: where it stands, where the line its track is on stands, and
# each line of text in it that wraps (it is taller than it is set on one line) or
# runs past the box.
_HEAD_BOXES = """() => [...document.querySelectorAll('.h2h-head .tile')].map(box => {
    const r = box.getBoundingClientRect();
    const track = box.querySelector('.lb-track, .lb-short').getBoundingClientRect();
    const lines = [...box.querySelectorAll('.h2h-about, .tile-label, .lb-rank, .lb-track, .lb-short')];
    const wrapped = lines.filter(line => {
      const set = line.getBoundingClientRect().height;
      line.style.whiteSpace = 'nowrap';
      const one = line.getBoundingClientRect().height;
      line.style.whiteSpace = '';
      return set > one + 1; }).map(line => line.innerText);
    const out = lines.filter(line => {
      const l = line.getBoundingClientRect();
      return line.scrollWidth > line.clientWidth + 1 || l.right > r.right + 0.5
        || l.left < r.left - 0.5; }).map(line => line.innerText);
    return {top: r.top, bottom: r.bottom, left: r.left, height: r.height,
            track: track.top + track.height / 2, wrapped, out}; })"""


@pytest.mark.parametrize("boxes, wide", [((1440, 900), True), ((1100, 900), True),
                                          ((1001, 900), True), ((999, 900), False),
                                          ((390, 844), False)])
def test_the_heads_three_boxes_stand_in_one_row_of_one_height_or_one_under_another(
    chromium, boxes, wide
):
    # The owner's look at the prototype: one row of three, built alike, at every
    # width where the three fit (down to 1001px), and one under another below. No
    # line of any box runs out of it, under names as long as the longest pair the
    # record gives a middle box: 16 and 12 letters, of the 29,065 pairs sharing
    # three events or more on 2026-12-14 (the median pair is 15 together). Nothing
    # wraps but the middle box's label, which names both pilots: it holds 28 letters
    # of names at 1440px, 20 at 1100px and 16 at 1001px, so a quarter of the pairs
    # take two lines at 1001px, and the owner ruled on 2026-12-14 that it may wrap
    # rather than lose its wording. The boxes keep one height and their tracks one
    # line whether it wraps or not.
    a, b = _meetings((1, 4), (6, 2), (3, None), (2, 5))
    width = "phone" if boxes[0] == 390 else "desktop"
    long = (("ann", "Annabel Q-Lowe X"), ("bob", "BobbyRiverso"))
    assert [len(label) for _, label in long] == [16, 12]
    with _head_to_head_of(chromium, (a, b), width, pilots=long) as page:
        page.set_viewport_size({"width": boxes[0], "height": boxes[1]})
        page.wait_for_timeout(300)
        drawn = page.evaluate(_HEAD_BOXES)
        sideways = _sideways_scroll(page)

    assert len(drawn) == 3 and sideways <= 0
    assert [box["out"] for box in drawn] == [[], [], []], drawn
    if wide:
        label = "ANNABEL Q-LOWE X FINISHED AHEAD OF BOBBYRIVERSO"
        allowed = [] if boxes[0] == 1440 else [label]
        assert [box["wrapped"] for box in drawn] == [[], allowed, []] or [
            box["wrapped"] for box in drawn] == [[], [], []], drawn
        assert len({round(box["top"]) for box in drawn}) == 1, drawn
        assert max(box["height"] for box in drawn) - min(box["height"] for box in drawn) <= 1
        assert max(box["track"] for box in drawn) - min(box["track"] for box in drawn) <= 1
        assert drawn[0]["left"] < drawn[1]["left"] < drawn[2]["left"]
    else:
        assert all(upper["bottom"] <= lower["top"] for upper, lower in zip(drawn, drawn[1:]))


# The running count's plot read off the page: its frame, the line's box, each name's
# box and text, and each year's name with its middle as a share of its plot's width,
# beside the Finishes chart's years read the same way.
_COUNT_DRAWN = """() => {
    const box = el => { const r = el.getBoundingClientRect();
      return {left: r.left, right: r.right, top: r.top, bottom: r.bottom}; };
    const years = (chart, plot) => { const p = plot.getBoundingClientRect();
      return [...chart.querySelectorAll('.fin-year')].map(year => { const r = year.getBoundingClientRect();
        return [year.innerText, (r.left + r.width / 2 - p.left) / p.width]; }); };
    const count = document.querySelector('.count-chart'), plot = count.querySelector('.count-plot');
    const finishes = document.querySelector('.fin-chart');
    return {plot: box(plot), line: box(count.querySelector('.count-line')),
            names: [...count.querySelectorAll('.count-who')].map(name => (
              {text: name.innerText, ...box(name)})),
            years: years(count, plot),
            finishes: years(finishes, finishes.querySelector('.fin-plot'))}; }"""


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_the_running_count_names_its_pilots_in_its_right_corners_clear_of_the_line(
        chromium, width):
    # Issue #433, worked by hand: sixty events a week apart from New Year 2025, the
    # first pilot behind at each of the first thirty and ahead at each after, so the
    # line falls to 30 behind and climbs back to level: it fills the plot's data top
    # to foot. 2025 holds 53 of the events and 2026 seven, each named under its run.
    places = [(2, 1)] * 30 + [(1, 2)] * 30
    long = (("ann", "Annabel Q-Lowe X"), ("bob", "BobbyRiverso"))
    with _head_to_head_of(chromium, _meetings(*places), width, pilots=long) as page:
        page.locator(".count-plot").scroll_into_view_if_needed()
        drawn = page.evaluate(_COUNT_DRAWN)
        sideways = _sideways_scroll(page)

    plot, line = drawn["plot"], drawn["line"]
    first, second = drawn["names"]
    assert first["text"] == "Annabel Q-Lowe X ahead" and second["text"] == "BobbyRiverso ahead"
    # Top right and bottom right, inside the plot.
    assert first["top"] - plot["top"] < 12 and plot["bottom"] - second["bottom"] < 12
    for name in (first, second):
        assert plot["right"] - name["right"] < 16 and name["left"] > plot["left"], name
        # Never on the line: the line keeps to the band between the two names.
        assert name["bottom"] <= line["top"] or name["top"] >= line["bottom"], (name, line)
    assert first["bottom"] <= line["top"] and second["top"] >= line["bottom"]
    # The line reaches from level to 30 behind: the data's top half is empty.
    assert line["bottom"] - line["top"] > (plot["bottom"] - plot["top"] - 60) / 2 - 2
    # The years where the Finishes chart has them, at the same share of the plot.
    assert [name for name, _ in drawn["years"]] == ["2025", "2026"]
    assert [name for name, _ in drawn["finishes"]] == ["2025", "2026"]
    for (_, at), (_, there) in zip(drawn["years"], drawn["finishes"]):
        assert abs(at - there) < 0.005, drawn
    assert sideways <= 0


def _most_met_pair() -> tuple[str, str, int]:
    """The two pilots of the real record who share the most events, as the picker
    names them, and how many they share. Picked by count, never by name."""
    conn = open_for_reading(artifact_path())
    entered: dict[str, set[str]] = {}
    for pilot, event in rows(conn.execute(
            "MATCH (p:Pilot)<-[:PILOTED_BY]-(:Deck)-[:PLAYED_AT]->(e:Event) "
            "RETURN DISTINCT p.pilot, e.event")):
        entered.setdefault(pilot, set()).add(event)
    met = Counter()
    by_event: dict[str, list[str]] = {}
    for pilot, events in entered.items():
        for event in events:
            by_event.setdefault(event, []).append(pilot)
    for pilots in by_event.values():
        for i, first in enumerate(sorted(pilots)):
            for second in sorted(pilots)[i + 1:]:
                met[first, second] += 1
    (first, second), shared = min(met.items(), key=lambda pair: (-pair[1], pair[0]))
    label = {key: label for label, key in _distinguish(pilot_catalogue(conn))}
    return label[first], label[second], shared


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_the_steps_walk_the_longest_head_to_head_on_the_real_record(chromium, record, width):
    # The pair who met most, at 1440px and at 390px, where a dot is tapped. Their two
    # dots of an event on one line to the pixel, the card opening on the newest, and
    # each step walking one event to the end, where it stops.
    first, second, events = _most_met_pair()
    page = _loaded(chromium, record, width)
    try:
        shots.tab(page, "Pilots")
        shots.chip(page, "View", "Head-to-head")
        shots.pick(page, "Pilot", first)
        shots.pick(page, "Second pilot (required)", second)
        shots.draw(page, settle=1000)
        card = _card_titled(page, "Finishes at shared events")
        card.wait_for(timeout=30_000)
        press = (lambda target: target.tap()) if width == "phone" else (
            lambda target: target.click())
        older = card.get_by_role("button", name="Older")
        newer = card.get_by_role("button", name="Newer")

        _assert_pair_selected(page, events - 1, events)
        card.locator(".fin-plot").scroll_into_view_if_needed()
        dots = page.evaluate(_PAIR_DOTS)
        for at in range(events):
            pair = [dot["x"] for dot in dots if dot["at"] == at]
            assert len(pair) == 2 and abs(pair[0] - pair[1]) <= 1, (at, pair)
        # A dot of its own, one no later dot lies over, selects its event.
        clear = next(i for i, dot in enumerate(dots)
                     if dot["left"] and dot["right"] and dot["at"] < events - 1)
        press(card.locator(".fin-dot").nth(clear))
        _assert_pair_selected(page, dots[clear]["at"], events)
        for at in range(dots[clear]["at"] + 1, events):
            press(newer)
            _assert_pair_selected(page, at, events)
        for at in range(events - 2, -1, -1):
            press(older)
            _assert_pair_selected(page, at, events)
        assert _sideways_scroll(page) <= 0
    finally:
        page.close()


# The head-to-head as drawn: the subject line, the head, its boxes and each card on
# show in the view, in the order they stand, each with its box.
_PAIR_STACK = """() => {
    const view = document.querySelector('#pilot-head-to-head');
    const box = el => { const r = el.getBoundingClientRect();
      return {left: r.left, right: r.right, top: r.top, bottom: r.bottom}; };
    const shown = el => el.getBoundingClientRect().height > 0;
    return {
      subject: box(view.querySelector('.subject-line')),
      head: box(view.querySelector('.h2h-head')),
      boxes: [...view.querySelectorAll('.h2h-head .tile')].map(box),
      cards: [...view.querySelectorAll('.results-stack .insight-card')]
        .filter(card => shown(card) && !card.parentElement.closest('.insight-card'))
        .map(card => ({title: card.querySelector('.t-result-title').innerText, ...box(card)})),
    }; }"""


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_a_pair_is_its_head_its_finishes_then_its_running_count_held_apart(
        chromium, record, width):
    # Issue #433 on the pair who met most: the subject line, the head, the Finishes
    # card and the running count's, and nothing else. The head's boxes are 16px apart
    # (12px before) side by side or stacked, and the head 20px over the Finishes card
    # (1px before), as the Community page holds its boxes; 1px of Gradio's gap allowed.
    first, second, _ = _most_met_pair()
    page = _loaded(chromium, record, width)
    try:
        shots.tab(page, "Pilots")
        shots.chip(page, "View", "Head-to-head")
        shots.pick(page, "Pilot", first)
        shots.pick(page, "Second pilot (required)", second)
        shots.draw(page, settle=1000)
        _card_titled(page, "Running count at shared events").wait_for(timeout=30_000)
        drawn = page.evaluate(_PAIR_STACK)
        sideways = _sideways_scroll(page)
    finally:
        page.close()

    assert [card["title"] for card in drawn["cards"]] == [
        "Finishes at shared events", "Running count at shared events"]
    assert drawn["subject"]["bottom"] <= drawn["head"]["top"]
    finishes, count = drawn["cards"]
    assert finishes["bottom"] <= count["top"]
    assert 20 <= finishes["top"] - drawn["head"]["bottom"] <= 21, drawn
    boxes = drawn["boxes"]
    assert len(boxes) == 3
    gaps = ([b["left"] - a["right"] for a, b in zip(boxes, boxes[1:])] if width == "desktop"
            else [b["top"] - a["bottom"] for a, b in zip(boxes, boxes[1:])])
    assert all(abs(gap - 16) <= 0.5 for gap in gaps), (gaps, boxes)
    assert sideways <= 0


# The landscape's names (#337). Plotly prints a name beside every dot and has no way
# to keep two of them apart, so the page decides which are drawn. What a reader gets
# is a matter of pixels (how wide a name is set, where its dot lands at this width),
# so it is read off the rendered chart: each name's box, each dot's, and the chart's
# own frame.
_LANDSCAPE_NAMES = """() => {
  const chart = document.querySelector('#landscape-result .js-plotly-plot');
  const main = selector => [...chart.querySelectorAll(selector)]
    .filter(el => !el.closest('.rangeslider-container'));
  const box = el => { const b = el.getBoundingClientRect();
    return {left: b.left, right: b.right, top: b.top, bottom: b.bottom}; };
  const shown = el => { const style = getComputedStyle(el);
    return style.display !== 'none' && style.visibility !== 'hidden'; };
  const frame = box(chart);
  frame.right = Math.min(frame.right, document.documentElement.clientWidth);
  return {
    frame,
    names: main('.scatterlayer .textpoint text').map(text => (
      {name: text.textContent, drawn: shown(text) && shown(text.parentElement),
       box: box(text)})),
    dots: main('.scatterlayer .points path.point').filter(shown).map(box),
  };
}"""


def _crowd(*rows: tuple) -> list[LandscapeCell]:
    """Landscape cells from ``(name, decks of a thousand, finish[, events])``, with a
    bar a tenth either side. A dot is sized by its events, eight unless a row says."""
    return [
        LandscapeCell(tag=name.lower(), archetype=name, year=2026, n=decks,
                      share=decks / 1000, year_total=1000, year_events=10,
                      mean_norm=1 - finish, events=events[0] if events else 8,
                      scored=decks, mean_low=1 - finish - 0.1,
                      mean_high=1 - finish + 0.1)
        for name, decks, finish, *events in rows
    ]


@contextmanager
def _landscape_of(chromium, cells: list[LandscapeCell], width: str = "desktop"):
    """A page holding the landscape of ``cells`` in the card the app draws it in,
    with the page script the app loads, at one of the three widths."""
    with gr.Blocks() as demo:
        with gr.Group(elem_classes="insight-card", elem_id="landscape-result"):
            gr.Plot(value=_landscape_figure(cells))
        demo.load(fn=None, js=_LANDSCAPE_NAMES_JS)
    _, url, _ = demo.launch(prevent_thread_lock=True, **launch_kwargs())
    tab = chromium.new_page(**shots.VIEWPORTS[width])
    try:
        tab.goto(url, wait_until="networkidle")
        tab.locator("#landscape-result .scatterlayer .textpoint").first.wait_for(
            state="attached", timeout=30_000)
        tab.wait_for_timeout(1000)
        yield tab
    finally:
        tab.close()
        demo.close()


def _overlap(a: dict, b: dict) -> bool:
    return (a["left"] < b["right"] and b["left"] < a["right"]
            and a["top"] < b["bottom"] and b["top"] < a["bottom"])


def _drawn(read: dict) -> list[str]:
    return [name["name"] for name in read["names"] if name["drawn"]]


def _assert_every_drawn_name_is_legible(read: dict, where: str = "") -> None:
    """No drawn name runs past the chart, into another name, or over a dot that is
    not its own. A name sits beside its own dot, so no dot's box reaches it."""
    drawn = [name for name in read["names"] if name["drawn"]]
    frame = read["frame"]
    cut = [name["name"] for name in drawn
           if name["box"]["left"] < frame["left"] or name["box"]["right"] > frame["right"]
           or name["box"]["top"] < frame["top"] or name["box"]["bottom"] > frame["bottom"]]
    assert not cut, f"{where}: cut off at the chart's edge: {cut}"
    stacked = [(a["name"], b["name"]) for i, a in enumerate(drawn) for b in drawn[i + 1:]
               if _overlap(a["box"], b["box"])]
    assert not stacked, f"{where}: printed over each other: {stacked}"
    on_a_dot = [name["name"] for name in drawn
                if any(_overlap(name["box"], dot) for dot in read["dots"])]
    assert not on_a_dot, f"{where}: printed over another archetype's dot: {on_a_dot}"


def test_a_name_that_would_run_off_the_plot_is_set_on_the_other_side_of_its_dot(chromium):
    # Issue #337: at 390px the most played archetype of 2026 sits against the right
    # edge and its name, set to the right of its dot, was cut off there. The dot at
    # the edge is the most played one by construction, so it is the last name a
    # reader should lose: it moves to the left of its dot.
    cells = _crowd(("Grixis Control", 300, 0.55), ("Lands", 100, 0.45), ("Storm", 50, 0.6))
    with _landscape_of(chromium, cells, "phone") as page:
        read = page.evaluate(_LANDSCAPE_NAMES)

    assert _drawn(read) == ["Grixis Control", "Lands", "Storm"]
    _assert_every_drawn_name_is_legible(read)


def test_two_names_wanting_one_spot_leave_it_to_the_more_played_archetype(chromium):
    # Two archetypes a hundredth of a finish and a tenth of a point of share apart,
    # against the left edge of a phone: neither name fits to the left of its dot,
    # and to the right the two land on one spot, 12px apart. One name is drawn
    # there, the more played archetype's, whichever the chart was handed first.
    cells = _crowd(("Rakdos Eclipse", 19, 0.5), ("Grixis", 300, 0.6),
                   ("Selesnya Lands", 20, 0.511))
    with _landscape_of(chromium, cells, "phone") as page:
        read = page.evaluate(_LANDSCAPE_NAMES)

    assert _drawn(read) == ["Grixis", "Selesnya Lands"]
    _assert_every_drawn_name_is_legible(read)


def _hovered(page, index: int, *, tap: bool = False) -> str:
    """What the chart says with the pointer on the middle of its dot number
    ``index``, counted as the chart was handed them, or with a finger put there."""
    point = page.locator(
        "#landscape-result .cartesianlayer .scatterlayer path.point").nth(index)
    point.scroll_into_view_if_needed()
    dot = point.bounding_box()
    x, y = dot["x"] + dot["width"] / 2, dot["y"] + dot["height"] / 2
    if tap:
        page.touchscreen.tap(x, y)
    else:
        # Moved onto the dot rather than placed on it: the library answers movement.
        page.mouse.move(x - 40, y - 40)
        page.mouse.move(x, y, steps=5)
    said = page.locator("#landscape-result .hoverlayer .hovertext")
    said.wait_for()
    # The library answers a few times a second, and on the way in the pointer
    # crosses whatever lies round the dot: the answer read is the one it rests on.
    page.wait_for_timeout(300)
    return said.text_content()


# Three archetypes in a row on one finish, a point of share apart, and a fourth far
# to the right that sets the axis. The middle one's name fits on neither side of
# its dot: each side is another archetype's dot.
_ROW = _crowd(("Grixis", 400, 0.6), ("Oracle", 200, 0.5), ("Blue Moon", 190, 0.5),
              ("Walks", 180, 0.5))
# The same row with two more archetypes on the middle one's share, a fiftieth of a
# finish above and below it: 23px on a desktop, where a dot is 9px round, so the
# middle one's name fits on no side of its dot.
_BOXED = [*_ROW, *_crowd(("Death", 190, 0.52), ("Storm", 190, 0.48))]


@pytest.mark.parametrize("dot_above", [False, True])
def test_a_name_with_another_dot_on_both_sides_is_set_above_or_below_its_dot(
    chromium, dot_above
):
    # Issue #382: on a phone the 2025 field left to the hover every name its two
    # sides could not hold, though there was room above or below the dot for two
    # more names in every year. A name whose sides are both taken is set above its
    # dot, centred on it, or below it where another archetype's dot is above.
    cells = [*_ROW, *_crowd(("Death", 190, 0.52))] if dot_above else _ROW
    with _landscape_of(chromium, cells) as page:
        read = page.evaluate(_LANDSCAPE_NAMES)

    assert "Blue Moon" in _drawn(read)
    _assert_every_drawn_name_is_legible(read)
    name, dot = read["names"][2]["box"], read["dots"][2]
    if dot_above:
        assert name["top"] >= dot["bottom"]
    else:
        assert name["bottom"] <= dot["top"]
    assert (name["left"] + name["right"]) / 2 == pytest.approx(
        (dot["left"] + dot["right"]) / 2, abs=1)


def test_a_name_with_another_dot_on_every_side_is_left_to_the_hover(chromium):
    # A name printed across a neighbour's ring reads as neither archetype's. It is
    # not drawn, and its dot still says whose it is under the pointer.
    with _landscape_of(chromium, _BOXED) as page:
        read = page.evaluate(_LANDSCAPE_NAMES)
        said = _hovered(page, 2)

    assert _drawn(read) == ["Grixis", "Oracle", "Walks", "Death", "Storm"]
    _assert_every_drawn_name_is_legible(read)
    assert said.startswith("Blue Moon · share 19%")


def _drag_the_filter(page, handle: str, to: float) -> None:
    """Drag one handle of the share range filter, ``min`` or ``max``, to a point
    along its band, 0 its left end and 1 its right."""
    spot = page.evaluate(
        """(handle) => { const card = document.querySelector('#landscape-result');
             const grab = card.querySelector(`.rangeslider-grabarea-${handle}`)
               .getBoundingClientRect();
             const band = card.querySelector('.rangeslider-bg').getBoundingClientRect();
             return {x: grab.left + grab.width / 2, y: grab.top + grab.height / 2,
                     left: band.left, width: band.width}; }""", handle)
    page.mouse.move(spot["x"], spot["y"])
    page.mouse.down()
    page.mouse.move(spot["left"] + spot["width"] * to, spot["y"], steps=10)
    page.mouse.up()
    page.wait_for_timeout(800)


def test_opening_the_crowded_end_with_the_range_filter_brings_its_names_back(chromium):
    # The filter is how a reader opens a crowd (ADR 0013). A name left out for want
    # of room is drawn once the drag has made the room.
    cells = [*_BOXED, *_crowd(("Jund", 390, 0.6))]
    with _landscape_of(chromium, cells) as page:
        before = _drawn(page.evaluate(_LANDSCAPE_NAMES))
        _drag_the_filter(page, "max", 0.6)
        _drag_the_filter(page, "min", 0.3)
        read = page.evaluate(_LANDSCAPE_NAMES)
        stood_in_for = page.evaluate(
            """() => document.querySelector('#landscape-result .js-plotly-plot')
                 .data[0].customdata.map(row => row[row.length - 1])""")

    assert "Blue Moon" not in before
    # Grixis and Jund are off the right of the filtered range, where the chart
    # draws nothing.
    assert _drawn(read) == ["Oracle", "Blue Moon", "Walks", "Death", "Storm"]
    _assert_every_drawn_name_is_legible(read)
    # Two dots the chart no longer draws are not on one spot, and no dot's hover
    # says they are.
    assert stood_in_for == [""] * 7


def _assert_a_plain_strip(strip: dict, words: list[str]) -> None:
    """A range control as the running page draws it is the one strip every chart
    carries (#335, #366): 24px deep, in the neutral ink a reference line is drawn in
    (the design doc's `text-dim`) at whatever strength, never the accent the slab
    wore, and the chart sets no word about filtering or dragging."""
    assert strip["height"] == pytest.approx(24, abs=1)
    neutral = [int(TOKENS["text-dim"][at:at + 2], 16) for at in (1, 3, 5)]
    for colour in (strip["fill"], strip["edge"]):
        assert [int(part) for part in re.findall(r"\d+", colour)[:3]] == neutral
    assert not [word for word in words
                if re.search(r"filter|drag|zoom|slice", word, re.I)]


def test_the_landscapes_range_control_is_drawn_as_the_strip_the_timelines_carry(chromium):
    # AC (#366): one control, one look. The landscape kept a 44px bar in the app's
    # accent with "◀ Share range filter (drag to zoom) ▶" written across it after
    # #335 gave the timelines a plain strip. On the running page it is that strip, held
    # to the same reading the timelines' is.
    with _landscape_of(chromium, _ROW) as page:
        read = page.evaluate(
            """() => { const chart = document.querySelector(
                   '#landscape-result .js-plotly-plot');
                 const strip = chart.querySelector('.rangeslider-bg');
                 return {strip: {height: strip.getBoundingClientRect().height,
                                 fill: getComputedStyle(strip).fill,
                                 edge: getComputedStyle(strip).stroke},
                         words: [...chart.querySelectorAll('text')]
                           .map(text => text.textContent)}; }""")

    _assert_a_plain_strip(read["strip"], read["words"])


def _landscape_years(page) -> list[str]:
    """The years the landscape's selector offers, as it lists them."""
    return page.evaluate(
        """() => [...[...document.querySelectorAll('fieldset')]
             .find(group => group.querySelector('[data-testid=block-info]')
                                 .textContent.trim() === 'Year')
             .querySelectorAll('label')].map(label => label.textContent.trim())""")


def _landscape_read(page, year: str) -> dict:
    """The landscape's names once it has drawn ``year``, and the most played
    archetype of the ones it draws, off the chart's own data."""
    page.wait_for_function(
        """(year) => { const card = document.querySelector('#landscape-result');
             return card.querySelector('.t-fieldstat')?.textContent.includes(year)
                 && card.querySelector('.scatterlayer .textpoint'); }""",
        arg=year, timeout=30_000)
    page.wait_for_timeout(1500)
    read = page.evaluate(_LANDSCAPE_NAMES)
    read["most_played"] = page.evaluate(
        """() => { const dots = document.querySelector(
               '#landscape-result .js-plotly-plot').data[0];
             return dots.text[dots.x.indexOf(Math.max(...dots.x))]; }""")
    return read


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_every_name_the_landscape_draws_is_legible_on_the_real_record(
    chromium, record, width
):
    # Issue #337, measured on 2026-11-17 over the real record: the landscape printed
    # 8 to 21 pairs of names over each other at 390px and 2 to 11 at 1440 and 1920,
    # year by year, and at 390 cut the most played archetype's name off at the right
    # edge in three of the four years. Every year the selector offers, each drawn by
    # picking it, which is how a reader reaches all but the first.
    page = _loaded(chromium, record, width)
    try:
        _card_titled(page, "Metagame landscape").wait_for(timeout=30_000)
        years = _landscape_years(page)
        reads = {years[0]: _landscape_read(page, years[0])}
        for year in years[1:]:
            shots.chip(page, "Year", year)
            reads[year] = _landscape_read(page, year)
    finally:
        page.close()

    assert len(reads) >= 4
    for year, read in reads.items():
        _assert_every_drawn_name_is_legible(read, f"{year} at {width}")
        # The most played archetypes are the ones that keep their names, and the
        # first of them stands clear of the rest by a point of share or more.
        assert read["most_played"] in _drawn(read), f"{year} at {width}"
        # Hiding names that fit would pass the lines above. A loose floor, not the
        # measured counts (7 to 15 of 24 or 25 at 390, 18 to 24 at 1440 and 1920):
        # a quarter of the dots keep a name on a phone and half on a desktop.
        floor = len(read["names"]) / (4 if width == "phone" else 2)
        assert len(_drawn(read)) >= floor, f"{year} at {width}"


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_an_archetype_whose_name_is_not_drawn_gives_it_on_hover_on_the_real_record(
    chromium, record, width
):
    # The names left out are not lost: the pointer on the middle of a dot gets a
    # box with its archetype's name in it, and so does a finger on a phone, where
    # half the names are left out (50 over the four years since #382, against 9 at
    # 1440 and 1920).
    # Every year, at the three widths. In 2024 the dots of Grixis and of Boros
    # Moonshine are 1px apart and the box over the middle of Grixis is Boros
    # Moonshine's, so the one box names both.
    page = _loaded(chromium, record, width)
    said = {}
    try:
        _card_titled(page, "Metagame landscape").wait_for(timeout=30_000)
        assert page.evaluate("() => matchMedia('(hover: none)').matches") == (width == "phone")
        years = _landscape_years(page)
        for year in years:
            if year != years[0]:
                shots.chip(page, "Year", year)
            read = _landscape_read(page, year)
            said[year] = {name["name"]: _hovered(page, index, tap=width == "phone")
                          for index, name in enumerate(read["names"]) if not name["drawn"]}
    finally:
        page.close()

    # Enough names left out that the hover is tried at all: about half the fewest
    # any width leaves out (9), so a shift of a few pixels does not trip it.
    assert sum(len(left_out) for left_out in said.values()) >= 5
    for year, left_out in said.items():
        for name, box in left_out.items():
            assert box.startswith(f"{name} · share ") or re.search(
                rf" · also on this spot: (.+, )?{re.escape(name)}(,|$)", box
            ), f"{name} in {year} at {width}: {box}"


def test_a_dot_that_answers_the_pointer_in_anothers_place_names_both(chromium):
    # Where two dots overlap, the chart library answers for the smaller one. In 2024
    # Grixis and Boros Moonshine have the same share and finishes 0.0007 apart, and
    # Grixis was scored at two more events: its ring is half a pixel wider all
    # round, so the pointer finds Boros Moonshine on all of it but that rim. Here a
    # like pair stands against the left edge of a phone, where one name fits, and the
    # archetype left without one is the one the pointer cannot find. The box that
    # comes up over its dot names it.
    cells = _crowd(("Boros Moonshine", 20, 0.5, 8), ("Grixis Control", 20, 0.5, 9),
                   ("Oracle", 300, 0.6))
    with _landscape_of(chromium, cells, "phone") as page:
        read = page.evaluate(_LANDSCAPE_NAMES)
        over_the_covered_dot = _hovered(page, 1)
        over_a_dot_alone = _hovered(page, 2)

    assert _drawn(read) == ["Boros Moonshine", "Oracle"]
    assert over_the_covered_dot == (
        "Boros Moonshine · share 2% (20 / 1,000 decks) · finish 0.50 "
        "(20 scored at 8 events) · also on this spot: Grixis Control")
    assert over_a_dot_alone == (
        "Oracle · share 30% (300 / 1,000 decks) · finish 0.60 (300 scored at 8 events)")


# The Community page (issue #346): the first tab, and the one the site opens on. Its
# charts are drawn by its own script to the width they are given, so what a reader
# gets is only known on a drawn page.

@contextmanager
def _community_page(chromium, url: str, width: str):
    """The page a visit opens on, at ``width``, once its charts are drawn."""
    page = _loaded(chromium, url, width, on=None)
    try:
        page.locator("circle.cm-event").first.wait_for()
        yield page
    finally:
        page.close()


_COMMUNITY = """() => {
  const page = document.querySelector('#community .community');
  const texts = (selector) => [...page.querySelectorAll(selector)]
    .map(node => node.textContent.replace(/\\s+/g, ' ').trim());
  return {
    open: document.querySelector('[role=tab][aria-selected=true]').textContent.trim(),
    shown: page.getBoundingClientRect().height > 0,
    values: texts('.cm-value'), beneath: texts('.cm-beneath'), key: texts('.cm-key span'),
    dots: page.querySelectorAll('circle.cm-event').length,
    majors: page.querySelectorAll('circle.cm-major').length,
    onDots: texts('[data-chart=events] text.cm-on'),
    ends: texts('[data-chart=pilots] text.cm-ink'),
    months: page.querySelectorAll('path.cm-month').length,
    busiest: texts('[data-chart=months] text.cm-ink'),
    rows: [...page.querySelectorAll('.cm-row')].map(row => ({
      year: row.querySelector('.cm-year').firstChild.textContent,
      parts: [...row.querySelectorAll('.cm-seg')].map(seg => seg.textContent.trim()),
      total: row.querySelector('.cm-total').textContent,
    })),
    note: texts('.cm-note')[0],
  };
}"""


def _community_of(bundle: Path) -> dict:
    return json.loads(figures_path(bundle).read_text())["community"]


def _assert_the_page_shows_the_file(read: dict, held: dict) -> None:
    """``read`` off the drawn page against ``held``, the bundle's own figures."""
    latest = held["years"][-1]
    totals, this_year, largest = held["totals"], held["this_year"], held["largest_field"]
    kinds = ("pilots", "events", "decks", "cards", "archetypes")
    assert read["values"] == [f"{totals[k]:,}" for k in kinds] + [f"{largest['players']:,}"]
    assert read["beneath"][:5] == [f"{this_year[k]:,} in {latest}" for k in kinds]
    assert read["beneath"][5] == (
        f"{largest['major']}, {largest['year']}" if largest["major"] else str(largest["year"]))
    assert read["key"][0].endswith(f"({held['majors']:,})")
    assert read["key"][1] == f"Other events ({held['other_events']:,})"
    # One dot an event, the majors solid, and the busiest month's count on its bar.
    assert read["dots"] == len(held["events"]) == totals["events"]
    assert read["majors"] == held["majors"]
    # A number on a dot is that event's players.
    assert not Counter(read["onDots"]) - Counter(str(e["players"]) for e in held["events"])
    assert read["ends"] == [f"{totals['pilots']:,}"]
    assert read["months"] == len(held["events_by_month"])
    assert read["busiest"] == [str(max(n for _, n in held["events_by_month"]))]
    assert read["rows"] == [
        {"year": str(row["year"]),
         "parts": [f"{n:,}" for n in row["first_played"].values()],
         "total": f"{row['pilots']:,}"}
        for row in held["pilots_by_year"]
    ]
    assert read["note"] == (
        f"{this_year['played_before']:,} of {latest}'s {this_year['pilots']:,} pilots had "
        f"played before. {held['played_every_year']:,} have played every year since "
        f"{held['years'][0]}.")


def test_the_site_opens_on_the_community_page_showing_what_its_figures_file_holds(
    landing, suite_bundle
):
    # AC (#346): Community is the tab a visit opens on, and every number and chart
    # on it is the figures file's, read here off the drawn page.
    read = landing.evaluate(_COMMUNITY)

    assert read["open"] == "Community" and read["shown"]
    _assert_the_page_shows_the_file(read, _community_of(suite_bundle))


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_the_community_page_shows_what_the_real_records_file_holds(chromium, record, width):
    # The same over the real record, at each width: the charts are drawn again for
    # the room they have, and must draw the same record in it.
    with _community_page(chromium, record, width) as page:
        read = page.evaluate(_COMMUNITY)

    held = _community_of(artifact_path())
    assert read["open"] == "Community" and read["shown"]
    _assert_the_page_shows_the_file(read, held)
    # A dot large enough to hold its number shows it, and on a phone none is.
    assert (str(held["largest_field"]["players"]) in read["onDots"]) == (width != "phone")


@pytest.fixture(params=["explorer", "record"])
def served(request) -> tuple[str, dict]:
    """The explorer over the suite's snapshot and over the real record, each with
    the Community figures of the bundle it is over."""
    url = request.getfixturevalue(request.param)
    bundle = (request.getfixturevalue("suite_bundle") if request.param == "explorer"
              else artifact_path())
    return url, _community_of(bundle)


def test_each_doorway_opens_its_tab_at_the_top(landing):
    # AC (#346): a click on a doorway opens the tab it names, from the top, and
    # there is one for each content tab.
    page = landing
    doors = page.locator("#community a.cm-door")
    tabs = doors.evaluate_all("doors => doors.map(door => door.dataset.tab)")
    assert tabs == [tab for tab, _ in community.DOORS]

    for tab in tabs:
        page.get_by_role("tab", name="Community", exact=True).click()
        page.locator(f"#community a.cm-door[data-tab='{tab}']").click()
        page.wait_for_function(
            "tab => document.querySelector('[role=tab][aria-selected=true]')"
            ".textContent.trim() === tab", arg=tab)
        assert page.evaluate("window.scrollY") == 0, tab
        assert page.evaluate(
            "document.querySelector('#community .community')"
            ".getBoundingClientRect().height") == 0, tab


_YEAR_LINES = """() => ['events', 'pilots', 'months'].map(chart =>
  [...document.querySelectorAll(`#community [data-chart=${chart}] line.cm-yearline`)]
    .map(line => [Number(line.dataset.year),
                  Math.round(line.getBoundingClientRect().left * 10) / 10]))"""


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_the_three_charts_draw_their_year_lines_at_the_same_positions(
    chromium, served, width
):
    # AC (#346): the dots, the running count and the months are on one time axis,
    # so a year starts at the same place down the page in all three, at 1440 and at
    # 390. One line for each year on record and one where the last year ends.
    url, held = served
    with _community_page(chromium, url, width) as page:
        events, pilots, months = page.evaluate(_YEAR_LINES)

    assert [year for year, _ in events] == [*held["years"], held["years"][-1] + 1]
    assert events == pilots == months
    assert [x for _, x in events] == sorted({x for _, x in events})


_OVERFLOWING = """() => {
  const page = document.querySelector('#community .community');
  const wide = document.documentElement.clientWidth;
  const out = [];
  for (const node of page.querySelectorAll('*')) {
    if (node.closest('.cm-tip')) continue;
    const box = node.getBoundingClientRect();
    if (!box.width || !box.height) continue;
    if (getComputedStyle(node).visibility === 'hidden') continue;
    if (box.left < -0.5 || box.right > wide + 0.5) {
      out.push(`${node.tagName}.${node.getAttribute('class')} ${box.left}..${box.right}`);
    }
  }
  // A number on a year's bar stays inside its own part of the bar.
  for (const part of page.querySelectorAll('.cm-seg:not(.cm-tight)')) {
    const own = part.getBoundingClientRect();
    const number = part.firstElementChild.getBoundingClientRect();
    if (number.right > own.right + 0.5) out.push(`number past its part: ${part.textContent}`);
  }
  return {out, sideways: document.documentElement.scrollWidth - wide};
}"""


def test_on_a_phone_nothing_on_the_community_page_is_cut_off_or_scrolls_sideways(
    chromium, served
):
    # AC (#346): the page is the first thing a phone visitor sees. At 390px every
    # mark and every word of it is inside the window, a dot at the edge of the
    # record included, and the page does not scroll sideways.
    url, _ = served
    with _community_page(chromium, url, "phone") as page:
        read = page.evaluate(_OVERFLOWING)

    assert read["out"] == []
    assert read["sideways"] <= 0


_TIP = """() => {
  const tip = document.querySelector('#community .cm-tip');
  if (getComputedStyle(tip).display === 'none') return null;
  return [tip.querySelector('b').textContent, tip.lastChild.textContent];
}"""

_MONTH_NAMES = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct",
                "Nov", "Dec"]


def _settled_in_view(page, selector: str):
    """The first ``selector``, scrolled to and left a moment: the page takes a
    mark's box down when it scrolls, and a scroll is reported a frame late."""
    mark = page.locator(selector).first
    mark.scroll_into_view_if_needed()
    page.wait_for_timeout(200)
    return mark


def test_a_dot_a_month_and_a_part_of_a_bar_each_say_their_value_under_the_pointer(
    chromium, served
):
    # AC (#346): hovering each kind of mark shows its value. An event says its
    # players, its name and its year, major or not (issue #340): never a date. The
    # running count says where the line is, and the month under it how many events
    # it holds. A part of a year's bar says its pilots and what share they are.
    url, held = served
    with _community_page(chromium, url, "desktop") as page:
        # The dots are drawn in the record's order. The one hovered is the first
        # that is no major, the kind that went unnamed until issue #340.
        at = next(i for i, event in enumerate(held["events"]) if not event["major"])
        page.locator("circle.cm-event").nth(at).hover()
        dot = page.evaluate(_TIP)

        # Past the last date on record the line stays at its last count.
        pair = _settled_in_view(page, "#community .cm-pair [data-chart=months]")
        box = pair.bounding_box()
        page.mouse.move(box["x"] + box["width"] - 2, box["y"] + box["height"] / 2)
        month = page.evaluate(_TIP)

        _settled_in_view(page, "#community .cm-seg").hover()
        part = page.evaluate(_TIP)

        page.mouse.move(2, 2)
        gone = page.evaluate(_TIP)

    event = held["events"][at]
    assert dot == [f"{event['players']:,} players",
                   f"{event['name']} · {event['date'][:4]}"]
    last_month, events = held["events_by_month"][-1]
    assert last_month == held["through"][:7]
    assert month == [
        f"{held['totals']['pilots']:,} pilots on record",
        f"{events} {'event' if events == 1 else 'events'} in "
        f"{_MONTH_NAMES[int(last_month[5:]) - 1]} {last_month[:4]}"]
    row = held["pilots_by_year"][0]
    first_played, pilots = next(iter(row["first_played"].items()))
    assert part[0] == f"{pilots:,} pilots"
    assert part[1].startswith(f"first played in {first_played} · ")
    assert part[1].endswith(f"% of {row['year']}")
    assert gone is None


def test_a_part_of_a_bar_says_its_value_on_keyboard_focus(landing):
    # AC (#346): what the pointer reaches the keyboard reaches too, where the mark
    # can take focus. The parts of a year's bar can, and are in the tab order.
    page = landing
    part = page.locator("#community .cm-seg").first
    assert part.evaluate("part => part.tabIndex") == 0

    # The bars are below the fold, so focus scrolls the page to the part. A scroll
    # takes a pointer's box down, and is reported a frame late: the box has to be
    # there once the page has settled, or a reader tabbing down never sees it.
    assert part.evaluate("part => part.getBoundingClientRect().top > innerHeight")
    part.focus()
    page.wait_for_timeout(300)
    focused = page.evaluate(_TIP)
    in_view = part.evaluate(
        "part => part.getBoundingClientRect().bottom <= innerHeight")
    part.evaluate("part => part.blur()")
    blurred = page.evaluate(_TIP)

    assert in_view

    assert focused[0] == f"{part.inner_text()} pilots"
    assert focused[1].startswith("first played in ")
    assert blurred is None


def test_on_a_phone_a_tapped_dot_keeps_its_value_up_until_the_next_tap(chromium, explorer):
    # A finger has no hover: a tap on a dot shows its value, the box stays up when
    # the finger lifts, and a tap elsewhere on the page takes it down.
    with _community_page(chromium, explorer, "phone") as page:
        dot = _settled_in_view(page, "circle.cm-event")
        box = dot.bounding_box()
        page.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        tapped = page.evaluate(_TIP)
        title = page.locator("#community .page-name").bounding_box()
        page.touchscreen.tap(title["x"] + 5, title["y"] + 5)
        after = page.evaluate(_TIP)

    assert tapped is not None and tapped[0].endswith(" players")
    assert after is None


@contextmanager
def _timeline_of(chromium, figure, width: str = "desktop"):
    """A page holding one finish timeline in the card the app draws it in, with the
    page script the app loads, at one of the three widths."""
    with gr.Blocks() as demo:
        with gr.Group(elem_classes="insight-card", elem_id="timeline"):
            gr.Plot(value=figure)
        demo.load(fn=None, js=_FIT_EVENTS_JS)
    _, url, _ = demo.launch(prevent_thread_lock=True, **launch_kwargs())
    tab = chromium.new_page(**shots.VIEWPORTS[width])
    try:
        tab.goto(url, wait_until="networkidle")
        tab.locator("#timeline .scatterlayer .point").first.wait_for(
            state="attached", timeout=30_000)
        tab.wait_for_timeout(1000)
        yield tab
    finally:
        tab.close()
        demo.close()


def _timeline(events: int, second: bool = True) -> Series:
    """An archetype's finishes at ``events`` events a day apart, the last of them
    today's, beside a second archetype's unless ``second`` is off."""
    return Series(cells=[
        ArchetypeTimelinePoint(
            event=f"E{at}", date=datetime(2026, 1, 1) + timedelta(days=at),
            mean_norm_a=0.2 + 0.6 * (at % 3) / 2, decks_a=1,
            mean_norm_b=0.5 if second else None, decks_b=int(second),
        )
        for at in range(events)
    ])


# What a timeline draws, read off the running page: the stretch of its x axis on
# show, how wide its plot is, the range control under it, every word it sets, and
# the lines and fills it paints.
_TIMELINE_AS_DRAWN = """() => {
  const chart = document.querySelector('#timeline .js-plotly-plot');
  const strip = chart.querySelector('.rangeslider-bg');
  const painted = selector => [...chart.querySelectorAll('.cartesianlayer ' + selector)]
    .filter(path => (path.getAttribute('d') || '').length > 1).length;
  return {
    range: chart._fullLayout.xaxis.range,
    plot: chart._fullLayout._size.w,
    strip: {height: strip.getBoundingClientRect().height,
            fill: getComputedStyle(strip).fill, edge: getComputedStyle(strip).stroke},
    words: [...chart.querySelectorAll('text')].map(text => text.textContent),
    lines: painted('.js-line'), fills: painted('.js-fill'),
    points: chart.querySelectorAll('.cartesianlayer .point').length,
    sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  };
}"""


@pytest.mark.parametrize("width", ["phone", "desktop", "wide"])
def test_a_long_pair_opens_on_as_many_of_its_latest_events_as_the_plot_has_room_for(
    chromium, width
):
    # AC (#335): evenly spaced, forty shared events still do not fit a phone, where the
    # two lines were unreadable in the prototype with every event on screen. A plot
    # too narrow to give each event 10px opens on the latest that fit, and the strip
    # under it reaches the rest. A desktop has the room and opens on them all.
    figure = _archetype_timeline_figure("Storm", "Lands", _timeline(40))
    with _timeline_of(chromium, figure, width) as page:
        read = page.evaluate(_TIMELINE_AS_DRAWN)

    first, last = read["range"]
    # Whatever it opens on ends at the latest event, three quarters of a slot past
    # its ring: event 39.
    assert last == pytest.approx(39.75)
    if width == "phone":
        # As many as fit: each event on show has its 10px, and one more would not.
        on_show = last - first
        assert on_show < 40
        assert read["plot"] / on_show >= 10 > read["plot"] / (on_show + 1)
    else:
        assert read["plot"] > 400
        assert first == pytest.approx(-0.75)
    assert read["sideways"] == 0


@pytest.mark.parametrize("second", [True, False], ids=["pair", "solo"])
def test_a_timelines_range_control_is_drawn_as_a_plain_strip(chromium, second):
    # AC (#335): the range control carries no instruction text and no accent tint, on
    # the running page.
    figure = _archetype_timeline_figure(
        "Storm", "Lands" if second else None, _timeline(6, second))
    with _timeline_of(chromium, figure) as page:
        read = page.evaluate(_TIMELINE_AS_DRAWN)

    _assert_a_plain_strip(read["strip"], read["words"])


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_a_solo_timeline_paints_its_events_as_points_and_nothing_else(chromium, width):
    # AC (#335): the single timeline shows points and the 0.5 line, with no fill and no
    # smoothed line. On the running page: a point for every event, and no line and no
    # filled area drawn for the series.
    figure = _archetype_timeline_figure("Storm", None, _timeline(40, second=False))
    with _timeline_of(chromium, figure, width) as page:
        read = page.evaluate(_TIMELINE_AS_DRAWN)

    assert read["points"] == 40
    assert (read["lines"], read["fills"]) == (0, 0)
    assert read["sideways"] == 0


def test_a_long_rivalry_opens_on_its_latest_events_on_a_phone_on_the_real_record(
    chromium, record
):
    # AC (#335): the explorer itself loads the script that fits a pair chart to its
    # plot, which the pages above load by hand. The suite's snapshot has no pair to
    # draw, so this is the real record's most played two, who share more events than
    # a phone has room for: the chart opens on the latest of them, each with its 10px.
    page = _loaded(chromium, record, "phone")
    try:
        shots.tab(page, "Archetypes")
        shots.pick(page, "Archetype", shots.ARCHETYPE)
        shots.pick(page, "Second archetype (optional)", shots.ARCHETYPE_B)
        _named_pair(page, shots.ARCHETYPE, shots.ARCHETYPE_B)
        _card_titled(page, "Finishes over time").wait_for(timeout=30_000)
        page.wait_for_timeout(2000)
        read = page.evaluate(
            "() => { const chart = [..." + _OPEN_TAB + """.querySelectorAll('.js-plotly-plot')]
                 .filter(chart => chart.getBoundingClientRect().height > 0).pop();
               const line = chart.data.find(trace => trace.name && trace.x.length > 1);
               return {range: chart._fullLayout.xaxis.range, events: line.x.length,
                       plot: chart._fullLayout._size.w,
                       sideways: document.documentElement.scrollWidth
                                 - document.documentElement.clientWidth}; }"""
        )
    finally:
        page.close()

    first, last = read["range"]
    on_show = last - first
    assert read["events"] > on_show
    assert last == pytest.approx(read["events"] - 0.25)
    assert read["plot"] / on_show >= 10 > read["plot"] / (on_show + 1)
    assert read["sideways"] == 0


def test_a_fitted_pair_follows_its_plots_width_until_a_reader_slices_it(chromium):
    # AC (#335): what the page opens a long pair on is the page's guess, made from the
    # plot's width, so it is made again when the width changes: a phone turned on its
    # side, or a chart first drawn at a width it does not keep. From the first range a
    # reader sets it is theirs, and no later change of width takes it from them.
    figure = _archetype_timeline_figure("Storm", "Lands", _timeline(40))
    shown = "() => document.querySelector('#timeline .js-plotly-plot')._fullLayout.xaxis.range"
    wide, narrow = ({"width": 1440, "height": 900}, {"width": 390, "height": 844})
    with _timeline_of(chromium, figure, "phone") as page:
        def at(viewport):
            page.set_viewport_size(viewport)
            page.wait_for_timeout(1500)
            return page.evaluate(shown)

        opened = page.evaluate(shown)
        widened = at(wide)
        narrowed = at(narrow)
        page.evaluate(
            "() => Plotly.relayout(document.querySelector('#timeline .js-plotly-plot'),"
            " {'xaxis.range': [5, 15]})")
        sliced = at(wide)

    assert opened[1] - opened[0] < 40
    assert widened == pytest.approx([-0.75, 39.75])
    assert narrowed == pytest.approx(opened)
    assert sliced == pytest.approx([5, 15])


# --- A pilot's Specialisation card (issue #419) ---


def _played_on(counts: dict[str, int]) -> list[PilotDeck]:
    """A record with one deck an event, ``counts`` events on each archetype, handed
    over newest first as the record is read."""
    names = [name for name, events in counts.items() for _ in range(events)]
    return [_finish(at, at % 9 + 1, 20, archetype=name) for at, name in enumerate(names)][::-1]


# Seven archetypes over 22 events. The five most played have a segment and a hue
# each, in this order, and the last two share the grey one.
_SEVEN = {"Storm": 6, "Grixis": 5, "Lands": 4, "Jund": 3, "Oracle": 2, "Walks": 1, "Zoo": 1}


@contextmanager
def _specialisation_of(chromium, record: list[PilotDeck], classes: list[str],
                       width: str = "desktop", pages: Pages = Pages()):
    """A page holding the Finishes card of ``record`` and the Specialisation card
    under it, as a pilot's page holds them and with the scripts the app draws them
    with. Each deck's broad class is ``classes`` in turn, oldest event first."""
    of_class = {deck.deck_id: classes[at % len(classes)]
                for at, deck in enumerate(record[::-1])}
    with gr.Blocks() as demo:
        with gr.Column(elem_id="pilot-overview"):
            with gr.Group(elem_classes="insight-card"):
                gr.HTML(_finishes_card(record), padding=False, js_on_load=FINISHES_JS)
            with gr.Group(elem_classes="insight-card"):
                gr.HTML(_specialisation_card(record, of_class, pages), padding=False,
                        js_on_load=specialisation_js(5))
    _, url, _ = demo.launch(prevent_thread_lock=True, **launch_kwargs())
    tab = chromium.new_page(**shots.VIEWPORTS[width])
    try:
        tab.goto(url, wait_until="networkidle")
        tab.locator(".spec-table").first.wait_for(timeout=30_000)
        yield tab
    finally:
        tab.close()
        demo.close()


# What the card has lit: the rows by their place in the table, each segment of the
# strip as lit, dimmed or neither, and the dots of the chart above that are dimmed,
# by the archetype each says it is. And how a dimmed thing is drawn.
_LIT = """() => {
    const state = el => el.classList.contains('on') ? 'on'
      : el.classList.contains('off') ? 'off' : '';
    const rows = [...document.querySelectorAll('.spec-table tbody tr')];
    const dots = [...document.querySelectorAll('.fin-dot')];
    const dim = dots.filter(dot => dot.classList.contains('dim'));
    const off = document.querySelector('.spec-seg.off');
    return {
      rows: rows.flatMap((row, at) => state(row) === 'on' ? [at] : []),
      unlit: rows.filter(row => state(row) === 'off').length,
      strip: [...document.querySelectorAll('.spec-seg')].map(state),
      dots: dots.length, dimmed: dim.length,
      left: [...new Set(dots.filter(dot => !dim.includes(dot)).map(dot => dot.dataset.arch))],
      fade: [off && getComputedStyle(off).opacity, dim[0] && getComputedStyle(dim[0]).opacity],
      well: rows.flatMap(row => state(row) === 'on'
        ? [getComputedStyle(row.cells[0]).backgroundColor] : []),
      inks: [...new Set(rows.filter(row => state(row) === 'on').flatMap(row =>
        [...row.querySelectorAll('td.num, .spec-name > span:last-child, .spec-name a, .no-page')]
          .map(el => getComputedStyle(el).color)))],
    }; }"""

_UNLIT = {"rows": [], "unlit": 0, "strip": [""] * 6, "dots": 22, "dimmed": 0}


def _lit(page) -> dict:
    """Read once a dimmed thing has faded: the strip's segments take 0.12s to."""
    page.wait_for_timeout(300)
    return page.evaluate(_LIT)


def _assert_lit(read: dict, rows: list[int], segment: int, archetypes: list[str]) -> None:
    """The card has ``rows`` lit and the others not, the one ``segment`` of the
    strip lit and the rest dimmed, and in the chart only the dots of
    ``archetypes`` (by their place among the pilot's own) left as they were."""
    events = sum(list(_SEVEN.values())[int(at)] for at in archetypes)
    assert read["rows"] == rows and read["unlit"] == 7 - len(rows), read
    assert read["strip"] == ["on" if at == segment else "off" for at in range(6)], read
    assert sorted(read["left"]) == archetypes and read["dimmed"] == 22 - events, read
    # What is dimmed is drawn well back: under half as strong as what is left.
    assert all(float(opacity) < 0.5 for opacity in read["fade"]), read
    # A lit row is on the well, a step lighter than the card, where the muted ink
    # of a name with no page would miss AA (4.23:1): every ink on it clears 4.5.
    assert read["well"] == [_rgb(TOKENS["surface-2"])] * len(rows), read
    assert read["inks"] and all(
        contrast_ratio(_over(ink, _rgb(TOKENS["surface-2"])), TOKENS["surface-2"]) >= 4.5
        for ink in read["inks"]), read


def test_a_pointer_over_a_segment_or_a_row_lights_both_and_dims_the_other_dots(chromium):
    # Worked by hand over seven archetypes at 6, 5, 4, 3, 2, 1 and 1 of 22 events. A
    # segment and its row answer each other, and the chart keeps that archetype's
    # dots: 5 for the second, so 17 dimmed. The grey segment stands for the two
    # past the fifth: both rows and both their dots. A row past the fifth lights
    # the grey segment and its own one dot.
    with _specialisation_of(chromium, _played_on(_SEVEN), ["combo", "tempo"]) as page:
        segments, rows = page.locator(".spec-seg"), page.locator(".spec-table tbody tr")
        opened = _lit(page)
        segments.nth(1).hover()
        over_segment = _lit(page)
        rows.nth(3).hover()
        over_row = _lit(page)
        segments.nth(5).hover()
        over_grey = _lit(page)
        rows.nth(6).hover()
        past_the_fifth = _lit(page)
        page.locator(".t-result-title").first.hover()
        left = _lit(page)

    assert {key: opened[key] for key in _UNLIT} == _UNLIT
    _assert_lit(over_segment, [1], 1, ["1"])
    _assert_lit(over_row, [3], 3, ["3"])
    _assert_lit(over_grey, [5, 6], 5, ["5", "6"])
    _assert_lit(past_the_fifth, [6], 5, ["6"])
    assert {key: left[key] for key in _UNLIT} == _UNLIT


def test_a_click_holds_what_is_lit_and_a_second_lets_it_go(chromium):
    pages = Pages(archetypes={"storm": "Storm"})
    with _specialisation_of(chromium, _played_on(_SEVEN), ["combo"], pages=pages) as page:
        segments, rows = page.locator(".spec-seg"), page.locator(".spec-table tbody tr")
        away = page.locator(".t-result-title").first
        segments.nth(2).click()
        away.hover()
        held = _lit(page)
        # Another one is lit while the pointer is on it, and what is held comes back.
        rows.nth(0).hover()
        passing = _lit(page)
        away.hover()
        back = _lit(page)
        # A dimmed dot is still a button: the newest event is one of Zoo's.
        page.locator(".fin-dot.dim").last.click()
        picked = page.locator(".fin-facts").locator("visible=true").inner_text()
        still = _lit(page)
        # The same archetype's row lets go of what its segment held.
        rows.nth(2).click()
        away.hover()
        let_go = _lit(page)
        # A name is a link and nothing else: a click on it holds nothing.
        rows.nth(0).locator("a[data-opens=archetype]").click()
        away.hover()
        named = _lit(page)

    _assert_lit(held, [2], 2, ["2"])
    _assert_lit(passing, [0], 0, ["0"])
    _assert_lit(back, [2], 2, ["2"])
    assert "Event 21" in picked
    _assert_lit(still, [2], 2, ["2"])
    assert {key: let_go[key] for key in _UNLIT} == _UNLIT
    assert {key: named[key] for key in _UNLIT} == _UNLIT


def test_on_a_phone_a_tap_holds_what_is_lit_and_a_second_lets_it_go(chromium):
    with _specialisation_of(chromium, _played_on(_SEVEN), ["combo"], "phone") as page:
        rows = page.locator(".spec-table tbody tr")
        rows.nth(1).tap()
        page.wait_for_timeout(200)
        held = _lit(page)
        rows.nth(5).tap()
        page.wait_for_timeout(200)
        another = _lit(page)
        rows.nth(5).tap()
        page.wait_for_timeout(200)
        let_go = _lit(page)

    _assert_lit(held, [1], 1, ["1"])
    _assert_lit(another, [5], 5, ["5"])
    assert {key: let_go[key] for key in _UNLIT} == _UNLIT


# The strip: each segment's width and fill, the name on it with its ink, whether the
# name is drawn (on the segment's one line, not dropped under it) and, where it is,
# whether all of it is inside the segment. And each dot's fill, by its archetype.
_STRIP = """() => ({
    segments: [...document.querySelectorAll('.spec-seg')].map(seg => {
      const box = seg.getBoundingClientRect(), name = seg.querySelector('span');
      const at = name.getBoundingClientRect();
      return {
        name: name.innerText, width: box.width, fill: getComputedStyle(seg).backgroundColor,
        ink: getComputedStyle(name).color, high: box.height,
        drawn: at.top < box.bottom - 1,
        whole: at.left >= box.left - 0.5 && at.right <= box.right + 0.5,
      }; }),
    strip: document.querySelector('.spec-strip').getBoundingClientRect().width,
    dots: Object.fromEntries([...document.querySelectorAll('.fin-dot')].map(dot =>
      [dot.dataset.arch, getComputedStyle(dot).backgroundColor])),
    sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  })"""

# One long name on a thin segment, which has the room at no width.
_LONG = {"Storm": 6, "Grixis": 5, "Lands": 4, "Jund": 3,
         "Four-Colour Omnath Pile Control": 2, "Walks": 1, "Zoo": 1}


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_a_strip_segment_is_its_dots_colour_and_its_name_is_whole_or_not_there(chromium, width):
    with _specialisation_of(chromium, _played_on(_LONG), ["combo"], width) as page:
        read = page.evaluate(_STRIP)

    segments = read["segments"]
    assert [segment["name"] for segment in segments] == [*list(_LONG)[:5], "2 others"]
    # As wide as its events, less the 2px between two segments.
    room = read["strip"] - 2 * 5
    for segment, events in zip(segments, (6, 5, 4, 3, 2, 2), strict=True):
        assert segment["width"] == pytest.approx(room * events / 22, abs=1), segment
        assert segment["high"] == 34
    # Five hues and one grey, each segment the colour of its archetype's dots.
    hues = [_rgb(hue) for hue in palette.CATEGORICAL[:5]]
    grey = _rgb(TOKENS["text-mute"])
    assert [segment["fill"] for segment in segments] == [*hues, grey]
    assert read["dots"] == {**{str(at): hue for at, hue in enumerate(hues)},
                            "5": grey, "6": grey}
    # A name is all there or not there. The long one is never there, the most
    # played always is, and a phone has no room for the thin ones.
    drawn = {segment["name"] for segment in segments if segment["drawn"]}
    assert all(segment["whole"] for segment in segments if segment["drawn"]), segments
    assert "Storm" in drawn and "Four-Colour Omnath Pile Control" not in drawn
    if width == "phone":
        assert "2 others" not in drawn
    else:
        assert drawn == {"Storm", "Grixis", "Lands", "Jund", "2 others"}
    assert {segment["ink"] for segment in segments} == {_rgb(TOKENS["bg"])}
    assert read["sideways"] <= 0


# The card's two sides and its table: where the table, the box of broad classes and
# the pie are, each column heading's box and whether its text fits it, and how a row
# under three events is set beside one over.
_LAID_OUT = """() => {
    const box = selector => { const r = document.querySelector(selector).getBoundingClientRect();
      return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width}; };
    const table = document.querySelector('.spec-table');
    const pie = document.querySelector('.spec-pie');
    const body = table.tBodies[0].rows;
    const cell = (row, at) => getComputedStyle(body[row].cells[at]);
    return {
      table: box('.spec-table'), classes: box('.spec-classes'), card: box('.specialisation'),
      headings: [...table.tHead.rows[0].cells].map(th => {
        const r = th.getBoundingClientRect();
        return {said: th.innerText, top: r.top, left: r.left, width: r.width,
                fits: th.scrollWidth <= th.clientWidth}; }),
      names: [...table.querySelectorAll('.spec-name > span:last-child')].map(name => {
        const r = name.getBoundingClientRect(), row = name.closest('tr').getBoundingClientRect();
        return [r.left >= row.left, r.right <= row.right + 0.5, r.width]; }),
      sizes: [cell(0, 1).fontSize, cell(body.length - 1, 1).fontSize].map(parseFloat),
      inks: [cell(0, 1).color, cell(body.length - 1, 1).color],
      bars: [...document.querySelectorAll('.spec-bar i')].map(bar => [
        bar.getBoundingClientRect().width / bar.parentNode.getBoundingClientRect().width,
        getComputedStyle(bar).backgroundColor]),
      pie: pie && {
        frame: (r => ({left: r.left, right: r.right, top: r.top, bottom: r.bottom}))(
          pie.getBoundingClientRect()),
        slices: [...pie.querySelectorAll('path')].map(path => getComputedStyle(path).fill),
        names: [...pie.querySelectorAll('text')].map(text => {
          const r = text.getBoundingClientRect();
          return {said: text.textContent, left: r.left, right: r.right, top: r.top,
                  bottom: r.bottom, ink: getComputedStyle(text).fill,
                  size: parseFloat(getComputedStyle(text).fontSize)
                        * pie.getBoundingClientRect().width / 4}; }),
      },
      sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    }; }"""


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_the_table_keeps_its_five_columns_and_the_class_box_sits_beside_or_under(
    chromium, width
):
    # Seven archetypes in four classes. From 900px the box of broad classes is
    # beside the strip and the table; on a phone it is under them, and the table
    # still has its five columns, the name with room for a word of it.
    classes = ["combo", "tempo", "ramp", "aggro"]
    with _specialisation_of(chromium, _played_on(_LONG), classes, width) as page:
        read = page.evaluate(_LAID_OUT)

    table, box, card = read["table"], read["classes"], read["card"]
    headings = read["headings"]
    assert [heading["said"] for heading in headings] == [
        "ARCHETYPE", "EVENTS", "SHARE", "TOP 8S", "WINS"]
    assert len({round(heading["top"]) for heading in headings}) == 1
    assert all(heading["fits"] for heading in headings), headings
    assert all(inside and within for inside, within, _ in read["names"]), read["names"]
    if width == "phone":
        assert box["top"] >= table["bottom"] and box["width"] == pytest.approx(
            card["width"], abs=1)
        assert table["width"] == pytest.approx(card["width"], abs=1)
        # The issue's 105px at 390px, with margin for the wider text of CI's Linux.
        assert headings[0]["width"] >= 100
    else:
        assert box["left"] >= table["right"] and box["top"] < table["bottom"]
        assert box["width"] == pytest.approx(320, abs=1)
        assert box["right"] == pytest.approx(card["right"], abs=1)
    # A row under three events is set smaller, its numbers in a dimmer ink.
    assert read["sizes"][0] > read["sizes"][1]
    assert read["inks"] == [_rgb(TOKENS["text"]), _rgb(TOKENS["text-dim"])]
    # The three largest classes in three steps of the violet and the rest grey, on
    # the bars and on the pie: 22 events as 6, 6, 5 and 5.
    steps = [_rgb(step) for step in palette.CLASS_STEPS] + [_rgb(TOKENS["text-mute"])]
    assert [fill for _, fill in read["bars"]] == steps
    assert [share for share, _ in read["bars"]] == pytest.approx(
        [6 / 22, 6 / 22, 5 / 22, 5 / 22], abs=0.01)
    assert read["pie"]["slices"] == steps
    assert read["sideways"] <= 0


def _apart(a: dict, b: dict) -> bool:
    return (a["right"] <= b["left"] or b["right"] <= a["left"]
            or a["bottom"] <= b["top"] or b["bottom"] <= a["top"])


@pytest.mark.parametrize("width", ["phone", "desktop"])
@pytest.mark.parametrize("split, named", [
    # One class nearly all of it, and three at an event each: the three slivers'
    # names would be drawn on top of one another at their own angles.
    ({"combo": 97, "aggro": 1, "ramp": 1, "tempo": 1}, ["combo", "aggro", "ramp", "1 other"]),
    ({"combo": 3, "aggro": 2}, ["combo", "aggro"]),
    (dict.fromkeys(("combo", "aggro", "ramp", "tempo", "control", "midrange", "prison"), 1),
     ["aggro", "combo", "control", "4 others"]),
    # Two halves, each named at the pie's widest point, one either side: where the
    # longest class name there is reaches furthest toward the frame.
    ({"control": 2, "midrange": 2}, ["control", "midrange"]),
])
def test_no_name_on_the_pie_leaves_its_frame_or_lies_on_another(chromium, width, split, named):
    classes = [name for name, events in split.items() for _ in range(events)]
    record = _played_on({"Storm": len(classes)})
    with _specialisation_of(chromium, record, classes, width) as page:
        read = page.evaluate(_LAID_OUT)

    pie, box = read["pie"], read["classes"]
    names = pie["names"]
    assert sorted(name["said"] for name in names) == sorted(named)
    assert len(pie["slices"]) == len(named) <= 4
    for name in names:
        # With a twentieth of its width to spare either side: the same text is set
        # about 3% wider on CI's Linux than on a Mac.
        spare = 0.05 * (name["right"] - name["left"])
        assert pie["frame"]["left"] + spare <= name["left"], name
        assert name["right"] <= pie["frame"]["right"] - spare, name
        assert pie["frame"]["top"] <= name["top"] and name["bottom"] <= pie["frame"]["bottom"], name
        assert name["ink"] == _rgb(TOKENS["text-dim"]) and name["size"] >= 11, name
    for at, name in enumerate(names):
        assert all(_apart(name, other) for other in names[at + 1:]), names
    assert box["left"] <= pie["frame"]["left"] and pie["frame"]["right"] <= box["right"]
    assert read["sideways"] <= 0


def test_the_class_box_is_beside_the_table_from_900px_and_under_it_below(chromium):
    with _specialisation_of(chromium, _played_on(_SEVEN), ["combo", "tempo"]) as page:
        def at(width: int) -> dict:
            page.set_viewport_size({"width": width, "height": 900})
            page.wait_for_timeout(300)
            return page.evaluate(_LAID_OUT)

        beside, under = at(900), at(899)

    assert beside["classes"]["left"] >= beside["table"]["right"]
    assert beside["classes"]["top"] < beside["table"]["bottom"]
    assert under["classes"]["top"] >= under["table"]["bottom"]
    assert beside["sideways"] <= 0 and under["sideways"] <= 0


def test_one_broad_class_has_its_bar_and_no_pie_on_the_page(chromium):
    with _specialisation_of(chromium, _played_on({"Storm": 4, "Grixis": 3}), ["combo"]) as page:
        read = page.evaluate(_LAID_OUT)
        said = page.locator(".spec-classes").inner_text().split("\n")

    assert read["pie"] is None and len(read["bars"]) == 1
    assert read["bars"][0] == [pytest.approx(1, abs=0.01), _rgb(palette.CLASS_STEPS[0])]
    assert [line.strip() for line in said if line.strip()] == [
        "BY BROAD CLASS", "7 of 7 events in combo decks.", "combo", "7 (100%)"]


def _pilot_of_the_most_archetypes() -> tuple[str, int, list[int]]:
    """The pilot of the real record with the most archetypes (the first by key among
    those level), as the picker names them, with how many events they played and
    the events on each archetype, most first. Never picked by name."""
    conn = open_for_reading(artifact_path())
    played = _archetypes_of_each_pilot()
    key = min(played, key=lambda pilot: (-len(played[pilot]), pilot))
    [(events,)] = rows(conn.execute(
        """MATCH (:Pilot {pilot: $pilot})<-[:PILOTED_BY]-(:Deck)-[:PLAYED_AT]->(e:Event)
           RETURN count(DISTINCT e)""", {"pilot": key}))
    return _picker_label(conn, key), events, played[key]


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_on_the_real_record_the_card_dims_the_chart_over_it_and_a_name_opens_its_page(
    chromium, record, width
):
    # The page itself, for the pilot with the most archetypes on record: the card
    # under the Finishes chart answers in that chart's dots, counted off the raw
    # rows, the strip holds five hues and a grey at most with no name cut short,
    # and an archetype named in the table opens that archetype's page.
    pilot, events, played = _pilot_of_the_most_archetypes()
    assert len(played) > 5 and played[0] >= 3
    page = _loaded(chromium, record, width)
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    try:
        shots.tab(page, "Pilots")
        shots.pick(page, "Pilot", pilot)
        card = _card_titled(page, "Specialisation")
        card.wait_for(timeout=30_000)
        shots.wait(page, 500)
        strip = page.evaluate(_STRIP)
        opened = _lit(page)
        table_rows = card.locator(".spec-table tbody tr")
        listed = table_rows.count()
        if width == "phone":
            # The pick was made with the browser's mouse, which a phone has none of:
            # left where it clicked, it is over the strip once the page scrolls to
            # the row, and answers as a pointer would. Parked first, off the card.
            table_rows.first.scroll_into_view_if_needed()
            page.mouse.move(1, 1)
            table_rows.first.tap()
        else:
            card.locator(".spec-seg").first.hover()
        shots.wait(page, 200)
        lit = _lit(page)
        sideways = _sideways_scroll(page)
        address = _marked(page)
        name = card.locator(".spec-table a[data-opens=archetype]").first
        archetype = name.inner_text()
        name.click()
        _assert_opened(page, "Archetypes", archetype, address)
    finally:
        page.close()

    assert not errors
    assert listed == len(played) and opened["dots"] == events and opened["dimmed"] == 0
    segments = strip["segments"]
    assert len(segments) == 6 and len({segment["fill"] for segment in segments}) == 6
    assert all(segment["whole"] for segment in segments if segment["drawn"]), segments
    # This pilot's most played is a tenth of their events, a segment with no room
    # for its name on a phone: the widest segment's is the one always drawn.
    assert max(segments, key=lambda segment: segment["width"])["drawn"]
    assert segments[-1]["name"] == f"{len(played) - 5} others"
    assert lit["rows"] == [0] and lit["strip"] == ["on"] + ["off"] * 5
    assert lit["left"] == ["0"] and lit["dimmed"] == events - played[0]
    assert sideways <= 0


# --- A card's Usage card (issue #432) ---

# Five archetypes running a card, written by hand, as the usage query hands them
# over: each under the broad class it is drawn under, with the decks of it running
# the card and the decks it has. As the table opens, the most decks running it
# first, then the larger share:
#   Grixis      169 of 1,000   16.9%   tempo
#   Blue Moon    43 of 100     43%     control
#   Delver       43 of 250     17.2%   tempo
#   Zoo          12 of 48      25%     aggro
#   Azorius      12 of 60      20%     control
# Grixis and Delver are both written 17%, and two pairs are level on decks.
_USAGE_ROWS = [("Grixis", "tempo", 169, 1000), ("Blue Moon", "control", 43, 100),
               ("Delver", "tempo", 43, 250), ("Zoo", "aggro", 12, 48),
               ("Azorius", "control", 12, 60)]
# The 279 decks running it by each deck's own class, in six classes: the four
# holding most take a violet each, and two share the grey.
_USAGE_CLASSES = {"tempo": 150, "control": 60, "aggro": 30, "midrange": 20, "combo": 12,
                  "ramp": 7}


def _usage_markup(pages: Pages = Pages()) -> str:
    nodes = [Node("card:x", "X", "Card", decks=279, total_decks=6000)]
    edges = []
    for klass in ("tempo", "control", "aggro"):
        nodes.append(Node(f"macro:{klass}", klass, "Macro"))
        edges.append(Edge("card:x", f"macro:{klass}", "", decks=1, total_decks=1))
    for name, klass, run, total in _USAGE_ROWS:
        tag = name.lower().replace(" ", "-")
        nodes.append(Node(f"arch:{tag}", name, "Archetype"))
        edges.append(Edge(f"macro:{klass}", f"arch:{tag}", "", decks=run, total_decks=total))
    return _usage_card(Subgraph(nodes=nodes, edges=edges), _USAGE_CLASSES, pages,
                       _USAGE_EXAMPLES)


# Every row's deck example but Zoo's (#430), the widest a month is written ("Sep").
_USAGE_EXAMPLES = {
    "grixis": DeckExample("g-deck", datetime(2026, 11, 20)),
    "blue-moon": DeckExample("b-deck", datetime(2026, 9, 2)),
    "delver": DeckExample("d-deck", datetime(2025, 9, 30)),
    "azorius": DeckExample("a-deck", datetime(2024, 5, 1)),
}


# A Usage table as drawn: the heading it is sorted by, with the way it says and the
# arrow it draws, and each row's cells as a reader is shown them, a cell that is
# not on show left out and a name without the line under it. The deck example's
# column (#430) is left out too: `_USAGE_EXAMPLES_DRAWN` reads it.
_USAGE_TABLE = """() => {
    const table = [...document.querySelectorAll('.usage-table')]
      .find(table => table.getBoundingClientRect().height > 0);
    const shown = el => el.getBoundingClientRect().width > 0;
    return {
      sorted: [...table.tHead.rows[0].cells].filter(th => th.getAttribute('aria-sort'))
        .map(th => [
          th.textContent.trim(), th.getAttribute('aria-sort'),
          getComputedStyle(th.querySelector('button'), '::after').content
            .replace(/[^↑↓]/g, '')]),
      rows: [...table.tBodies[0].rows].map(row => [...row.cells]
        .filter(cell => shown(cell) && !cell.classList.contains('example')).map(
        cell => cell.innerText.split('\\n')[0].trim())),
    }; }"""


def _usage_names(page) -> list[str]:
    return [row[0] for row in page.evaluate(_USAGE_TABLE)["rows"]]


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_a_heading_sorts_the_usage_table_in_the_page_and_says_which_way(chromium, width):
    # Issue #432: a press on a heading sorts the table by its column, a number from
    # the largest and a name from A, and a second press turns the order round. Rows
    # level on the column keep the order the table opened in. Share sorts on the
    # share itself and not on what is written: Delver's 17.2% is over Grixis's
    # 16.9%, both written 17%. The heading sorted by says which way and draws the
    # arrow. Every order below is worked from the rows above by hand. And it
    # happens in the page: no press asks the server for anything. On a phone the
    # press is a tap.
    opening = ["Grixis", "Blue Moon", "Delver", "Zoo", "Azorius"]
    with _card_of(chromium, _usage_markup(), width, STANDINGS_JS) as page:
        opened = page.evaluate(_USAGE_TABLE)
        asked = []
        page.on("request", lambda request: asked.append(request.url))

        def press(heading: str) -> dict:
            button = page.locator(".usage-table th button", has_text=heading)
            (button.tap if width == "phone" else button.click)()
            return page.evaluate(_USAGE_TABLE)

        by_share, by_share_turned = press("Share"), press("Share")
        by_name, by_name_turned = press("Archetype"), press("Archetype")
        by_decks, by_decks_turned = press("Running it"), press("Running it")
        by_class = press("Broad class") if width == "desktop" else None

    assert opened["sorted"] == [["Running it", "descending", "↓"]]
    assert [row[0] for row in opened["rows"]] == opening
    assert by_share["sorted"] == [["Share", "descending", "↓"]]
    assert [(row[0], row[-1]) for row in by_share["rows"]] == [
        ("Blue Moon", "43%"), ("Zoo", "25%"), ("Azorius", "20%"), ("Delver", "17%"),
        ("Grixis", "17%")]
    assert by_share_turned["sorted"] == [["Share", "ascending", "↑"]]
    assert [row[0] for row in by_share_turned["rows"]] == [
        "Grixis", "Delver", "Azorius", "Zoo", "Blue Moon"]
    assert by_name["sorted"] == [["Archetype", "ascending", "↑"]]
    assert [row[0] for row in by_name["rows"]] == [
        "Azorius", "Blue Moon", "Delver", "Grixis", "Zoo"]
    assert by_name_turned["sorted"] == [["Archetype", "descending", "↓"]]
    assert [row[0] for row in by_name_turned["rows"]] == [
        "Zoo", "Grixis", "Delver", "Blue Moon", "Azorius"]
    # Back as it opened, and turned round with the level pairs kept in that order.
    assert by_decks == opened
    assert [row[0] for row in by_decks_turned["rows"]] == [
        "Zoo", "Azorius", "Blue Moon", "Delver", "Grixis"]
    if by_class:
        assert by_class["sorted"] == [["Broad class", "ascending", "↑"]]
        assert [(row[0], row[1]) for row in by_class["rows"]] == [
            ("Zoo", "Aggro"), ("Blue Moon", "Control"), ("Azorius", "Control"),
            ("Grixis", "Tempo"), ("Delver", "Tempo")]
    assert asked == []


# How a Usage card is laid out: the table, the box and the card, each heading on
# show, the line under each name, the bars and the pie, and what a row under the
# pointer is filled with.
_USAGE_LAID_OUT = """() => {
    const box = selector => { const r = document.querySelector(selector).getBoundingClientRect();
      return {left: r.left, right: r.right, top: r.top, bottom: r.bottom, width: r.width}; };
    const table = document.querySelector('.usage-table');
    const shown = el => el.getBoundingClientRect().width > 0;
    const pie = document.querySelector('.usage .spec-pie');
    return {
      table: box('.usage-table'), classes: box('.usage .spec-classes'), card: box('.usage'),
      headings: [...table.tHead.rows[0].cells].filter(shown).map(th => {
        const r = th.getBoundingClientRect();
        return {said: th.innerText.trim(), top: r.top, width: r.width,
                fits: th.scrollWidth <= th.clientWidth}; }),
      under: [...table.querySelectorAll('tbody .sub')].map(sub => {
        const r = sub.getBoundingClientRect();
        const name = sub.parentNode.firstChild;
        const above = document.createRange(); above.selectNode(name);
        return r.height > 0
          ? [sub.textContent, r.top >= above.getBoundingClientRect().bottom - 1] : null; }),
      bars: [...document.querySelectorAll('.usage .spec-bar i')].map(bar => [
        bar.getBoundingClientRect().width / bar.parentNode.getBoundingClientRect().width,
        getComputedStyle(bar).backgroundColor]),
      counts: [...new Set([...document.querySelectorAll('.usage .spec-bars > span:nth-child(3n)')]
        .map(count => getComputedStyle(count).color))],
      slices: pie ? [...pie.querySelectorAll('path')].map(path => getComputedStyle(path).fill)
                  : null,
      marks: document.querySelectorAll('.usage .key-dot, .usage .spec-strip').length,
      fills: [...new Set([...table.querySelectorAll('tr, td')]
        .map(el => getComputedStyle(el).backgroundColor))],
      sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    }; }"""


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_the_usage_table_sits_beside_its_box_and_on_a_phone_over_it_with_the_class_under_the_name(
    chromium, width
):
    # From 900px the box of broad classes is beside the table, and the table has its
    # five columns. On a phone the box is under the table, the "Broad class" column
    # goes, and each archetype's class is a line under its name. Nothing scrolls
    # sideways at any width, and every heading is whole on one line, the one sorted
    # by with its arrow (at 390px "Running it" ran 21px past its column).
    with _card_of(chromium, _usage_markup(), width, STANDINGS_JS) as page:
        if width != "phone":
            page.locator(".usage-table tbody tr").first.hover()
            page.wait_for_timeout(200)
        read = page.evaluate(_USAGE_LAID_OUT)
        sorted_by = {}
        for heading in read["headings"]:
            page.locator(".usage-table th button", has_text=heading["said"].title()).or_(
                page.locator(".usage-table th button", has_text=heading["said"].capitalize())
            ).first.click()
            sorted_by[heading["said"]] = page.evaluate(_USAGE_LAID_OUT)["headings"]

    table, box, card = read["table"], read["classes"], read["card"]
    headings = read["headings"]
    assert all(heading["fits"] for heading in headings), headings
    for pressed, then in sorted_by.items():
        assert all(heading["fits"] for heading in then), (pressed, then)
    assert len({round(heading["top"]) for heading in headings}) == 1
    if width == "phone":
        assert [heading["said"] for heading in headings] == [
            "ARCHETYPE", "RUNNING IT", "DECKS", "SHARE"]
        assert read["under"] == [["Tempo", True], ["Control", True], ["Tempo", True],
                                 ["Aggro", True], ["Control", True]]
        assert box["top"] >= table["bottom"]
        assert box["width"] == pytest.approx(card["width"], abs=1)
        assert table["width"] == pytest.approx(card["width"], abs=1)
        # Room for a word of the name beside three columns of numbers.
        assert headings[0]["width"] >= 100
    else:
        assert [heading["said"] for heading in headings] == [
            "ARCHETYPE", "BROAD CLASS", "RUNNING IT", "DECKS", "SHARE", "DECK EXAMPLE"]
        assert read["under"] == [None] * 5
        assert box["left"] >= table["right"] and box["top"] < table["bottom"]
        assert box["width"] == pytest.approx(320, abs=1)
        assert box["right"] == pytest.approx(card["right"], abs=1)
    # The four classes holding most in four steps of the violet and the other two
    # grey: six bars, each as long as its share of the 279 decks, and five slices,
    # a bar in its slice's colour. A bar's count is in the main ink.
    steps = [_rgb(step) for step in palette.CARD_CLASS_STEPS]
    grey = _rgb(TOKENS["text-mute"])
    assert [fill for _, fill in read["bars"]] == steps + [grey, grey]
    assert [share for share, _ in read["bars"]] == pytest.approx(
        [150 / 279, 60 / 279, 30 / 279, 20 / 279, 12 / 279, 7 / 279], abs=0.01)
    assert read["slices"] == steps + [grey]
    assert read["counts"] == [_rgb(TOKENS["text"])]
    # No swatch and no strip, and a row under the pointer is filled with nothing.
    assert read["marks"] == 0
    assert read["fills"] == ["rgba(0, 0, 0, 0)"]
    assert read["sideways"] <= 0


def test_the_usage_box_goes_under_the_table_below_900px(chromium):
    with _card_of(chromium, _usage_markup(), script=STANDINGS_JS) as page:
        def at(width: int) -> dict:
            page.set_viewport_size({"width": width, "height": 900})
            page.wait_for_timeout(300)
            return page.evaluate(_USAGE_LAID_OUT)

        beside, under = at(900), at(899)
        # The deck example's column (#430) shows only where the name keeps 100px
        # beside it: from 776px with the box under the table, not at 775px, and not
        # beside the box under 1120px.
        edges = {width: at(width) for width in (775, 776, 1119, 1120)}

    assert beside["classes"]["left"] >= beside["table"]["right"]
    assert under["classes"]["top"] >= under["table"]["bottom"]
    assert beside["sideways"] <= 0 and under["sideways"] <= 0
    for width, read in [(899, under), (900, beside), *edges.items()]:
        shown = [heading["said"] for heading in read["headings"]]
        assert ("DECK EXAMPLE" in shown) == (width in (776, 899, 1120)), width
        # Where it shows, its heading is whole and the name keeps its 100px. (The
        # name is narrower than that beside the box from 900px with or without it.)
        if "DECK EXAMPLE" in shown:
            assert read["headings"][-1]["fits"], width
            assert read["headings"][0]["width"] >= 100, width
        assert read["sideways"] <= 0, width


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_a_card_no_archetype_runs_on_the_board_picked_says_so_on_its_usage_card(
    chromium, explorer, width
):
    # The suite's Brainstorm is in three main boards and no side board. On the side
    # board its Usage card keeps its title and says the one line, with no table and
    # no box, the adoption card still follows it, and the page raises no error.
    page = _loaded(chromium, explorer, width)
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    try:
        shots.tab(page, "Cards")
        shots.pick(page, "Card", CARD)
        _card_titled(page, "Adoption over time").wait_for(timeout=20_000)
        listed = _usage_names(page)
        shots.chip(page, "Board", "Side")
        card = _card_titled(page, "Usage")
        card.locator(".t-state").wait_for(timeout=20_000)
        said = [line.strip() for line in card.inner_text().split("\n") if line.strip()]
        read = page.evaluate(_PAGE_FROM_THE_TOP)
        within = card.locator("table, .spec-classes").count()
    finally:
        page.close()

    assert listed == ["Grixis", "Storm"]
    assert said == ["Usage", "How this is measured",
                    "No archetype runs it under these filters."]
    assert within == 0
    assert read["order"] == [*_HEAD, "Usage", "Adoption over time"]
    assert read["sideways"] <= 0
    assert not errors


def _usage_on_record(card: str) -> tuple[int, list[tuple[str, int, int]]]:
    """A card's usage on the real record, read off the graph's raw rows: how many
    archetypes run it on either board, and the ones the table lists as it opens,
    each with the decks of it running the card and the decks it has."""
    conn = open_for_reading(artifact_path())
    canon = card.lower()
    totals = dict(rows(conn.execute(
        "MATCH (a:Archetype)<-[:HAS_ARCHETYPE {isPrimary: true}]-(d:Deck) "
        "RETURN a.tag, count(DISTINCT d)")))
    running = list(rows(conn.execute(
        "MATCH (a:Archetype)<-[:HAS_ARCHETYPE {isPrimary: true}]-(d:Deck)"
        "-[:CONTAINS]->(:Card {canon: $canon}) RETURN a.tag, a.name, count(DISTINCT d)",
        {"canon": canon})))
    [(decks,)] = rows(conn.execute(
        "MATCH (d:Deck)-[:CONTAINS]->(:Card {canon: $canon}) RETURN count(DISTINCT d)",
        {"canon": canon}))
    listed = sorted(
        ((name, run, totals[tag]) for tag, name, run in running
         if run >= 5 or run / totals[tag] >= 0.25 or run >= decks / 10),
        key=lambda row: (-row[1], -row[1] / row[2], row[0]))
    return len(running), listed


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_a_staples_usage_card_lists_sorts_and_opens_an_archetype_on_the_real_record(
    chromium, record, width
):
    # The page itself, for the acceptance script's card, which over thirty
    # archetypes run: the overview is its head, the Usage card and the adoption
    # card. The table lists the archetypes the three clauses keep, worked out here
    # from the graph's raw rows, and fewer than the tile counts. A press on Share
    # sorts them by the share itself. An archetype's name opens its page.
    on_record, expected = _usage_on_record(shots.CARD)
    assert 5 < len(expected) < on_record
    page = _loaded(chromium, record, width)
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    try:
        shots.tab(page, "Cards")
        shots.pick(page, "Card", shots.CARD)
        card = _card_titled(page, "Usage")
        card.locator(".usage-table").wait_for(timeout=30_000)
        _card_titled(page, "Adoption over time").wait_for(timeout=30_000)
        read = page.evaluate(_PAGE_FROM_THE_TOP)
        drawn = page.evaluate(_OVERVIEW_GRAPHS)
        tile = page.locator(".tile", has_text="Archetypes running it").locator(
            "visible=true").locator(".tile-value").inner_text()
        opened = page.evaluate(_USAGE_TABLE)
        share = card.locator(".usage-table th button", has_text="Share")
        share.scroll_into_view_if_needed()
        (share.tap if width == "phone" else share.click)()
        by_share = page.evaluate(_USAGE_TABLE)
        sideways = _sideways_scroll(page)
        address = _marked(page)
        name = card.locator(".usage-table a[data-opens=archetype]").first
        archetype = name.inner_text()
        name.click()
        _assert_opened(page, "Archetypes", archetype, address)
    finally:
        page.close()

    assert not errors
    assert read["order"] == [*_HEAD, "Usage", "Adoption over time"]
    assert drawn == {"graphs": 0, "named": False}
    assert tile.startswith(f"{on_record} (")
    assert [(row[0], row[-3], row[-2]) for row in opened["rows"]] == [
        (name, f"{run:,}", f"{total:,}") for name, run, total in expected]
    assert [row[-1] for row in opened["rows"]] == [
        numfmt.share(run / total) for _, run, total in expected]
    assert by_share["sorted"] == [["Share", "descending", "↓"]]
    # Level shares keep the order the table opened in, which the sort here keeps too.
    assert [row[0] for row in by_share["rows"]] == [
        name for name, _, _ in sorted(expected, key=lambda row: -row[1] / row[2])]
    assert sideways <= 0



# --- A deck example (issue #430) ---


def _record_picks(canon: str | None = None, board: str | None = None) -> dict:
    """The record's deck examples, read off the bundle the explorer serves."""
    return deck_examples(open_for_reading(artifact_path()), canon, board)


def _example_link(pick) -> tuple[str, str]:
    """What a pick's link reads in a table, and where it goes, written by hand."""
    return f"{pick.date:%b %Y} ↗", f"https://moxfield.com/decks/{pick.deck_id}"


def _opened_by(page, link) -> str:
    """The address a click on ``link`` opens in a new tab. Moxfield is answered here,
    so the click asks nothing of the outside world."""
    page.context.route("https://moxfield.com/**",
                       lambda route: route.fulfill(status=200, body="a decklist"))
    with page.expect_popup() as opened:
        link.click()
    popup = opened.value
    popup.wait_for_load_state()
    url = popup.url
    popup.close()
    return url


# Each row of the visible Meta share list: the archetype it names, then what its
# last cell shows a reader and where that cell's link goes.
_SHARE_EXAMPLES = """() => {
    const list = [...document.querySelectorAll('.share-list')]
      .find(list => list.getBoundingClientRect().height > 0);
    return [...list.querySelectorAll('tbody tr')].map(row => {
      const last = row.cells[row.cells.length - 1], link = last.querySelector('a');
      return [row.querySelector('a[data-opens=archetype]').dataset.key,
              last.getBoundingClientRect().width > 0 ? last.innerText.trim() : null,
              link ? link.getAttribute('href') : null];
    }); }"""


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_the_meta_share_list_links_each_archetypes_deck_example_and_not_on_a_phone(
    chromium, record, width
):
    # #430: the Meta share table's last column links each archetype's best recent
    # deck on Moxfield, reading its event's month and year, and a click opens that
    # deck in a new tab. On a phone the column is gone: the archetype's page, one
    # tap away through its name, carries the link.
    picks = _record_picks()
    page = _loaded(chromium, record, width)
    try:
        rows = page.evaluate(_SHARE_EXAMPLES)
        first = page.locator(".share-list tbody tr").locator("visible=true").first
        opened = (_opened_by(page, first.locator("td").last.locator("a"))
                  if width == "desktop" else None)
    finally:
        page.close()

    assert len(rows) > 10
    if width == "phone":
        assert [shown for _, shown, _ in rows] == [None] * len(rows)
        return
    # Every archetype the list names has a deck on record to offer (97 of 97).
    assert [(shown, href) for _, shown, href in rows] == [
        _example_link(picks[tag]) for tag, _, _ in rows]
    assert opened == rows[0][2]


def test_an_archetypes_page_links_its_deck_example_and_a_pair_one_each(chromium, record):
    # #430: beside the archetype's name, "(Deck example ↗)" opens its best recent
    # deck, and with two archetypes each name carries its own.
    picks = _record_picks()
    page = _loaded(chromium, record)
    try:
        shots.tab(page, "Archetypes")
        names = _example_chips(page).all_inner_texts()[:2]
        _example_chips(page).first.click()
        _card_titled(page, "Finishes over time").wait_for(timeout=30_000)
        head = page.locator("#archetype-page .page-head").locator("visible=true")
        solo = head.locator(".page-name").inner_text()
        solo_links = head.locator(".page-name a").evaluate_all(
            "links => links.map(a => [a.innerText, a.getAttribute('href'), a.target])")
        opened = _opened_by(page, head.locator(".page-name a").first)
        shots.pick(page, "Second archetype (optional)", names[1])
        head.locator(".page-name").filter(has_text=" vs ").wait_for(timeout=30_000)
        pair = head.locator(".page-name").inner_text()
        pair_links = head.locator(".page-name a").evaluate_all(
            "links => links.map(a => a.getAttribute('href'))")
        tags = page.evaluate(
            "() => [...document.querySelectorAll('.share-list a[data-opens=archetype]')]"
            ".slice(0, 2).map(a => a.dataset.key)")
    finally:
        page.close()

    first, second = (f"https://moxfield.com/decks/{picks[tag].deck_id}" for tag in tags)
    assert solo == f"{names[0]} (Deck example ↗)"
    assert solo_links == [["Deck example ↗", first, "_blank"]]
    assert opened == first
    assert pair == f"{names[0]} (Deck example ↗) vs {names[1]} (Deck example ↗)"
    assert pair_links == [first, second]


# Each row of the visible Usage table: the archetype it names, then the deck example
# a reader is shown, as what it reads and where it goes, in whichever place it is on
# show: its column, or the line under the name.
_USAGE_EXAMPLES_DRAWN = """() => {
    const table = [...document.querySelectorAll('.usage-table')]
      .find(table => table.getBoundingClientRect().height > 0);
    const shown = el => el.getBoundingClientRect().width > 0;
    const column = table.tHead.querySelector('th.example');
    return {
      column: shown(column),
      rows: [...table.tBodies[0].rows].map(row => {
        const links = [...row.querySelectorAll('td.example a, .sub-example a')].filter(shown);
        return [row.querySelector('a[data-opens=archetype]').dataset.key,
                links.map(a => [a.innerText.trim(), a.getAttribute('href')])];
      }),
      sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    }; }"""


_SPLIT_CARD = "Force of Negation"


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_a_cards_usage_table_links_the_best_deck_of_each_archetype_running_it(
    chromium, record, width
):
    # #430 on the real record: each row links the best recent deck of that
    # archetype that runs the card, on the board picked, and a click opens it. At
    # desktop width it is the table's last column. On a phone the column goes and
    # the link is the line under the name, naming itself there (ruled 2026-12-15).
    # Force of Negation is in main and side boards both: under Side 16 of its 32
    # rows link another deck than under either board, so the board moves the links.
    canon = _SPLIT_CARD.lower()
    either, side = _record_picks(canon), _record_picks(canon, "Side")
    page = _loaded(chromium, record, width)
    try:
        shots.tab(page, "Cards")
        shots.pick(page, "Card", _SPLIT_CARD)
        card = _card_titled(page, "Usage")
        card.locator(".usage-table").wait_for(timeout=30_000)
        drawn = page.evaluate(_USAGE_EXAMPLES_DRAWN)
        link = card.locator("td.example a, .sub-example a").locator("visible=true").first
        link.scroll_into_view_if_needed()
        opened = _opened_by(page, link)
        page.evaluate("() => document.querySelectorAll('.usage-table')"
                      ".forEach(table => { table.dataset.was = 'either'; })")
        shots.chip(page, "Board", "Side")
        page.wait_for_function(
            "() => [...document.querySelectorAll('.usage-table')].some(table =>"
            " table.getBoundingClientRect().height > 0 && !table.dataset.was)",
            timeout=30_000)
        drawn_side = page.evaluate(_USAGE_EXAMPLES_DRAWN)
    finally:
        page.close()

    said = "" if width == "desktop" else "Deck example, "

    def expected(picks, rows):
        def links(tag):
            if tag not in picks:
                return []
            text, href = _example_link(picks[tag])
            return [[said + text, href]]
        return [[tag, links(tag)] for tag, _ in rows]

    assert drawn["column"] == (width == "desktop")
    assert len(drawn["rows"]) > 5 and drawn["rows"] != drawn_side["rows"]
    assert drawn["rows"] == expected(either, drawn["rows"])
    assert opened == drawn["rows"][0][1][0][1]
    assert drawn_side["rows"] == expected(side, drawn_side["rows"])
    assert drawn["sideways"] <= 0 and drawn_side["sideways"] <= 0
