"""The presentation parts every page shares: tile, table, caption and page head.

Written once here, apart from the app's query glue (issue #329), so each later page
is built from the same parts as the pilot and card pages. Pure markup: a function
takes display values and returns the HTML the app sets in a ``gr.HTML``. What each
class looks like is the stylesheet's (:func:`graph7ph.theme.build_css`).

Every string handed in is escaped, since names come from the source. The one way
round that is :class:`Markup`, for a cell or a column header the app has already
built as markup.
"""

import html
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Tile:
    """One headline figure of a page: what it is, the figure, and an optional note.
    The figure is text, or :class:`Markup` where it is a link."""

    label: str
    value: str
    note: str | None = None


@dataclass(frozen=True)
class Lead:
    """The box a page head opens its tiles with, wider than a tile (issue #412):
    what it is, labelled as a tile is, and a body the app has built as markup."""

    label: str
    body: "Markup"


def tiles(items: Sequence[Tile], lead: Lead | None = None) -> str:
    """A page's headline figures as a row of tiles, after the ``lead`` box where
    there is one. A lead with no tile after it stands ``alone``. A led row states
    how many tiles follow the box (``--n``), which the stylesheet sets its columns
    by."""
    def tile(item: Tile) -> str:
        note = (f"<div class='tile-note'>{html.escape(item.note)}</div>"
                if item.note else "")
        return (
            "<div class='tile'>"
            f"<div class='tile-label'>{html.escape(item.label)}</div>"
            f"<div class='tile-value'>{_cell(item.value)}</div>"
            f"{note}</div>"
        )

    row = "".join(tile(item) for item in items)
    if lead is None:
        return f"<div class='tiles'>{row}</div>"
    columns = f" style='--n:{len(items)}'" if items else ""
    return (
        f"<div class='tiles led{'' if items else ' alone'}'{columns}><div class='tile lead'>"
        f"<div class='tile-label'>{html.escape(lead.label)}</div>{lead.body}</div>"
        f"{row}</div>"
    )


def page_head(name: str, descriptor: str, items: Sequence[Tile] = (),
              lead: Lead | None = None) -> str:
    """The top of a subject's page: its name, a one-line descriptor, and its tiles,
    where it has any, after its ``lead`` box, where it has one (a pilot's, #412).
    The name is text, or :class:`Markup` where it carries a link (an archetype's
    deck example, #430)."""
    return (
        "<div class='page-head'>"
        f"<h2 class='page-name'>{_cell(name)}</h2>"
        f"<div class='page-descriptor'>{html.escape(descriptor)}</div>"
        f"{tiles(items, lead) if items or lead else ''}</div>"
    )


def caption(text: str, figure: str | None = None) -> str:
    """A caption under the one caption rule: a sentence, and at most one figure.

    The rule (#329): a caption is ordinary text in the text colour, never the
    accent, which is kept for what can be clicked. It may highlight one figure,
    which goes where ``text`` has ``{}``. It is written as short sentences, not as
    fragments joined with middle dots, and it does not count nodes.
    """
    # Text between tags, so a quote in it is left as written.
    before, _, after = (html.escape(part, quote=False) for part in text.partition("{}"))
    highlighted = (f"<span class='figure'>{html.escape(figure, quote=False)}</span>"
                   if figure is not None else "")
    return f"<div class='caption'>{before}{highlighted}{after}</div>"


def card_head(title: str, *captions: str) -> str:
    """A card's head: its title, then each caption (built by :func:`caption`)."""
    return f"<div class='t-result-title'>{html.escape(title)}</div>" + "".join(captions)


class Markup(str):
    """A table cell or column header the app has already built as markup, set as
    it stands."""


def link(text: str, href: str) -> Markup:
    """A cell that opens ``href`` in a new tab."""
    return Markup(
        f"<a href='{html.escape(href, quote=True)}' target='_blank' rel='noopener'>"
        f"{html.escape(text)}</a>"
    )


def opens(kind: str, key: str, text: str) -> Markup:
    """A name that opens its subject's page on a click (issue #333).

    ``kind`` is what the subject is (a pilot, a card, an archetype) and ``key`` is
    what its picker knows it by. The link carries no address, since nothing in this
    app is reached by one: the page's own script answers the click
    (``app._JUMPS_JS``) by opening the subject's tab with its page drawn.
    """
    return Markup(
        f"<a href='#' data-opens='{html.escape(kind, quote=True)}' "
        f"data-key='{html.escape(key, quote=True)}'>{html.escape(text)}</a>"
    )


def with_base(figure: str, base: str) -> Markup:
    """A figure with what it rests on in parentheses after it, set back: a share
    and its counts as ``70.53% (146 / 207)``."""
    return Markup(f"{html.escape(figure)} <span class='base'>({html.escape(base)})</span>")


@dataclass(frozen=True)
class Column:
    """One column of a table: its header, text or :class:`Markup`, and how its
    cells are set.

    ``numeric`` sets the header and every cell right-aligned in tabular figures.
    ``quiet`` sets the column back, for a figure that qualifies the one beside it.
    ``wide_only`` leaves the column out on a narrow screen. ``title`` is a longer
    reading of the header, shown on hover.
    """

    header: str
    numeric: bool = False
    quiet: bool = False
    wide_only: bool = False
    title: str | None = None


def _cell(value: str) -> str:
    return value if isinstance(value, Markup) else html.escape(value)


def table(columns: Sequence[Column], rows: Sequence[Sequence[str]]) -> str:
    """The one table every page draws: hairline rows, numbers set to the right.
    Two are built apart, in this table's styles: the leaderboard's standings
    (``app._leaderboard_html``), which sort and are wider than a phone, and a
    pilot's archetypes (``app._specialisation_card``), whose rows answer a pointer.

    A row is its cells in column order. A cell is text, escaped here, or
    :class:`Markup`.
    """
    def classes(column: Column) -> str:
        names = [name for name, on in (("num", column.numeric), ("quiet", column.quiet),
                                       ("wide-only", column.wide_only)) if on]
        return f" class='{' '.join(names)}'" if names else ""

    def header(column: Column) -> str:
        title = f" title='{html.escape(column.title, quote=True)}'" if column.title else ""
        return f"<th{classes(column)}{title}>{_cell(column.header)}</th>"

    def row(cells: Sequence[str]) -> str:
        return "<tr>" + "".join(
            f"<td{classes(column)}>{_cell(value)}</td>"
            for column, value in zip(columns, cells)
        ) + "</tr>"

    return (
        "<table class='data-table'><thead><tr>"
        f"{''.join(header(column) for column in columns)}</tr></thead>"
        f"<tbody>{''.join(row(cells) for cells in rows)}</tbody></table>"
    )
