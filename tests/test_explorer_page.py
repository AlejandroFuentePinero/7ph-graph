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

import gc
import importlib.util
import json
import re
import shutil
from collections import Counter
from contextlib import contextmanager
from datetime import datetime, timedelta
from functools import cache
from itertools import combinations
from pathlib import Path

import gradio as gr
import pytest

from graph7ph import community, numfmt, palette, parts, theme
from graph7ph.app import (
    _FAQ_ENTRIES,
    Pages,
    _distinguish,
    _finishes_card,
    _head_to_head,
    _leaderboard_box,
    _pilot_tiles,
    _played_with_card,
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
    Cooccurrence,
    DeckExample,
    Edge,
    Node,
    Partner,
    PilotDeck,
    Subgraph,
    card_deck_counts,
    deck_examples,
    pilot_catalogue,
)
from graph7ph.theme import (
    FIGURE_BLUE,
    FINISHES_JS,
    FONTS,
    HEAD_TO_HEAD_JS,
    HEADER_ONE_ROW_PX,
    STANDINGS_JS,
    TOKENS,
    contrast_ratio,
    specialisation_js,
)
from graph7ph.trends import (
    NotEnoughHistory,
    RaceCell,
    archetype_timeline,
    archetypes_with_history,
    latest_deck_year,
    meta_share_over_time,
)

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
    """A ``#rrggbb`` token as the browser reports a computed colour, or a variable
    the server writes (``var(--hue-1)``) as the dark page draws it (#451)."""
    if hex_.startswith("var(--"):
        hex_ = theme.variables("dark")[hex_[6:-1]]
    value = hex_.lstrip("#")
    return "rgb({}, {}, {})".format(*(int(value[i:i + 2], 16) for i in (0, 2, 4)))


class _DarkByDefault:
    """A Chromium whose pages and contexts open with the system asking for dark,
    unless a test asks for another setting.

    The app follows the reader's system (issue #451) and Playwright's pages ask for
    light by default, so without this every test written for the dark page would
    grade Paper. The dark page is the one most of these tests pin, as main draws it.
    """

    def __init__(self, engine):
        self._engine = engine

    def new_page(self, **options):
        return self._engine.new_page(**({"color_scheme": "dark"} | options))

    def new_context(self, **options):
        return self._engine.new_context(**({"color_scheme": "dark"} | options))


def _solid(computed: str) -> tuple[int, int, int] | None:
    """An opaque computed colour as the 8-bit channels it paints, or None for one with
    an alpha. A colour mixed in the browser (``color-mix()``, #451) is reported in
    ``color(srgb ...)`` form, with channels from 0 to 1, where a hex is ``rgb()``."""
    if found := re.fullmatch(r"rgb\((\d+), (\d+), (\d+)\)", computed):
        return tuple(int(channel) for channel in found.groups())
    if found := re.fullmatch(r"color\(srgb ([\d.]+) ([\d.]+) ([\d.]+)\)", computed):
        return tuple(round(float(channel) * 255) for channel in found.groups())
    return None


@pytest.fixture(scope="module")
def chromium():
    """A Chromium to load the explorer in, or a skip naming what is missing."""
    with sync_playwright() as play:
        try:
            engine = play.chromium.launch()
        except Exception as missing:  # noqa: BLE001 - any launch failure is the same skip
            pytest.skip(f"no Chromium to load the explorer in: {missing}")
        yield _DarkByDefault(engine)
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


# The archetype in each place of an event of the seasons record, first place first,
# by year. Every event of a year seats the same field, so the archetype in the
# first two places is clear of the middle of the field and the one in the last two
# is clear under it.
SEASONS = {
    2024: ["Oracle"] * 2 + ["Grixis"] * 3 + ["Boros Moonshine"] * 3 + ["Storm"] * 2
          + ["Rogue"] * 2,
    2025: ["Oracle"] * 2 + ["Cradlehoof"] * 2 + ["Grixis"] * 3 + ["Boros Moonshine"]
          + ["Storm"] + ["Reanimator"] + ["Rogue"] * 2,
}


@pytest.fixture(scope="module")
def seasons(tmp_path_factory, snapshot_dir):
    """The explorer over a record with a field to table (issue #441): the suite's
    snapshot, and four events of twelve in each of two years (:data:`SEASONS`).

    The suite's own two events published a handful of the field they declare, so
    no archetype of it has a finish and its Metagame is one line. These eight
    published every place, each to a pilot of its own. 2024 holds five archetypes
    and 2025 seven, so a year picked is told from the other by its rows, and the
    archetypes have a page, which neither of the suite's has.
    """
    root = tmp_path_factory.mktemp("seasons")
    snap = root / "snap"
    shutil.copytree(snapshot_dir, snap)
    decks = json.loads((snap / "decks.json").read_text())
    template = decks[0]
    for year, seats in SEASONS.items():
        for month in (2, 5, 8, 11):
            event = f"Field{year % 100}{month:02d}"
            for place, archetype in enumerate(seats, start=1):
                tag = "engine:" + archetype.lower().replace(" ", "-")
                decks.append({
                    **template,
                    "deckId": f"{event}-{place}",
                    "name": f"{place}th Entrant {event} {place} - {archetype} - {event}",
                    "deckName": archetype,
                    "pilot": f"{event}-{place}",
                    "event": event, "eventId": f"evt_{event}", "eventSize": len(seats),
                    "placement": place, "placementNorm": (place - 1) / (len(seats) - 1),
                    "createdAt": f"{year}-{month:02d}-10T00:00:00+00:00",
                    "updatedAt": f"{year}-{month:02d}-10T00:00:00+00:00",
                    "engineTags": [tag], "engineTagLabels": {tag: archetype},
                    "primaryTag": tag, "primaryTagWeights": {tag: 100},
                })
    (snap / "decks.json").write_text(json.dumps(decks))
    index = json.loads((snap / "cards_index.json").read_text())
    index["decks"].update({deck["deckId"]: {"m": [], "s": []} for deck in decks
                           if deck["deckId"] not in index["decks"]})
    (snap / "cards_index.json").write_text(json.dumps(index))
    build_graph(load_snapshot(snap), root / "graph")
    with _explorer_over(root / "graph") as url:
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
        ("Players", None, [("Player", PILOT)]),
        ("Players", "Head-to-head", [("Player", PILOT), ("Second player (required)", PILOT_B)]),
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


def test_the_standings_draw_no_table_frame_on_the_real_record(chromium):
    # The standings, where they are drawn: the suite's snapshot has no race, so its
    # explorer does not draw them. What the stylesheet makes of the table's markup
    # is held everywhere on a stand-in (`tests/test_page_style.py`); this holds the
    # table the app really builds and the block it really sets it in. Graded on the real record and skipped where
    # it is absent or built from other sources, as `conftest.live_graph` is.
    artifact = artifact_path()
    if not database_path(artifact).exists():
        pytest.skip(f"no graph artifact at {artifact}; build one with `uv run graph7ph build`")
    if staleness(artifact):
        pytest.skip(f"cannot grade the real record: {staleness(artifact)}")

    with _explorer_over(artifact) as url:
        page = _loaded(chromium, url)
        tab = "Player leaderboard"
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


# Metagame's table of a year's field (issue #441), read off the open tab: its card's
# title and the inside of its card, each heading on show with the lines it takes and
# the way it says it is sorted, and for each row what it states and how that is
# drawn. A share is its number, the exact share its markup carries (`--share`), its
# bar on its track and each year's bar in the frame it stands in. A finish is its
# figure, what it sorts by, and the range's track with the bar and the dot on it,
# each with where its markup puts it (`--lo`, `--hi`, `--at`).
_FIELD_TABLE = "() => { const open = " + _OPEN_TAB + """;
    const box = el => { const r = el.getBoundingClientRect();
                        return {left: r.left, right: r.right, top: r.top, bottom: r.bottom,
                                width: r.width, height: r.height}; };
    const shown = el => el.getBoundingClientRect().width > 0;
    const set = (el, name) => parseFloat(getComputedStyle(el).getPropertyValue(name));
    // The lines some text is set on: its boxes, top to bottom, a new line wherever
    // one starts under the last. From `start` for `length` characters of each text
    // node where they are given, and the whole of the text where not.
    const lines = (el, start, length) => {
      const boxes = [];
      const walk = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
      for (let node = walk.nextNode(); node; node = walk.nextNode()) {
        const range = document.createRange();
        range.setStart(node, start ?? 0);
        range.setEnd(node, length === undefined ? node.length : start + length);
        boxes.push(...[...range.getClientRects()].filter(r => r.width > 0));
      }
      boxes.sort((a, b) => a.top - b.top);
      let count = 0, foot = -Infinity;
      for (const r of boxes) { if (r.top > foot - 3) count += 1; foot = Math.max(foot, r.bottom); }
      return count;
    };
    const card = open.querySelector('.field-card');
    const table = card.querySelector('.field table.data-table');
    const style = getComputedStyle(card), around = card.getBoundingClientRect();
    return {
      title: card.querySelector('.t-result-title').textContent,
      inside: {
        left: around.left + parseFloat(style.paddingLeft) + parseFloat(style.borderLeftWidth),
        right: around.right - parseFloat(style.paddingRight) - parseFloat(style.borderRightWidth)},
      table: box(table),
      headings: [...table.tHead.rows[0].cells].filter(shown).map(heading => ({
        words: heading.textContent.replace(/\\s+/g, ' ').trim(),
        lines: lines(heading),
        sorted: heading.getAttribute('aria-sort'),
        arrow: heading.querySelector('button')
          ? getComputedStyle(heading.querySelector('button'), '::after').content : null,
      })),
      rows: [...table.tBodies[0].rows].map(row => {
        const name = row.querySelector('a[data-opens=archetype]');
        const finish = row.querySelector('.finish'), range = row.querySelector('.finish-range');
        const bar = range && range.querySelector('i'), dot = range && range.querySelector('b');
        const under = cell => { const sub = cell.querySelector('.sub');
                                return shown(sub) ? sub.textContent : null; };
        return {
          rank: row.cells[0].textContent, name: name.textContent, key: name.dataset.key,
          // The words of the name that are set on more than one line.
          split: [...name.textContent.matchAll(/\\S+/g)]
            .filter(word => lines(name, word.index, word[0].length) > 1).map(word => word[0]),
          said: row.querySelector('.share-now').textContent,
          exact: 100 * set(row.querySelector('.share-track'), '--share'),
          track: box(row.querySelector('.share-track')),
          bar: box(row.querySelector('.share-bar')),
          decks: under(row.querySelector('.share-now').closest('td')),
          frame: box(row.querySelector('.share-history')),
          years: [...row.querySelectorAll('.share-year')].map(year => ({
            // What its lane says in the box (#448), year first: "2023: 10%".
            said: year.parentNode.dataset.tipMore.slice(-4) + ': ' + year.parentNode.dataset.tip,
            exact: 100 * set(year, '--share'), box: box(year),
            lit: year.classList.contains('now'),
            colour: getComputedStyle(year).backgroundColor,
          })),
          finish: finish.textContent, by: parseFloat(finish.closest('td').dataset.v),
          state: ['above', 'below'].find(state => finish.classList.contains(state)) || '',
          ink: getComputedStyle(finish).color,
          between: under(finish.closest('td')),
          range: {
            drawn: shown(range), track: box(range),
            state: ['above', 'below'].find(state => range.classList.contains(state)) || '',
            at: set(dot, '--at'), dot: box(dot), dot_ink: getComputedStyle(dot).backgroundColor,
            lo: bar && set(bar, '--lo'), hi: bar && set(bar, '--hi'),
            bar: bar && box(bar), bar_ink: bar && getComputedStyle(bar).backgroundColor,
          },
        }; }),
    }; }"""


def _percent(said: str) -> float:
    return float(re.search(r"([\d.]+)%", said).group(1))


def _assert_said_rounds(said: str, exact: float) -> None:
    """The share written is the exact one rounded to the step it is written in: a
    whole percent, or two decimals within a point of either end (issue #399)."""
    written = re.search(r"([\d.]+)%", said).group(1)
    half_step = 0.005 if "." in written else 0.5
    assert abs(float(written) - exact) <= half_step + 1e-9, (said, exact)


def _field_read(page) -> dict:
    """:data:`_FIELD_TABLE`, once the card is drawn."""
    page.locator(".field-card .field tbody tr").locator("visible=true").first.wait_for(
        timeout=30_000)
    return page.evaluate(_FIELD_TABLE)


# The ink of a finish in each state: its figure, its range's bar and its dot.
_FINISH_INKS = {
    "above": (palette.CATEGORICAL[2],) * 3,
    "below": (palette.CATEGORICAL[7],) * 3,
    "": (TOKENS["text"], TOKENS["text-mute"], TOKENS["text-dim"]),
}


def _assert_the_table_draws_what_it_states(page, width: str) -> dict:
    """Metagame's table, as drawn: every bar is as long as the share written beside
    it says, every range is where its numbers put it and in the ink of the state
    those numbers make, each on one scale down the table, and the table is inside
    its card. Hands the reading back."""
    read = _field_read(page)
    _assert_tables_fit_and_are_plain(page, f"Metagame at {width}")
    assert read["table"]["right"] <= read["inside"]["right"] + 0.5
    year = read["title"][-4:]
    assert read["title"] == f"The field in {year}"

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
        # The picked year's bar is the lit one, and the row's share is that year's.
        assert [at["said"][:4] for at in row["years"] if at["lit"]] == [year], row
        (lit,) = [at for at in row["years"] if at["lit"]]
        assert _percent(lit["said"]) == _percent(row["said"]), row
        # A finish is in a state only when its whole range is on one side of the
        # middle, the figure and the range are in the same one, and the figure is
        # the mean it sorts by, under the mark of its state.
        drawn = row["range"]
        state = ("above" if drawn["lo"] > 0.5 else "below" if drawn["hi"] < 0.5 else "")
        assert (row["state"], drawn["state"]) == (state, state), row
        mark = {"above": "▲ ", "below": "▼ ", "": ""}[state]
        assert row["finish"] == mark + f"{row['by']:.2f}", row
        assert abs(row["by"] - drawn["at"]) <= 1e-4, row
        figure, _, _ = _FINISH_INKS[state]
        assert row["ink"] == _rgb(figure), row

    if width == "phone":
        # Five columns are left. The decks are under the share and the range, in
        # words, under the mean, and no name is broken inside a word.
        headed = [heading["words"] for heading in read["headings"]]
        assert [words for words in headed if not words.startswith("Change from")] == [
            "#", "Archetype", "Share of decks", "Mean finish 1 = first"], headed
        assert len(headed) <= 5
        for row in rows:
            assert re.fullmatch(r"[\d,]+ decks?", row["decks"]), row
            low, high = map(float, row["between"].split(" to "))
            assert abs(low - row["range"]["lo"]) <= 0.005 + 1e-4, row
            assert abs(high - row["range"]["hi"]) <= 0.005 + 1e-4, row
            assert not row["range"]["drawn"] and row["frame"]["width"] == 0, row
            assert row["split"] == [], row
        return read

    # On a wider screen neither is written under its figure: each has its column.
    assert {(row["decks"], row["between"]) for row in rows} == {(None, None)}
    # One scale for the years: the tallest bar on the table fills its frame, each
    # stands on the frame's foot, and each is read back as the share its year
    # carries, which its title writes rounded. The lit one is in the charts' blue
    # and the others are set back.
    tallest = max(at["exact"] for row in rows for at in row["years"])
    assert len({round(row["frame"]["height"], 1) for row in rows}) == 1
    for row in rows:
        a_pixel = tallest / row["frame"]["height"]
        assert [at["said"][:4] for at in row["years"]] == sorted(
            at["said"][:4] for at in row["years"]), row
        for at in row["years"]:
            assert abs(at["box"]["bottom"] - row["frame"]["bottom"]) <= 0.5, row
            assert abs(at["box"]["height"] * a_pixel - at["exact"]) <= a_pixel, row
            _assert_said_rounds(at["said"], at["exact"])
            assert at["colour"] == _rgb(
                palette.CATEGORICAL[0] if at["lit"] else TOKENS["text-mute"]), row
        assert row["split"] == [], row
    # And one for the finishes: every track starts at one point and is one length,
    # from last at its left edge to first at its right. The dot's middle is at the
    # mean and the bar runs between the two ends of the range, to within a pixel.
    assert len({(round(row["range"]["track"]["left"], 1),
                 round(row["range"]["track"]["width"], 1)) for row in rows}) == 1
    for row in rows:
        drawn = row["range"]
        track = drawn["track"]

        def placed(share: float) -> float:
            return track["left"] + share * track["width"]

        assert abs((drawn["dot"]["left"] + drawn["dot"]["right"]) / 2
                   - placed(drawn["at"])) <= 1, row
        assert abs(drawn["bar"]["left"] - placed(drawn["lo"])) <= 1, row
        assert abs(drawn["bar"]["right"] - placed(drawn["hi"])) <= 1, row
        _, bar, dot = _FINISH_INKS[drawn["state"]]
        assert (drawn["bar_ink"], drawn["dot_ink"]) == (_rgb(bar), _rgb(dot)), row
    return read


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_metagames_table_draws_every_share_and_finish_as_stated(chromium, seasons, width):
    # Issues #334 and #441: who is played and what wins is one table. How long a bar
    # is drawn and where a range sits are the stylesheet's arithmetic on what the
    # markup carries, so only the drawn page can say the picture agrees with its
    # numbers. On the seasons record all three states of a finish are on one page.
    page = _loaded(chromium, seasons, width)
    try:
        read = _assert_the_table_draws_what_it_states(page, width)
        assert [row["name"] for row in read["rows"]] == [
            "Grixis", "Cradlehoof", "Oracle", "Rogue", "Storm", "Boros Moonshine",
            "Reanimator"]
        shots.chip(page, "Year", "2024")
        page.locator(".field-card .t-result-title", has_text="2024").wait_for(timeout=30_000)
        earlier = _assert_the_table_draws_what_it_states(page, width)
    finally:
        page.close()

    # Oracle fills the first two places of every event and Rogue the last two;
    # Boros Moonshine sat in the middle of 2024's and was clear under it in 2025.
    assert {row["name"]: row["state"] for row in read["rows"]} == {
        "Grixis": "above", "Cradlehoof": "above", "Oracle": "above", "Rogue": "below",
        "Storm": "below", "Boros Moonshine": "below", "Reanimator": "below"}
    assert {row["name"]: row["state"] for row in earlier["rows"]} == {
        "Boros Moonshine": "", "Grixis": "above", "Oracle": "above", "Rogue": "below",
        "Storm": "below"}


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_the_table_draws_what_it_states_in_every_year_of_the_real_record(
    chromium, record, width
):
    # The real record's table: some thirty rows a year over four years, with names
    # long enough to wrap on a phone. Nothing in it is cut off at 390px, and no
    # name is broken inside a word at any width.
    page = _loaded(chromium, record, width)
    try:
        years = _chips(page)["Year"]
        read = {years[0]: _assert_the_table_draws_what_it_states(page, width)}
        for year in years[1:]:
            shots.chip(page, "Year", year)
            page.locator(".field-card .t-result-title", has_text=year).wait_for(
                timeout=30_000)
            read[year] = _assert_the_table_draws_what_it_states(page, width)
    finally:
        page.close()

    assert len(years) > 1 and all(len(table["rows"]) > 20 for table in read.values())
    # The first year on record has no change to state, so a column fewer.
    heads = {year: [heading["words"] for heading in table["headings"]]
             for year, table in read.items()}
    assert [any(words.startswith("Change from") for words in heads[year])
            for year in years] == [True] * (len(years) - 1) + [False]


