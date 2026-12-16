"""PROTOTYPE for issue #425, round two. Throwaway: no tests, never merged into main.

Round one (commit ff3f3c7 on this branch) put three frames beside today's; the owner
kept today's style whole and asked for a better typeface only, with every size left
as it is. So this round changes the faces and nothing else: today's stylesheet, sizes
and weights stand, and each variant swaps the display face (today Fraunces: page
names, card titles, tile figures) and the body face (today Hanken Grotesk: the rest).
Switched by ``?variant=`` and by the pill at the foot of the page (the arrow keys
work too, with nothing focused).

    GRADIO_SERVER_PORT=7425 uv run graph7ph app
    P425_VARIANT=b ...   (the variant a page opens on without ``?variant=``, for shots)

Every variant, today's included, is on #455's open page (the window less a 32px
gutter, the FAQ kept in the column), as in round one.

- ``today``: Fraunces over Hanken Grotesk.
- ``a`` Inter: one face for everything, anzrcdata.com's.
- ``b`` Source: Source Serif 4 over Source Sans 3, a classic serif and sans pair.
- ``c`` Plex: IBM Plex Sans for everything, an engineered sans with plain figures.
- ``d`` Newsreader: a quieter book serif over Inter.

The faces are the variable latin files from Fontsource (npm ``@fontsource-variable``,
Inter, Source Serif 4 and Source Sans 3 at 5.3.2, Newsreader and IBM Plex Sans at
5.3.1), embedded as the app embeds its own. Hooked in by two lines in ``theme.py``,
each marked ``PROTOTYPE #425``.
"""

import base64
import json
import os
from pathlib import Path

VARIANTS = [("today", "Fraunces + Hanken"), ("a", "Inter"), ("b", "Source Serif + Sans"),
            ("c", "IBM Plex Sans"), ("d", "Newsreader + Inter")]

FAQ_PX = 1216

_DIR = Path(__file__).parent / "assets" / "fonts" / "prototype-425"
# (family, file, weight range)
_FACES = [
    ("P425 Inter", "inter.woff2", "100 900"),
    ("P425 Source Serif", "source-serif-4.woff2", "200 900"),
    ("P425 Source Sans", "source-sans-3.woff2", "200 900"),
    ("P425 Plex Sans", "ibm-plex-sans.woff2", "100 700"),
    ("P425 Newsreader", "newsreader.woff2", "200 800"),
]
_SANS = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif'
_SERIF = "Georgia, 'Times New Roman', serif"
# variant: (display stack, body stack)
_PAIRS = {
    "a": (f"'P425 Inter', {_SANS}", f"'P425 Inter', {_SANS}"),
    "b": (f"'P425 Source Serif', {_SERIF}", f"'P425 Source Sans', {_SANS}"),
    "c": (f"'P425 Plex Sans', {_SANS}", f"'P425 Plex Sans', {_SANS}"),
    "d": (f"'P425 Newsreader', {_SERIF}", f"'P425 Inter', {_SANS}"),
}
# Every selector today's stylesheet sets in the display face.
_DISPLAY = (".brand .brand-name, .cm-door h3, .data-table .group th, .node-name, .page-name, "
            ".prose h3, .t-result-title, .subject-line, .tile-value")


def _faces() -> str:
    rules = []
    for family, file, weight in _FACES:
        b64 = base64.b64encode((_DIR / file).read_bytes()).decode("ascii")
        rules.append(f"@font-face {{ font-family: '{family}'; font-style: normal; "
                     f"font-weight: {weight}; font-display: swap; "
                     f"src: url(data:font/woff2;base64,{b64}) format('woff2'); }}")
    return "\n".join(rules)


def css() -> str:
    every = ':root:root:root:root[data-p425]'
    out = [_faces(), f"""
/* every variant: #455's open page (#415's pick) */
{every} .gradio-container .app {{ max-width: none; }}
{every} .tabitem:has(.faq-card) {{ max-width: {FAQ_PX}px; margin-left: auto; margin-right: auto; }}
"""]
    for key, (display, body) in _PAIRS.items():
        v = f':root:root:root:root[data-p425="{key}"]'
        out.append(f"""
{v} .gradio-container, {v} .gradio-container *, {v} .cm-tip {{ font-family: {body} !important; }}
{v} :is({_DISPLAY}), {v} :is({_DISPLAY}) * {{ font-family: {display} !important; }}
{v} .page-name .deck-example, {v} .page-name .deck-example * {{ font-family: {body} !important; }}
""")
    out.append("""
/* The pill: not part of any design, so it is drawn to look like none of them. */
#p425-pill {
  position: fixed; z-index: 1000; left: 50%; bottom: 14px; transform: translateX(-50%);
  display: flex; align-items: center; gap: 2px; padding: 4px;
  background: #111827; color: #f9fafb; border: 1px solid #f9fafb; border-radius: 999px;
  box-shadow: 0 6px 24px rgba(0, 0, 0, 0.45);
  font: 600 13px/1 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}
#p425-pill * { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif !important; }
#p425-pill button {
  all: unset; cursor: pointer; width: 34px; height: 34px; border-radius: 999px;
  text-align: center; font-size: 16px;
}
#p425-pill button:hover { background: #374151; }
#p425-pill span { min-width: 12rem; text-align: center; white-space: nowrap; }
""")
    return "\n".join(out)


def head() -> str:
    """Reads the variant before the first paint; draws the pill once there is a body."""
    default = os.environ.get("P425_VARIANT", "today")
    return "<script>(function () {\n" + f"""
  var VARIANTS = {json.dumps(VARIANTS)};
  var root = document.documentElement;
  var asked = new URLSearchParams(location.search).get("variant") || {json.dumps(default)};
  var at = Math.max(0, VARIANTS.findIndex(function (v) {{ return v[0] === asked; }}));

  function draw() {{
    root.setAttribute("data-p425", VARIANTS[at][0]);
    var label = document.getElementById("p425-label");
    if (label) label.textContent = (at ? VARIANTS[at][0].toUpperCase() + " " : "") + VARIANTS[at][1];
    // Charts drawn by script measure their labels; a new face redraws them.
    window.dispatchEvent(new Event("resize"));
  }}
  function go(to) {{
    at = (to + VARIANTS.length) % VARIANTS.length;
    var address = new URL(location.href);
    address.searchParams.set("variant", VARIANTS[at][0]);
    history.replaceState(null, "", address);
    draw();
  }}
  root.setAttribute("data-p425", VARIANTS[at][0]);

  document.addEventListener("DOMContentLoaded", function () {{
    var pill = document.createElement("div");
    pill.id = "p425-pill";
    pill.innerHTML = "<button type='button' aria-label='Previous face'>&#8592;</button>"
        + "<span id='p425-label'></span>"
        + "<button type='button' aria-label='Next face'>&#8594;</button>";
    var arrows = pill.querySelectorAll("button");
    arrows[0].addEventListener("click", function () {{ go(at - 1); }});
    arrows[1].addEventListener("click", function () {{ go(at + 1); }});
    if (!navigator.webdriver) document.body.appendChild(pill);
    draw();
  }});
  document.addEventListener("keydown", function (event) {{
    if (event.target !== document.body) return;
    if (event.key === "ArrowLeft") go(at - 1);
    if (event.key === "ArrowRight") go(at + 1);
  }});
""" + "})();</script>"
