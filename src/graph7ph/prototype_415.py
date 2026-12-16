"""PROTOTYPE for issue #415. Throwaway: no tests, never merged into main.

The question: should a wide window give the page its width, as anzrcdata.com does, and
if so the whole page or only the tables and charts? Three answers on the real app and
the real record, beside today's column, switched by ``?variant=`` and by the pill at
the foot of the page (the arrow keys work too, with nothing focused). Pure stylesheet:
no card, chart or table is redrawn, so what changes is only the room each is given.

    GRADIO_SERVER_PORT=7415 uv run graph7ph app

- ``today``: one centred column capped at 1,280px (1,216px of content), as on main.
- ``a`` Open page: no column. Everything takes the window less a 32px gutter each
  side, as anzrcdata.com's ``main`` does. Running text keeps its 62ch measure. The FAQ
  tab alone keeps the column, since nothing else holds an answer's line length.
- ``b`` Wide results: the column stays for the page's head (the lede, the controls, a
  subject's name and tiles) and for the FAQ, and every result card (a table or a
  chart) breaks out of it to the window less the same gutters, centred on it.
- ``c`` Side by side: the page opens as in A, and from a 2,516px window up (two
  cards of today's 1,216px and a gap) a view's result cards sit two to a row instead
  of one, so a wide window shows more at once rather than the same cards wider. A
  view with one card (the standings, the Metagame table) gives it the full width,
  as in A, and below 2,516px C is A.

Phone and tablet: every rule is a no-op below a 1,280px window, where the column never
bit. Hooked in by two lines in ``theme.py``, each marked ``PROTOTYPE #415``.
"""

VARIANTS = [("today", "Column (today)"), ("a", "Open page"), ("b", "Wide results"),
            ("c", "Side by side")]

GUTTER_PX = 32
FAQ_PX = 1216  # today's content width, kept by the FAQ in every variant
TWO_UP_PX = 2 * FAQ_PX + 20 + 2 * GUTTER_PX  # 2,516: two cards of today's width fit

# The outermost result card of each kind. Gradio nests a group inside one with the
# same classes, so the inner copy is left alone (it would otherwise break out twice).
_RESULTS = ".results-stack, .standings-card, .field-card, .cm-card"
_OUTER = f":is({_RESULTS}):not(:is({_RESULTS}) *)"


def css() -> str:
    a, b, c = (f':root:root:root[data-p415="{k}"]' for k in "abc")
    return f"""
/* A and C: no column. Gradio's own padding on `.app` is the 32px gutter. */
:is({a}, {c}) .gradio-container .app {{ max-width: none; }}
:is({a}, {c}) .tabitem:has(.faq-card) {{
  max-width: {FAQ_PX}px; margin-left: auto; margin-right: auto;
}}

/* B: the page is open, and the column is put back as padding on the page's grid, so
   everything sits in it as today; each result card then takes the padding back with
   negative margins. Inside the padding box, so no ancestor's overflow clips it.
   Only where the column bit (a window over 1,280px): below it nothing changes. */
{b} {{
  @media (min-width: {FAQ_PX + 2 * GUTTER_PX + 1}px) {{
    .gradio-container .app {{ max-width: none; }}
    .column:has(> .masthead) {{
      padding-left: max(0px, calc((100% - {FAQ_PX}px) / 2));
      padding-right: max(0px, calc((100% - {FAQ_PX}px) / 2));
    }}
    .tabitem:not(:has(.faq-card)) {_OUTER} {{
      margin-left: calc((100vw - var(--p415-sb, 0px) - {2 * GUTTER_PX + FAQ_PX}px) / -2);
      margin-right: calc((100vw - var(--p415-sb, 0px) - {2 * GUTTER_PX + FAQ_PX}px) / -2);
      max-width: none; width: auto;
    }}
    /* Gradio's groups clip what overflows them, the card's margins included. */
    .tabitem :has({_OUTER}) {{ overflow: visible; }}
  }}
}}

/* C: two result cards to a row once each can keep today's 1,216px, tops aligned.
   Narrower than that a card's inside (laid out by the window's width, not the
   card's) breaks: at 918px the Usage table set its names a letter a line. */
{c} {{
  @media (min-width: {TWO_UP_PX}px) {{
    .results-stack > .styler:has(> .insight-card ~ .insight-card) {{
      display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
      column-gap: 20px; align-items: start;
    }}
    .results-stack > .styler > :not(.insight-card) {{ grid-column: 1 / -1; }}
    .community:has(.cm-card ~ .cm-card) {{
      display: grid; grid-template-columns: repeat(2, minmax(0, 1fr));
      column-gap: 20px; align-items: start;
    }}
    .community > :not(.cm-card) {{ grid-column: 1 / -1; }}
  }}
}}

/* The pill: not part of any design, so it is drawn to look like none of them. */
#p415-pill {{
  position: fixed; z-index: 1000; left: 50%; bottom: 14px; transform: translateX(-50%);
  display: flex; align-items: center; gap: 2px; padding: 4px;
  background: #111827; color: #f9fafb; border: 1px solid #f9fafb; border-radius: 999px;
  box-shadow: 0 6px 24px rgba(0, 0, 0, 0.45);
  font: 600 13px/1 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}}
#p415-pill button {{
  all: unset; cursor: pointer; width: 34px; height: 34px; border-radius: 999px;
  text-align: center; font-size: 16px;
}}
#p415-pill button:hover {{ background: #374151; }}
#p415-pill span {{ min-width: 11rem; text-align: center; white-space: nowrap; }}
#p415-pill small {{ opacity: 0.6; font-weight: 400; margin-left: 0.4rem; }}
"""


