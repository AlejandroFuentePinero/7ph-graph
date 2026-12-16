"""PROTOTYPE for issue #425. Throwaway: no tests, never merged into main.

The question: the frame around the content (colour, labels, boxes, type, chart
defaults and explaining text) is cluttered; which shared rules make it recede?
Three answers on the real app and the real record, beside today's, switched by
``?variant=`` and by the pill at the foot of the page (the arrow keys work too, with
nothing focused). Pure stylesheet and a small text pass: no card, chart or table is
redrawn, so what changes is only the frame each is drawn in.

    GRADIO_SERVER_PORT=7425 uv run graph7ph app
    P425_VARIANT=b ...   (the variant a page opens on without ``?variant=``, for shots)

Every variant, today's included, is on #455's open page (the window less a 32px
gutter, the FAQ kept in the column), since the pick has to fit the width #455 leaves.

- ``today``: main as it is, on the open page.
- ``a`` Sheet: anzrcdata.com's rules taken whole. One face, sentence case, one hue
  beyond ink (the clay, for what can be clicked and the picked state). A card's
  heading sits on the page and only its content is boxed, in a white sheet with a
  hairline. The tiles become ruled figures, as on Community, so there is one tile
  style. Single-series marks go neutral; categories keep their hues. Text: a note only
  where a number needs defining (a dot's size, what a Major is, the hollow column,
  Played with's first row); read-outs the chart already shows, method, axis titles,
  the tab intros and the privacy line above the controls go (the footer keeps the
  offer).
- ``b`` Ruled: no surface anywhere. Each result is bounded by an ink rule over its
  heading and the space under it, as a printed report. Display serif for names,
  headings and figures only; everything else in the sans. The frame has no hue at
  all: names are ink, underlined; the picked tab and chip are ink, underlined; the
  accent survives only in the mark and the focus ring. Hue belongs to the data, and
  every single-series chart takes the one figure blue. Text: none, but the owner's
  kept Played with sentence and the keys a mark needs.
- ``c`` Panel: a dense instrument. Every surface is a flat fill with no edge; the
  tiles and the Community figures are one segmented strip; the controls are a
  toolbar with joined chips, the picked one in solid ink. Smaller type, one face. The
  one hue is blue, for both what can be clicked and the single-series marks; the
  clay leaves the frame. Text: method and axis lines go, read-outs stay, the tab
  intros and the privacy line stay (set quieter), "How this is measured" is "Method".

Hooked in by two lines in ``theme.py``, each marked ``PROTOTYPE #425``.
"""

import json
import os

VARIANTS = [("today", "Today"), ("a", "Sheet"), ("b", "Ruled"), ("c", "Panel")]

GUTTER_PX = 32
FAQ_PX = 1216

# Text the variants rewrite, as (pattern, replacement) on text nodes. Regex, since a
# count in a key comes from the record.
TEXT = {
    "a": [[r"^Last updated [^·]+· ", ""]],
    "b": [[r"^Last updated [^·]+· ", ""],
          [r"^Major, a field over \d+ that published its standings", "Major"]],
    "c": [[r"^Last updated [^·]+· ", ""], [r"^How this is measured$", "Method"]],
}