def _tabled(page) -> dict:
    """What the tab holds, top to bottom: each card on show by its title, whether
    the year's control is over the first of them, and how many charts of the
    chart library are drawn."""
    return page.evaluate(
        "() => { const open = " + _OPEN_TAB + """;
            const box = el => el.getBoundingClientRect();
            // Gradio sets a group as two boxes of one class, one in the other.
            const cards = [...open.querySelectorAll('.insight-card')]
              .filter(card => box(card).height > 0
                              && !card.parentElement.closest('.insight-card'));
            const year = [...open.querySelectorAll('fieldset')]
              .find(group => group.querySelector('[data-testid=block-info]')
                                  .textContent.trim() === 'Year');
            const lede = open.querySelector('.t-lede');
            return {
              titles: cards.map(card => card.querySelector('.t-result-title').textContent),
              captions: [...cards[0].querySelectorAll('.caption')].map(c => c.textContent),
              lede_over_year: box(lede).bottom <= box(year).top,
              year_over_card: box(year).bottom <= box(cards[0]).top,
              charts: open.querySelectorAll('.js-plotly-plot').length,
              sideways: document.documentElement.scrollWidth
                        - document.documentElement.clientWidth,
            }; }""")


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_metagame_is_its_lede_the_year_and_one_card_with_no_chart(chromium, seasons, width):
    # Issue #441: Metagame is the whole field as one table, under the year it is
    # of. It was a list of the latest year's shares and, under the year, a scatter
    # of the picked one's. Nothing on the tab draws a chart, at any width, and the
    # page does not scroll sideways.
    errors = []
    page = _loaded(chromium, seasons, width)
    page.on("pageerror", lambda error: errors.append(str(error)))
    try:
        _field_read(page)
        opened = _tabled(page)
        shots.chip(page, "Year", "2024")
        page.locator(".field-card .t-result-title", has_text="2024").wait_for(timeout=30_000)
        earlier = _tabled(page)
    finally:
        page.close()

    # The captions by hand, off the seats. In 2025 Oracle, Cradlehoof and Grixis sit
    # in the first seven places of twelve, and each is clear of the middle. Its 48
    # seats and the suite's own three decks, at two more events, are 51 decks over
    # 6 events, and it is the latest year, still filling. In 2024 Oracle and Grixis
    # are above the middle and Boros Moonshine, 6th to 8th, is under it.
    assert opened == {
        "titles": ["The field in 2025"], "lede_over_year": True,
        "year_over_card": True, "charts": 0, "sideways": 0,
        "captions": [
            "3 of the 7 most played archetypes finished above the middle of the field, "
            "3 by more than their 90% range.",
            "The archetypes with at least 1% of the year's decks, of 7 played. "
            "2025 so far: 6 events, 51 decks."]}
    assert earlier == {
        **opened, "titles": ["The field in 2024"],
        "captions": [
            "2 of the 5 most played archetypes finished above the middle of the field, "
            "2 by more than their 90% range.",
            "The archetypes with at least 1% of the year's decks, of 5 played. "
            "2024: 4 events, 48 decks."]}
    assert errors == []


def _sorted_by(read: dict) -> list[tuple]:
    """The headings that say they are sorted by: their words, which way, and the
    arrow drawn after them."""
    return [(heading["words"], heading["sorted"], heading["arrow"])
            for heading in read["headings"] if heading["sorted"]]


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_a_year_picked_is_the_tables_and_a_heading_sorts_it(chromium, seasons, width):
    # AC (#441): the table is the picked year's, and a heading sorts it in the
    # page. 2024 is the first year of the seasons record: five archetypes where
    # 2025 has seven, no change to state, and its own bar lit, the first of two.
    # A click on "Mean finish" puts the best first by the mean it is and not the
    # one it reads, a second turns the order round, and "Archetype" is A to Z. The
    # sorted heading says which way. On a phone the click is a tap.
    page = _loaded(chromium, seasons, width)

    def press(words: str) -> dict:
        heading = page.locator(".field th button", has_text=words).locator("visible=true")
        (heading.tap if width == "phone" else heading.click)()
        return page.evaluate(_FIELD_TABLE)

    try:
        latest = _field_read(page)
        shots.chip(page, "Year", "2024")
        page.locator(".field-card .t-result-title", has_text="2024").wait_for(timeout=30_000)
        picked = _field_read(page)
        best = press("Mean finish")
        worst = press("Mean finish")
        named = press("Archetype")
    finally:
        page.close()

    def headed(read: dict) -> list[str]:
        return [heading["words"] for heading in read["headings"]]

    assert (latest["title"], len(latest["rows"])) == ("The field in 2025", 7)
    assert (picked["title"], len(picked["rows"])) == ("The field in 2024", 5)
    assert "Change from 2024" in headed(latest)
    assert not [words for words in headed(picked) if words.startswith("Change")]
    assert {tuple(at["lit"] for at in row["years"]) for row in latest["rows"]} == {
        (False, True)}
    assert {tuple(at["lit"] for at in row["years"]) for row in picked["rows"]} == {
        (True, False)}
    # It opens most played first, which the share's heading says.
    assert _sorted_by(picked) == [("Share of decks", "descending", '" ↓"')]

    # Worked by hand off the seats: Oracle's two decks finished 1st and 2nd of
    # twelve, Grixis 3rd to 5th, Boros Moonshine 6th to 8th, Storm 9th and 10th,
    # and Rogue last.
    by_mean = ["Oracle", "Grixis", "Boros Moonshine", "Storm", "Rogue"]
    assert [row["name"] for row in best["rows"]] == by_mean
    assert [row["by"] for row in best["rows"]] == sorted(
        (row["by"] for row in picked["rows"]), reverse=True)
    assert _sorted_by(best) == [("Mean finish 1 = first", "descending", '" ↓"')]
    assert [row["name"] for row in worst["rows"]] == by_mean[::-1]
    assert _sorted_by(worst) == [("Mean finish 1 = first", "ascending", '" ↑"')]
    assert [row["name"] for row in named["rows"]] == sorted(by_mean)
    assert _sorted_by(named) == [("Archetype", "ascending", '" ↑"')]


# The three desktop widths the table is held to its card at. The page is open since
# #455 (the pick on #415), so the card is the window less its gutters at each of them.
_DESKTOPS = [1280, 1440, 1920]


def _assert_every_heading_is_one_line_and_the_table_fits(chromium, url: str, pixels: int):
    page = chromium.new_page(viewport={"width": pixels, "height": 900})
    try:
        page.goto(url, wait_until="networkidle")
        shots.tab(page, "Metagame")
        read = _field_read(page)
        sideways = _sideways_scroll(page)
    finally:
        page.close()
    assert [heading["words"] for heading in read["headings"]][:4] == [
        "#", "Archetype", "Share of decks", "Decks"]
    assert [heading["words"] for heading in read["headings"]][-4:] == [
        "Mean finish 1 = first", "last90% rangefirst", "Events", "Deck example"]
    assert {heading["lines"] for heading in read["headings"]} == {1}, read["headings"]
    assert read["table"]["right"] <= read["inside"]["right"] + 0.5
    assert read["table"]["left"] >= read["inside"]["left"] - 0.5
    assert [row["split"] for row in read["rows"]] == [[]] * len(read["rows"])
    assert sideways <= 0


@pytest.mark.parametrize("pixels", _DESKTOPS)
def test_every_heading_is_on_one_line_and_the_table_is_no_wider_than_its_card(
    chromium, seasons, pixels
):
    # The owner on the prototype's head (2026-12-15): "columns overall should be a
    # bit cleaner". Every heading is one line, the note in it included, and the ten
    # columns are held to the card: measured, at each width.
    _assert_every_heading_is_one_line_and_the_table_fits(chromium, seasons, pixels)


@pytest.mark.parametrize("pixels", _DESKTOPS)
def test_every_heading_is_on_one_line_on_the_real_record(chromium, record, pixels):
    # The record's own names and figures, which are what the ten columns have to
    # make room for: "Boros Moonshine", "+5.24%", a deck example in every row.
    _assert_every_heading_is_one_line_and_the_table_fits(chromium, record, pixels)


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_an_archetype_in_the_table_opens_its_page_on_the_real_record(chromium, record, width):
    # Issues #333 and #334: an archetype's own share over the years was the focus
    # picker's to draw, and is its page's now. A name in Metagame's table is the way
    # there. The suite's snapshot has no archetype with a page, so this is the real
    # record's, and whichever archetype stands tenth in it.
    page = _loaded(chromium, record, width)
    try:
        _card_titled(page, "The field in").wait_for(timeout=30_000)
        address = _marked(page)
        name = _names_on_show(page, "archetype", ".field").nth(9)
        archetype = name.inner_text()
        name.scroll_into_view_if_needed()

        (name.tap if width == "phone" else name.click)()

        _assert_opened(page, "Archetypes", archetype, address)
        _card_titled(page, "Share over time").wait_for(timeout=30_000)
    finally:
        page.close()


# Every tab, the picks that put its charts on screen, and how many charts a walk
# waits for. Cards is walked twice, since its two views each draw a chart of their
# own: Adoption over time, the page's own markup since #447, as every chart is. The
# suite's snapshot draws a card's adoption in both views; it has no archetype with
# a timeline, no rivalry to chart, and no race. A pilot's page draws none on any
# record (#411), and nor does Metagame, a table since #441.
SUITE_WALK = [
    ("Metagame", [], 0),
    ("Archetypes", [], 0),
    ("Cards", [("Card", CARD)], 1),
    ("Cards", [("View", "Co-occurrence"), ("Card", CARD)], 1),
    ("Players", [("Player", PILOT)], 0),
    ("Player leaderboard", [], 0),
    ("FAQ", [], 0),
]


def _walked(page, walk) -> None:
    """Each tab of ``walk`` in turn with its charts drawn."""
    for name, picks, charts in walk:
        shots.tab(page, name)
        for label, text in picks:
            # The view is a row of chips; everything else picked here is a search.
            (shots.chip if label == "View" else shots.pick)(page, label, text)
        if picks and page.get_by_role("button", name="Draw", exact=True).locator(
                "visible=true").count():
            shots.draw(page, settle=500)
        if charts:
            page.locator(".share-chart").locator("visible=true").nth(charts - 1).wait_for(
                timeout=60_000)
            page.wait_for_timeout(500)


# The same walk over the real record, which draws the charts the suite's snapshot
# cannot. An archetype's page draws two the walk does not wait for, its share
# (#445) and its running count (#442): the tests that read them count them. Pilots
# is walked twice as Cards is: a pilot's page draws no chart since #411, the
# head-to-head none since #422, and the leaderboard none since #396. The picks are
# the acceptance script's own.
RECORD_WALK = [
    ("Metagame", [], 0),
    ("Archetypes", [("Archetype", shots.ARCHETYPE)], 0),
    ("Cards", [("Card", shots.CARD)], 1),
    ("Cards", [("View", "Co-occurrence"), ("Card", shots.CARD),
               ("Second card (optional)", shots.CARD_B)], 1),
    ("Players", [("Player", shots.PILOT)], 0),
    ("Players", [("View", "Head-to-head"), ("Player", shots.PILOT_RIVAL),
                ("Second player (required)", shots.PILOT_B)], 0),
    ("Player leaderboard", [], 0),
    ("FAQ", [], 0),
]


# The first family each painted text and each field computes to, with one text in
# it to name it by, and the faces the document has loaded and the font files it
# fetched. A field's typed text is its value and no text node, so fields are read
# too: Gradio sets them in its own `--font`.
_FACES = r"""() => {
  const faces = {};
  for (const el of document.querySelectorAll('*')) {
    const text = el.matches('input, textarea') ? el.value || el.placeholder :
      [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent).join('').trim();
    const box = el.getBoundingClientRect();
    if (!text || box.width < 1 || box.height < 1) continue;
    const first = getComputedStyle(el).fontFamily.split(',')[0].replace(/["']/g, '').trim();
    faces[first] = faces[first] || text.slice(0, 40);
  }
  return {faces,
          loaded: [...document.fonts].filter(face => face.status !== 'unloaded')
            .map(face => face.family.replace(/["']/g, '')),
          files: performance.getEntriesByType('resource').map(entry => entry.name)
            .filter(name => /\.(woff2?|ttf|otf)(\?|$)/.test(name))};
}"""


@pytest.mark.parametrize(("over", "walk"), [("explorer", SUITE_WALK), ("record", RECORD_WALK)],
                         ids=["suite", "real record"])
def test_every_text_is_set_in_inter_and_the_page_loads_that_one_face(
        chromium, request, over, walk):
    # Issue #456 (the pick on #425): every word and figure is in one face, Inter.
    # Community as a visit finds it, then every tab with its picks drawn. Main set
    # titles in Fraunces and the rest in Hanken Grotesk, and a visit fetched Gradio's
    # IBM Plex Sans or Mono as well, though no text was set in either.
    page = _loaded(chromium, request.getfixturevalue(over), on=None)
    try:
        page.locator("circle.cm-event").first.wait_for()
        read = {"Community": page.evaluate(_FACES)}
        for step in walk:
            _walked(page, [step])
            read[" ".join([step[0], *(text for _, text in step[1])])] = page.evaluate(_FACES)
    finally:
        page.close()

    assert {state: sorted(seen["faces"]) for state, seen in read.items()} == {
        state: ["Inter"] for state in read}, {state: seen["faces"] for state, seen in read.items()}
    assert {family for seen in read.values() for family in seen["loaded"]} == {"Inter"}
    assert [name for seen in read.values() for name in seen["files"]] == []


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


# What the page's palette is, read off the running page: the ground the body is
# painted, whether Gradio's own dark rules are in force (its `dark` class), which of
# the switch's two icons is drawn, the palette the reader pressed for and kept, and
# the address.
_PALETTE_ON = """() => {
  const shown = icon => {
    const drawn = document.querySelector('.theme-switch .' + icon);
    return drawn !== null && getComputedStyle(drawn).display !== 'none';
  };
  return {ground: getComputedStyle(document.body).backgroundColor,
          dark: document.body.classList.contains('dark'),
          sun: shown('sun'), moon: shown('moon'),
          kept: localStorage.getItem('theme'), address: location.href};
}"""


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_a_first_visit_fetches_the_page_once_and_ends_in_the_palette_its_system_asks_for(
        chromium, explorer, scheme):
    # Issue #327: every visit downloaded the page twice. It arrived, found no dark
    # marker in its address, and sent itself to the same address with one, with a
    # blank flash between: about 1.5s more from the live site. The page is counted
    # as the browser fetches it, under each setting an operating system can hand it,
    # at an address that carries a query of the visitor's own. Since #451 a first
    # visit ends in the palette the system asks for, with Gradio's own dark rules in
    # force on the dark page only, and the switch showing the other palette's icon.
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
        on = page.evaluate(_PALETTE_ON)
    finally:
        context.close()

    assert len(documents) == 1
    assert on["ground"] == _rgb(theme.PALETTES[scheme]["bg"])
    assert on["dark"] == (scheme == "dark")
    assert (on["sun"], on["moon"]) == ((True, False) if scheme == "dark" else (False, True))
    # Nothing pressed, so nothing kept; and the address is the one the visitor came in on.
    assert on["kept"] is None
    assert on["address"].endswith("/?from=a-link&year=2025")


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_the_page_as_served_paints_its_systems_ground_before_any_script_runs(
        chromium, explorer, scheme):
    # Issue #327: the stylesheet arrives with the page's script, so until that runs
    # the page is whatever the document itself paints, which was nothing: a white
    # screen ahead of a dark app. Loaded with scripts off, so what is measured is
    # the document as served and nothing a script did to it. Since #451 the document
    # paints the ground of the palette the system asks for, so neither palette's
    # first frame is the other's.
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

    assert painted == _rgb(theme.PALETTES[scheme]["bg"])


def test_the_switch_flips_the_palette_at_once_and_a_reload_keeps_it(chromium, explorer):
    # Issue #451: a reader whose system is light gets Paper; a press of the switch
    # gives them the dark page at once, with no second download, and the page stays
    # dark on their next visit. The press is kept in their browser, never in the
    # address. A second press goes back to Paper, and that is kept too.
    context = chromium.new_context(color_scheme="light")
    page = context.new_page()
    documents = []
    page.on("request", lambda request: request.resource_type == "document"
            and documents.append(request.url))
    try:
        page.goto(explorer, wait_until="networkidle")
        page.get_by_role("tab", name="Metagame", exact=True).wait_for()
        switch = page.get_by_role("button", name="Switch between the light and dark theme")
        first = page.evaluate(_PALETTE_ON)
        switch.click()
        pressed = page.evaluate(_PALETTE_ON)
        fetched = list(documents)
        page.reload(wait_until="networkidle")
        page.get_by_role("tab", name="Metagame", exact=True).wait_for()
        page.wait_for_timeout(500)  # past Gradio's mount, which sets its own class
        kept = page.evaluate(_PALETTE_ON)
        switch.click()
        back = page.evaluate(_PALETTE_ON)
    finally:
        context.close()

    paper, dark = (_rgb(theme.PALETTES[name]["bg"]) for name in ("light", "dark"))
    assert (first["ground"], first["dark"], first["moon"]) == (paper, False, True)
    assert (pressed["ground"], pressed["dark"], pressed["sun"]) == (dark, True, True)
    assert pressed["kept"] == "dark" and fetched == [explorer]
    assert (kept["ground"], kept["dark"], kept["sun"], kept["kept"]) == (dark, True, True, "dark")
    assert (back["ground"], back["dark"], back["moon"], back["kept"]) == (
        paper, False, True, "light")
    assert {on["address"] for on in (first, pressed, kept, back)} == {explorer}


def test_a_kept_palette_wins_over_the_system_from_the_first_frame(chromium, explorer):
    # Issue #451: a press is kept and wins from then on. A reader whose system is
    # dark and who pressed for Paper gets Paper's ground on the first frame of their
    # next visit, before Gradio has mounted to set its own class from the system.
    context = chromium.new_context(color_scheme="dark")
    context.add_init_script("localStorage.setItem('theme', 'light')")
    page = context.new_page()
    try:
        page.goto(explorer, wait_until="commit")
        page.wait_for_function("() => document.body !== null")
        early = page.evaluate("() => getComputedStyle(document.body).backgroundColor")
        page.wait_for_load_state("networkidle")
        page.get_by_role("tab", name="Metagame", exact=True).wait_for()
        page.wait_for_timeout(500)
        late = page.evaluate(_PALETTE_ON)
    finally:
        context.close()

    paper = _rgb(theme.PALETTES["light"]["bg"])
    assert early == paper
    assert (late["ground"], late["dark"], late["moon"]) == (paper, False, True)


def test_throttle_holds_a_new_page_after_an_old_one_is_closed(chromium):
    # Issue #455: the acceptance script kept a page's CDP session under `id(page)`,
    # and a closed page's id is handed to a new one, so a state shot in a fresh
    # context reused a dead session and Playwright raised (the 57th of 80 shots).
    # Python hands a closed page's id on only some of the time, so pages are opened
    # until three new ones have come back with an id already used, and the test
    # fails if fewer did: it would have graded too little.
    seen, reused = set(), 0
    for _ in range(300):
        context = chromium.new_context()
        page = context.new_page()
        reused += id(page) in seen
        seen.add(id(page))
        shots.throttle(page, 0)
        context.close()
        del page, context
        gc.collect()
        if reused == 3:
            break
    assert reused == 3, f"only {reused} of {len(seen)} pages came back with a used id"


def _open_tab_across(page) -> tuple[float, float, int]:
    """The open tab's left and right edges, and the window's width less its scrollbar."""
    return page.evaluate(
        "() => { const box = " + _OPEN_TAB + ".getBoundingClientRect();"
        " return [box.left, box.right, document.documentElement.clientWidth]; }"
    )


@pytest.mark.parametrize("pixels", [1100, 1280, 1440, 1920, 2560])
def test_every_page_but_the_faq_takes_the_window_less_a_32px_gutter(
    chromium, explorer, pixels
):
    # Issue #455, the pick on #415 (2026-12-16): the column #327 capped at 1,280px
    # left most of a wide window empty. The page takes the window less a 32px gutter
    # each side, as anzrcdata.com does. At 1,280 and below that is what the column
    # gave too, so nothing there moves.
    page = chromium.new_page(viewport={"width": pixels, "height": 900})
    found = {}
    try:
        page.goto(explorer, wait_until="networkidle")
        page.locator("circle.cm-event").first.wait_for()
        found["Community"] = _open_tab_across(page), _sideways_scroll(page)
        for name in ("Player leaderboard", "Metagame"):
            shots.tab(page, name)
            found[name] = _open_tab_across(page), _sideways_scroll(page)
        for name, label, subject in (("Players", "Player", PILOT), ("Cards", "Card", CARD)):
            shots.tab(page, name)
            shots.pick(page, label, subject)
            _results_on_show(page).first.wait_for(timeout=20_000)
            shots.wait(page, 1500)
            found[name] = _open_tab_across(page), _sideways_scroll(page)
    finally:
        page.close()

    for name, ((left, right, window), sideways) in found.items():
        assert window == pixels, name
        assert (left, window - right) == (32, 32), name
        assert sideways <= 0, name


@pytest.mark.parametrize("pixels", [1920, 2560])
def test_the_faq_alone_keeps_the_column_centred(chromium, explorer, pixels):
    # Issue #455: an answer's line length is held by nothing but the column, so the
    # FAQ keeps today's 1,216px of content, in the middle of the window.
    page = chromium.new_page(viewport={"width": pixels, "height": 900})
    try:
        page.goto(explorer, wait_until="networkidle")
        shots.tab(page, "FAQ")
        left, right, window = _open_tab_across(page)
        sideways = _sideways_scroll(page)
    finally:
        page.close()

    assert window == pixels
    assert right - left == 1216
    assert abs(left - (window - right)) <= 1
    assert sideways <= 0


