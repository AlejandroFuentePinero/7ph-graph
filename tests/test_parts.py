"""The shared presentation parts (issue #329): tile, table, caption and page head.

Pure markup, tested on what it emits. What the stylesheet makes of that markup is
measured on a real browser in ``tests/test_explorer_page.py``.
"""

import re

from graph7ph import theme
from graph7ph.parts import (
    Column, Lead, Markup, Tile, caption,
    card_head, link, opens, page_head, table, tiles,
)


def test_a_tile_states_its_label_its_value_and_its_note():
    row = tiles([Tile("Decks", "34"), Tile("Rank in 2026", "1st", "of 96")])

    assert row.count("class='tile'") == 2
    assert row.index("Decks") < row.index("34") < row.index("Rank in 2026")
    assert row.index("1st") < row.index("of 96")
    # A tile with no note draws no empty line for one.
    assert row.count("class='tile-note'") == 1


def test_a_tile_escapes_the_names_it_is_handed():
    # An archetype's name is free text from the source.
    row = tiles([Tile("Most played in", "A<b>", "at 2 events & more")])

    assert "A&lt;b&gt;" in row and "<b>" not in row
    assert "&amp; more" in row


def test_a_page_opens_with_its_name_then_a_descriptor_then_its_tiles():
    head = page_head("Ada <L>", "Card, on record from 2023 to 2026.",
                     [Tile("Decks", "34")])

    assert (head.index("page-name") < head.index("Ada &lt;L&gt;")
            < head.index("Card, on record") < head.index("Decks"))
    assert "<L>" not in head


def test_a_page_with_no_tiles_opens_with_its_name_and_descriptor_alone():
    # A head with nothing to state in a tile leaves no empty row for them.
    head = page_head("Ada", "Pilot, on record in 2024.")

    assert head.index("page-name") < head.index("Ada") < head.index("Pilot, on record")
    assert "tiles" not in head


def test_a_tile_whose_value_is_a_link_is_set_as_the_link_it_is():
    # A pilot's most-played archetype is the way to that archetype's page (#412).
    row = tiles([Tile("Most-played archetype", opens("archetype", "a<b", "A<b>"),
                      "at 9 events")])

    assert ("<div class='tile-value'><a href='#' data-opens='archetype' "
            "data-key='a&lt;b'>A&lt;b&gt;</a></div>") in row


def test_a_page_head_opens_its_tiles_with_a_lead_box_and_says_when_it_stands_alone():
    # Issue #412: a pilot's head leads with their place on the leaderboard, in a box
    # wider than a tile, labelled as a tile is, its body the app's own markup.
    lead = Lead("Player <leaderboard>", Markup("<b class='rank'>94th</b>"))

    head = page_head("Ada", "Pilot.", [Tile("Events played", "33")], lead)

    # The row says how many tiles follow the box, which is what the stylesheet sets
    # its columns by: a pilot's head has four, or three (issue #419).
    assert "<div class='tiles led' style='--n:1'>" in head
    assert "<div class='tiles led' style='--n:3'>" in page_head(
        "Ada", "Pilot.", [Tile("A", "1"), Tile("B", "2"), Tile("C", "3")], lead)
    assert ("<div class='tile lead'><div class='tile-label'>Player &lt;leaderboard&gt;"
            "</div><b class='rank'>94th</b></div>") in head
    assert head.index("tile lead") < head.index("Events played")
    assert head.count("class='tile'") == 1
    # With no tile after it, the head says so, since the box is then no part of a row.
    alone = page_head("Ada", "Pilot.", lead=lead)
    assert "<div class='tiles led alone'>" in alone and "class='tile'" not in alone


def test_a_caption_is_a_sentence_with_at_most_one_highlighted_figure():
    # The caption rule (#329): ordinary text, and one figure the eye lands on.
    line = caption("Finishes ahead of {} of the field, over 12 events.", "74%")

    assert line.count("class='figure'") == 1
    assert "Finishes ahead of <span class='figure'>74%</span> of the field" in line

    plain = caption("Counted on the main board.")
    assert "figure" not in plain and "Counted on the main board." in plain

    # Names reach a caption too, and are escaped wherever they land.
    named = caption("The share of A<b>'s {} decks.", "1<2")
    assert "A&lt;b&gt;" in named and "1&lt;2" in named


