"""PROTOTYPE: the landing page's six figures, three other ways. Throwaway: no tests,
never merged into main.

The question: the row of six numbers under the title carries a colour dot a label
and reads as unfinished. What should it be? Three variants beside today's, on the
real landing page, switched by ``?variant=`` and by the pill at the foot of the page
(the arrow keys work too, with nothing focused).

    GRAPH7PH_DB=../graph-7ph/data/graph GRADIO_SERVER_PORT=7470 uv run graph7ph app

- ``today``: the row on one hairline, a dot a label.
- ``a`` Tiles: six boxes, the tile of a subject's page (label, figure, note).
- ``b`` Panel: one card, as wide as the cards under it, six cells parted by
  hairlines, the figure first and its name beneath.
- ``c`` Line: no boxes. The figures set as one line of type under the title, each
  number with its name beside it, the newest year's as a second quiet line.

No variant has a dot. Hooked in by two lines, in ``community.py`` and ``theme.py``,
each marked ``PROTOTYPE figures``.
"""

import html
import json

VARIANTS = [("today", "Today"), ("a", "Tiles"), ("b", "Panel"), ("c", "Line")]


def _rows(record: dict) -> list[tuple[str, int, str]]:
    """(label, figure, note beneath) for the six, as today's row has them."""
    latest = record["years"][-1]
    rows = [(name.capitalize(), record["totals"][name],
             f"{record['this_year'][name]:,} in {latest}")
            for name in ("pilots", "events", "decks", "cards", "archetypes")]
    largest = record["largest_field"]
    where = ", ".join(str(part) for part in (largest["major"], largest["year"]) if part)
    rows.append(("Largest field", largest["players"], where))
    return rows


def markup(record: dict) -> str:
    """The three variants' markup, set after today's row; the stylesheet shows one."""
    rows = _rows(record)
    esc = html.escape

    tiles = "".join(
        f"<div class='pf-tile'><div class='pf-label t-control-label'>{label}</div>"
        f"<div class='pf-value'>{value:,}</div><div class='pf-note'>{esc(note)}</div></div>"
        for label, value, note in rows)

    cells = "".join(
        f"<div class='pf-cell'><div class='pf-value'>{value:,}</div>"
        f"<div class='pf-name'>{label}</div><div class='pf-note'>{esc(note)}</div></div>"
        for label, value, note in rows)

    line = "".join(
        f"<span class='pf-item'><b>{value:,}</b><span class='pf-name'>{label.lower()}</span>"
        f"<span class='pf-note'>{esc(note)}</span></span>"
        for label, value, note in rows)

    return (
        f"<section class='pf pf-a' aria-label='The record in six numbers'>{tiles}</section>"
        f"<section class='pf pf-b' aria-label='The record in six numbers'>{cells}</section>"
        f"<section class='pf pf-c' aria-label='The record in six numbers'>{line}</section>"
    )