def css() -> str:
    from graph7ph.theme import DISPLAY_STACK, FONT_STACK

    a, b, c = (f':root:root:root:root[data-p425="{k}"]' for k in "abc")
    every = ':root:root:root:root[data-p425]'
    sans = FONT_STACK
    serif = DISPLAY_STACK
    # A neutral mark: the muted ink, which holds 3:1 on the card in either palette
    # (4.4 dark, 5.4 light) and takes the ground's colour as a label's ink.
    neutral = "var(--text-mute)"
    hover = "color-mix(in srgb, var(--text) 8%, transparent)"
    # Where a card's content is, for A's sheet. A card holding none of these keeps
    # today's box (pages outside the three this prototype is judged on).
    content = (".finishes, .spec-split, .share-chart, table.played-table, "
               ".prose > table.data-table, .cm-plot[data-chart=events], .cm-pair, .cm-years")
    serif_roles = (".brand .brand-name, .t-result-title, .prose h3, .page-name, "
                   ".tile-value, .cm-value, .cm-door h3, .faq h3, .cm-intro .page-name, .node-name")
    links = (".gradio-container a[data-opens], .data-table a, .tile-value a, "
             ".titled a.measured, .page-name .deck-example a, .faq-index a, .finishes .facts a")
    return f"""
/* ---------- every variant: #455's open page (#415's pick) ---------- */
{every} .gradio-container .app {{ max-width: none; }}
{every} .tabitem:has(.faq-card) {{ max-width: {FAQ_PX}px; margin-left: auto; margin-right: auto; }}

/* ---------- shared by A, B and C: one case ---------- */
:is({a}, {b}, {c}) :is(.t-control-label, .tile-label, .data-table th, .panel-eyebrow,
    .facts dt, .fin-ytitle, .fin-xtitle, .faq-tag, .field .range-ends > span,
    .gradio-container span[data-testid="block-info"], .cm-label, .cm-sub) {{
  text-transform: none !important; letter-spacing: 0 !important;
}}
:is({a}, {c}) :is({serif_roles}) {{ font-family: {sans} !important; letter-spacing: -0.01em; }}
/* The Community figures' dots key nothing on the page. */
:is({a}, {b}, {c}) .cm-label .cm-dot {{ display: none; }}
/* The footer's counts repeat the Community figures. */
:is({a}, {b}, {c}) .provenance .coverage {{ display: none; }}
:is({a}, {b}, {c}) .provenance {{ margin-top: 3rem; }}

/* ================= A: Sheet ================= */
{a} .gradio-container {{
  --color-accent: var(--accent-bright);
  --checkbox-label-background-fill: transparent;
  --checkbox-label-background-fill-hover: {hover};
  --checkbox-label-background-fill-selected: color-mix(in srgb, var(--text) 10%, transparent);
  --checkbox-label-border-color: transparent;
  --checkbox-label-border-color-selected: var(--border);
  --checkbox-label-text-color: var(--text-dim);
  --checkbox-label-text-color-selected: var(--text);
}}
/* Type: one face, six sizes (26, 20, 16, 15, 14, 13). */
{a} .brand .brand-name {{ font-size: 20px; font-weight: 700; }}
{a} .page-name, {a} .cm-intro .page-name {{ font-size: 26px; font-weight: 650; }}
{a} .t-result-title, {a} .prose h3 {{ font-size: 20px; font-weight: 650; }}
{a} .tile-value, {a} .cm-value {{ font-size: 26px; font-weight: 650; }}
{a} :is(.t-control-label, .tile-label, .cm-label, .cm-sub, .panel-eyebrow, .facts dt,
        .gradio-container span[data-testid="block-info"]) {{
  font-size: 14px !important; font-weight: 500 !important; color: var(--text-dim) !important;
}}
{a} .data-table th {{ font-size: 14px; font-weight: 600; color: var(--text); }}
{a} .data-table {{ font-size: 15px; }}
{a} .tile-note, {a} .cm-beneath {{ font-size: 14px; }}
/* Controls: no well. Fields are white sheets with a hairline; chips are quiet until
   picked. */
{a} .control-panel:not(.gr-group > .gr-group) {{
  background: transparent; border: 0; padding: 0; margin-bottom: 1.75rem; border-radius: 0;
}}
{a} .control-panel .row.clearable .container > .wrap {{ background: var(--surface); border-radius: 8px; }}
{a} .control-panel fieldset.block label {{ border-radius: 8px; }}
{a} .gradio-container .control-panel .row.clearable .clear-btn {{
  background: transparent !important; border: 1px solid var(--border) !important;
  color: var(--text-mute) !important; border-radius: 8px !important;
}}
{a} .control-panel .checkbox-container {{ background: transparent; border-color: transparent; border-radius: 8px; }}
/* Tiles: ruled figures, as Community's, so one tile style. */
{a} .tiles {{ gap: 0; border-top: 1px solid var(--border); }}
{a} .tile {{
  background: transparent; border: 0; border-radius: 0; padding: 0.9rem 1.25rem 0.2rem;
  border-left: 1px solid var(--border);
}}
{a} .tile:first-child {{ border-left: 0; padding-left: 0; }}
{a} .page-head {{ padding-bottom: 2rem; }}
/* Cards: the heading on the page, the content in one white sheet. */
{a} .insight-card:not(.gr-group > .gr-group):has(:is({content})) {{
  background: transparent; border: 0; border-radius: 0; padding: 0; margin-bottom: 2rem;
}}
{a} .insight-card :is({content}) {{
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
  margin-top: 0.75rem;
}}
{a} .insight-card :is(.finishes, .spec-split, .cm-pair, .cm-years) {{ padding: 14px 16px; }}
{a} .insight-card .share-chart {{ padding: 14px 16px 14px calc(16px + 4.4rem); }}
/* The events plot sizes itself from its own box, so its sheet is drawn outside it. */
{a} .insight-card .cm-plot[data-chart=events] {{
  border: 0; margin: 36px 17px 17px;
  box-shadow: 0 0 0 16px var(--surface), 0 0 0 17px var(--border);
}}
{a} .insight-card table:is(.played-table, .data-table) {{ border-collapse: separate; border-spacing: 0; }}
{a} .insight-card table:is(.played-table, .data-table) :is(th, td):first-child {{ padding-left: 16px; }}
{a} .insight-card table:is(.played-table, .data-table) :is(th, td):last-child {{ padding-right: 16px; }}
{a} .insight-card .spec-split table.data-table {{ border: 0; margin: 0; background: transparent; }}
{a} .insight-card .spec-split table.data-table :is(th, td):first-child {{ padding-left: 0; }}
{a} .spec-classes {{ border: 0; border-left: 1px solid var(--border); border-radius: 0; }}
{a} .cm-figures {{ border-top: 1px solid var(--border); }}
/* A phone: the ruled columns wrap, so each figure takes a rule over it instead. */
{a} {{
  @media (max-width: 640px) {{
    .tiles {{ border-top: 0; column-gap: 1rem; }}
    .tile, .tile:first-child {{ border-left: 0; border-top: 1px solid var(--border); padding: 0.6rem 0 0.2rem; }}
    .spec-classes {{ border-left: 0; border-top: 1px solid var(--border); padding-left: 0; }}
  }}
}}
{a} .cm-doors a.cm-door {{ background: transparent; border-radius: 12px; }}
/* Colour: single-series marks neutral; the clay only on what is clicked. */
{a} .share-chart:not(.paired) .share-col {{ --hue: {neutral} !important; }}
{a} .cm-card :is(.cm-plot, .cm-plot ~ .cm-key i) {{ --k: {neutral} !important; }}
{a} .cm-plot text.cm-on {{ fill: var(--bg); }}
{a} .caption .figure {{ color: var(--text); }}
/* Text: a note only where a number needs defining. */
{a} :is(.t-lede, .privacy-line, .community .cm-source, .fin-ytitle, .fin-xtitle,
        .specialisation > .caption, .spec-breadth, .spec-classes > .caption,
        .cm-card:has(.cm-pair) > .caption, .prose:has(> table.data-table) > .caption) {{
  display: none !important;
}}

/* ================= B: Ruled ================= */
{b} .gradio-container {{
  --color-accent: var(--text);
  --checkbox-label-background-fill: transparent;
  --checkbox-label-background-fill-hover: transparent;
  --checkbox-label-background-fill-selected: transparent;
  --checkbox-label-border-color: transparent;
  --checkbox-label-border-color-selected: transparent;
  --checkbox-label-text-color: var(--text-dim);
  --checkbox-label-text-color-selected: var(--text);
}}
{b} .brand .brand-name {{ font-size: 20px; }}
{b} .page-name {{ font-size: 32px; }}
{b} .t-result-title {{ font-size: 22px; }}
{b} :is(.t-control-label, .tile-label, .cm-label, .cm-sub, .panel-eyebrow, .facts dt,
        .gradio-container span[data-testid="block-info"]) {{
  font-size: 13px !important; font-weight: 500 !important; color: var(--text-dim) !important;
}}
{b} .data-table th {{ font-size: 13px; font-weight: 600; color: var(--text-dim); }}
/* No surfaces: nothing is filled or framed. */
{b} .control-panel:not(.gr-group > .gr-group) {{ background: transparent; border: 0; padding: 0; border-radius: 0; margin-bottom: 2rem; }}
{b} .control-panel .row.clearable .container > .wrap {{
  background: transparent; box-shadow: inset 0 -1px 0 var(--text-mute); border-radius: 0;
}}
{b} .control-panel fieldset.block label {{ padding: 0 0.6rem; border-radius: 0; }}
{b} .control-panel fieldset.block label:has(input:checked) {{ box-shadow: inset 0 -2px 0 var(--text); font-weight: 600; }}
{b} .gradio-container .control-panel .row.clearable .clear-btn {{
  background: transparent !important; border: 0 !important; color: var(--text-mute) !important;
}}
{b} .control-panel .checkbox-container {{ background: transparent; border: 0; }}
{b} .tiles {{ gap: 2.5rem; grid-template-columns: repeat(auto-fit, minmax(9rem, max-content)) !important; }}
{b} .tile {{ background: transparent; border: 0; border-radius: 0; padding: 0; display: flex; flex-direction: column; }}
{b} .tile .tile-label {{ order: 2; }}
{b} .tile .tile-note {{ order: 3; }}
{b} .tile-value {{ font-size: 30px; }}
{b} .tiles.led .lead {{ min-width: 20rem; }}
{b} {{ @media (max-width: 640px) {{ .tiles {{ gap: 1rem 1.5rem; }} .tiles.led .lead {{ min-width: 0; }} }} }}
{b} .insight-card:not(.gr-group > .gr-group) {{
  background: transparent; border: 0; border-top: 1px solid var(--text); border-radius: 0;
  padding: 0.9rem 0 0; margin-bottom: 3rem;
}}
{b} .spec-classes {{ border: 0; border-radius: 0; padding: 0; }}
{b} .fin-panel {{ border-left: 0; }}
{b} .cm-figures {{ border-top: 0; gap: 2.5rem; }}
{b} .cm-fig, {b} .cm-fig + .cm-fig {{ border: 0 !important; padding-left: 0 !important; display: flex; flex-direction: column; }}
{b} .cm-fig .cm-label {{ order: 2; }}
{b} .cm-fig .cm-beneath {{ order: 3; }}
{b} .cm-doors {{ display: block; border-top: 1px solid var(--text); }}
{b} .cm-doors a.cm-door {{
  display: flex; align-items: baseline; gap: 1rem; background: transparent; border: 0;
  border-bottom: 1px solid var(--border); border-radius: 0; padding: 0.8rem 0; min-height: 0;
}}
{b} .cm-door h3 {{ font-size: 18px; margin: 0; min-width: 12rem; }}
{b} .cm-door .cm-arrow {{ order: 3; margin-left: auto; position: static; }}
/* Colour: the frame has none. Names are ink, underlined. */
{b} :is({links}) {{
  color: var(--text) !important; text-decoration: underline; text-decoration-color: var(--text-mute);
  text-decoration-thickness: 1px; text-underline-offset: 3px;
}}
{b} .titled a.measured {{ color: var(--text-dim) !important; }}
{b} .caption .figure {{ color: var(--text); }}
{b} .share-chart:not(.paired) .share-col {{ --hue: var(--hue-1) !important; }}
{b} .cm-card :is(.cm-plot, .cm-plot ~ .cm-key i) {{ --k: var(--hue-1) !important; }}
{b} .cm-plot text.cm-on {{ fill: var(--ink-on-hue-1); }}
/* Text: none but Played with's first row and the keys a mark needs. */
{b} :is(.t-lede, .privacy-line, .community .cm-source, .fin-ytitle, .fin-xtitle,
        .insight-card .caption:not(.played > .caption), .spec-breadth, .community .cm-note,
        .fin-panel .panel-eyebrow, .spec-classes .panel-eyebrow, .cm-card > .caption) {{
  display: none !important;
}}

/* ================= C: Panel ================= */
{c} .gradio-container {{
  --color-accent: var(--hue-1);
  --checkbox-label-background-fill: var(--surface);
  --checkbox-label-background-fill-hover: var(--surface-2);
  --checkbox-label-background-fill-selected: var(--text);
  --checkbox-label-border-color: var(--border);
  --checkbox-label-border-color-selected: var(--text);
  --checkbox-label-text-color: var(--text-dim);
  --checkbox-label-text-color-selected: var(--bg);
}}
/* Type: one face, small and tight (22, 16, 14, 13, 12). */
{c} .brand .brand-name {{ font-size: 16px; font-weight: 700; }}
{c} .page-name, {c} .cm-intro .page-name {{ font-size: 22px; font-weight: 700; }}
{c} .t-result-title, {c} .prose h3 {{ font-size: 16px; font-weight: 700; }}
{c} .tile-value, {c} .cm-value {{ font-size: 22px; font-weight: 700; }}
{c} :is(.t-control-label, .tile-label, .cm-label, .cm-sub, .panel-eyebrow, .facts dt,
        .gradio-container span[data-testid="block-info"]) {{
  font-size: 12px !important; font-weight: 600 !important; color: var(--text-dim) !important;
}}
{c} .data-table {{ font-size: 13px; }}
{c} .data-table th {{ font-size: 12px; font-weight: 600; color: var(--text-dim); }}
{c} .t-lede, {c} .t-lede .prose p {{ font-size: 14px; }}
{c} .privacy-line .t-body {{ font-size: 13px; color: var(--text-mute); }}
/* Surfaces: flat fills, no edges, one depth. */
{c} .control-panel:not(.gr-group > .gr-group) {{ background: var(--surface); border: 0; border-radius: 8px; padding: 0.5rem 0.75rem 0.6rem; }}
{c} .control-panel .row.clearable .container > .wrap {{ background: var(--bg); box-shadow: none; border-radius: 6px; }}
{c} .control-panel .block .wrap {{ gap: 0 !important; }}
{c} .control-panel fieldset.block label {{ border-radius: 0; margin-left: -1px; }}
{c} .control-panel fieldset.block label:first-child {{ border-radius: 6px 0 0 6px; margin-left: 0; }}
{c} .control-panel fieldset.block label:last-child {{ border-radius: 0 6px 6px 0; }}
{c} .gradio-container .control-panel .row.clearable .clear-btn {{
  background: var(--bg) !important; border: 0 !important; color: var(--text-dim) !important; border-radius: 6px !important;
}}
{c} .control-panel .checkbox-container {{ background: var(--bg); border: 0; border-radius: 6px; }}
{c} .tiles, {c} .cm-figures {{
  gap: 1px !important; background: var(--border); border: 0; border-radius: 8px; overflow: hidden;
}}
{c} .tile, {c} .cm-fig, {c} .cm-fig + .cm-fig {{
  background: var(--surface); border: 0 !important; border-radius: 0; padding: 0.6rem 0.9rem 0.7rem !important;
}}
{c} .page-head {{ padding-bottom: 0.75rem; }}
{c} .insight-card:not(.gr-group > .gr-group) {{ background: var(--surface); border: 0; border-radius: 8px; padding: 0.75rem 1rem 1rem; margin-bottom: 0.75rem; }}
{c} .spec-classes {{ border: 0; border-left: 1px solid var(--border); border-radius: 0; }}
{c} .fin-panel {{ border-left-color: var(--border); }}
{c} .cm-doors {{ grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 0.75rem; }}
{c} .cm-doors a.cm-door {{ background: var(--surface); border: 0; border-radius: 8px; padding: 0.75rem 1rem; }}
{c} .community .cm-source {{ margin-bottom: 0.75rem; }}
/* Colour: blue is the one hue, for what is clicked and for a single series. */
{c} :is({links}) {{ color: var(--hue-1) !important; }}
{c} .caption .figure {{ color: var(--text); }}
{c} .share-chart:not(.paired) .share-col {{ --hue: var(--hue-1) !important; }}
{c} .cm-card :is(.cm-plot, .cm-plot ~ .cm-key i) {{ --k: var(--hue-1) !important; }}
{c} .cm-plot text.cm-on {{ fill: var(--ink-on-hue-1); }}
/* Text: method and axis lines go; read-outs, intros and the privacy line stay. */
{c} :is(.community .cm-source, .fin-ytitle, .fin-xtitle,
        .cm-card:has(.cm-pair) > .caption, .prose:has(> table.data-table) > .caption) {{
  display: none !important;
}}
{c} {{
  @media (max-width: 900px) {{ .cm-doors {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }} }}
}}

/* The pill: not part of any design, so it is drawn to look like none of them. */
#p425-pill {{
  position: fixed; z-index: 1000; left: 50%; bottom: 14px; transform: translateX(-50%);
  display: flex; align-items: center; gap: 2px; padding: 4px;
  background: #111827; color: #f9fafb; border: 1px solid #f9fafb; border-radius: 999px;
  box-shadow: 0 6px 24px rgba(0, 0, 0, 0.45);
  font: 600 13px/1 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}}
#p425-pill button {{
  all: unset; cursor: pointer; width: 34px; height: 34px; border-radius: 999px;
  text-align: center; font-size: 16px;
}}
#p425-pill button:hover {{ background: #374151; }}
#p425-pill span {{ min-width: 8rem; text-align: center; white-space: nowrap; }}
"""