def _header_parts(page) -> dict[str, dict]:
    """The box of each part of the header, as the browser laid it out."""
    return page.evaluate(
        """() => Object.fromEntries(Object.entries({
             mark: '.brand-mark svg', name: '.brand-name',
             tabs: '[role=tablist]', freshness: '.freshness span',
             switch: '.theme-switch',
           }).map(([part, selector]) => {
             const box = document.querySelector(selector).getBoundingClientRect();
             return [part, {left: box.left, right: box.right, top: box.top,
                            bottom: box.bottom}];
           }))"""
    )


def test_one_slim_row_carries_the_mark_the_name_the_tabs_the_freshness_and_the_switch(page):
    # Issue #327: the title, the tab strip and a heading repeating the open tab took
    # three rows, and the first result on Meta started 454px down a 900px window.
    # Where each part lands is the browser's answer to Gradio's markup and the
    # stylesheet together, so it is read off the running page. The switch between the
    # palettes ends the row (#451), a round button 36px across.
    parts = _header_parts(page)
    order = [parts[part] for part in ("mark", "name", "tabs", "freshness", "switch")]

    # One row: there is a line across the page that passes through all four.
    assert max(box["top"] for box in order) < min(box["bottom"] for box in order)
    # Side by side in reading order, none over another.
    for before, after in zip(order, order[1:]):
        assert before["right"] <= after["left"]
    # And slim: from the top of the tallest part to the foot of the lowest.
    assert max(b["bottom"] for b in order) - min(b["top"] for b in order) <= 48

    switch = parts["switch"]
    assert (switch["right"] - switch["left"], switch["bottom"] - switch["top"]) == (36, 36)
    assert page.locator(".theme-switch").evaluate(
        "button => getComputedStyle(button).borderRadius") == "999px"

    assert page.locator(".brand-name").inner_text() == "7PH Graph"
    assert re.fullmatch(r"\d+ events(, updated \d{1,2} [A-Z][a-z]{2} \d{4})?",
                        page.locator(".freshness").inner_text())
    # Every tab is on the strip, with none scrolled out of it at this width: seven
    # since #437 (eight since #346 put Community first).
    strip = page.locator("[role=tablist]")
    assert strip.get_by_role("tab").count() == 7
    assert strip.evaluate("strip => strip.scrollWidth <= strip.clientWidth")


def test_the_narrowest_one_row_header_holds_every_tab(chromium, record):
    # Issue #332: "Metagame" is 33px wider than "Meta", and the header went to one
    # row at a window 5px too narrow for seven tabs: from 1100 to 1105px the strip
    # was clipped by up to 5px beside the freshness line, with nothing saying it
    # scrolled. At the narrowest window whose header is one row, every tab is on the
    # strip. On the real record, whose freshness line is the width the row is
    # measured against. An eighth tab (#346) moved that window from 1140 to 1240px:
    # at 1140 the eight were clipped by 69px. Seven again since #437, and the window
    # is left where it was.
    page = chromium.new_page(viewport={"width": HEADER_ONE_ROW_PX, "height": 900})
    try:
        page.goto(record, wait_until="networkidle")
        page.get_by_role("tab", name="Metagame", exact=True).wait_for()
        parts = _header_parts(page)
        strip = page.locator("[role=tablist]").evaluate(
            "strip => [strip.scrollWidth, strip.clientWidth]")
    finally:
        page.close()

    order = [parts[part] for part in ("mark", "name", "tabs", "freshness", "switch")]
    assert max(box["top"] for box in order) < min(box["bottom"] for box in order)
    assert strip[0] <= strip[1]


def test_on_a_phone_the_freshness_line_wraps_to_two_lines_beside_the_switch(chromium, record):
    # Issue #451: at 390px the name, the freshness line and the switch do not fit one
    # row, and on #410 the line ran 24px under the name. It takes two lines instead,
    # beside the switch, all three on the one row. On the real record, whose line is
    # the length it has to fit.
    page = chromium.new_page(**shots.VIEWPORTS["phone"])
    try:
        page.goto(record, wait_until="networkidle")
        page.get_by_role("tab", name="Metagame", exact=True).wait_for()
        parts = _header_parts(page)
        height, line = page.locator(".freshness span").evaluate(
            "line => [line.getBoundingClientRect().height,"
            " parseFloat(getComputedStyle(line).lineHeight)]")
    finally:
        page.close()

    order = [parts[part] for part in ("name", "freshness", "switch")]
    assert max(box["top"] for box in order) < min(box["bottom"] for box in order)
    for before, after in zip(order, order[1:]):
        assert before["right"] <= after["left"]
    assert parts["switch"]["right"] <= 390
    assert height == pytest.approx(2 * line, abs=1)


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


@pytest.mark.parametrize("tab", ["Players", "Player leaderboard"])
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
        # suite's snapshot since its share chart became a list (#334). Its plot area
        # was 259px here as a line chart; without the 48px the tighter margins gave,
        # it would have been 211px. A column a quarter since #447.
        shots.tab(page, "Cards")
        shots.pick(page, "Card", CARD)
        page.locator(".share-plot").locator("visible=true").first.wait_for(timeout=30_000)
        plot_area = page.evaluate(
            "() => " + _OPEN_TAB + ".querySelector('.share-plot')"
            ".getBoundingClientRect().width"
        )
    finally:
        page.close()

    assert len(tabs) == 7 and min(tabs) >= 44
    # No room for one row here: the name and the freshness share a line, clear of
    # each other, and the strip has the full width of the line below.
    assert parts["name"]["right"] < parts["freshness"]["left"]
    assert parts["tabs"]["top"] >= max(parts["name"]["bottom"], parts["freshness"]["bottom"])
    assert plot_area >= 255


@pytest.mark.parametrize("width", [360, 375, 390, 412, 430])
def test_a_phone_shows_the_pilots_tabs_whole_and_cuts_the_next_at_the_edge(
    chromium, explorer, width
):
    # Issue #394: pilots are the priority reader, and their two tabs came sixth and
    # seventh of the eight there were, both off a 390px screen until the strip was swiped.
    # They sit straight after Community now, whole on the strip as a visit finds it.
    # The other tabs keep the order they had, with FAQ last. At each phone width
    # from 360px to 430px (issue #470).
    page = chromium.new_page(viewport={"width": width, "height": 844},
                             device_scale_factor=2, is_mobile=True, has_touch=True)
    try:
        page.goto(explorer, wait_until="networkidle")
        page.get_by_role("tab", name="Metagame", exact=True).wait_for()
        strip = page.evaluate(
            """() => { const strip = document.querySelector('[role=tablist]');
               const edge = Math.min(strip.getBoundingClientRect().right, innerWidth);
               return {scrolled: strip.scrollLeft,
                 tabs: [...strip.querySelectorAll('[role=tab]')].map(tab => {
                   const box = tab.getBoundingClientRect();
                   const text = document.createRange(); text.selectNodeContents(tab);
                   const label = text.getBoundingClientRect();
                   const cut = label.left < edge && label.right > edge;
                   return {name: tab.textContent.trim(), tall: box.height, wide: box.width,
                           whole: box.left >= 0 && box.right <= edge,
                           showing: cut ? edge - label.left : 0,
                           hidden: cut ? label.right - edge : 0};
                 })}; }"""
        )
    finally:
        page.close()

    tabs = strip["tabs"]
    assert strip["scrolled"] == 0
    assert [tab["name"] for tab in tabs] == [
        "Community", "Players", "Player leaderboard", "Metagame", "Archetypes", "Cards",
        "FAQ"]
    assert [tab["name"] for tab in tabs if tab["whole"]] == [
        "Community", "Players", "Player leaderboard"]
    assert min(min(tab["tall"], tab["wide"]) for tab in tabs) >= 44
    # The strip scrolls sideways (#172), and what says so is a tab cut at its edge:
    # its label starts inside the strip and ends outside, with enough of it on screen
    # to read as one and enough off it to read as cut. Read as a visit finds the
    # strip, since opening a tab off its edge scrolls it. A tab's padding follows the
    # screen's width (#470), so the next tab, "Metagame", has the same 27.5px of its
    # label showing at every width up to 407px in Chromium on macOS, and more past
    # that. The Linux the checks run on sets the labels a little wider, so less
    # shows there: in Hanken Grotesk the first three were about 7px wider, and Inter
    # there is unmeasured.
    cut = {tab["name"]: (tab["showing"], tab["hidden"]) for tab in tabs if tab["showing"]}
    assert list(cut) == ["Metagame"]
    assert cut["Metagame"][0] >= 15 and cut["Metagame"][1] >= 15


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
    shots.tab(page, "Players")
    assert _draw_buttons(page) == 0

    shots.pick(page, "Player", PILOT)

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
    # over the table it governs (#441): the cut and the focus search over the
    # share chart went with the chart (#334).
    ((year, years),) = _chips(page).items()
    assert year == "Year" and years and all(y.isdigit() for y in years)
    assert _dropdown_labels(page) == []

    shots.tab(page, "Archetypes")
    assert _chips(page) == {}
    assert _dropdown_labels(page) == ["Archetype", "Second archetype (optional)"]

    shots.tab(page, "Players")
    assert _chips(page) == {"View": ["Player overview", "Head-to-head"]}
    assert _dropdown_labels(page) == ["Player"]

    shots.tab(page, "Cards")
    assert _chips(page) == {
        "View": ["Card overview", "Co-occurrence"],
        "Board": ["Main or side", "Main", "Side"],
    }
    assert _dropdown_labels(page) == ["Card"]

    # With no button, a chip has to redraw what it changes: a filter, then the view.
    shots.pick(page, "Card", CARD)
    _results_on_show(page).first.wait_for(timeout=20_000)
    shots.chip(page, "Board", "Side")
    # The board is said once, in the page head (#425).
    page.locator(".page-descriptor", has_text="on the side board").locator(
        "visible=true").first.wait_for(timeout=20_000)
    shots.chip(page, "View", "Co-occurrence")
    page.locator(".results-stack .t-result-title", has_text="Played with").locator(
        "visible=true").wait_for(timeout=20_000)
    shots.chip(page, "Cards to show", "5")
    page.wait_for_function(
        "() => [...document.querySelectorAll('.played-table')].some(table =>"
        " table.getBoundingClientRect().height > 0 && table.tBodies[0].rows.length === 5)",
        timeout=20_000)
    assert _chips(page) == {
        "View": ["Card overview", "Co-occurrence"],
        "Cards to show": ["5", "15", "25"],
    }
    assert _dropdown_labels(page) == ["Card", "Second card (optional)"]