def head() -> str:
    """Reads the variant before the first paint; draws the pill once there is a body."""
    names = ", ".join(f'["{k}", "{n}"]' for k, n in VARIANTS)
    return "<script>(function () {\n" + f"""
  var VARIANTS = [{names}];
  var root = document.documentElement;
  var asked = new URLSearchParams(location.search).get("variant");
  var at = Math.max(0, VARIANTS.findIndex(function (v) {{ return v[0] === asked; }}));

  function measure() {{
    root.style.setProperty("--p415-sb", (innerWidth - root.clientWidth) + "px");
    var size = document.getElementById("p415-size");
    if (size) size.textContent = innerWidth + "px";
  }}
  function draw() {{
    root.setAttribute("data-p415", VARIANTS[at][0]);
    var label = document.getElementById("p415-label");
    if (label) label.firstChild.textContent = (at ? VARIANTS[at][0].toUpperCase() + " " : "")
        + VARIANTS[at][1];
    measure();
    // Charts drawn by script size themselves on a resize.
    window.dispatchEvent(new Event("resize"));
  }}
  function go(to) {{
    at = (to + VARIANTS.length) % VARIANTS.length;
    var address = new URL(location.href);
    if (at) address.searchParams.set("variant", VARIANTS[at][0]);
    else address.searchParams.delete("variant");
    history.replaceState(null, "", address);
    draw();
  }}
  root.setAttribute("data-p415", VARIANTS[at][0]);

  document.addEventListener("DOMContentLoaded", function () {{
    var pill = document.createElement("div");
    pill.id = "p415-pill";
    pill.innerHTML = "<button type='button' aria-label='Previous width'>&#8592;</button>"
        + "<span id='p415-label'>x<small id='p415-size'></small></span>"
        + "<button type='button' aria-label='Next width'>&#8594;</button>";
    var arrows = pill.querySelectorAll("button");
    arrows[0].addEventListener("click", function () {{ go(at - 1); }});
    arrows[1].addEventListener("click", function () {{ go(at + 1); }});
    document.body.appendChild(pill);
    draw();
    new ResizeObserver(measure).observe(root);
  }});
  addEventListener("resize", measure);
  document.addEventListener("keydown", function (event) {{
    if (event.target !== document.body) return;
    if (event.key === "ArrowLeft") go(at - 1);
    if (event.key === "ArrowRight") go(at + 1);
  }});
""" + "})();</script>"