def head() -> str:
    """Reads the variant before the first paint; draws the pill once there is a body."""
    default = os.environ.get("P425_VARIANT", "today")
    return "<script>(function () {\n" + f"""
  var VARIANTS = {json.dumps(VARIANTS)};
  var TEXT = {json.dumps(TEXT)};
  var root = document.documentElement;
  var asked = new URLSearchParams(location.search).get("variant") || {json.dumps(default)};
  var at = Math.max(0, VARIANTS.findIndex(function (v) {{ return v[0] === asked; }}));
  var originals = new Map();

  // The text pass: each variant's rewrites, from the original text, so flipping back
  // restores it.
  function rewrite() {{
    var rules = TEXT[VARIANTS[at][0]] || [];
    var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    var node;
    while ((node = walker.nextNode())) {{
      if (node.parentElement && node.parentElement.closest("#p425-pill")) continue;
      var was = originals.has(node) ? originals.get(node) : node.nodeValue;
      var now = was;
      rules.forEach(function (r) {{ now = now.replace(new RegExp(r[0]), r[1]); }});
      if (now !== was) originals.set(node, was);
      if (node.nodeValue !== now) node.nodeValue = now;
    }}
  }}
  function draw() {{
    root.setAttribute("data-p425", VARIANTS[at][0]);
    var label = document.getElementById("p425-label");
    if (label) label.textContent = (at ? VARIANTS[at][0].toUpperCase() + " " : "") + VARIANTS[at][1];
    rewrite();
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
    pill.innerHTML = "<button type='button' aria-label='Previous style'>&#8592;</button>"
        + "<span id='p425-label'></span>"
        + "<button type='button' aria-label='Next style'>&#8594;</button>";
    var arrows = pill.querySelectorAll("button");
    arrows[0].addEventListener("click", function () {{ go(at - 1); }});
    arrows[1].addEventListener("click", function () {{ go(at + 1); }});
    if (!navigator.webdriver) document.body.appendChild(pill);
    draw();
    var pending = false;
    new MutationObserver(function () {{
      if (pending) return;
      pending = true;
      requestAnimationFrame(function () {{ pending = false; rewrite(); }});
    }}).observe(document.body, {{ childList: true, subtree: true, characterData: true }});
  }});
  document.addEventListener("keydown", function (event) {{
    if (event.target !== document.body) return;
    if (event.key === "ArrowLeft") go(at - 1);
    if (event.key === "ArrowRight") go(at + 1);
  }});
""" + "})();</script>"