def test_the_head_to_head_keeps_one_draw_that_waits_for_both_pilots(page):
    # Issue #328: a rivalry needs two pilots, so the first pick cannot draw it and
    # this is the one view that keeps a Draw. It used to take a press with a pilot
    # missing, and answered with nothing; now it takes none until both are chosen.
    shots.tab(page, "Players")
    shots.chip(page, "View", "Head-to-head")
    button = page.get_by_role("button", name="Draw", exact=True).locator("visible=true")
    assert button.count() == 1 and button.is_disabled()

    shots.pick(page, "Player", PILOT)
    shots.wait(page, 1500)
    assert button.is_disabled()
    assert _results_on_show(page).count() == 0

    shots.pick(page, "Second player (required)", PILOT_B)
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
_FINDER = "Find players (up to six)"
SEARCHES = [
    ("Archetypes", None, "Archetype", "archetypes with 2+ events"),
    ("Archetypes", None, "Second archetype (optional)", "archetypes with 2+ events"),
    ("Cards", None, "Card", "cards"),
    ("Cards", "Co-occurrence", "Second card (optional)", "cards"),
    ("Players", None, "Player", "players"),
    ("Players", "Head-to-head", "Second player (required)", "players"),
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


# What a search field looks like: the frame round it, the magnifier that leads it,
# the arrow it no longer has, and the edge it takes when it is typed into. Read
# off every search the open tab shows, by its label.
_SEARCH_FRAMES = """() => {
  const ink = (name) => {
    const probe = document.body.appendChild(document.createElement('i'));
    probe.style.color = `var(${name})`;
    const read = getComputedStyle(probe).color;
    probe.remove();
    return read;
  };
  const read = (box) => {
    const frame = box.closest('.container').querySelector(':scope > .wrap');
    const inner = frame.querySelector('.wrap-inner');
    const glass = getComputedStyle(inner, '::before');
    const arrow = frame.querySelector('.icon-wrap');
    const looks = getComputedStyle(frame);
    box.focus();
    const ringed = getComputedStyle(frame);
    const ring = [ringed.outlineStyle, ringed.boxShadow];
    box.blur();
    return {
      radius: looks.borderRadius, edge: looks.boxShadow, fill: looks.backgroundColor,
      glass: [glass.width, glass.height, glass.backgroundColor],
      masked: (glass.maskImage || glass.webkitMaskImage).includes('svg'),
      arrow: !!arrow && getComputedStyle(arrow).display !== 'none',
      ring, height: frame.getBoundingClientRect().height,
    };
  };
  const shown = [...document.querySelectorAll('input[role=combobox]')]
    .filter(box => box.getBoundingClientRect().height > 0);
  return {
    accent: ink('--accent'), bright: ink('--accent-bright'), surface: ink('--surface'),
    fields: Object.fromEntries(shown.map(box => [box.getAttribute('aria-label'), read(box)])),
  };
}"""


def _assert_framed(read: dict, label: str) -> None:
    """The search ``label`` of a ``_SEARCH_FRAMES`` read is the app's one field."""
    field = read["fields"][label]
    assert field["radius"] == "10px", label
    assert field["fill"] == read["surface"], label
    assert read["accent"] in field["edge"] and "1.5px inset" in field["edge"], label
    assert field["glass"] == ["18px", "18px", read["accent"]] and field["masked"], label
    assert not field["arrow"], label
    # Typed into, the edge itself is heavier and brighter: no ring outside the field.
    glow, edge = field["ring"]
    assert glow == "none" and read["bright"] in edge and "2px inset" in edge, label
    assert edge.count("rgb") == 1, label


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_every_search_is_one_framed_field_led_by_a_magnifier(chromium, explorer, width):
    # The Community search (#463) was a frame and the others were a line of text on
    # a panel, which did not read as somewhere to type. Every search is the one
    # field now: the surface, the accent's edge, the 10px corner, a magnifier, no
    # arrow, and the same heavier edge when typed into. Only the size is the page's own:
    # the Community search is the largest, since it is that page's first control.
    heights = {}
    page = _loaded(chromium, explorer, width, on=None)
    try:
        page.locator("#find-a-pilot input").wait_for()
        for tab, view, label, _ in [("Community", None, "Find a player", ""), *SEARCHES]:
            shots.tab(page, tab)
            if view:
                shots.chip(page, "View", view)
            read = page.evaluate(_SEARCH_FRAMES)
            _assert_framed(read, label)
            heights[label] = read["fields"][label]["height"]
    finally:
        page.close()

    hero = heights.pop("Find a player")
    assert len(heights) == len(SEARCHES)
    assert all(hero > height >= 38 for height in heights.values())


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_the_leaderboards_finder_is_the_same_field_standing_alone(chromium, record, width):
    # The finder was a line of text in a panel under a label. It is the app's one
    # search field, alone above the standings: no panel round it, and no label
    # drawn, so the field itself says what it searches and how many it holds. On
    # the real record, since the suite's snapshot draws no leaderboard.
    page = _loaded(chromium, record, width, on="Player leaderboard")
    try:
        page.locator("#find-players input").wait_for()
        read = page.evaluate(_SEARCH_FRAMES)
        drawn = page.evaluate("""() => {
          const field = document.querySelector('#find-players');
          const label = field.querySelector('[data-testid=block-info]').getBoundingClientRect();
          const panel = getComputedStyle(field.closest('.control-panel'));
          const box = field.querySelector('.container > .wrap').getBoundingClientRect();
          const card = document.querySelector('.standings-card').getBoundingClientRect();
          return {
            label: [label.width, label.height], panel: [panel.backgroundColor, panel.borderTopWidth],
            says: field.querySelector('input').placeholder,
            width: box.width, left: box.left, bottom: box.bottom,
            card: [card.left, card.top, card.width],
            sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
          };
        }""")
    finally:
        page.close()

    _assert_framed(read, _FINDER)
    assert read["fields"][_FINDER]["height"] >= 44
    assert drawn["label"] == [1, 1]
    assert drawn["panel"] == ["rgba(0, 0, 0, 0)", "0px"]
    assert re.fullmatch(r"Search [\d,]+ players, up to six to compare", drawn["says"])
    left, top, across = drawn["card"]
    assert abs(drawn["left"] - left) <= 1 and drawn["bottom"] < top
    assert drawn["width"] <= 640 if width == "desktop" else abs(drawn["width"] - across) <= 1
    assert drawn["sideways"] <= 0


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

    shots.tab(page, "Players")
    assert _example_chips(page).count() == 0
    assert page.locator(".examples").locator("visible=true").count() == 0


def test_archetypes_offers_the_most_played_to_try_and_two_picked_are_the_comparison(
    chromium, record
):
    # Issue #340, on the real record, since no archetype of the suite's snapshot has
    # a page. Archetypes opened as two empty boxes: it offers the five most played
    # archetypes to try, read here a second way, off the first five rows of
    # Metagame's table. A chip is a pick like any other. With a second archetype the
    # head is the comparison: named for the pair, every tile both sides' value.
    page = _loaded(chromium, record)
    try:
        listed = page.locator(".field a[data-opens=archetype]").locator(
            "visible=true").all_inner_texts()[:5]
        shots.tab(page, "Archetypes")
        names = _example_chips(page).all_inner_texts()
        assert len(listed) == 5 and names == listed

        _example_chips(page).first.click()
        _card_titled(page, "Running count").wait_for(timeout=30_000)
        head = page.locator("#archetype-page .page-head").locator("visible=true")
        assert _name_of(head.locator(".page-name")) == names[0]
        assert shots.field(page, "Archetype").input_value().startswith(names[0] + " (")
        assert _example_chips(page).count() == 0
        alone = head.locator(".tile-label").all_inner_texts()

        shots.pick(page, "Second archetype (optional)", names[1])
        _named_pair(page, names[0], names[1])
        _card_titled(page, "Running count").wait_for(timeout=30_000)
        labels = head.locator(".tile-label").all_inner_texts()
        values = head.locator(".tile-value").all_inner_texts()
        # Two: who finished better is the running count's headline since #442, and
        # the two shares are Share over time's since #445. Alone the head has three,
        # the first its rank.
        assert [label.upper() for label in labels] == [
            alone[1].upper(), alone[2].upper()]
        assert all(re.fullmatch(r"\S+ vs \S+", value) for value in values), values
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
# its other view. Metagame's one panel is the year's own, over its table
# (#441): it holds one control and is no row to grade.
PANELS = [
    ("Archetypes", None),
    ("Cards", None), ("Cards", "Co-occurrence"),
    ("Players", None), ("Players", "Head-to-head"),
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
    shots.tab(page, "Players")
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

    shots.tab(page, "Players")
    shots.pick(page, "Player", PILOT)
    assert _in_view(page, _settled_top(page, subject))


def test_a_pick_brings_its_result_into_view_on_the_real_record(chromium, record):
    # The picks the suite's snapshot cannot draw: an archetype's page, whose
    # timeline landed 1,330px down a 900px window before #328, and a rivalry. Since
    # #332 the pick draws a whole page, and its head is what comes into view.
    page = _loaded(chromium, record)
    try:
        shots.tab(page, "Archetypes")
        shots.pick(page, "Archetype", shots.ARCHETYPE)
        _card_titled(page, "Running count").wait_for(timeout=30_000)
        archetype = _settled_top(page, page.locator(
            ".view-body", has=page.locator(".page-head")).locator("visible=true").first)

        shots.tab(page, "Players")
        shots.chip(page, "View", "Head-to-head")
        shots.pick(page, "Player", shots.PILOT_RIVAL)
        shots.pick(page, "Second player (required)", shots.PILOT_B)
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
    shots.tab(page, "Players")
    line = page.locator(".t-state", has_text="Drawing…").locator("visible=true")
    assert line.count() == 0

    shots.throttle(page, 1000)
    try:
        shots.pick(page, "Player", PILOT)
        line.wait_for(timeout=10_000)
        assert _results_on_show(page).count() == 0
    finally:
        shots.throttle(page, 0)

    _results_on_show(page).first.wait_for(timeout=20_000)
    line.wait_for(state="hidden", timeout=10_000)


def _channels(colour: str) -> list[float]:
    """A computed ``rgb()`` or ``rgba()`` colour as its numbers, channels 0 to 255.
    A colour mixed in the browser (``color-mix()``, #451) is reported as
    ``color(srgb r g b / a)`` with channels from 0 to 1, so those are scaled."""
    found = [float(n) for n in re.findall(r"[\d.]+(?:e-?\d+)?", colour)]
    if colour.startswith("color(srgb"):
        found[:3] = [channel * 255 for channel in found[:3]]
    return found


def _over(colour: str, ground: str) -> str:
    """``colour`` as it is seen on an opaque ``ground``, as ``#rrggbb``."""
    red, green, blue, *alpha = _channels(colour)
    alpha = alpha[0] if alpha else 1.0
    return "#" + "".join(
        f"{round(top * alpha + under * (1 - alpha)):02x}"
        for top, under in zip((red, green, blue), _channels(ground))
    )


@pytest.mark.parametrize("tab", ["Archetypes", "Cards", "Players"])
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


def _in_the_face(read: dict) -> bool:
    return read["face"].strip("'\"").startswith(FONTS["text"]["family"])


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
    # Issues #411 and #412: a pilot's page is its name in the title role and a
    # descriptor, then the player card, then the Finishes card. The suite's pilot
    # played two events, which are no chart: the leaderboard's box alone in the
    # head, and the facts of each event. And no archetype at three events, so no
    # Specialisation card and nothing in its place (#419): the graph is gone.
    asked = []
    page.on("request", lambda request: "/queue/join" in request.url
            and asked.append(request.post_data_json["data"]))
    shots.tab(page, "Players")
    shots.pick(page, "Player", PILOT)
    _results_on_show(page).first.wait_for(timeout=20_000)
    shots.wait(page, 1000)

    read = page.evaluate(_PAGE_FROM_THE_TOP)

    # The pick is one draw request, the view's key and the pilot, as it was with
    # four cards to draw: the usage record counts a pilot looked up by that key.
    assert [data[0] for data in asked if len(data) == 2] == ["pilot_overview"]
    assert read["order"] == _pilot_page(charted=False)
    assert [box["label"] for box in read["boxes"]] == _BOXES[:1] and _in_the_face(read)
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
        shots.tab(page, "Players")
        shots.pick(page, "Player", pilot)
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
        "A player", "Player, on record from 2022 to 2026.",
        _pilot_tiles([_finish(i, i + 1, 30) for i in range(3)], 170),
        _leaderboard_box(_standing(94, 29, 151, majors=19), 169, (19, 4)))
    said = "Could sit anywhere from 29th to 151st, read off 19 major events"
    with _head_of(chromium, head, width) as page:
        read = page.evaluate(_TRACK)
        named = page.get_by_role("img", name=said).count()
        tip = page.locator(".lead [data-tip]")
        hover = f"{tip.get_attribute('data-tip')}, {tip.get_attribute('data-tip-more')}"

    assert read["track"] > 100
    assert read["bar"] == pytest.approx([28 / 169, 123 / 169], abs=0.005)
    assert read["tick"] == pytest.approx(93.5 / 169, abs=0.005)
    # The rank in the title role, of how many, the track's two ends, and no
    # sentence: the range in numbers is the track's name and its hover text.
    assert read["said"] == ["PLAYER LEADERBOARD", "94th of 169 ranked players",
                            "1st", "169th"]
    assert read["rank"].strip("'\"").startswith(FONTS["text"]["family"])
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
    head = parts.page_head("A player", "Player, on record in 2026.",
                           lead=_leaderboard_box(None, 169, (3, 1)))
    with _head_of(chromium, head) as page:
        read = page.evaluate(_PIPS)

    ink, mute, clear = _rgb(TOKENS["text"]), _rgb(TOKENS["text-mute"]), "rgba(0, 0, 0, 0)"
    assert read["pips"] == [[ink, ink, 10]] * 3 + [[clear, mute, 10]] * 2
    assert read["said"] == ["PLAYER LEADERBOARD", "Not ranked yet", "3 of 5 major events"]


def test_a_drawn_archetype_page_runs_head_then_share_then_finishes(chromium, record):
    # Issue #332: everything about one archetype was split across two tabs, two picks
    # and no numbers. One pick draws its page: the name in the title role, a
    # descriptor and three tiles (four until #445), then its share over time and its
    # running count (#442), with the page's top brought into view. A second
    # archetype is compared on both cards and named in the descriptor. The suite's
    # snapshot has no archetype with a timeline, so this is the real record's.
    page = _loaded(chromium, record)
    try:
        shots.tab(page, "Archetypes")
        opened_on = page.evaluate(
            "() => [..." + _OPEN_TAB + """.querySelectorAll('.page-head, .insight-card')]
                 .filter(part => part.getBoundingClientRect().height > 0).length"""
        )
        shots.pick(page, "Archetype", shots.ARCHETYPE)
        _card_titled(page, "Running count").wait_for(timeout=30_000)
        read = page.evaluate(_PAGE_FROM_THE_TOP)
        name = _name_of(page.locator(".page-name").locator("visible=true"))
        alone = _share_named(page)

        shots.pick(page, "Second archetype (optional)", shots.ARCHETYPE_B)
        _named_pair(page, shots.ARCHETYPE, shots.ARCHETYPE_B)
        _card_titled(page, "Running count").wait_for(timeout=30_000)
        compared = _share_named(page)
    finally:
        page.close()

    # It opens on its picker and nothing else: no head and no card.
    assert opened_on == 0
    assert read["order"] == [*_HEAD, "Share over time", "Running count"]
    assert read["tiles"] == 3 and _in_the_face(read) and name == shots.ARCHETYPE
    # Alone the share card names no archetype (the head does); a pair's key names
    # the two, the first picked first.
    assert alone == []
    assert compared == [shots.ARCHETYPE, shots.ARCHETYPE_B]


def _share_named(page) -> list[str]:
    """The archetypes the open tab's share card names in its key, in order: its key
    lines with a hue, which leaves out the line for a hollow column."""
    return page.evaluate(
        "() => [..." + _OPEN_TAB + """.querySelectorAll('.share-key .share-who')]
             .filter(who => who.getBoundingClientRect().height > 0
                            && who.querySelector('.key-dot'))
             .map(who => who.innerText.trim())"""
    )


def test_the_acceptance_scripts_refused_state_is_a_refusal_on_the_real_record(
    chromium, record
):
    # Issue #408: the script named the pair it expected the app to refuse, a ruling
    # grouped one of the two names under a family (#382), and the pass stopped at its
    # sixth state with no such archetype to pick. The state is driven here as the
    # script drives it. It ends on a pair the page names in its head, the sentence
    # saying the two cannot be compared, and one chart, their share: the running
    # count card holds its title and that sentence, and draws nothing.
    refused = next(shot for shot in shots.recipes() if shot.name == "archetypes-refused")
    page = _loaded(chromium, record, on=None)
    try:
        refused.steps(page)
        head = _name_of(page.locator(".page-name").locator("visible=true"))
        said = page.locator("#archetype-page").get_by_text(
            "so there is no run to compare").locator("visible=true").all_inner_texts()
        charts = _share_named(page)
        count = _card_titled(page, "Running count")
        finishes, plots = count.count(), count.locator("svg").count()
    finally:
        page.close()

    first, second = head.split(" vs ")
    assert len(said) == 1 and re.fullmatch(
        re.escape(f"{first} and {second} ") + "were (never both placed at the same event"
        "|both placed at only 1 event), so there is no run to compare.", said[0]), said
    assert charts == [first, second] and (finishes, plots) == (1, 0)


def test_the_acceptance_script_says_when_a_build_has_no_pair_to_refuse(suite_bundle):
    # The suite's snapshot has no archetype with a page, so no two for the page to
    # refuse. The script stops on a line saying so, where it would otherwise go on to
    # the picker with nothing to type.
    with pytest.raises(SystemExit, match="no two archetypes .* refuses to compare"):
        shots.refused_pair(suite_bundle)


# An archetype's running count read off the page (issue #442): its plot, its corners'
# text and boxes, its key, each ▽ with its box and size, its x title, and whether the
# page scrolls sideways.
_ARCHETYPE_COUNT_DRAWN = """() => {
    const box = el => { const r = el.getBoundingClientRect();
      return {left: r.left, right: r.right, top: r.top, bottom: r.bottom,
              height: r.height}; };
    const card = [...document.querySelectorAll('#archetype-page .count-chart')]
      .find(el => el.getBoundingClientRect().height > 0).closest('.insight-card');
    return {plot: box(card.querySelector('.count-plot')),
            names: [...card.querySelectorAll('.count-who')].map(name => (
              {text: name.innerText, ...box(name)})),
            key: (card.querySelector('.count-key') || {innerText: ''}).innerText,
            bounds: [...card.querySelectorAll('.count-bound')].map(mark => (
              {...box(mark), size: getComputedStyle(mark).fontSize})),
            coin: card.querySelectorAll('polygon.count-coin').length,
            xtitle: card.querySelector('.fin-xtitle').innerText,
            sideways: document.documentElement.scrollWidth
                      - document.documentElement.clientWidth}; }"""


def _count_drawn(page, corners: tuple[str, str]) -> dict:
    """The running count once its corners read ``corners``."""
    page.wait_for_function(
        "(want) => { const shown = [...document.querySelectorAll('#archetype-page .count-who')]"
        ".filter(el => el.getBoundingClientRect().height > 0).map(el => el.innerText);"
        " return JSON.stringify(shown) === JSON.stringify(want); }",
        arg=list(corners), timeout=30_000)
    page.locator("#archetype-page .count-plot").locator("visible=true").scroll_into_view_if_needed()
    return page.evaluate(_ARCHETYPE_COUNT_DRAWN)


def _assert_count_frame(drawn: dict, width: str) -> None:
    """The frame every archetype running count keeps: the head-to-head's plot height
    at the width, both corners inside the plot at its right, no range of a fair
    coin's (the owner's ruling of 2026-12-15), and no sideways scroll."""
    plot = drawn["plot"]
    assert plot["height"] == pytest.approx(160 if width == "phone" else 200, abs=0.5)
    first, second = drawn["names"]
    assert first["top"] - plot["top"] < 12 and plot["bottom"] - second["bottom"] < 12
    for name in (first, second):
        assert name["left"] > plot["left"] and name["right"] <= plot["right"], name
        assert plot["top"] <= name["top"] and name["bottom"] <= plot["bottom"], name
    assert drawn["coin"] == 0 and "coin" not in drawn["key"]
    assert drawn["sideways"] <= 0


def _count_corners(first: str, second: str | None = None) -> tuple[str, str]:
    """What the two corners of an archetype's running count read on the record in
    hand, for archetypes as the picker names them, counted by hand off the
    timeline's finishes as the page's own test counts them
    (``test_the_running_count_draws_the_issues_four_cases_on_the_real_record`` in
    ``test_app_pages.py``): alone, the events its mean finished above and below the
    middle of the field; a pair, the events each finished the better at."""
    conn = open_for_reading(artifact_path())
    tags = {name: tag for name, tag, _ in archetypes_with_history(conn)}
    cells = archetype_timeline(conn, tags[first], tags[second] if second else None).cells
    if second is None:
        finishes = [(cell.mean_norm_a, 0.5) for cell in cells if cell.mean_norm_a is not None]
    else:
        finishes = [(a, b) for (a, _), (b, _) in (cell.drawn() for cell in cells)
                    if a is not None and b is not None]
    # A finish is from the top, so the lower one is the better.
    up = sum(a < b for a, b in finishes)
    down = sum(a > b for a, b in finishes)
    assert up + down, (first, second)
    if second is None:
        return (f"Above the middle at {up}", f"Below the middle at {down}")
    return (f"{first} ahead at {up}", f"{second} ahead at {down}")


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_an_archetypes_running_count_draws_the_issues_four_cases_on_the_real_record(
        chromium, record, width):
    # Issue #442's four cases, picked as a reader picks them, with each corner's count
    # taken by hand off the record in hand (`_count_corners`): the issue's table
    # quotes them off the 2026-12 record, and a refresh moves them.
    page = _loaded(chromium, record, width)
    try:
        shots.tab(page, "Archetypes")
        drawn = {}
        shots.pick(page, "Archetype", "Wheels")
        drawn["Wheels"] = _count_drawn(page, _count_corners("Wheels"))
        shots.pick(page, "Archetype", "Grixis")
        drawn["Grixis"] = _count_drawn(page, _count_corners("Grixis"))
        shots.pick(page, "Second archetype (optional)", "Walks")
        drawn["Walks"] = _count_drawn(page, _count_corners("Grixis", "Walks"))
        shots.pick(page, "Second archetype (optional)", "Aluren")
        drawn["Aluren"] = _count_drawn(page, _count_corners("Grixis", "Aluren"))
    finally:
        page.close()

    for case, read in drawn.items():
        _assert_count_frame(read, width)
        assert read["xtitle"] == ("Events, oldest to newest" if case in ("Wheels", "Grixis")
                                  else "Shared events, oldest to newest").upper(), case
        # The key names the ▽ only where one is drawn.
        assert ("Drawn at the best it could have been" in read["key"]) == bool(
            read["bounds"]), case


# The archetypes of issue #445's cases, as the picker names them.
_SHARE_SIDES = ("Grixis", "Walks", "Cradlehoof")
# The round shares a scale tops out at, the issues' ladder (#445, #447): the first
# at or over the tallest quarter of 50 decks.
_LADDER = (0.005, 0.01, 0.02, 0.03, 0.04, 0.05, 0.06, 0.08, 0.1, 0.12, 0.15, 0.2, 0.25,
           0.3, 0.4, 0.5, 0.6, 0.8, 1)


@cache
def _event_quarters() -> dict[str, tuple[int, int]]:
    """Each event's quarter off raw rows, apart from the app's tools: its earliest
    list's month, in the year of its ``IN_YEAR`` edge."""
    conn = open_for_reading(artifact_path())
    return {event: (year, (first.month - 1) // 3 + 1) for event, year, first in rows(
        conn.execute("MATCH (d:Deck)-[:PLAYED_AT]->(e:Event)-[:IN_YEAR]->(y:Year) "
                     "RETURN e.event, y.year, min(d.createdAt)"))}


def _by_quarter(events) -> dict[tuple[int, int], int]:
    """How many of ``events``, one for each deck counted, fall in each quarter."""
    quarters = _event_quarters()
    return dict(Counter(quarters[event] for event in events))


def _quarter_table(*series: dict) -> dict[tuple[int, int], tuple[int, ...]]:
    """An issue's table off the record in hand: each quarter with an event, its
    decks, then each of ``series``' decks in it. A series no deck is counted in
    would agree with a chart of nothing, so it is refused."""
    conn = open_for_reading(artifact_path())
    field = _by_quarter(event for _, event in rows(conn.execute(
        "MATCH (d:Deck)-[:PLAYED_AT]->(e:Event) RETURN d.deckId, e.event")))
    assert field and all(series), "a series of the table counts no deck of the record"
    return {key: (field[key], *(run.get(key, 0) for run in series)) for key in sorted(field)}


# Issues #445 and #447 each quote a table off the 2026-12 record. A refresh moves
# the newest quarter, so the tables are read off the record in hand instead, by
# raw rows apart from the app's tools. On the bundle of that record the rows below
# give both tables to the figure, and the ladder every scale top the issues quote
# (checked on 2026-12-26, when the first refresh after them turned the quotes red).
@cache
def _share_quarters() -> dict[tuple[int, int], tuple[int, ...]]:
    """Issue #445's table: each quarter with an event, its decks, and those whose
    primary archetype is Grixis, Walks and Cradlehoof."""
    conn = open_for_reading(artifact_path())
    return _quarter_table(*(_by_quarter(event for _, event in rows(conn.execute(
        "MATCH (:Archetype {name: $name})<-[h:HAS_ARCHETYPE]-(d:Deck)-[:PLAYED_AT]->(e:Event) "
        "WHERE h.isPrimary RETURN d.deckId, e.event", {"name": name})))
        for name in _SHARE_SIDES))


def _scale_top(shares) -> float:
    """The round share a scale tops out at, for the ``shares`` of its quarters of 50
    decks or more."""
    tallest = max(shares)
    return next(step for step in _LADDER if step >= tallest)

# The share card read off the page under ``root`` (issues #445, #447): its key, its
# scale, each slot's label, "No event" and columns (hue, cut or zero, the figure as
# shown, its height and the data's), each year line as shown with its box, the
# head's tiles, the running count's corner hues, whether any mark of the chart
# carries a title, and whether the page scrolls sideways.
_SHARE_DRAWN = """(root) => {
    const shown = el => el && el.getBoundingClientRect().height > 0;
    const page = document.querySelector(root);
    const card = [...page.querySelectorAll('.share-chart')].find(shown).closest('.insight-card');
    const data = card.querySelector('.share-data').getBoundingClientRect();
    const box = el => { const r = el.getBoundingClientRect();
      return {left: r.left, right: r.right, top: r.top, bottom: r.bottom}; };
    // What an element shows: an element drawn as nothing reads as its text content.
    const said = el => el && el.getClientRects().length ? el.innerText : '';
    return {
      key: [...card.querySelectorAll('.share-who')].map(el => el.innerText),
      scale: [...card.querySelectorAll('.share-tick')].map(el => el.innerText),
      slots: [...card.querySelectorAll('.share-q')].map(q => ({
        label: said(q.querySelector('.share-qn')),
        gone: said(q.querySelector('.share-gone')),
        thin: q.classList.contains('thin'),
        cols: [...q.querySelectorAll('.share-col')].map(col => ({
          hue: getComputedStyle(col).getPropertyValue('--hue').trim(),
          cut: col.classList.contains('cut'), zero: col.classList.contains('zero'),
          figure: said(col.querySelector('em')),
          height: col.getBoundingClientRect().height,
          top: col.getBoundingClientRect().top})),
      })),
      data: {top: data.top, height: data.height},
      years: [...card.querySelectorAll('.share-yname')].map(el => ({
        text: el.innerText.replace(/\\s+/g, ' ').trim(), ...box(el)})),
      tiles: [...page.querySelectorAll('.page-head .tile')].filter(shown).map(box),
      corners: [...page.querySelectorAll('.count-who .key-dot')].filter(shown).map(
        dot => getComputedStyle(dot).backgroundColor),
      titled: card.querySelectorAll('.share-chart [title]').length,
      sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    }; }"""


def _share_shown(page, years: list[str], root: str = "#archetype-page") -> dict:
    """The share card under ``root`` once its year lines read ``years``."""
    page.wait_for_function(
        "([root, want]) => { const lines = [...document.querySelectorAll(root + ' .share-yname')]"
        ".filter(el => el.getBoundingClientRect().height > 0)"
        ".map(el => el.innerText.replace(/\\s+/g, ' ').trim());"
        " return JSON.stringify(lines) === JSON.stringify(want); }",
        arg=[root, years], timeout=30_000)
    page.locator(f"{root} .share-plot").locator("visible=true").scroll_into_view_if_needed()
    return page.evaluate(_SHARE_DRAWN, root)


def _share_years(sides: tuple[str, ...], width: str) -> list[str]:
    """Each year's line as the issue's table makes it, at ``width``: the year, "so
    far" on the newest, then the share and decks alone, or a pair's two shares and
    decks and the year's decks. A phone drops the unit."""
    lines = []
    table = _share_quarters()
    years = sorted({year for year, _ in table})
    for year in years:
        own = [q for key, q in table.items() if key[0] == year]
        total = sum(q[0] for q in own)
        decks = [sum(q[1 + _SHARE_SIDES.index(side)] for q in own) for side in sides]
        unit = "" if width == "phone" else " decks"
        named = f"{year} so far" if year == years[-1] else str(year)
        if len(sides) == 1:
            lines.append(f"{named} {numfmt.share(decks[0] / total)} "
                         f"{decks[0]:,} / {total:,}{unit}")
        else:
            said = " ".join(f"{numfmt.share(n / total)} {n:,}" for n in decks)
            lines.append(f"{named} {said} of {total:,}{unit}")
    return lines


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_an_archetypes_share_over_time_draws_the_issues_five_cases_on_the_real_record(
        chromium, record, width):
    # Issue #445: Share over time is a column a quarter, read here as a reader picks
    # the issue's five cases and against its table, read off the record in hand
    # (`_share_quarters`). Every mark is derived from the table: a quarter with no
    # event draws nothing (and says so at desktop width), one of none a stub with no
    # figure, one under 50 decks in outline, cut where it passes the scale. The
    # columns' heights stand to the scale, a pair is the palette's first two hues in
    # pick order as its running count is, and the head has three tiles alone and
    # two for a pair.
    cases = [("Grixis",), ("Cradlehoof",), ("Walks",), ("Grixis", "Walks"),
             ("Grixis", "Cradlehoof")]
    page = _loaded(chromium, record, width)
    drawn = {}
    try:
        shots.tab(page, "Archetypes")
        for sides in cases:
            shots.pick(page, "Archetype", sides[0])
            shots.pick(page, "Second archetype (optional)", sides[1] if len(sides) > 1
                       else sides[0])
            drawn[sides] = _share_shown(page, _share_years(sides, width))
    finally:
        page.close()

    hues = [_rgb(hue) for hue in palette.CATEGORICAL[:2]]
    table = _share_quarters()
    years = sorted({year for year, _ in table})
    for sides, read in drawn.items():
        top = _scale_top(row[1 + _SHARE_SIDES.index(side)] / row[0]
                         for side in sides for row in table.values() if row[0] >= 50)
        assert read["scale"] == [f"{top * 100:g}%", f"{top * 50:g}%", "0%"], sides
        hollow = False
        assert len(read["slots"]) == 4 * len(years), sides
        for at, slot in enumerate(read["slots"]):
            key = (years[at // 4], at % 4 + 1)
            assert slot["label"] == ("" if width == "phone" else f"Q{key[1]}"), sides
            if key not in table:
                assert slot["cols"] == [], (sides, key)
                assert slot["gone"] == ("" if width == "phone" else "No event"), sides
                continue
            total, *counts = table[key]
            assert slot["thin"] == (total < 50), (sides, key)
            assert len(slot["cols"]) == len(sides), (sides, key)
            for side, col in zip(sides, slot["cols"]):
                n = counts[_SHARE_SIDES.index(side)]
                share = n / total
                hollow = hollow or (total < 50 and n > 0)
                # On a phone only a cut column says its share: its height doesn't.
                cut = total < 50 and share > top
                figure = numfmt.share(share) if n and (width != "phone" or cut) else ""
                assert (col["zero"], col["cut"], col["figure"]) == (
                    not n, cut, figure), (sides, key, side)
                if n and not col["cut"]:
                    assert col["height"] == pytest.approx(
                        share / top * read["data"]["height"], abs=1.5), (sides, key, side)
                if col["cut"]:
                    assert col["top"] < read["data"]["top"], (sides, key, side)
                if len(sides) == 2:
                    assert _rgb(col["hue"]) == hues[sides.index(side)], (sides, key)
        names = list(sides) if len(sides) == 2 else []
        assert read["key"] == names + (["A quarter of fewer than 50 decks"] if hollow
                                       else []), sides
        # The four year lines stay on one line of columns, inside the card.
        assert len({round(line["top"]) for line in read["years"]}) == 1, sides
        assert read["sideways"] <= 0, sides
        tiles = read["tiles"]
        assert len(tiles) == (3 if len(sides) == 1 else 2), sides
        if width == "desktop" or len(sides) == 2:
            assert len({round(tile["top"]) for tile in tiles}) == 1, sides
        else:
            # On a phone the third of three takes the row under the first two whole.
            first, second, third = tiles
            assert first["top"] == second["top"] < third["top"], sides
            assert (third["left"], third["right"]) == (first["left"], second["right"])
        if len(sides) == 2:
            assert read["corners"] == hues, sides
    # The cases the acceptance criteria name: Walks's hollow 2023 Q1 is cut, and
    # Grixis's is not.
    assert drawn[("Walks",)]["slots"][0]["cols"][0]["cut"]
    assert not drawn[("Grixis",)]["slots"][0]["cols"][0]["cut"]


_TS, _TS_SIDE, _SHREDDER, _BOWMASTERS, _TS_BOWMASTERS = range(5)
_BILBO = "Bilbo, Thief in the Night"


def _raw_quarters(*canons: str, board: str | None = None) -> dict[tuple[int, int], int]:
    """The decks running every card of ``canons``, in either board or on ``board``
    alone, by quarter, off raw rows apart from the app's tools."""
    conn = open_for_reading(artifact_path())
    where, on = ("WHERE c.board = $board ", {"board": board}) if board else ("", {})
    running = None
    for canon in canons:
        decks = dict(rows(conn.execute(
            "MATCH (:Card {canon: $canon})<-[c:CONTAINS]-(d:Deck)-[:PLAYED_AT]->(e:Event) "
            f"{where}RETURN DISTINCT d.deckId, e.event", {"canon": canon, **on})))
        running = decks if running is None else {d: e for d, e in decks.items() if d in running}
    return _by_quarter(running.values())


@cache
def _adoption_quarters() -> dict[tuple[int, int], tuple[int, ...]]:
    """Issue #447's table: each quarter with an event, its decks, and the decks
    running Thoughtseize, Thoughtseize on the side board, Super Shredder, Orcish
    Bowmasters, and Thoughtseize with Orcish Bowmasters."""
    return _quarter_table(
        _raw_quarters("thoughtseize"), _raw_quarters("thoughtseize", board="Side"),
        _raw_quarters("super shredder"), _raw_quarters("orcish bowmasters"),
        _raw_quarters("thoughtseize", "orcish bowmasters"))


def _adoption_cases() -> dict[tuple[str, str], tuple[list[str], list[dict]]]:
    """The issue's five cases, and one card on the Co-occurrence view: each as a
    reader picks it (the card, then the board, or the second card or "" for none),
    with its series' names and each series' decks by quarter."""
    tabled = [{key: row[1 + at] for key, row in _adoption_quarters().items()}
              for at in range(5)]
    bilbo = _raw_quarters(_BILBO.lower())
    together = _raw_quarters("thoughtseize", _BILBO.lower())
    return {
        ("Thoughtseize", "Main or side"): (["Thoughtseize"], [tabled[_TS]]),
        ("Super Shredder", "Main or side"): (["Super Shredder"], [tabled[_SHREDDER]]),
        ("Thoughtseize", "Side"): (["Thoughtseize"], [tabled[_TS_SIDE]]),
        # Co-occurrence has no board control, so it counts either board.
        ("Thoughtseize", ""): (["Thoughtseize"], [tabled[_TS]]),
        ("Thoughtseize", "Orcish Bowmasters"): (
            ["Thoughtseize", "Orcish Bowmasters", "Together"],
            [tabled[_TS], tabled[_BOWMASTERS], tabled[_TS_BOWMASTERS]]),
        ("Thoughtseize", _BILBO): (["Thoughtseize", _BILBO, "Together"],
                                   [tabled[_TS], bilbo, together]),
    }


def _adoption_years(names: list[str], runs: list[dict], width: str) -> list[str]:
    """Each year's line as the issue says it, at ``width``: the year, "so far" on the
    newest, then one card's share and decks, or a pair's three shares, with their
    decks at desktop width, and the year's decks. A phone drops the unit."""
    table = _adoption_quarters()
    years = sorted({year for year, _ in table})
    lines = []
    for year in years:
        total = sum(row[0] for key, row in table.items() if key[0] == year)
        decks = [sum(n for key, n in run.items() if key[0] == year) for run in runs]
        unit = "" if width == "phone" else " decks"
        named = f"{year} so far" if year == years[-1] else str(year)
        if len(names) == 1:
            lines.append(f"{named} {numfmt.share(decks[0] / total)} "
                         f"{decks[0]:,} / {total:,}{unit}")
        else:
            said = " ".join(numfmt.share(n / total) + ("" if width == "phone" else f" {n:,}")
                            for n in decks)
            lines.append(f"{named} {said} of {total:,}{unit}")
    return lines


# The gap between each two stacked result cards of the page under ``root``, top to
# bottom, as drawn. A card's group is drawn as two boxes, one in the other, both
# carrying the class: the outer is the card.
_STACK_GAPS = """(root) => {
    const cards = [...document.querySelectorAll(root + ' .results-stack .insight-card')]
      .filter(el => !el.parentElement.closest('.insight-card'))
      .filter(el => el.getBoundingClientRect().height > 0).map(el => el.getBoundingClientRect());
    return cards.slice(1).map((card, at) => card.top - cards[at].bottom); }"""


def _adoption_drawn(page, case: tuple[str, str], width: str, expected) -> dict:
    """Pick ``case`` as a reader does and read its Adoption over time and the gaps
    between the page's cards."""
    card, other = case
    names = expected[0]
    if other in ("Main or side", "Main", "Side"):
        root = "#card-overview"
        shots.pick(page, "Card", card)
        shots.chip(page, "Board", other)
    else:
        root = "#card-cooccurrence"
        if not page.locator(root).locator("visible=true").count():
            shots.chip(page, "View", "Co-occurrence")
        shots.pick(page, "Card", card)
        if other:
            shots.pick(page, "Second card (optional)", other)
    read = _share_shown(page, _adoption_years(names, expected[1], width), root)
    read["gaps"] = page.evaluate(_STACK_GAPS, root)
    return read


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_a_cards_adoption_over_time_draws_the_issues_cases_on_both_views_on_the_real_record(
        chromium, record, width):
    # Issue #447: a card's Adoption over time is #445's chart, read here as a reader
    # picks the issue's five cases and one card on Co-occurrence, against its table,
    # read off the record in hand (`_adoption_quarters`; Bilbo beside it, as the
    # table leaves it out). A quarter with no event draws nothing, one of none a
    # stub, one under 50 decks in outline, cut where it passes the scale. A pair is
    # three columns a slot in the palette's
    # first three hues, with no figure over them. The head has two tiles, set two
    # across, no column carries a title, nothing scrolls sideways, and the gap
    # between every two stacked cards is the system's: the 20 to 22px measured on
    # main between two result cards, the one under the chart included, which sat
    # 1px over the next in the prototype.
    cases = _adoption_cases()
    page = _loaded(chromium, record, width)
    drawn = {}
    try:
        shots.tab(page, "Cards")
        for case, expected in cases.items():
            drawn[case] = _adoption_drawn(page, case, width, expected)
    finally:
        page.close()

    hues = [_rgb(hue) for hue in palette.CATEGORICAL[:3]]
    table = _adoption_quarters()
    years = sorted({year for year, _ in table})
    for case, (names, runs) in cases.items():
        read = drawn[case]
        top = _scale_top(run.get(key, 0) / row[0] for run in runs
                         for key, row in table.items() if row[0] >= 50)
        assert read["scale"] == [f"{top * 100:g}%", f"{top * 50:g}%", "0%"], case
        hollow = False
        assert len(read["slots"]) == 4 * len(years), case
        for at, slot in enumerate(read["slots"]):
            key = (years[at // 4], at % 4 + 1)
            assert slot["label"] == ("" if width == "phone" else f"Q{key[1]}"), case
            if key not in table:
                assert slot["cols"] == [], (case, key)
                assert slot["gone"] == ("" if width == "phone" else "No event"), case
                continue
            total = table[key][0]
            assert slot["thin"] == (total < 50), (case, key)
            assert len(slot["cols"]) == len(names), (case, key)
            for side, (run, col) in enumerate(zip(runs, slot["cols"])):
                n = run.get(key, 0)
                share = n / total
                hollow = hollow or (total < 50 and n > 0)
                cut = total < 50 and share > top
                # One card's column says its share over it at desktop width, and on
                # a phone only where it is cut; a pair's never.
                figure = (numfmt.share(share) if n and len(names) == 1
                          and (width != "phone" or cut) else "")
                assert (col["zero"], col["cut"], col["figure"]) == (not n, cut, figure), (
                    case, key, side)
                if n and not cut:
                    assert col["height"] == pytest.approx(
                        share / top * read["data"]["height"], abs=1.5), (case, key, side)
                if len(names) == 3:
                    assert _rgb(col["hue"]) == hues[side], (case, key)
        assert read["key"] == (names if len(names) == 3 else []) + (
            ["A quarter of fewer than 50 decks"] if hollow else []), case
        assert len({round(line["top"]) for line in read["years"]}) == 1, case
        assert read["sideways"] <= 0, case
        assert read["titled"] == 0, case
        tiles = read["tiles"]
        assert len(tiles) == 2 and tiles[0]["top"] == tiles[1]["top"], case
        assert read["gaps"] and all(20 <= gap <= 22 for gap in read["gaps"]), (case, read["gaps"])
        assert max(read["gaps"]) - min(read["gaps"]) <= 2, (case, read["gaps"])
    # The cases the issue names: a year of none reads as a real zero, and Bilbo has
    # no deck in the record's first three years.
    unit = "" if width == "phone" else " decks"
    first = sum(row[0] for key, row in table.items() if key[0] == years[0])
    assert not any(row[1 + _SHREDDER] for key, row in table.items() if key[0] == years[0])
    assert drawn[("Super Shredder", "Main or side")]["years"][0]["text"] == (
        f"{years[0]} 0% 0 / {first:,}{unit}")
    assert not any(not slot["cols"][1]["zero"]
                   for slot in drawn[("Thoughtseize", _BILBO)]["slots"][:12] if slot["cols"])


def _tap_title(page, title: str) -> None:
    """Tap the title of the card on show titled ``title``: a point on no mark."""
    heading = _card_titled(page, title).locator(".t-result-title")
    heading.scroll_into_view_if_needed()
    box = heading.bounding_box()
    page.touchscreen.tap(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)


# What the one box says, under ``root``, or null while it is down.
_TIP_SAYS = """(root) => {
  const tip = [...document.querySelectorAll(root + ' .cm-tip')]
    .find(el => getComputedStyle(el).display !== 'none');
  return tip ? [tip.querySelector('b').textContent, tip.lastChild.textContent] : null;
}"""


def _tip_says(page, root: str) -> tuple[str, str] | None:
    said = page.evaluate(_TIP_SAYS, root)
    return tuple(said) if said else None


def _lane(page, root: str, year: int, quarter: int, column: int | None = 0) -> dict:
    """Where a pointer goes for a slot of the chart under ``root``: near the top of
    its lane, across from its ``column`` (``None`` for a slot with no column)."""
    return page.evaluate(
        """([root, at, column]) => {
          const chart = [...document.querySelectorAll(root + ' .share-chart')]
            .find(el => el.getBoundingClientRect().height > 0);
          const lane = chart.querySelectorAll('.share-q')[at];
          const slot = lane.getBoundingClientRect();
          const col = column === null ? null
            : lane.querySelectorAll('.share-col')[column].getBoundingClientRect();
          return {x: col ? col.left + col.width / 2 : slot.left + slot.width / 2,
                  y: slot.top + 6}; }""",
        [root, (year - 2023) * 4 + quarter - 1, column])


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_a_column_says_its_value_under_the_pointer_and_a_tap_on_the_real_record(
        chromium, record, width):
    # Issue #447: a column says its value at once in the Community page's box, over
    # the whole height of its lane, so the top of a flat stub's lane answers as a
    # tall column's does, and a slot with no event says so. On one card's chart, a
    # pair's (the series' name first) and an archetype's. Under a finger a tap
    # leaves the box up until a tap off the chart or a scroll. Figures from the
    # issues' tables, read off the record in hand.
    page = _loaded(chromium, record, width)
    adoption = _adoption_quarters()
    said = []

    def point(root: str, year: int, quarter: int, column: int | None = 0):
        page.locator(f"{root} .share-plot").locator("visible=true").scroll_into_view_if_needed()
        at = _lane(page, root, year, quarter, column)
        if width == "phone":
            page.touchscreen.tap(at["x"], at["y"])
        else:
            page.mouse.move(at["x"], at["y"] + 30)
            page.mouse.move(at["x"], at["y"], steps=3)
        said.append(_tip_says(page, root))

    try:
        # A phone's page keeps the browser's mouse: parked off the charts first.
        page.mouse.move(0, 0)
        shots.tab(page, "Cards")
        shots.pick(page, "Card", "Thoughtseize")
        _share_shown(page, _adoption_years(
            ["Thoughtseize"], [{key: row[1 + _TS] for key, row in adoption.items()}],
            width), "#card-overview")
        point("#card-overview", 2026, 4)
        point("#card-overview", 2023, 2, None)
        if width == "phone":
            # A tap off the chart takes the box down; so does a scroll. Off on its
            # title: since #448 every chart's marks answer a tap, so a fixed point of
            # the window can land on another chart's.
            _tap_title(page, "Adoption over time")
            said.append(_tip_says(page, "#card-overview"))
            point("#card-overview", 2026, 4)
            before = page.evaluate("() => scrollY")
            # Up: the chart is the foot of the page.
            page.evaluate("() => scrollBy(0, -40)")
            page.wait_for_function("(before) => scrollY !== before", arg=before)
            page.wait_for_timeout(100)
            said.append(_tip_says(page, "#card-overview"))
        shots.pick(page, "Card", "Super Shredder")
        opening = sum(row[0] for key, row in adoption.items() if key[0] == 2023)
        page.locator("#card-overview .share-yname",
                     has_text=f"0 / {opening:,}").first.wait_for(timeout=30_000)
        point("#card-overview", 2025, 4)
        shots.chip(page, "View", "Co-occurrence")
        shots.pick(page, "Card", "Thoughtseize")
        shots.pick(page, "Second card (optional)", "Orcish Bowmasters")
        page.locator("#card-cooccurrence .share-who", has_text="Together").first.wait_for(
            timeout=30_000)
        point("#card-cooccurrence", 2026, 4, 2)
        shots.tab(page, "Archetypes")
        shots.pick(page, "Archetype", "Grixis")
        _share_shown(page, _share_years(("Grixis",), width))
        point("#archetype-page", 2026, 4)
    finally:
        page.close()

    def says(table: dict, key: tuple[int, int], at: int, name: str = "") -> tuple[str, str]:
        total, *counts = table[key]
        return (name + numfmt.share(counts[at] / total),
                f"{counts[at]:,} / {total:,} decks · {key[0]} Q{key[1]}")

    tall = says(adoption, (2026, 4), _TS)
    rest = [says(adoption, (2025, 4), _SHREDDER),
            says(adoption, (2026, 4), _TS_BOWMASTERS, "Together "),
            says(_share_quarters(), (2026, 4), _SHARE_SIDES.index("Grixis"))]
    # The stub the test points at is still one: no deck ran Super Shredder then.
    assert rest[0][1].startswith("0 / ") and (2023, 2) not in adoption
    if width == "phone":
        assert said == [tall, ("No event", "2023 Q2"), None, tall, None, *rest]
    else:
        assert said == [tall, ("No event", "2023 Q2"), *rest]


def _bounded_pair() -> tuple[str, str, int]:
    """Two archetypes of the real record whose running count draws a ▽, as the picker
    names them, and how many: the pair of the most played archetypes with the most
    bounded meetings. Picked by count, never by name."""
    conn = open_for_reading(artifact_path())
    offered = sorted(archetypes_with_history(conn), key=lambda row: -row[2])[:25]
    best = None
    for (name_a, a, _), (name_b, b, _) in combinations(offered, 2):
        try:
            cells = archetype_timeline(conn, a, b).cells
        except NotEnoughHistory:
            continue
        bounded = sum(any(is_bound for _, is_bound in cell.drawn()) for cell in cells)
        if bounded and (best is None or bounded > best[2]):
            best = (name_a, name_b, bounded)
    assert best, "no pair of the 25 most played draws a bound"
    return best


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_a_bounded_meeting_draws_its_triangle_at_a_fixed_size_on_the_real_record(
        chromium, record, width):
    # ADR 0024, on one of the pairs the record bounds: each bounded meeting is a ▽ on
    # its step, at the key's own type size at every width, and the key names it.
    name_a, name_b, bounded = _bounded_pair()
    page = _loaded(chromium, record, width)
    try:
        shots.tab(page, "Archetypes")
        shots.pick(page, "Archetype", name_a)
        shots.pick(page, "Second archetype (optional)", name_b)
        _named_pair(page, name_a, name_b)
        page.locator("#archetype-page .count-bound").locator("visible=true").first.wait_for(
            timeout=30_000)
        corners = page.locator("#archetype-page .count-who").locator(
            "visible=true").all_inner_texts()
        read = _count_drawn(page, tuple(corners))
    finally:
        page.close()

    _assert_count_frame(read, width)
    assert len(read["bounds"]) == bounded
    assert "▽ Drawn at the best it could have been" in read["key"]
    plot = read["plot"]
    for mark in read["bounds"]:
        assert mark["size"] == "12px" and mark["height"] < 20, mark
        assert plot["left"] < mark["left"] and mark["right"] < plot["right"] + 8, mark


# What a card's view holds besides its cards: anything that draws a graph, and the
# name of the list the usage graph's panel had.
_VIEW_GRAPHS = """(view) => {
    const drawn = document.querySelector('#' + view);
    return {
      graphs: drawn.querySelectorAll('.graph-split, iframe, canvas').length,
      named: document.body.innerHTML.includes('Archetypes by share'),
    }; }"""


def test_a_drawn_card_page_opens_with_its_head_and_carries_a_list_on_each_view(page):
    # Issue #432: a card's overview is its head, the Usage card and the adoption
    # card, and nothing else. The Usage card is a table beside a box and draws no
    # graph (it was a node-link graph with a list of ten beside it, and the same
    # archetypes again in a table under the adoption chart). The co-occurrence view
    # is its head, the Played with card and the adoption card, and draws no graph
    # either (#436): nothing on the Cards tab does. A card's head has two tiles
    # since #447, as the chart prints every year's share.
    shots.tab(page, "Cards")
    shots.pick(page, "Card", CARD)
    _card_titled(page, "Adoption over time").wait_for(timeout=20_000)
    overview = page.evaluate(_PAGE_FROM_THE_TOP)
    drawn = page.evaluate(_VIEW_GRAPHS, "card-overview")
    _card_titled(page, "Usage").locator("th button", has_text="Archetype").click()
    by_name = page.evaluate(_USAGE_TABLE)["sorted"]

    shots.chip(page, "View", "Co-occurrence")
    _card_titled(page, "Played with").wait_for(timeout=20_000)
    cooccurrence = page.evaluate(_PAGE_FROM_THE_TOP)
    drawn_beside = page.evaluate(_VIEW_GRAPHS, "card-cooccurrence")

    assert overview["order"] == [*_HEAD, "Usage", "Adoption over time"]
    assert overview["tiles"] == 2 and _in_the_face(overview)
    # Brainstorm is in all three decks: its two archetypes are the table's two rows.
    assert overview["rows"] == [2]
    assert drawn == {"graphs": 0, "named": False}
    # A heading sorts it on the page the app serves: the script is on this card.
    assert by_name == [["Archetype", "ascending", "↑"]]
    assert cooccurrence["order"] == [*_HEAD, "Played with", "Adoption over time"]
    assert cooccurrence["tiles"] == 2 and cooccurrence["rows"] == [15]
    assert drawn_beside == {"graphs": 0, "named": False}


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
        _card_titled(page, "Played with").wait_for(timeout=20_000)
        _assert_tables_fit_and_are_plain(page, "Cards, co-occurrence")
    finally:
        page.close()


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_no_table_runs_past_its_card_on_any_tab_of_the_real_record(chromium, record, width):
    # The tables the suite's snapshot cannot fill or draw at all. A pilot's
    # archetypes here run to a dozen and more in the Specialisation card's five columns (#419), and a staple
    # card's to over a hundred rows. The standings are
    # the one table wider than a phone by design, and scroll inside a box of their
    # own (#417): the test after this one is theirs.
    page = _loaded(chromium, record, width)
    try:
        shots.tab(page, "Players")
        shots.pick(page, "Player", shots.PILOT)
        _card_titled(page, "Specialisation").wait_for(timeout=30_000)
        _assert_tables_fit_and_are_plain(page, "Players")

        shots.tab(page, "Cards")
        shots.pick(page, "Card", shots.CARD_B)
        _card_titled(page, "Adoption over time").wait_for(timeout=30_000)
        _assert_tables_fit_and_are_plain(page, "Cards, overview")
        shots.chip(page, "View", "Co-occurrence")
        _card_titled(page, "Played with").wait_for(timeout=30_000)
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
        assert _placeholders(page)[finder] == (
            f"Search {len(labels):,} players, up to six to compare")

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
        assert [[_solid(tint) for tint in row] for row in tints] == [[(58, 37, 26)]] * 2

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
    # player's name is to theirs
    # (`test_a_pilot_in_the_standings_opens_their_page_on_the_real_record`), and the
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
        _card_titled(page, "Running count").wait_for(timeout=30_000)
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
        assert read["order"] == [*_HEAD, "Played with", "Adoption over time",
                                 "Co-occurrence by year"]
        # The Played with table, then the one year on record.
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
# and whether any card still carries a caption in the older role.
_CAPTIONS = "() => { const open = " + _OPEN_TAB + """;
    const shown = el => el.getBoundingClientRect().height > 0;
    return {
      captions: [...open.querySelectorAll('.caption')].filter(shown).map(el => ({
        said: el.innerText, colour: getComputedStyle(el).color,
        figures: el.querySelectorAll('.figure').length,
      })),
      older: [...open.querySelectorAll('.insight-card .t-caption')]
        .filter(shown).map(el => el.innerText),
    }; }"""


def test_a_caption_on_the_pilot_and_card_pages_is_text_with_at_most_one_figure(page):
    # The caption rule (#329): a caption was set in the accent, the colour of what can
    # be clicked. It is ordinary text in the text colour, with at most one figure
    # set apart, on every card of both tabs.
    read = []
    shots.tab(page, "Players")
    shots.pick(page, "Player", PILOT)
    _card_titled(page, "Finishes").wait_for(timeout=20_000)
    read.append(page.evaluate(_CAPTIONS))
    shots.tab(page, "Cards")
    shots.pick(page, "Card", CARD)
    _card_titled(page, "Adoption over time").wait_for(timeout=20_000)
    read.append(page.evaluate(_CAPTIONS))
    shots.chip(page, "View", "Co-occurrence")
    _card_titled(page, "Played with").wait_for(timeout=20_000)
    read.append(page.evaluate(_CAPTIONS))

    # A pilot's page states one, the Finishes card's, with the graph gone (#419),
    # a card's overview one, the sentence of its box of broad classes (#432), and its
    # co-occurrence one, the sentence reading the first row out (#436).
    for view, least in zip(read, (1, 1, 1), strict=True):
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
        shots.tab(page, "Players")
        shots.pick(page, "Player", PILOT)
        _card_titled(page, "Finishes").wait_for(timeout=20_000)
        gaps["Players"] = page.evaluate(_HEAD_GAP)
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


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_the_name_in_the_header_opens_the_community_page(chromium, explorer, width):
    # The name in the header is the way home: from any tab, a click on it opens
    # Community, the page the site opens on, at its top, with nothing loaded and the
    # address left alone. It still reads as the name: the main ink, no underline.
    page = _loaded(chromium, explorer, width)
    try:
        address = _marked(page)
        name = page.locator(".masthead .brand-name")
        ink, line = name.evaluate(
            "el => [getComputedStyle(el).color, getComputedStyle(el.closest('a')).textDecorationLine]")
        name.click()

        page.locator("circle.cm-event").first.wait_for()
        assert page.get_by_role("tab", name="Community", exact=True).get_attribute(
            "aria-selected") == "true"
        assert page.evaluate("scrollY") == 0
        _assert_same_document(page, address)
    finally:
        page.close()

    assert (ink, line) == (_rgb(TOKENS["text"]), "none")


def _names_on_show(page, kind: str, within: str = ""):
    """The names on the open tab that open a ``kind``'s page, inside ``within``."""
    return page.locator(f"{within} a[data-opens={kind}]").locator("visible=true")


def test_a_card_named_beside_a_card_opens_that_cards_page(page):
    # Issue #333: a name was plain text everywhere, so going from a card to one it is
    # played with meant typing the second card's name into the picker. The name in the
    # Played with table is the way there (#436): its own page, the overview, drawn by
    # the click.
    shots.tab(page, "Cards")
    shots.chip(page, "View", "Co-occurrence")
    shots.pick(page, "Card", CARD)
    _card_titled(page, "Played with").wait_for(timeout=20_000)
    address = _marked(page)

    name = page.locator(".played-table a[data-opens=card]").locator("visible=true").first
    beside = name.inner_text()
    assert beside != CARD
    # The name is the link, and only the name: the rest of its row opens nothing.
    page.locator(".played-table tbody tr").locator("visible=true").first.locator(
        "td.num").last.click()
    shots.wait(page, 300)
    assert page.evaluate(_PAGE_NAME) == CARD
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
    # The jump shows the tab at once and scrolls on the frame after (`_JUMPS_JS`).
    # Read between the two, the box is wherever the window stood on the tab left
    # behind (#459), so the frames the click has already asked for are let run
    # first. Two frames, not a wait for the box to arrive: a page that never
    # scrolls must still be read, and fail.
    page.evaluate("() => new Promise(done =>"
                  " requestAnimationFrame(() => requestAnimationFrame(done)))")
    assert 0 <= box.bounding_box()["y"] < page.viewport_size["height"] / 2
    _assert_same_document(page, address)


# Each chart on show on the open tab: its card's title, and the FAQ entry the
# "How this is measured" link in that card's head names, or null where it has none.
_MEASURED = "() => { const open = " + _OPEN_TAB + """;
    return [...open.querySelectorAll(
        '.field, .finishes, .specialisation, .count-chart, .usage,'
        + ' .played, .share-chart')]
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
        # Metagame's table is headed as the charts it replaced were (#334, #441),
        # so its card carries the link too, beside the charts of the walk, where
        # the record has a field to table: the suite's snapshot has one line there.
        # So does a pilot's Finishes card, which is no chart of the chart library's,
        # and the Specialisation card under it where the pilot has one (#419), and
        # the head-to-head's card of finishes at shared events (#422) and, for a
        # pair with three or more, its running count (#433). And a card's Usage
        # card, a table beside a box (#432), and its Played with card (#436). And an
        # archetype's share over time (#445) and running count (#442), both drawn by
        # the page rather than the library.
        finishes = name == "Players" and [label for label, _ in picks] == ["Player"]
        carded = finishes and "Specialisation" in entries
        shared = name == "Players" and ("View", "Head-to-head") in picks
        counted = shared and "Running count at shared events" in entries
        usage = name == "Cards" and [label for label, _ in picks] == ["Card"]
        played = name == "Cards" and ("View", "Co-occurrence") in picks
        tabled = name == "Metagame" and any(
            title.startswith("The field in") for title in entries)
        stepped = 2 * (name == "Archetypes" and bool(picks))
        linked = (charts + tabled + finishes + carded + shared + counted + usage
                  + played + stepped)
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
    # The suite's snapshot draws one kind of chart, a pilot's Finishes and a
    # card's Usage and Played with cards.
    _assert_each_chart_opens_its_entry(page, SUITE_WALK, {
        "Adoption over time": "faq-adoption",
        "Finishes": "faq-pilot-page", "Usage": "faq-usage",
        "Played with": "faq-cooccurrence",
    })


def test_metagames_table_carries_the_link_that_opens_how_it_is_measured(chromium, seasons):
    # Issue #441: the card is titled by the year picked, and whichever year that
    # is, its head opens the FAQ on how a share and a finish are worked out.
    page = _loaded(chromium, seasons)
    try:
        _assert_each_chart_opens_its_entry(
            page, [("Metagame", [], 0)], {"The field in 2025": "faq-meta"})
        shots.chip(page, "Year", "2024")
        page.locator(".field-card .t-result-title", has_text="2024").wait_for(timeout=30_000)
        _assert_each_chart_opens_its_entry(
            page, [("Metagame", [], 0)], {"The field in 2024": "faq-meta"})
    finally:
        page.close()


def test_each_chart_opens_how_it_is_measured_on_the_real_record(chromium, record):
    # All four charts, which only the real record draws, Metagame's table, a pilot's
    # Finishes and their Specialisation card, which the suite's pilot has none of,
    # and a head-to-head's card.
    assert _carded(shots.PILOT)
    year = latest_deck_year(meta_share_over_time(open_for_reading(artifact_path())))
    page = _loaded(chromium, record)
    try:
        _assert_each_chart_opens_its_entry(page, RECORD_WALK, {
            f"The field in {year}": "faq-meta", "Share over time": "faq-meta",
            "Running count": "faq-archetype-timeline",
            "Adoption over time": "faq-adoption", "Usage": "faq-usage",
            "Played with": "faq-cooccurrence",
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
    shots.tab(page, "Players")
    shots.chip(page, "View", "Head-to-head")
    shots.pick(page, "Player", PILOT)
    shots.pick(page, "Second player (required)", PILOT_B)
    shots.draw(page, settle=1000)
    address = _marked(page)

    name = _names_on_show(page, "pilot", ".h2h-head").last
    pilot = name.inner_text()
    assert pilot == PILOT_B
    name.click()

    _assert_opened(page, "Players", pilot, address)
    _card_titled(page, "Finishes").wait_for(timeout=20_000)
    assert shots.field(page, "Player").input_value() == pilot


def test_a_name_is_reached_by_keyboard_with_a_ring_and_opens_on_enter(page):
    # Issue #333: a name is a link, so the Tab key reaches it like any other, it
    # shows the app's focus ring while it has the focus, and Enter follows it.
    shots.tab(page, "Cards")
    shots.chip(page, "View", "Co-occurrence")
    shots.pick(page, "Card", CARD)
    _card_titled(page, "Played with").wait_for(timeout=20_000)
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
# table or a caption (the caption rule's, and the older role a chart's head
# still uses) that is no link, and a name that opens a page that is not in it.
_ACCENTED = "(accent) => { const open = " + _OPEN_TAB + """;
    const shown = el => el.getBoundingClientRect().height > 0;
    const inked = el => [...el.childNodes].some(
      node => node.nodeType === Node.TEXT_NODE && node.textContent.trim());
    const said = [...open.querySelectorAll(
      'table.data-table, .caption, .t-caption')].filter(shown);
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


def test_on_metagames_table_only_a_link_is_in_the_accent(chromium, seasons):
    # The table's two captions and its rows (#441): a name and a deck example are
    # links, and nothing else is in the accent. The two hues a finish clear of the
    # middle is set in are the palette's, and neither is the accent.
    page = _loaded(chromium, seasons)
    try:
        _field_read(page)
        read = _accented_on(page, [("Metagame", [], 0)])
    finally:
        page.close()

    assert _assert_the_accent_is_kept_for_links(read) == 7
    assert read[("Metagame",)]["read"] == 3


def test_only_a_link_is_in_the_accent_on_any_tab_of_the_real_record(chromium, record):
    # The tabs the suite's snapshot cannot fill: Metagame states a reading under
    # its title, and the standings name a hundred pilots.
    page = _loaded(chromium, record)
    try:
        read = _accented_on(page, RECORD_WALK)
    finally:
        page.close()

    assert _assert_the_accent_is_kept_for_links(read) > 50
    standings = read[("Player leaderboard",)]
    assert standings["names"] > 0 and standings["read"] > 1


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
        shots.tab(page, "Players")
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

        _assert_opened(page, "Players", pilot, address)
        _card_titled(page, "Finishes").wait_for(timeout=30_000)
        assert shots.field(page, "Player").input_value() == pilot
        # A page opened from far down another one starts at its top.
        assert page.evaluate("() => window.scrollY") < page.viewport_size["height"] / 2

        # The same name again, with the page it opens already drawn: nothing is
        # redrawn, so nothing brings the window back up but the jump itself.
        shots.tab(page, "Player leaderboard")
        name = _names_on_show(page, "pilot", ".data-table").nth(29)
        name.scroll_into_view_if_needed()
        assert page.evaluate("() => window.scrollY") > page.viewport_size["height"] / 2
        (name.tap if width == "phone" else name.click)()
        _assert_opened(page, "Players", pilot, address)
        assert page.evaluate("() => window.scrollY") == 0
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
        shots.tab(page, "Players")
        shots.pick(page, "Player", pilot)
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
        shots.pick(page, "Player", other)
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
        shots.tab(page, "Players")
        shots.pick(page, "Player", _pilot_with(33)[0])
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
        _card_titled(page, "Running count").wait_for(timeout=30_000)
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
        shots.tab(page, "Players")
        shots.chip(page, "View", "Head-to-head")
        shots.pick(page, "Player", first)
        shots.pick(page, "Second player (required)", second)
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
        shots.tab(page, "Players")
        shots.chip(page, "View", "Head-to-head")
        shots.pick(page, "Player", first)
        shots.pick(page, "Second player (required)", second)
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
        f"{this_year['played_before']:,} of {latest}'s {this_year['pilots']:,} players had "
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


# The six figures' panel against the first card under it (issue #465).
_FIGURES_PANEL = """() => {
  const page = document.querySelector('#community .community');
  const panel = page.querySelector('.cm-figures'), card = page.querySelector('.cm-card');
  const box = (node) => node.getBoundingClientRect();
  const look = (node) => {
    const style = getComputedStyle(node);
    return [style.backgroundColor, style.borderTopWidth, style.borderTopColor,
            style.borderTopLeftRadius];
  };
  const cells = [...panel.querySelectorAll('.cm-fig')];
  return {
    edges: [box(panel).left, box(panel).right], cardEdges: [box(card).left, box(card).right],
    look: look(panel), cardLook: look(card),
    across: new Set(cells.map(cell => Math.round(box(cell).left))).size,
    cells: cells.length,
    stacked: cells.every(cell => {
      const [value, name, beneath] = ['.cm-value', '.cm-label', '.cm-beneath']
        .map(part => box(cell.querySelector(part)));
      return value.bottom <= name.top + 0.5 && name.bottom <= beneath.top + 0.5
        && value.left >= box(cell).left - 0.5 && value.right <= box(cell).right + 0.5
        && name.left >= box(cell).left - 0.5 && name.right <= box(cell).right + 0.5
        && beneath.left >= box(cell).left - 0.5 && beneath.right <= box(cell).right + 0.5;
    }),
    oneLine: cells.every(cell => box(cell.querySelector('.cm-value')).height < 50),
    dots: page.querySelectorAll('.cm-dot').length,
    sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  };
}"""


@pytest.mark.parametrize("width, across", [(1440, 6), (820, 3), (390, 2)])
def test_the_six_figures_are_one_panel_edge_to_edge_with_the_cards(
    chromium, served, width, across
):
    # AC (#465): the figures are one card on the page's surface, as wide as the
    # cards under it, six cells across on a desktop, three on a tablet and two on
    # a phone, each cell its figure over its name over its note, with no dot.
    url, _ = served
    page = chromium.new_page(viewport={"width": width, "height": 900})
    try:
        page.goto(url, wait_until="networkidle")
        page.locator("circle.cm-event").first.wait_for()
        read = page.evaluate(_FIGURES_PANEL)
    finally:
        page.close()

    assert read["edges"] == read["cardEdges"]
    assert read["look"] == read["cardLook"] and read["look"][1] == "1px"
    assert (read["cells"], read["across"]) == (6, across)
    assert read["stacked"] and read["oneLine"]
    assert read["dots"] == 0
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
    assert dot == [f"{event['players']:,} entrants",
                   f"{event['name']} · {event['date'][:4]}"]
    last_month, events = held["events_by_month"][-1]
    assert last_month == held["through"][:7]
    assert month == [
        f"{held['totals']['pilots']:,} players on record",
        f"{events} {'event' if events == 1 else 'events'} in "
        f"{_MONTH_NAMES[int(last_month[5:]) - 1]} {last_month[:4]}"]
    row = held["pilots_by_year"][0]
    first_played, pilots = next(iter(row["first_played"].items()))
    assert part[0] == f"{pilots:,} players"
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

    assert focused[0] == f"{part.inner_text()} players"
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
        title = page.locator("#community-head .page-name").bounding_box()
        page.touchscreen.tap(title["x"] + 5, title["y"] + 5)
        after = page.evaluate(_TIP)

    assert tapped is not None and tapped[0].endswith(" entrants")
    assert after is None


# --- The Community page's pilot search (issue #463) ---
# The page leads with a search: a typed and picked name opens that pilot's page on
# the Pilots tab, as a clicked name does. What a pick does is spread over a Gradio
# control, a page script and the Pilots picker's own change, so it is read off the
# running page.

_SEARCH = "#find-a-pilot input"
_OPEN_NOW = "() => document.querySelector('[role=tab][aria-selected=true]').textContent.trim()"
# What the search's list says, as a reader sees it: its options, and whatever it
# writes in their place when it has none.
_LISTED = """() => {
  const list = document.querySelector('#find-a-pilot [role=listbox]');
  if (!list || !list.getBoundingClientRect().height) return null;
  const said = getComputedStyle(list, '::after').content;
  return {options: list.querySelectorAll('[role=option]').length,
          said: said === 'none' ? '' : JSON.parse(said)};
}"""


def _search_community_for(page, name: str, how: str) -> None:
    """Type ``name`` into the Community page's search and take it, by a click on its
    option, a tap on it, or Enter."""
    field = page.locator(_SEARCH)
    field.tap() if how == "tap" else field.click()
    page.keyboard.type(name)
    option = page.locator(f'#find-a-pilot [role=option][aria-label="{name}"]')
    option.wait_for()
    if how == "keyboard":
        page.keyboard.press("Enter")
    elif how == "tap":
        option.tap()
    else:
        option.click()


def _pilot_page_text(page) -> str:
    """The pilot overview on show, as its words."""
    return " ".join(page.locator("#pilot-overview").locator("visible=true").first
                    .inner_text().split())


@pytest.mark.parametrize(("width", "how"), [
    ("desktop", "click"), ("desktop", "keyboard"), ("phone", "tap"), ("phone", "keyboard"),
])
def test_a_name_picked_in_the_community_search_opens_that_pilots_page(
    chromium, explorer, width, how
):
    # AC (#463): from Community, a typed and picked name opens that pilot's
    # overview, by tap, by click and by keyboard, at 390px and at 1440px. Nothing is
    # loaded and the address is left alone. Coming back finds the search empty and
    # the pilot's page still drawn on Pilots, and picking the pilot already open
    # shows the Pilots tab again.
    with _community_page(chromium, explorer, width) as page:
        address = _marked(page)
        _search_community_for(page, PILOT, how)

        _assert_opened(page, "Players", PILOT, address)
        assert shots.field(page, "Player").input_value() == PILOT
        # At the head of the pilot's page, not where Community was left. Not pinned
        # to the very top: a pick brings its result into view (`into_view_js`), which
        # on a phone can move the page a few pixels under the stacked controls. It
        # read 3px once on CI.
        page.wait_for_function(
            "() => { const name = [...(" + _OPEN_TAB + ").querySelectorAll('.page-name')]"
            ".find(el => el.getBoundingClientRect().height > 0).getBoundingClientRect();"
            " return name.top >= 0 && name.bottom <= innerHeight && scrollY < innerHeight / 2; }",
            timeout=10_000)

        shots.tab(page, "Community")
        search = page.locator(_SEARCH)
        assert search.input_value() == ""
        assert search.get_attribute("placeholder").startswith("Search ")
        shots.tab(page, "Players")
        assert page.evaluate(_PAGE_NAME) == PILOT and _results_on_show(page).count()

        shots.tab(page, "Community")
        _search_community_for(page, PILOT, how)
        page.wait_for_function("() => (" + _OPEN_NOW + ")() === 'Players'")
        shots.wait(page, 1500)
        assert page.evaluate(_PAGE_NAME) == PILOT and _results_on_show(page).count()
        _assert_same_document(page, address)


def test_a_name_with_no_match_says_so_and_opens_nothing(landing):
    # AC (#463): a name with no match says so in a plain sentence, where the names
    # would be listed, and Enter on it opens nothing.
    landing.locator(_SEARCH).click()
    landing.keyboard.type("Jor")
    landing.locator("#find-a-pilot [role=option]").first.wait_for()
    assert landing.evaluate(_LISTED)["said"] == ""

    landing.keyboard.type("zzq")
    landing.wait_for_function("(" + _LISTED + ")()?.options === 0")
    assert landing.evaluate(_LISTED)["said"] == "No player on record by that name."
    landing.keyboard.press("Enter")
    shots.wait(landing, 800)

    assert landing.evaluate(_OPEN_NOW) == "Community"
    shots.tab(landing, "Players")
    assert shots.field(landing, "Player").input_value() == ""
    assert _results_on_show(landing).count() == 0


def test_a_pick_from_community_opens_the_overview_after_a_head_to_head(page):
    # AC (#463): after head-to-head was left open on Pilots, a pick from Community
    # opens the overview, of the pilot the head-to-head already held included.
    shots.tab(page, "Players")
    shots.chip(page, "View", "Head-to-head")
    shots.pick(page, "Player", PILOT)
    shots.pick(page, "Second player (required)", PILOT_B)
    shots.draw(page, settle=500)
    shots.tab(page, "Community")
    address = _marked(page)

    _search_community_for(page, PILOT, "click")

    _assert_opened(page, "Players", PILOT, address)
    assert page.locator("#pilot-overview").locator("visible=true").count()
    assert page.get_by_role("radio", name="Player overview").is_checked()


@pytest.mark.parametrize("events", [1, 2, 30], ids=["one event", "two", "thirty or more"])
def test_a_pilots_page_is_the_same_opened_from_community_as_picked_on_pilots(
    chromium, record, events
):
    # AC (#463): the pilot's page is the same as when picked on the Pilots tab, for
    # a pilot with one event (facts and no chart), with two, and with 30 or more.
    pilot, _ = _pilot_with(events)
    page = _loaded(chromium, record, on="Players")
    try:
        shots.pick(page, "Player", pilot)
        _results_on_show(page).first.wait_for(timeout=30_000)
        shots.wait(page, 1500)
        picked = _pilot_page_text(page)
    finally:
        page.close()

    with _community_page(chromium, record, "desktop") as page:
        _search_community_for(page, pilot, "click")
        _results_on_show(page).first.wait_for(timeout=30_000)
        shots.wait(page, 1500)
        opened = _pilot_page_text(page)

    assert picked and opened == picked


_HERO = """() => {
  const box = (selector) => {
    const b = document.querySelector(selector).getBoundingClientRect();
    return {left: b.left, right: b.right, top: b.top, bottom: b.bottom, width: b.width};
  };
  const title = document.querySelector('#community-head .page-name');
  return {
    title: box('#community-head .page-name'), line: box('#community-head .cm-finds'),
    search: box('#find-a-pilot'), figures: box('#community .cm-figures'),
    titleSize: parseFloat(getComputedStyle(title).fontSize),
    titleAlign: getComputedStyle(title).textAlign,
    searchSize: parseFloat(getComputedStyle(document.querySelector('#find-a-pilot input')).fontSize),
    face: getComputedStyle(document.querySelector('#find-a-pilot input')).fontFamily,
    across: document.documentElement.clientWidth,
    sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
  };
}"""


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_the_community_page_leads_with_a_large_centred_search(chromium, explorer, width):
    # Issue #463, the look picked on #462: the title, centred and larger than it
    # was (34px, and 28px on a phone); one line; then the search, about 720px wide
    # on a desktop and the full width of the page on a phone; then the figures. In
    # the app's face, and large enough that a phone does not zoom in on it (16px).
    with _community_page(chromium, explorer, width) as page:
        read = page.evaluate(_HERO)

    title, line, search, figures = (read[part] for part in ("title", "line", "search", "figures"))
    assert title["bottom"] <= line["top"] < line["bottom"] <= search["top"]
    assert search["bottom"] <= figures["top"]
    middle = read["across"] / 2
    assert read["titleAlign"] == "center"
    for part in (title, line, search):
        assert abs((part["left"] + part["right"]) / 2 - middle) <= 1
    assert read["titleSize"] > (28 if width == "phone" else 34)
    assert read["searchSize"] >= 16 and read["face"].startswith("Inter")
    assert search["bottom"] - search["top"] >= 44
    if width == "phone":
        # The field runs the width the figures do.
        assert abs(search["left"] - figures["left"]) <= 1
        assert abs(search["right"] - figures["right"]) <= 1
    else:
        assert 700 <= search["width"] <= 720
    assert read["sideways"] <= 0


_SEARCH_INKS = """() => {
  const ground = (el) => {
    for (let node = el; node; node = node.parentElement) {
      const fill = getComputedStyle(node).backgroundColor;
      if (fill !== 'rgba(0, 0, 0, 0)') return fill;
    }
  };
  const field = document.querySelector('#find-a-pilot input');
  const line = document.querySelector('#community-head .cm-finds');
  const list = document.querySelector('#find-a-pilot [role=listbox]');
  const option = list.querySelector('[role=option]');
  return {
    typed: [getComputedStyle(field).color, ground(field)],
    placeholder: [getComputedStyle(field, '::placeholder').color, ground(field)],
    line: [getComputedStyle(line).color, ground(line)],
    option: option && [getComputedStyle(option).color, ground(option)],
    said: [getComputedStyle(list, '::after').color, ground(list)],
  };
}"""


@pytest.mark.parametrize("scheme", shots.THEMES)
def test_the_search_is_legible_in_both_palettes(chromium, explorer, scheme):
    # AC (#463): the search's text meets WCAG AA in both themes: what is typed, the
    # empty field's line, the line over it, a listed name, and the sentence for a
    # name with no match. Each read with the ground it is drawn on.
    page = chromium.new_page(**shots.VIEWPORTS["desktop"], color_scheme=scheme)
    try:
        page.goto(explorer, wait_until="networkidle")
        page.locator("circle.cm-event").first.wait_for()
        page.locator(_SEARCH).click()
        page.keyboard.type("Jor")
        page.locator("#find-a-pilot [role=option]").first.wait_for()
        listed = page.evaluate(_SEARCH_INKS)
        page.keyboard.type("zzq")
        page.wait_for_function("(" + _LISTED + ")()?.options === 0")
        unmatched = page.evaluate(_SEARCH_INKS)
    finally:
        page.close()

    read = {**unmatched, "option": listed["option"]}
    for what, (ink, ground) in read.items():
        assert contrast_ratio(_over(ink, ground), _over(ground, ground)) >= 4.5, (what, ink, ground)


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
        shots.tab(page, "Players")
        shots.pick(page, "Player", pilot)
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
      counts: [...new Set([...document.querySelectorAll('.usage .spec-row > span:nth-child(3)')]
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
        drawn = page.evaluate(_VIEW_GRAPHS, "card-overview")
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


# --- A card's Played with card (issue #436) ---

# Five cards the decks running a card also run, written by hand, as the query hands
# them over: of its 1,000 decks and the 4,000 others, in the order the table opens
# in, by the difference as written.
#   Brainstorm      900  90%   400  10%   +80%
#   Force of Will   356  36%     0   0%   +36%
#   Daze            364  36%    40   1%   +35%
#   Ponder          100  10%   800  20%   −10%
#   Lightning Bolt   50   5%  2,000 50%   −45%
# Daze's 36.4% is over Force of Will's 35.6%, both written 36%.
_PLAYED_ROWS = [("Brainstorm", 900, 400), ("Force of Will", 356, 0), ("Daze", 364, 40),
                ("Ponder", 100, 800), ("Lightning Bolt", 50, 2000)]


def _played_markup() -> str:
    partners = tuple(Partner(name.casefold(), name, "Instant", with_it, 1000, without, 4000)
                     for name, with_it, without in _PLAYED_ROWS)
    return _played_with_card(Cooccurrence(("x",), 1000, 4000, partners), ["X"])


# A Played with table as drawn: the heading it is sorted by, with the way it says
# and the arrow it draws, and each row's cells on show, a name without the line
# under it.
_PLAYED_TABLE = """() => {
    const table = [...document.querySelectorAll('.played-table')]
      .find(table => table.getBoundingClientRect().height > 0);
    const shown = el => el.getBoundingClientRect().width > 0;
    return {
      sorted: [...table.tHead.rows[0].cells].filter(th => th.getAttribute('aria-sort'))
        .map(th => [
          th.innerText.trim(), th.getAttribute('aria-sort'),
          getComputedStyle(th.querySelector('button'), '::after').content
            .replace(/[^↑↓]/g, '')]),
      rows: [...table.tBodies[0].rows].map(row => [...row.cells].filter(shown).map(
        cell => cell.innerText.split('\\n')[0].trim())),
    }; }"""


def _press_played(page, column: int, width: str) -> dict:
    """Press the heading of the table's ``column``, counted from 0, by a tap on a
    phone, and read the table back."""
    button = page.locator(".played-table thead th").nth(column).locator("button")
    (button.tap if width == "phone" else button.click)()
    return page.evaluate(_PLAYED_TABLE)


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_a_heading_sorts_the_played_with_table_in_the_page_and_says_which_way(
    chromium, width
):
    # Issue #436: a press on a heading sorts the table by its column, a number from
    # the largest and a name from A, and a second press turns it round. A share
    # sorts on the share itself and not on what is written: Daze's 36.4% is over
    # Force of Will's 35.6%, both 36%, where the table opens with Force of Will by
    # its larger difference. Every order below is worked from the rows above by
    # hand. It happens in the page: no press asks the server for anything. On a
    # phone the press is a tap, and the share headings name their side.
    with _card_of(chromium, _played_markup(), width, STANDINGS_JS) as page:
        opened = page.evaluate(_PLAYED_TABLE)
        asked = []
        page.on("request", lambda request: asked.append(request.url))
        by_with, by_with_turned = _press_played(page, 2, width), _press_played(page, 2, width)
        by_name = _press_played(page, 0, width)
        by_without = _press_played(page, 4, width)
        by_difference = _press_played(page, 5, width)

    with_it, without_it = ("WITH IT", "WITHOUT IT") if width == "phone" else ("SHARE",) * 2
    names = [[row[0] for row in read["rows"]]
             for read in (opened, by_with, by_with_turned, by_name, by_without)]
    assert opened["sorted"] == [["DIFFERENCE", "descending", "↓"]]
    assert names[0] == ["Brainstorm", "Force of Will", "Daze", "Ponder", "Lightning Bolt"]
    assert [row[-2 if width == "desktop" else -1] for row in opened["rows"]] == [
        "+80%", "+36%", "+35%", "−10%", "−45%"]
    assert by_with["sorted"] == [[with_it, "descending", "↓"]]
    assert names[1] == ["Brainstorm", "Daze", "Force of Will", "Ponder", "Lightning Bolt"]
    assert by_with_turned["sorted"] == [[with_it, "ascending", "↑"]]
    assert names[2] == ["Lightning Bolt", "Ponder", "Force of Will", "Daze", "Brainstorm"]
    assert by_name["sorted"] == [["CARD", "ascending", "↑"]]
    assert names[3] == ["Brainstorm", "Daze", "Force of Will", "Lightning Bolt", "Ponder"]
    assert by_without["sorted"] == [[without_it, "descending", "↓"]]
    assert names[4] == ["Lightning Bolt", "Ponder", "Brainstorm", "Daze", "Force of Will"]
    # Back as it opened.
    assert by_difference == opened
    assert asked == []


# How a Played with table is laid out: each heading with a button on show, whether
# it is whole, the line under each name, each row's two bars against their track,
# the two swatches, the scale, and how far the page scrolls sideways.
_PLAYED_LAID_OUT = """() => {
    const table = document.querySelector('.played-table');
    const shown = el => el.getBoundingClientRect().width > 0;
    const colour = el => getComputedStyle(el).backgroundColor;
    return {
      headings: [...table.tHead.rows[0].cells].filter(th => shown(th) && th.querySelector('button'))
        .map(th => ({said: th.innerText.trim(), fits: th.scrollWidth <= th.clientWidth})),
      under: [...table.querySelectorAll('tbody .sub')].map(sub => {
        const above = document.createRange(); above.selectNode(sub.parentNode.firstChild);
        const name = above.getBoundingClientRect();
        return shown(sub)
          ? [sub.textContent, sub.getBoundingClientRect().top >= name.bottom - 1] : null; }),
      bars: [...table.querySelectorAll('.both-bars')].filter(shown).map(track =>
        [...track.querySelectorAll('i')].map(bar => [
          bar.getBoundingClientRect().width / track.getBoundingClientRect().width,
          colour(bar)])),
      swatches: [...table.querySelectorAll('.swatch')].filter(shown).map(colour),
      scale: [...table.querySelectorAll('.scale span')].filter(shown).map(el => el.innerText),
      sideways: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    }; }"""


@pytest.mark.parametrize("width", list(shots.VIEWPORTS))
def test_the_played_with_table_draws_both_shares_and_on_a_phone_keeps_the_count_under_the_name(
    chromium, width
):
    # Issue #436: on a desktop a row is the card, its two counts and two shares, the
    # difference, and the two shares as two bars on one track from 0 to 100%: the
    # share with the card in the chart blue over the share without in the muted
    # ink, and each count's heading has a swatch in its bar's colour. On a phone
    # the counts and the bars go, the shares are headed for their side, and the
    # count is a line under the card's name. Every heading is whole, the one
    # sorted by with its arrow, and nothing scrolls sideways.
    with _card_of(chromium, _played_markup(), width, STANDINGS_JS) as page:
        read = page.evaluate(_PLAYED_LAID_OUT)
        pressed = []
        for column in ((0, 2, 4, 5) if width == "phone" else range(6)):
            page.locator(".played-table thead th").nth(column).locator("button").click()
            pressed.append(page.evaluate(_PLAYED_LAID_OUT)["headings"])

    assert all(heading["fits"] for heading in read["headings"]), read["headings"]
    for then in pressed:
        assert all(heading["fits"] for heading in then), then
    assert read["sideways"] <= 0
    blue, mute = _rgb(FIGURE_BLUE), _rgb(TOKENS["text-mute"])
    if width == "phone":
        assert [heading["said"] for heading in read["headings"]] == [
            "CARD", "WITH IT", "WITHOUT IT", "DIFFERENCE"]
        assert read["under"] == [[f"{with_it:,} / 1,000 decks", True]
                                 for _, with_it, _ in _PLAYED_ROWS]
        assert read["bars"] == [] and read["swatches"] == [] and read["scale"] == []
    else:
        assert [heading["said"] for heading in read["headings"]] == [
            "CARD", "DECKS WITH IT", "SHARE", "DECKS WITHOUT IT", "SHARE", "DIFFERENCE"]
        assert read["under"] == [None] * len(_PLAYED_ROWS)
        assert read["scale"] == ["0%", "50%", "100%"]
        assert read["swatches"] == [blue, mute]
        assert [[fill for _, fill in row] for row in read["bars"]] == [
            [blue, mute]] * len(_PLAYED_ROWS)
        assert [share for row in read["bars"] for share, _ in row] == pytest.approx(
            [share for _, with_it, without in _PLAYED_ROWS
             for share in (with_it / 1000, without / 4000)], abs=0.01)


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_two_cards_no_deck_runs_together_have_the_played_with_title_and_one_line(
    chromium, explorer, width
):
    # The suite's Dark Ritual and Daze share no deck. The Played with card keeps
    # its title and says the one line, with no table, the adoption card still
    # follows it, and the page raises no error.
    page = _loaded(chromium, explorer, width)
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    try:
        shots.tab(page, "Cards")
        shots.chip(page, "View", "Co-occurrence")
        shots.pick(page, "Card", "Dark Ritual")
        shots.pick(page, "Second card (optional)", "Daze")
        card = _card_titled(page, "Played with")
        card.locator(".t-state").wait_for(timeout=20_000)
        _card_titled(page, "Adoption over time").wait_for(timeout=20_000)
        said = [line.strip() for line in card.inner_text().split("\n") if line.strip()]
        read = page.evaluate(_PAGE_FROM_THE_TOP)
        within = card.locator("table").count()
    finally:
        page.close()

    assert said == ["Played with", "How this is measured", "No deck runs both."]
    assert within == 0
    assert read["order"][:5] == [*_HEAD, "Played with", "Adoption over time"]
    assert read["sideways"] <= 0
    assert not errors


def _played_with_on_record(card: str) -> tuple[int, int, list[tuple[str, int, int]]]:
    """What the decks running ``card`` also run on the real record, read off each
    deck's own list in either board: the decks running it, every other deck, and per
    other card the decks of each side running it."""
    conn = open_for_reading(artifact_path())
    lists: dict[str, set[str]] = {}
    for deck, name in rows(conn.execute(
            "MATCH (d:Deck)-[:CONTAINS]->(c:Card) RETURN d.deckId, c.name")):
        lists.setdefault(deck, set()).add(name)
    [(total,)] = rows(conn.execute("MATCH (d:Deck) RETURN count(d)"))
    running = [cards for cards in lists.values() if card in cards]
    others = [cards for cards in lists.values() if card not in cards]
    beside = Counter(name for cards in running for name in cards if name != card)
    elsewhere = Counter(name for cards in others for name in cards)
    return len(running), total - len(running), [
        (name, n, elsewhere[name]) for name, n in beside.items()]


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_kaldras_played_with_card_reads_its_first_row_and_sorts_on_the_real_record(
    chromium, record, width
):
    # The issue's worked example: of the 33 decks running Kaldra Compleat on the
    # record of December 2026, 31 run Stoneforge Mystic, which 329 of the 6,772
    # others run, and the table opens with it. The sentence under the title reads
    # that row out. A press on the first "Share" sorts by the share unrounded, as
    # worked out here from each deck's own list.
    with_it, without, partners = _played_with_on_record("Kaldra Compleat")
    stoneforge = next(row for row in partners if row[0] == "Stoneforge Mystic")
    page = _loaded(chromium, record, width)
    errors = []
    page.on("pageerror", lambda error: errors.append(error))
    try:
        shots.tab(page, "Cards")
        shots.chip(page, "View", "Co-occurrence")
        shots.pick(page, "Card", "Kaldra Compleat")
        card = _card_titled(page, "Played with")
        card.locator(".played-table").wait_for(timeout=30_000)
        said = card.locator(".caption").inner_text()
        opened = page.evaluate(_PLAYED_TABLE)
        card.locator(".played-table thead th").nth(2).scroll_into_view_if_needed()
        by_with = _press_played(page, 2, width)
        sideways = _sideways_scroll(page)
    finally:
        page.close()

    assert not errors and sideways <= 0
    assert said == (
        f"Stoneforge Mystic is in {numfmt.share(stoneforge[1] / with_it)} of the "
        f"{with_it:,} decks with Kaldra Compleat, and in "
        f"{numfmt.share(stoneforge[2] / without)} of the {without:,} decks without it.")
    assert opened["rows"][0][0] == "Stoneforge Mystic" and len(opened["rows"]) == 15
    shown = {row[0] for row in opened["rows"]}
    expected = sorted((row for row in partners if row[0] in shown),
                      key=lambda row: -row[1] / with_it)
    # Level shares keep the order the table opened in, which a stable sort keeps too.
    opening = [row[0] for row in opened["rows"]]
    expected.sort(key=lambda row: (-row[1] / with_it, opening.index(row[0])))
    assert [row[0] for row in by_with["rows"]] == [row[0] for row in expected]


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


# Each row of Metagame's table on show: the archetype it names, then what its
# last cell shows a reader and where that cell's link goes.
_FIELD_EXAMPLES = """() => {
    const list = [...document.querySelectorAll('.field')]
      .find(list => list.getBoundingClientRect().height > 0);
    return [...list.querySelectorAll('tbody tr')].map(row => {
      const last = row.cells[row.cells.length - 1], link = last.querySelector('a');
      return [row.querySelector('a[data-opens=archetype]').dataset.key,
              last.getBoundingClientRect().width > 0 ? last.innerText.trim() : null,
              link ? link.getAttribute('href') : null];
    }); }"""


@pytest.mark.parametrize("width", ["phone", "desktop"])
def test_metagames_table_links_each_archetypes_deck_example_and_not_on_a_phone(
    chromium, record, width
):
    # #430: the last column of Metagame's table links each archetype's best recent
    # deck on Moxfield, reading its event's month and year, and a click opens that
    # deck in a new tab. On a phone the column is gone: the archetype's page, one
    # tap away through its name, carries the link.
    picks = _record_picks()
    page = _loaded(chromium, record, width)
    try:
        rows = page.evaluate(_FIELD_EXAMPLES)
        first = page.locator(".field tbody tr").locator("visible=true").first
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
        _card_titled(page, "Running count").wait_for(timeout=30_000)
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
            "() => [...document.querySelectorAll('.field a[data-opens=archetype]')]"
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


# Issue #448: every drawn mark says its value in the app's one box (`.cm-tip`), at
# once under the pointer and under a finger, and none carries a `title`.

# What the box on show says, as its strong line and the rest, or null while every
# box is down; and the window's width, to hold it inside.
_BOX_SAYS = """() => {
  const tip = [...document.querySelectorAll('.cm-tip')]
    .find(el => getComputedStyle(el).display !== 'none');
  if (!tip) return null;
  const box = tip.getBoundingClientRect();
  return {strong: tip.querySelector('b').textContent,
          more: tip.childNodes.length > 1 ? tip.lastChild.textContent : '',
          left: box.left, right: box.right, top: box.top, bottom: box.bottom,
          shown: [...document.querySelectorAll('.cm-tip')]
            .filter(el => getComputedStyle(el).display !== 'none').length,
          width: innerWidth, height: innerHeight};
}"""


# Resolves once the page has not scrolled for five frames running.
_SCROLL_AT_REST = """() => new Promise(done => {
  let last = scrollY, still = 0;
  const look = () => { still = scrollY === last ? still + 1 : 0; last = scrollY;
                       still >= 5 ? done() : requestAnimationFrame(look); };
  requestAnimationFrame(look);
})"""


def _words(text: str) -> list[str]:
    """What a text says, as its words in no order: two texts that say the same
    things in another order or with other commas are equal."""
    return sorted(re.findall(r"[^\s,·()]+", text.replace("–", " to ").casefold()))


def _point_at(page, mark, width: str) -> dict | None:
    """Put the pointer, or a finger at 390px, on the middle of ``mark`` (a locator)
    and read the box straight after, with no wait: a box that comes later than
    the event's own handler is not at once."""
    mark.scroll_into_view_if_needed()
    # A scroll takes the box down by design, so the page is let come to rest first.
    page.evaluate(_SCROLL_AT_REST)
    box = mark.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    if width == "phone":
        page.touchscreen.tap(x, y)
    else:
        page.mouse.move(x, y + 40)
        page.mouse.move(x, y, steps=2)
    return page.evaluate(_BOX_SAYS)


def _assert_says(said: dict | None, *texts: str) -> None:
    """The box is up, inside the window, alone, and says what ``texts`` say."""
    assert said, texts
    assert _words(f"{said['strong']} {said['more']}") == _words(" ".join(texts)), (said, texts)
    assert said["shown"] == 1, said
    assert 0 <= said["left"] and said["right"] <= said["width"], said
    assert 0 <= said["top"] and said["bottom"] <= said["height"], said


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_every_mark_of_a_pilots_page_says_its_value_in_the_box_on_the_real_record(
        chromium, record, width):
    # The pilot with the longest record: ranked, with a Specialisation card. Each
    # mark's box is read back against what the mark or its row already says.
    pilot, events = _pilot_with()
    page = _loaded(chromium, record, width)
    try:
        page.mouse.move(0, 0)
        shots.tab(page, "Players")
        shots.pick(page, "Player", pilot)
        shots.drawn(page, settle=1000)
        view = page.locator("#pilot-overview")
        track = view.locator(".lead .lb-track")
        _assert_says(_point_at(page, track, width),
                     track.locator("[role=img]").get_attribute("aria-label"))
        dot = view.locator(".fin-dot").nth(3)
        _assert_says(_point_at(page, dot, width), dot.get_attribute("aria-label"))
        # A part of the strip says its row's events, of the pilot's, and its name.
        name, played = view.locator(".spec-table tr[data-spec='0'] td").all_inner_texts()[:2]
        _assert_says(_point_at(page, view.locator(".spec-seg[data-spec='0']"), width),
                     name, f"{played} of {events:,} events")
        # A class's bar says what its row prints; its slice of the pie, the count.
        row = view.locator(".spec-bars .spec-row").first
        klass, _, count = row.locator("span").all_inner_texts()[:3]
        _assert_says(_point_at(page, row.locator(".spec-bar"), width), klass, count)
        _assert_says(_point_at(page, view.locator(".spec-pie path").first, width),
                     klass, f"{count.split()[0]} of {events:,} events")
        assert page.evaluate(_BOX_SAYS)["shown"] == 1
    finally:
        page.close()


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_every_mark_of_a_head_to_head_says_its_value_in_the_box_on_the_real_record(
        chromium, record, width):
    # The pair who met most: each pilot's box and the box between them say their
    # track's name, a dot says its own, and the running count's newest step says the
    # newest event, as the card's panel names it, and the count the plot ends at.
    first, second, _ = _most_met_pair()
    page = _loaded(chromium, record, width)
    try:
        page.mouse.move(0, 0)
        shots.tab(page, "Players")
        shots.chip(page, "View", "Head-to-head")
        shots.pick(page, "Player", first)
        shots.pick(page, "Second player (required)", second)
        shots.draw(page, settle=1000)
        view = page.locator("#pilot-head-to-head")
        # Read before a tap on a dot selects that dot's event.
        newest = view.locator(".fin-panel .fin-facts:not([hidden])").first.inner_text()
        tracks = view.locator(".h2h-head .lb-track")
        assert tracks.count() == 3
        for at in range(3):
            track = tracks.nth(at)
            _assert_says(_point_at(page, track, width),
                         track.locator("[role=img]").get_attribute("aria-label"))
        dot = view.locator(".fin-dot").nth(2)
        _assert_says(_point_at(page, dot, width), dot.get_attribute("aria-label"))
        count = _card_titled(page, "Running count at shared events")
        ends = count.locator("svg[role=img]").get_attribute("aria-label").split(": ")[1]
        said = _point_at(page, count.locator(".count-step").last, width)
        assert said and _words(said["strong"]) == _words(ends), (said, ends)
        # Its event and day are the newest panel's, and who finished ahead is read
        # off the two finishes the panel prints (a level or a missing one aside).
        event, rest = said["more"].split(" · ")
        day, who = rest.split("\n")
        assert event in newest and f"Registered {day}" in newest, (said, newest)
        places = [int(place) for place in re.findall(r"FINISH\s+(\d+)", newest, re.I)]
        if len(places) == 2 and places[0] != places[1]:
            assert who == f"{(first, second)[places[0] > places[1]]} finished ahead", (
                said, newest)
        assert said["shown"] == 1 and said["right"] <= said["width"]
    finally:
        page.close()


def _figures(text: str) -> list[str]:
    """The numbers a text prints, in order, as written without their commas."""
    return [n.replace(",", "") for n in re.findall(r"\d[\d,.]*", text)]


@pytest.mark.parametrize("width", ["desktop", "phone"])
def test_every_mark_of_the_tables_and_an_archetype_says_its_value_in_the_box_on_the_real_record(
        chromium, record, width):
    # Each mark's box read back against what its row prints for it. A mark a phone
    # does not draw (the trend, the range, Played with's bars) is pointed at on a
    # desktop only.
    wide = width == "desktop"
    page = _loaded(chromium, record, width, on="Player leaderboard")
    try:
        page.mouse.move(0, 0)
        # Standings: a row's track says its range, as its row prints it, and the
        # majors it was read off, and names no pilot.
        row = page.locator(".standings tbody tr").nth(4)
        cells = row.locator("td").all_inner_texts()
        said = _point_at(page, row.locator("td").nth(3), width)
        assert said and _figures(said["strong"] + " " + said["more"]) == (
            _figures(cells[3]) + _figures(cells[4])), (said, cells)
        assert cells[1] not in said["strong"] + said["more"]

        # Metagame: a row's share bar says the share and the decks it prints; a
        # year's bar of its trend says what the trend's name says of that year; the
        # range says its name.
        shots.tab(page, "Metagame")
        row = page.locator(".field tbody tr").nth(2)
        share = row.locator(".share-now").inner_text()
        decks = row.locator("td").nth(2).locator(".sub").inner_text()
        said = _point_at(page, row.locator("td").nth(2), width)
        assert said and said["strong"] == share, (said, share)
        assert _figures(said["more"])[0] == _figures(decks)[0], (said, decks)
        if wide:
            trend = row.locator(".share-history")
            years = dict(part.split(" ") for part in
                         trend.get_attribute("aria-label").split(", "))
            said = _point_at(page, trend.locator(".share-lane").first, width)
            year = min(years)
            assert said and said["strong"] == years[year] and year in said["more"], said
            ranged = row.locator(".finish-range")
            _assert_says(_point_at(page, ranged, width), ranged.get_attribute("aria-label"))

        # Cards: a class's bar and slice on Usage, and a row's two bars in Played with.
        shots.tab(page, "Cards")
        shots.pick(page, "Card", "Thoughtseize")
        shots.drawn(page, settle=1000)
        view = page.locator("#card-overview")
        bar = view.locator(".spec-bars .spec-row").first
        klass, _, count = bar.locator("span").all_inner_texts()[:3]
        _assert_says(_point_at(page, bar.locator(".spec-bar"), width), klass, count)
        said = _point_at(page, view.locator(".spec-pie path").first, width)
        assert said and klass == said["more"], (said, klass)
        assert _figures(said["strong"])[0] == _figures(count)[0], (said, count)
        if wide:
            shots.chip(page, "View", "Co-occurrence")
            shots.pick(page, "Card", "Thoughtseize")
            shots.drawn(page, settle=1000)
            row = page.locator("#card-cooccurrence .played-table tbody tr").first
            cells = row.locator("td").all_inner_texts()
            said = _point_at(page, row.locator("td.bar"), width)
            assert said, cells
            printed = _figures(said["strong"] + " " + said["more"])
            for figure in _figures(cells[0]) + _figures(cells[2]) + _figures(cells[3]) \
                    + _figures(cells[4]):
                assert figure in printed, (figure, said, cells)

        # An archetype's running count: the newest step says the count the plot ends at.
        shots.tab(page, "Archetypes")
        shots.pick(page, "Archetype", "Grixis")
        shots.drawn(page, settle=1000)
        count = _card_titled(page, "Running count")
        ends = count.locator("svg[role=img]").get_attribute("aria-label").split(": ")[1]
        said = _point_at(page, count.locator(".count-step").last, width)
        assert said and _words(said["strong"]) == _words(ends), (said, ends)
        assert said["shown"] == 1 and said["right"] <= said["width"]
    finally:
        page.close()


# Every element inside a drawn card that carries a `title`, or is an SVG `<title>`,
# but a table's heading, which is not a mark (issue #448).
_TITLED = """() => [...document.querySelectorAll(
    ':is(.insight-card, .community, .tiles) :is([title], svg title)')]
  .filter(el => !el.closest('th')
          && el.closest('.insight-card, .community, .tiles').getBoundingClientRect().height > 0)
  .map(el => el.outerHTML.slice(0, 120))"""


def test_no_mark_of_any_chart_carries_a_title_on_the_real_record(chromium, record):
    # Over every tab with a subject drawn: a pilot, a head-to-head, the standings,
    # the field, a card and a pair of cards, an archetype and a pair of them, and the
    # Community page.
    first, second, _ = _most_met_pair()
    page = _loaded(chromium, record, on=None)
    found = {}
    try:
        found["Community"] = page.evaluate(_TITLED)
        shots.tab(page, "Players")
        shots.pick(page, "Player", _pilot_with()[0])
        shots.drawn(page, settle=1000)
        found["Player"] = page.evaluate(_TITLED)
        shots.chip(page, "View", "Head-to-head")
        shots.pick(page, "Player", first)
        shots.pick(page, "Second player (required)", second)
        shots.draw(page, settle=1000)
        found["Head-to-head"] = page.evaluate(_TITLED)
        shots.tab(page, "Player leaderboard")
        found["Player leaderboard"] = page.evaluate(_TITLED)
        shots.tab(page, "Metagame")
        found["Metagame"] = page.evaluate(_TITLED)
        shots.tab(page, "Cards")
        shots.pick(page, "Card", "Thoughtseize")
        shots.drawn(page, settle=1000)
        found["Card"] = page.evaluate(_TITLED)
        shots.chip(page, "View", "Co-occurrence")
        shots.pick(page, "Card", "Thoughtseize")
        shots.pick(page, "Second card (optional)", "Orcish Bowmasters")
        shots.drawn(page, settle=1000)
        found["Pair of cards"] = page.evaluate(_TITLED)
        shots.tab(page, "Archetypes")
        shots.pick(page, "Archetype", "Grixis")
        shots.drawn(page, settle=1000)
        found["Archetype"] = page.evaluate(_TITLED)
    finally:
        page.close()
    assert found == {where: [] for where in found}


def test_a_tapped_mark_keeps_its_box_until_a_tap_off_or_a_scroll_and_a_focused_one_says_it(
        chromium, record):
    # At 390px: a tap on a dot leaves its box up, a tap off the chart takes it down,
    # and so does a scroll. At 1440px a dot reached by the keyboard says its value.
    pilot, _ = _pilot_with()
    page = _loaded(chromium, record, "phone")
    try:
        page.mouse.move(0, 0)
        shots.tab(page, "Players")
        shots.pick(page, "Player", pilot)
        shots.drawn(page, settle=1000)
        dot = page.locator("#pilot-overview .fin-dot").nth(3)
        label = dot.get_attribute("aria-label")
        tapped = _point_at(page, dot, "phone")
        page.wait_for_timeout(400)
        held = page.evaluate(_BOX_SAYS)
        _tap_title(page, "Finishes")
        off = page.evaluate(_BOX_SAYS)
        _point_at(page, dot, "phone")
        before = page.evaluate("() => scrollY")
        page.evaluate("() => scrollBy(0, -40)")
        page.wait_for_function("(before) => scrollY !== before", arg=before)
        page.wait_for_timeout(100)
        scrolled = page.evaluate(_BOX_SAYS)
    finally:
        page.close()
    _assert_says(tapped, label)
    assert held and (held["strong"], held["more"]) == (tapped["strong"], tapped["more"])
    assert off is None and scrolled is None, (off, scrolled)

    page = _loaded(chromium, record)
    try:
        shots.tab(page, "Players")
        shots.pick(page, "Player", pilot)
        shots.drawn(page, settle=1000)
        dots = page.locator("#pilot-overview .fin-dot")
        dots.nth(2).focus()
        page.keyboard.press("Tab")
        focused = page.evaluate(_BOX_SAYS)
        label = dots.nth(3).get_attribute("aria-label")
    finally:
        page.close()
    _assert_says(focused, label)


# Everything the page is telling a reader at this moment: the text on screen, and
# what any element says aloud, under the pointer or in an empty field. Not what a
# field holds, which is a name the source gave.
_TOLD = """() => {
  const told = [document.body.innerText];
  for (const el of document.querySelectorAll('body *'))
    for (const name of ['aria-label', 'title', 'alt', 'placeholder', 'data-tip', 'data-tip-more'])
      if (el.hasAttribute(name)) told.push(el.getAttribute(name));
  return told.join('\\n');
}"""


def _told_on_every_screen(page, player: str, first: str, second: str, card: str,
                          archetype: str | None = None) -> dict[str, str]:
    """What the page tells a reader on each of its screens, by a name for the screen:
    every tab, and Players with nobody picked, one player, two players and the same
    player twice. ``page`` is a visit as it opens, on Community."""
    told = {}

    def read(screen: str) -> None:
        told[screen] = page.evaluate(_TOLD)

    read("Community")
    shots.tab(page, "Players")
    read("Players, nobody picked")
    shots.pick(page, "Player", player)
    shots.drawn(page, settle=1000)
    read("Players, one player")
    shots.chip(page, "View", "Head-to-head")
    read("Head-to-head, one player")
    shots.pick(page, "Player", first)
    shots.pick(page, "Second player (required)", second)
    shots.draw(page, settle=1000)
    read("Head-to-head, two players")
    shots.pick(page, "Second player (required)", first)
    shots.draw(page, settle=1000)
    read("Head-to-head, the same player twice")
    for name in ("Player leaderboard", "Metagame", "Archetypes", "Cards", "FAQ"):
        shots.tab(page, name)
        if name == "Cards":
            shots.pick(page, "Card", card)
            shots.drawn(page, settle=1000)
        if name == "Archetypes" and archetype:
            shots.pick(page, "Archetype", archetype)
            _card_titled(page, "Running count").wait_for(timeout=30_000)
        read(name)
    return told


def _says_pilot(told: dict[str, str], names: frozenset[str] = frozenset()) -> dict[str, list[str]]:
    """The lines of each screen that say "pilot", once the ``names`` the source gave
    are taken out of them."""
    found = {}
    for screen, text in told.items():
        for name in sorted(names, key=len, reverse=True):
            text = text.replace(name, "")
        lines = [line.strip() for line in text.splitlines() if "pilot" in line.lower()]
        if lines:
            found[screen] = lines
    return found


def test_no_screen_says_pilot(landing):
    # Issue #464: "player" is the word the community uses for itself, and the only
    # word for a person on any screen: text, accessible names, hover text and
    # placeholders, with nobody picked, one player and two. Read off the running
    # page, since the Community charts and the searches are written by script.
    told = _told_on_every_screen(landing, PILOT, PILOT, PILOT_B, CARD)

    assert "Pick two different players to compare." in told[
        "Head-to-head, the same player twice"]
    assert "Search 2 players" in told["Players, nobody picked"]
    assert "players on record" in told["Community"].lower()
    assert _says_pilot(told) == {}


def test_no_screen_says_pilot_on_the_real_record(chromium, record):
    # The same walk over the real record, which draws what the suite's snapshot
    # cannot: the standings, a charted player, a pair with a running count, and an
    # archetype's page. A name the source gave keeps its own words (issue #464), so
    # every name on record that holds the word is taken out before the read.
    conn = open_for_reading(artifact_path())
    names = frozenset(
        name for query in (
            "MATCH (e:Event) RETURN e.event", "MATCH (c:Card) RETURN c.name",
            "MATCH (a:Archetype) RETURN a.name", "MATCH (d:Deck) RETURN d.deckName",
            "MATCH (d:Deck) RETURN d.name",
            "MATCH (p:Pilot) RETURN p.displayName",
        ) for (name,) in rows(conn.execute(query))
        if name and "pilot" in name.lower())
    page = _loaded(chromium, record, on=None)
    try:
        page.locator("circle.cm-event").first.wait_for()
        told = _told_on_every_screen(
            page, shots.PILOT, shots.PILOT_RIVAL, shots.PILOT_B, shots.CARD, shots.ARCHETYPE)
    finally:
        page.close()

    assert "other players are not ranked yet" in told["Player leaderboard"]
    assert _says_pilot(told, names) == {}