def test_a_card_is_headed_by_its_title_and_its_captions():
    head = card_head("Archetypes", caption("{} archetypes, by share.", "34"))

    assert head.index("Archetypes") < head.index("34")
    assert "t-result-title" in head  # the insight title's role, as every card's is
    assert card_head("Usage").count("caption") == 0


def _rows(markup: str) -> list[str]:
    return re.findall(r"<tr[^>]*>.*?</tr>", markup)


def test_a_table_sets_its_numbers_apart_and_escapes_its_names():
    out = table(
        [Column("Archetype"), Column("Decks", numeric=True),
         Column("Rank range", numeric=True, quiet=True)],
        [["Grixis <Tempo>", "12 / 48", "1 to 4"], ["Storm", "3 / 9", "2 to 9"]],
    )

    header, first, second = _rows(out)
    assert header.count("<th") == 3 and first.count("<td") == 3
    assert "Grixis &lt;Tempo&gt;" in first and "<Tempo>" not in first
    # A number column is marked on its header and on every cell under it, so both
    # line up on the right; a text column carries no mark.
    assert "<th>Archetype</th>" in header
    assert "<th class='num'>Decks</th>" in header
    assert "<td class='num'>12 / 48</td>" in first
    assert "<td class='num quiet'>2 to 9</td>" in second


def test_a_table_header_is_text_or_markup_the_app_has_built():
    # A header is escaped as a cell is, and like a cell it can be markup the app has
    # already built: Metagame's list of the most played heads its history with the
    # two years it runs between (issue #334).
    out = table(
        [Column("A <b>"), Column(Markup("<span class='scale'>1st</span>Range"), numeric=True)],
        [["x", "1 to 4"]],
    )

    header, _ = _rows(out)
    assert "<th>A &lt;b&gt;</th>" in header
    assert "<th class='num'><span class='scale'>1st</span>Range</th>" in header


def test_a_table_cell_can_carry_a_link_and_a_column_can_leave_a_phone():
    out = table(
        [Column("Event"), Column("Date", wide_only=True), Column("Decklist")],
        [["SSWam", "12 Mar 2025", link("Open", "https://moxfield.com/decks/a&b")]],
    )

    header, row = _rows(out)
    # The date has a column of its own on a wide screen, left out on a narrow one.
    assert "<th class='wide-only'>Date</th>" in header
    assert "<td class='wide-only'>12 Mar 2025</td>" in row
    # A link is markup the table leaves alone, with its address escaped.
    assert "<a href='https://moxfield.com/decks/a&amp;b'" in row and ">Open</a>" in row
    assert "target='_blank'" in row and "rel='noopener'" in row


def test_every_class_the_parts_emit_is_one_the_stylesheet_draws():
    # Raw markup on a dark card: a class named here and nowhere in the stylesheet
    # draws as the browser's default.
    markup = (
        page_head("Ada", "Card.", [Tile("Decks", "3", "since 2023")])
        + page_head("Ada", "Pilot.", [Tile("Events played", "3")],
                    Lead("Player leaderboard", Markup("")))
        + page_head("Ada", "Pilot.", lead=Lead("Player leaderboard", Markup("")))
        + card_head("Archetypes", caption("{} archetypes.", "3"))
        + table(
            [Column("Event"), Column("Date", wide_only=True),
             Column("Finish", numeric=True, quiet=True), Column("Decklist")],
            [["SSWam", "12 Mar 2025", "3 / 24", link("Open", "#")]],
        )
    )
    css = theme.build_css()

    classes = set(re.findall(r"class='([^']+)'", markup))
    for name in {c for group in classes for c in group.split()}:
        assert f".{name}" in css, name


def test_a_name_that_opens_a_page_carries_its_kind_and_key_and_no_address():
    # Issue #333: the name is the way to its subject's page. What the page's script
    # needs to open it rides on the link, and nothing else: no page here is reached
    # by an address, so the link holds none.
    name = opens("card", "lightning bolt", "Lightning Bolt")

    assert name == ("<a href='#' data-opens='card' data-key='lightning bolt'>"
                    "Lightning Bolt</a>")


def test_a_name_that_opens_a_page_escapes_the_key_and_the_name():
    # Both are free text from the source: a card's canon can hold a quote.
    name = opens("card", "urza's <saga>", "Urza's <Saga>")

    assert "data-key='urza&#x27;s &lt;saga&gt;'" in name
    assert ">Urza&#x27;s &lt;Saga&gt;</a>" in name