_CSS = """
/* One variant at a time. */
.pf { display: none; font-variant-numeric: tabular-nums; }
:root[data-pfig="a"] .cm-figures, :root[data-pfig="b"] .cm-figures,
:root[data-pfig="c"] .cm-figures { display: none !important; }
.community .pf .pf-value, .community .pf b { color: var(--text); }
.community .pf .pf-note { color: var(--text-mute); font-size: 13px; line-height: 1.4; }

/* a, Tiles: the tile of a subject's page, six across. */
:root[data-pfig="a"] .pf-a {
  display: grid; grid-template-columns: repeat(6, minmax(0, 1fr)); gap: 0.75rem;
  margin: 2rem 0 0.85rem;
}
.community .pf .pf-tile {
  min-width: 0; background: var(--surface); border: 1px solid var(--border);
  border-radius: 12px; padding: 0.8rem 1rem 0.85rem;
}
.pf-tile .pf-value {
  font-size: 30px; font-weight: 600; line-height: 1.2; letter-spacing: -0.02em;
  margin-top: 0.3rem;
}

/* b, Panel: one card the width of the cards under it, the figure first. */
:root[data-pfig="b"] .community .pf-b {
  display: grid; grid-template-columns: repeat(6, minmax(0, 1fr));
  margin: 2rem 0 0.85rem; padding: 1.4rem 0 1.3rem;
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
}
.pf-cell { min-width: 0; padding: 0 1.25rem; text-align: center; }
.community .pf .pf-cell + .pf-cell { border-left: 1px solid var(--border); }
.pf-cell .pf-value {
  font-size: 34px; font-weight: 600; line-height: 1.1; letter-spacing: -0.02em;
}
.community .pf-cell .pf-name {
  font-size: 15px; font-weight: 500; line-height: 1.4; color: var(--text-dim);
  margin-top: 0.3rem;
}

/* c, Line: type only, under the title. */
:root[data-pfig="c"] .pf-c {
  display: flex; flex-wrap: wrap; gap: 0.9rem 2.5rem; margin: 1.1rem 0 1.6rem;
}
.pf-item { display: grid; grid-template-columns: auto auto; column-gap: 0.45rem;
  align-items: baseline; justify-content: start; }
.pf-item b { font-size: 26px; font-weight: 600; line-height: 1.2; letter-spacing: -0.02em; }
.community .pf-item .pf-name { font-size: 16px; color: var(--text-dim); }
.pf-item .pf-note { grid-column: 1 / -1; }

@media (min-width: 641px) and (max-width: 1000px) {
  :root[data-pfig="a"] .pf-a, :root[data-pfig="b"] .community .pf-b {
    grid-template-columns: repeat(3, minmax(0, 1fr));
  }
  :root[data-pfig="b"] .community .pf-b { row-gap: 1.4rem; }
  .community .pf .pf-cell:nth-child(3n + 1) { border-left: 0; }
}
@media (max-width: 640px) {
  :root[data-pfig="a"] .pf-a, :root[data-pfig="b"] .community .pf-b {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
  :root[data-pfig="a"] .pf-a { gap: 0.5rem; margin-top: 1.25rem; }
  :root[data-pfig="b"] .community .pf-b { row-gap: 1.2rem; margin-top: 1.25rem; padding: 1.1rem 0; }
  .pf-cell { padding: 0 0.6rem; }
  .community .pf .pf-cell:nth-child(odd) { border-left: 0; }
  .pf-tile .pf-value, .pf-cell .pf-value { font-size: 26px; }
  :root[data-pfig="c"] .pf-c { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.8rem 1rem; }
  .pf-item b { font-size: 22px; }
}

/* The pill: not part of any design, so it is drawn to look like none of them. */
#pfig-pill {
  position: fixed; z-index: 1000; left: 50%; bottom: 14px; transform: translateX(-50%);
  display: flex; align-items: center; gap: 2px; padding: 4px;
  background: #111827; color: #f9fafb; border: 1px solid #f9fafb; border-radius: 999px;
  box-shadow: 0 6px 24px rgba(0, 0, 0, 0.45);
  font: 600 13px/1 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}
#pfig-pill button {
  all: unset; cursor: pointer; width: 34px; height: 34px; border-radius: 999px;
  text-align: center; font-size: 16px;
}
#pfig-pill button:hover { background: #374151; }
#pfig-pill span { min-width: 7rem; text-align: center; white-space: nowrap; }
"""


def head() -> str:
    """The variants' styles, the variant read before the first paint, and the pill."""
    return f"<style>{_CSS}</style>" + "<script>(function () {\n" + f"""
  var VARIANTS = {json.dumps(VARIANTS)};
  var root = document.documentElement;
  var asked = new URLSearchParams(location.search).get("variant") || "today";
  var at = Math.max(0, VARIANTS.findIndex(function (v) {{ return v[0] === asked; }}));

  function draw() {{
    root.setAttribute("data-pfig", VARIANTS[at][0]);
    var label = document.getElementById("pfig-label");
    if (label) label.textContent = (at ? VARIANTS[at][0].toUpperCase() + " " : "") + VARIANTS[at][1];
  }}
  function go(to) {{
    at = (to + VARIANTS.length) % VARIANTS.length;
    var address = new URL(location.href);
    address.searchParams.set("variant", VARIANTS[at][0]);
    history.replaceState(null, "", address);
    draw();
  }}
  draw();

  document.addEventListener("DOMContentLoaded", function () {{
    var pill = document.createElement("div");
    pill.id = "pfig-pill";
    pill.innerHTML = "<button type='button' aria-label='Previous variant'>&#8592;</button>"
        + "<span id='pfig-label'></span>"
        + "<button type='button' aria-label='Next variant'>&#8594;</button>";
    var arrows = pill.querySelectorAll("button");
    arrows[0].addEventListener("click", function () {{ go(at - 1); }});
    arrows[1].addEventListener("click", function () {{ go(at + 1); }});
    document.body.appendChild(pill);
    draw();
  }});
  document.addEventListener("keydown", function (event) {{
    if (event.target !== document.body) return;
    if (event.key === "ArrowLeft") go(at - 1);
    if (event.key === "ArrowRight") go(at + 1);
  }});
""" + "})();</script>"
