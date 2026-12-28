"""The v1 theme: the design tokens of its two palettes, the type system, and the CSS
that commits every surface to them.

The single source of truth is ``docs/design/v1-visual-direction.md`` (§2 tokens, §3
type system, §12 insight cards, §13 control panel, §15 signature). This module is that
document as data: the tokens defined once, the one self-hosted face, the eight type
roles, the card / panel surfaces, and a ``build_css`` that serialises them into the
``:root`` custom properties and role styles the app injects at the ``gr.Blocks`` level.
``dark_theme`` binds Gradio's own chrome to the same tokens, so the app reads as one
coherent build in either palette.

Two palettes (issue #451): the dark one, and Paper, a light one, each a value for the
same roles. A first visit gets the one the reader's system asks for, and the switch at
the end of the header picks the other and is remembered in the reader's browser
(``theme_head``). Every colour the server writes is a variable, so a page drawn before
the server can know the reader's palette follows it. ``contrast_ratio`` lets the tests
hold every text role to WCAG AA on each palette's grounds, so a token edited to an
illegible value fails a test rather than a reader.
"""

import base64
import html
import json
import tempfile
from functools import lru_cache
from pathlib import Path

from graph7ph import palette

# §2. Defined once here, referenced everywhere by role. The names are the CSS custom
# property suffixes (``bg`` -> ``--bg``), so this dict and the stylesheet cannot drift.
TOKENS: dict[str, str] = {
    "bg": "#131110",  # ground: warm near-black, biased toward the accent
    "surface": "#1c1917",  # cards, chart surface, graph ground
    "surface-2": "#24201d",  # wells, insets
    "border": "#37312b",  # hairline dividers
    "text": "#f2ede6",  # primary ink
    "text-dim": "#b4aca2",  # ledes, secondary
    "text-mute": "#8a8178",  # captions, axis/tick labels
    "accent": "#e26a2c",  # primary action, active state
    "accent-bright": "#f4823f",  # on-surface emphasis, links, raised chart line
}

# Paper (issue #451, the pick on #410): the same roles for a light page, a warm paper
# ground with near-white cards raised on it and the house clay as the accent. The inks
# were solved, not picked: the muted ink holds 4.6 on all three grounds (4.65 on the
# well, where the dark one's 4.23 is why that pairing is banned in the dark palette),
# and the bright accent holds 4.6 on every accent tint the stylesheet lays over a card
# or a well.
PAPER: dict[str, str] = {
    "bg": "#f5f2ea",
    "surface": "#fdfcf9",
    "surface-2": "#f0ece2",
    "border": "#dcd6c9",
    "text": "#1e1a14",
    "text-dim": "#534d45",
    "text-mute": "#6f6860",
    "accent": "#ac4d25",
    "accent-bright": "#95390a",
}

# The two palettes by the name the page carries (``data-theme``).
PALETTES: dict[str, dict[str, str]] = {"dark": TOKENS, "light": PAPER}

# The one ink that is no token: a name on a deep fill is set in white in either palette.
WHITE = "#ffffff"

# A menu's shadow. The dark one is 45% black; on a light page that is a smudge, so
# Paper's is a faint warm brown.
SHADOWS: dict[str, str] = {"dark": "rgba(0, 0, 0, 0.45)", "light": "rgba(40, 30, 20, 0.16)"}

# §3 (revised by #456, the pick on #425). One self-hosted face for every role, Inter,
# at the sizes and weights each role had in the two faces it replaced (Fraunces for
# titles, Hanken Grotesk for the rest). Named once (a face swap is one edit here, not a
# sweep across the stylesheet), mapped to its woff2 and the weights it covers.
FONT_DIR = Path(__file__).parent / "assets" / "fonts"
FONTS: dict[str, dict] = {
    # (family, file, css font-weight declaration). Inter is a variable font: one woff2
    # covers the 100-900 range, so its face declares the range, not a single weight.
    "text": {"family": "Inter", "file": "inter.woff2", "weight": "100 900"},
}

# The fallback stack: the system sans stands in for the first paint before the woff2
# decodes (``font-display: swap``), so nothing renders in an invisible face.
FONT_STACK = (
    f"'{FONTS['text']['family']}', -apple-system, BlinkMacSystemFont, "
    '"Segoe UI", Roboto, sans-serif'
)

# §3. Reading measure: no paragraph runs the full width of a wide monitor.
MEASURE_CH = 62

# A tab button's height, and so the header row's (#327). Gradio's is 31px; 44px is
# the least a finger can be asked to hit, and a desktop row of the same height is
# still one slim row, so one size serves every width.
TAB_PX = 44

# The narrowest window whose header is one row (#327). Measured on the real record:
# the mark and name (139px), seven tabs (659px), the freshness line (195px) and the
# two gaps between them need 1,041px of column, which is a 1,105px window once the
# page's padding is added. Rounded up, so a longer tab label has a little room
# before the strip starts to scroll. It was 1100 while the first tab was "Meta" and
# the seven needed 626px: "Metagame" (#332) is 33px wider, and from 1100 to 1105px
# the row clipped the last tab by up to 5px. An eighth tab, "Community" (#346), is
# 104px more: the eight need 763px, which is 1,145px of column and a 1,209px window,
# and from 1140 to 1209px the row clipped the last tab by up to 69px. Those widths
# are Hanken Grotesk's. In Inter (#456) the name is 4px narrower and the tabs 23px
# wider: at a 1,240px window they end at 864px, 60px short of the strip's end.
HEADER_ONE_ROW_PX = 1240

# The FAQ's column, the page's 32px gutters included. The whole page was held to it
# from #327 until #455 opened the page to the window (the pick on #415); the FAQ
# alone keeps it, since nothing else holds an answer's line length.
COLUMN_PX = 1280


# Under this width a chart and the panel beside it stack: the chart, then the panel
# under it (a pilot's Finishes card, #411).
PANEL_STACK_PX = 760


@lru_cache(maxsize=1)
def _font_faces() -> str:
    """The ``@font-face`` rule for the one face, its woff2 base64-embedded as a data URI.

    Embedding (rather than linking) means the Space serves no external font request and
    needs no static-file config: the whole face travels in the injected stylesheet. Read
    once and memoised, since the bytes never change within a process.
    """
    rules = []
    for spec in FONTS.values():
        b64 = base64.b64encode((FONT_DIR / spec["file"]).read_bytes()).decode("ascii")
        rules.append(
            f"@font-face {{\n"
            f"  font-family: '{spec['family']}';\n"
            f"  font-style: normal;\n"
            f"  font-weight: {spec['weight']};\n"
            f"  font-display: swap;\n"
            f"  src: url(data:font/woff2;base64,{b64}) format('woff2');\n"
            f"}}"
        )
    return "\n".join(rules)


def _relative_luminance(hex_colour: str) -> float:
    """A hex colour's sRGB relative luminance, 0 (black) to 1 (white), per WCAG 2."""
    def _linear(channel: float) -> float:
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4
    r, g, b = (_linear(int(hex_colour[i:i + 2], 16) / 255) for i in (1, 3, 5))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast_ratio(fg: str, bg: str) -> float:
    """The WCAG contrast ratio between two hex colours, from 1 (identical) to 21."""
    a, b = _relative_luminance(fg), _relative_luminance(bg)
    hi, lo = max(a, b), min(a, b)
    return (hi + 0.05) / (lo + 0.05)


def _inks(name: str) -> tuple[tuple[str, str], tuple[str, str]]:
    """The two pairs of inks a figure set on a fill is chosen between, in the palette
    ``name``: for a name on a hue or the grey (issue #419), and for a number on a step
    of the first-played ramp (#346). In the dark palette they are the dark ground or
    white, and the ink or the dark ground. On Paper the ground is light, so it is no
    longer the dark one of either pair: both are the ink or white (#451)."""
    if name == "dark":
        return (TOKENS["bg"], WHITE), (TOKENS["text"], TOKENS["bg"])
    tokens = PALETTES[name]
    return (tokens["text"], WHITE), (tokens["text"], WHITE)


def variables(name: str) -> dict[str, str]:
    """Every variable the stylesheet defines, as its value in the palette ``name``:
    the tokens, each colour ``palette`` hands out, the ink on each of those a figure
    is set on, and the shadow. The property name without its ``--``, to the colour."""
    tokens = PALETTES[name]
    on_hue, on_step = _inks(name)
    found = dict(tokens) | palette.values(name)

    def better(fill: str, inks: tuple[str, str]) -> str:
        return max(inks, key=lambda ink: contrast_ratio(ink, fill))

    for fill in [*(f"hue-{n}" for n in range(1, palette.MAX_SLOTS + 1)), "text-mute"]:
        found[f"ink-on-{fill}"] = better(found[fill], on_hue)
    for fill in [key for key in found if key.startswith("first-played-")]:
        found[f"ink-on-{fill}"] = better(found[fill], on_step)
    found["shadow"] = SHADOWS[name]
    return found


@lru_cache(maxsize=1)
def _inked() -> frozenset[str]:
    """The names of the ink variables, the same in either palette."""
    return frozenset(key for key in variables("dark") if key.startswith("ink-on-"))


def ink_on(fill: str) -> str:
    """The ink a name set on ``fill`` reads better in, as the variable each palette
    gives its own value (``_inks``). ``fill`` is a variable this module or ``palette``
    hands out: a hue, the grey, or a step of the first-played ramp."""
    ink = f"ink-on-{fill.removeprefix('var(--').removesuffix(')')}"
    if not fill.startswith("var(--") or ink not in _inked():
        raise ValueError(f"no ink is defined for a name on {fill}")
    return f"var(--{ink})"


def _themed(values: dict[str, dict[str, str]], root: str = ":root") -> str:
    """The rules that give each palette's ``values`` to the page: the dark palette on
    ``root``, Paper where the reader pressed the switch for it (``data-theme``), and
    Paper where nothing was pressed and the reader's system asks for light.

    The light rules outrank a plain ``:root`` and a ``:root:root``, so neither the
    dark rule here nor the one the page is served with can win over them. The media
    query is nested in its rule: Gradio rewrites a top-level ``@media`` in the app's
    stylesheet with its own container in front, which no root sits inside.
    """
    def body(name: str, indent: str) -> str:
        return "\n".join(f"{indent}--{key}: {value};" for key, value in values[name].items())

    return (
        f"{root} {{\n{body('dark', '  ')}\n}}\n"
        f':root:root[data-theme="light"] {{\n{body("light", "  ")}\n}}\n'
        ':root:root:not([data-theme="dark"]) {\n'
        "  @media (prefers-color-scheme: light) {\n"
        f"{body('light', '    ')}\n  }}\n}}"
    )


# The highlighted figure in a caption (`.caption .figure`), taken from the shared
# categorical set rather than named again here, so the number the eye lands on is
# the same blue the charts draw a series in.
FIGURE_BLUE = palette.CATEGORICAL[0]


# The FAQ category tags and the hue each is tinted with. The three entity categories
# take the graph's own colour for that node kind, so a "Players" tag and a pilot node are
# the same orange; the shared primitive every metric is built on belongs to no entity, so
# it takes the neutral surface instead of a ninth hue (§5-6: colour names entities).
FAQ_TAGS: dict[str, str | None] = {
    "Metric": None,
    "Archetypes": palette.CATEGORICAL[3],
    "Players": palette.CATEGORICAL[1],
    "Cards": palette.CATEGORICAL[2],
}


def _faq_tag_tints() -> str:
    """One tinted-pill rule per FAQ category, keyed by its lowercased name."""
    rules = []
    for name, hue in FAQ_TAGS.items():
        fill, edge = (
            ("var(--surface-2)", "var(--border)") if hue is None
            else (_translucent(hue, 0.18), _translucent(hue, 0.55))
        )
        rules.append(f".faq-tag-{name.lower()} {{ background: {fill}; border-color: {edge}; }}")
    return "\n".join(rules)


# The magnifier that leads every search field, as a mask: the field's rule gives it
# its ink, so it follows the palette.
_MAGNIFIER = (
    "url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' "
    "fill='none' stroke='currentColor' stroke-width='2.2' stroke-linecap='round'%3E%3Ccircle cx='11' "
    "cy='11' r='7'/%3E%3Cpath d='M20 20l-3.8-3.8'/%3E%3C/svg%3E\")"
)


def _translucent(colour: str, alpha: float) -> str:
    """A colour variable at the given alpha, mixed in the browser so that it follows
    the palette (#451). It was an ``rgba()`` of a hex until then."""
    return f"color-mix(in srgb, {colour} {alpha * 100:g}%, transparent)"


def _tint(colour: str, alpha: float, ground: str) -> str:
    """``colour`` at ``alpha`` over ``ground``, as the one solid colour that
    draws: for a tinted cell that must hide what passes under it."""
    return f"color-mix(in srgb, {colour} {alpha * 100:g}%, {ground})"


def build_css() -> str:
    """The stylesheet the app injects at the ``gr.Blocks`` level.

    Prepends the ``@font-face`` face (§3), defines the tokens once in ``:root``,
    and reads them by role for the eight-role type system (§3), the insight-card and
    control-panel surfaces (§12/§13), and the graph mark (§15). The insight title
    lands on the page's own markdown; the control label lands on Gradio's field title
    (its ``block-info`` span); the rest are utility classes. The reading measure bounds
    prose to ``MEASURE_CH``. A quiet quality floor (reduced motion, visible focus) rides
    at the end, and the default-Gradio footer is retired (#115).
    """
    palettes = _themed({name: variables(name) for name in PALETTES})
    return f"""{_font_faces()}

{palettes}

/* The switch's icon (#451): the moon while the page is light, on the same two
   conditions as the light palette's values above. */
:root:root:root[data-theme="light"] .theme-switch .sun {{ display: none; }}
:root:root:root[data-theme="light"] .theme-switch .moon {{ display: block; }}
:root:root:root:not([data-theme="dark"]) {{
  @media (prefers-color-scheme: light) {{
    .theme-switch .sun {{ display: none; }}
    .theme-switch .moon {{ display: block; }}
  }}
}}

/* Everything below is nested in this one block, which adds three pseudo-classes of
   specificity to every rule in it and changes nothing else: `:root:root:root .x` matches
   exactly what `.x` matches. Gradio 6 needs it. Its own component rules now outrank a
   bare class from the app's stylesheet, so without the lift the page keeps the tokens
   and loses the design: the title falls to Gradio's 26px, a card to Gradio's group
   surface and radius, a plot gains Gradio's block border (issue #307). Lifted once
   here rather than with `!important` on each declaration, so a rule added later is
   lifted with the rest and none can be forgotten. The palettes stay outside, on the
   root, and so do the `@font-face` rules, which cannot be nested. */
:root:root:root {{

.gradio-container {{ font-family: {FONT_STACK}; }}

/* The page is open (#455): the window less Gradio's own 32px padding on `.app` each
   side, as anzrcdata.com sets its page. Gradio's own cap on `.app` steps with the
   window (1,280px at a 1,440 window), so it is lifted too. Up to a 1,280px window
   this is the page the column gave. The FAQ alone keeps the column #327 set,
   centred: nothing else holds an answer's line length. */
.gradio-container .app {{ max-width: none; }}
.tabitem:has(.faq-card) {{
  max-width: {COLUMN_PX - 64}px; margin-left: auto; margin-right: auto;
}}

/* The header (#327): the mark and the short name, the tab strip, and how fresh the
   data is, on one row. It replaced a full-width title, the strip on a row of its own
   and a heading under that repeating the open tab, three rows that put the first
   result on Meta 454px down a 900px window.

   The strip is Gradio's, nested inside its tabs element, and the name and the
   freshness are the app's, nested inside an HTML block, so no one element holds all
   three. The wrappers between are taken out of the layout (`display: contents`) and
   the page's column becomes a grid, which makes the three its own items: name, strip
   and freshness in the first row, sized by what they hold, and everything else (the
   open tab, the footer) across the full width below. The column is found by what it
   holds, since Gradio gives it no name of the app's.

   The hairline under the row is the column's own, drawn across all three. It was the
   strip's border, which now stops where the strip does. */
.column:has(> .masthead) {{
  display: grid; grid-template-columns: auto minmax(0, 1fr) auto;
  column-gap: 1.5rem; align-items: center;
}}
.column:has(> .masthead) > *, .column:has(> .masthead) > .tabs > .tabitem {{ grid-column: 1 / -1; }}
.masthead, .masthead > .html-container, .column:has(> .masthead) > .tabs {{ display: contents; }}
.column:has(> .masthead)::before {{
  content: ""; grid-area: 1 / 1 / 2 / -1; align-self: end;
  border-bottom: 1px solid var(--border);
}}
.brand {{ grid-area: 1 / 1; display: flex; align-items: center; gap: 0.55rem; }}
/* The mark and the name are a link home, and read as the name: no underline. */
.masthead a.brand {{ text-decoration: none; }}
.brand-mark svg {{ display: block; width: 24px; height: 24px; }}
/* The page's one top-level heading, set at the row's scale. Every property Gradio
   gives a heading in an HTML block is stated, margin and padding included. */
.brand .brand-name {{
  font-family: {FONT_STACK}; font-size: 20px; font-weight: 600; letter-spacing: -0.005em;
  line-height: 1; color: var(--text); margin: 0; padding: 0; white-space: nowrap;
}}
.column:has(> .masthead) > .tabs > .tab-wrapper {{
  grid-area: 1 / 2; min-width: 0; height: auto; margin: 0; padding: 0;
}}
.freshness {{
  grid-area: 1 / 3; font-size: 13px; line-height: 1.5; color: var(--text-mute);
  white-space: nowrap; display: flex; align-items: center; gap: 0.75rem;
}}
/* The switch between the palettes ends the row (#451): round, the height of a
   finger's least target less a margin, in the set-back ink until a pointer finds it.
   Gradio gives a button in an HTML block margins of its own, which `all` clears. */
.theme-switch {{
  all: unset; box-sizing: border-box; flex: none; cursor: pointer;
  width: 36px; height: 36px; border-radius: 999px; border: 1px solid var(--border);
  display: inline-flex; align-items: center; justify-content: center;
  color: var(--text-dim);
}}
.theme-switch:hover {{ color: var(--accent-bright); border-color: var(--accent); }}
.theme-switch:focus-visible {{ outline: 2px solid var(--accent-bright); outline-offset: 2px; }}
.theme-switch svg {{ width: 18px; height: 18px; }}
.theme-switch .moon {{ display: none; }}
/* On a phone the name, the freshness line and the switch do not fit one row
   (measured at 390px on #410: the line ran 24px under the name), so the line takes
   two, beside the switch. */
@media (max-width: 480px) {{
  .freshness span {{ white-space: normal; text-align: right; line-height: 1.3; }}
}}
/* Below the width where the tabs fit beside the rest, the strip takes a row of its
   own under the name and the freshness, and scrolls sideways there (#172, below). */
@media (max-width: {HEADER_ONE_ROW_PX - 1}px) {{
  .column:has(> .masthead) {{ grid-template-columns: auto minmax(0, 1fr); }}
  .column:has(> .masthead)::before {{ grid-row: 2; }}
  .column:has(> .masthead) > .tabs > .tab-wrapper {{ grid-area: 2 / 1 / 3 / -1; }}
  .freshness {{ grid-area: 1 / 2; justify-self: end; }}
}}

/* §3 type system, in the one face since #456. Titles are set larger and at 600;
   body, ledes, captions, labels and numerics at their own sizes. The insight title
   applies to the page's own markdown; the utility classes carry the rest for
   deliberate use where results are framed. The page title and the section heading had rules here until #327, which
   left the page with neither: the header's name is set above. */
/* Insight title (§3, renamed from result title): a plot's title inside its card,
   no longer echoing the subject (§14). Kept as `.t-result-title` so the framing
   helpers and their tests keep one class name. */
.prose h3, .t-result-title {{
  font-family: {FONT_STACK}; font-size: 20px; font-weight: 600; line-height: 1.25; color: var(--text);
}}
/* Lede applies to a tab's intro line; the descendant selector wins over `.prose p`
   (body) by specificity, so the intro reads as a lede rather than plain body. Gradio
   puts `elem_classes` on BOTH the outer Block and the `.prose` element itself, so the
   `.t-lede .prose p` descendant reliably matches (reading only Markdown.svelte, which
   shows the class on `.prose`, makes this selector look dead; it is not). */
.t-lede, .t-lede .prose p {{
  font-size: 17px; font-weight: 400; line-height: 1.5; color: var(--text-dim);
}}
/* `.info-text` is a control's help line. Gradio 5 drew it as Markdown, so it took the
   body role through `.prose p`; Gradio 6 draws it as a plain div of its own, which
   would otherwise fall to Gradio's small muted caption. */
.prose p, .prose li, .t-body, .info-text {{ font-size: 15px; font-weight: 400; line-height: 1.6; color: var(--text); }}
.t-caption {{ font-size: 13px; font-weight: 400; line-height: 1.5; color: var(--text-mute); }}
/* State message (#114): the one on-theme surface for every state with nothing (or not
   yet) to draw (nothing picked, empty result, a refused trend, too-large-to-draw). It
   pairs with `.t-body` for the type, adding only the padding that seats the line where a
   plot would sit, so it reads the same as the Markdown refusal notes (`.prose p`). This
   retires the inline-styled divs' `padding:1rem;font-family:sans-serif`. */
.t-state {{ padding: 0.75rem 0; }}
/* Numeric readout (§3): the sans's tabular figures where digits align in a column.
   `.tabular` opts any run of digits back into alignment. */
.t-numeric {{ font-size: 14px; font-weight: 550; color: var(--text); font-variant-numeric: tabular-nums; }}
.tabular {{ font-variant-numeric: tabular-nums; }}

/* Control label (§3). Size, weight and colour ride Gradio's own theme vars (set in
   `dark_theme`); the uppercase and tracking, which those vars cannot carry, land on
   the field-title span here. `.t-control-label` is the standalone utility. */
.t-control-label, .tile-label {{
  font-size: 12px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase; color: var(--text-mute);
}}
.gradio-container span[data-testid="block-info"] {{ letter-spacing: 0.06em; text-transform: uppercase; }}

/* Reading measure: bound prose, not the widgets, so paragraphs stay legible on a
   wide monitor while controls and charts still fill their space. */
.prose p, .prose li, .t-lede, .t-body {{ max-width: {MEASURE_CH}ch; }}
/* The help line again, which had the measure through `.prose p` while it was Markdown. */
.info-text {{ max-width: {MEASURE_CH}ch; }}

/* The FAQ tab is the one place the reading measure is dropped: its boxes are full-width,
   one per row, and the answer runs the width of its box. A measure-bound paragraph in a
   wide box reads as a narrow ragged column against empty space, which is worse here than
   a long line, because an answer is a handful of sentences read once rather than a page
   of prose. The box is the bound; the paragraph fills it.

   Twice tried and twice reverted at the maintainer's call (2026-07-26), so do not "fix"
   this again without asking: capping the card put one narrow column down the left of a
   wide screen with the rest empty, and flowing the cards into as many measure-wide
   columns as fit broke the one-question-per-row reading order. The layout is the
   decision; #85's criterion 4 is answered against it, not the other way round.

   The privacy line on Pilots and the player leaderboard is outside the measure too,
   for its own reason: it is one line (#327), and the measure would break it in three. */
.faq-card p, .faq-card li, .privacy-line .t-body {{ max-width: none; }}

/* The way to a question (#338): the tab opens on its questions as a list of links,
   over the boxes, which are left as they are above. The list is set in as many
   columns as the tab has room for, three on a desktop and one on a phone, and a tag's
   questions are kept together in one of them, so it is a short block and not a
   screen of its own before the first answer. The same list held beside boxes as wide
   as the measure was built first and turned down on 2026-11-18, the third attempt to
   bring the answers onto the measure and the third reverted.

   A question in it is a link and nothing else: in the accent, as what can be clicked
   is, a step under the body size, with no bullet and no measure of its own.

   Brought back by the button below, the list comes with what stands over it, the
   header and the tab's opening line, so the tab is as it opened: the list starts 118px
   down the page on a desktop and 158px on a phone, under a header of two rows, and
   the margin over it is wider than either, so the page goes back to its top. */
.faq-index {{ scroll-margin-top: 14rem; }}
/* A box brought into view by a link to it stops a step short of the window's edge.
   Flush with the edge it could sit a fraction of a pixel past it: the list puts the
   boxes at fractional offsets, and the window scrolls in whole pixels. */
.faq-card {{ scroll-margin-top: 1rem; }}
.faq-index nav {{ columns: 22rem; column-gap: 2.5rem; }}
/* The space under a group is the group's own padding: Gradio takes the bottom margin
   off the last element in a box, and a margin is dropped at the foot of a column. */
.faq-index section {{ break-inside: avoid; padding-bottom: 1.1rem; }}
.faq-index .faq-tag {{ margin-bottom: 0.45rem; }}
.faq-index ul {{ list-style: none; margin: 0; padding: 0; }}
.faq-index li {{
  list-style: none; margin: 0; padding: 0.22rem 0; max-width: none;
  font-size: 14px; line-height: 1.4;
}}
.faq-index a {{ color: var(--accent-bright); text-decoration: none; }}
.faq-index a:hover {{ text-decoration: underline; }}
/* The way back to the list, for as long as the list is out of view (`app._FAQ_UP_JS`
   marks it shown): a button held in the bottom right corner of the FAQ's column, at
   the height a finger can hit. Under the list there are several screens of answers,
   and without it the next question is a long scroll away. Its edge is the boxes' edge:
   the page's padding in from the window, and on a window wider than the FAQ's column,
   the column's margin as well. */
.faq-index a.faq-up {{
  display: none; position: fixed; z-index: 10; bottom: 1.25rem;
  right: calc(max(0px, 50vw - {COLUMN_PX // 2}px) + 32px);
  align-items: center; height: {TAB_PX}px; padding: 0 1.1rem;
  background: var(--surface-2); border: 1px solid var(--border); border-radius: 999px;
  box-shadow: 0 8px 24px var(--shadow);
  font-size: 13px; font-weight: 600;
}}
.faq-index a.faq-up.shown {{ display: inline-flex; }}
@media (max-width: 640px) {{
  .faq-index a.faq-up {{ right: 16px; }}
}}
/* The question is the box's own heading and the reader's entry point into it, so it
   takes the accent: eight boxes at a glance are scanned by their questions. */
.faq h3 {{ color: var(--accent-bright); }}

/* The category tag above each question: what the answer is about, so the boxes read as
   grouped rather than as eight unrelated notes. Set as a quiet pill in the caption role,
   tinted by the entity it names, and the tint is that kind's own hue
   (`palette.KIND_COLOURS`: Pilot slot 2, Card slot 3, Archetype slot 4), as the
   Community page's figures draw it. The hue carries the tint only, never the label
   text, which stays on `--text` and so keeps its contrast without depending on a hue
   validated for chart marks rather than for 11px type. */
.faq-tag {{
  display: inline-block; margin-bottom: 0.5rem; padding: 0.1rem 0.55rem;
  border: 1px solid; border-radius: 999px;
  font-size: 11px; font-weight: 600; letter-spacing: 0.08em; text-transform: uppercase;
  color: var(--text);
}}
{_faq_tag_tints()}

/* §12 insight card: each plot is a bounded answer on the ground, not a slab in a
   continuous sheet. The card carries the surface, edge, radius and padding; adjacent
   cards are held apart by the bottom-margin gap, not a shared rule. The inner Gradio
   blocks are flattened so the card is the only surface (no card-in-card). */
.insight-card {{
  background: var(--surface); border: 1px solid var(--border);
  border-radius: 12px; padding: 1rem 1.25rem 1.25rem; margin-bottom: 1.25rem;
}}
/* Gradio 6 draws a `gr.Group` as two nested elements and puts `elem_classes` on both,
   where Gradio 5 put them on one. Left alone, every surface the app gives a group (a
   card, a control panel) is drawn twice, one inside the other, with
   its padding and edge doubled. The inner copy is flattened, for any group and any
   class, so the outer element is the one surface, as it was. */
.gr-group > .gr-group {{
  background: transparent; border: 0; border-radius: 0; box-shadow: none;
  padding: 0; margin: 0;
}}
/* A `gr.HTML` is padded when its `padding` argument says so, and only then, as in
   Gradio 5. Gradio 6 pads the container inside the block whatever the argument says,
   which pushes every heading the app sets flush (`padding=False`) off its line. What
   the argument still does is mark the block `.padded`, so the container's padding is
   put back on exactly those. */
.html-container {{ padding: 0; }}
.block.padded > .html-container {{ padding: var(--block-padding); }}
/* A link in a `gr.HTML` is text in its line. Gradio 6 pads every one as if it were a
   button, which opens a gap either side of the address in the footer. */
.gradio-style a {{ padding: 0; }}
/* The radio and checkbox marks take their edge from the theme, where it is the input's
   border width (none). Gradio 6 resets both to a 1px edge in a rule that outranks the
   component's own, which drew an outline round every unselected mark. */
[type="checkbox"], [type="radio"] {{ border-width: var(--checkbox-border-width); }}
/* `border: 0`, not `border: none`: Gradio 6 writes `border-style: solid` on a block's
   own style attribute, which no stylesheet rule outranks, so a rule that only removes
   the style leaves the width at the shorthand's `medium` and the block draws a 3px
   frame in the text colour. A width of zero draws nothing whatever the style. */
.insight-card .block, .insight-card .form, .insight-card .styler {{
  background: transparent; border: 0; box-shadow: none;
}}
.insight-card .t-result-title {{ margin-bottom: 0.1rem; }}
/* The plot's subtitle, under its title inside the card: it names what the plot is
   bounded to (a cut, a board, a season), or states the read of it, which is part of
   reading the plot rather than fine print about it, so it is set in the text colour
   rather than in the caption's mute. It was in the accent until #333, when a name
   became a link: the accent is kept for what can be clicked (the caption rule,
   #329), and an orange sentence over a table of orange names read as one more link. */
.insight-card .t-caption {{ color: var(--text); }}
/* A chart's title with the way to how it is measured (#333): the title, and at the
   far end of its line a small link to the chart's FAQ entry. Where the two do not
   fit one line, on a phone, the link goes under the title. */
.titled {{
  display: flex; flex-wrap: wrap; align-items: baseline; justify-content: space-between;
  gap: 0 1rem;
}}
.titled a.measured {{
  font-size: 13px; font-weight: 400; color: var(--accent-bright); text-decoration: none;
  white-space: nowrap;
}}
.titled a.measured:hover {{ text-decoration: underline; }}
/* A name that opens its subject's page (#333, `parts.opens`), wherever it is
   drawn: in a table, heading a table's group, as a clicked node's name or among its
   facts. In the accent, as what can be clicked is, and otherwise set as the text
   it stands in. */
a[data-opens] {{ color: var(--accent-bright); text-decoration: none; }}
a[data-opens]:hover {{ text-decoration: underline; }}
/* A name whose kind has pages but which has none of its own (a thin archetype, #340):
   the muted ink, so it is told apart from a link and from a group's heading. */
.no-page {{ color: var(--text-mute); }}

/* The parts every page shares (#329, `graph7ph.parts`): the page head with its
   tiles, the caption, and the one table.

   A subject's page opens with its name in the title role, a one-line descriptor
   and four tiles (a pilot's are led by a wider box, below). A tile is a small card: what the figure is in the control-label
   role (`.tile-label`, set with `.t-control-label` above), the figure at a title's
   weight, and a quiet note under it. Four across, two across at 640px and under. */
/* The space under the tiles is padding and not a margin: the block Gradio sets the
   head in is as tall as its content box, so a bottom margin fell outside it and the
   tiles sat 1px over the first card. A step more than the gap between two cards, so
   the head reads apart from the stack under it. */
.page-head {{ margin-top: 0.25rem; padding-bottom: 1.5rem; }}
.page-name {{
  font-family: {FONT_STACK}; font-size: 30px; font-weight: 600; letter-spacing: -0.01em;
  line-height: 1.15; color: var(--text); margin: 0;
}}
/* An archetype's deck example beside its name (#430): set back from the name, in the
   body's size and weight, and kept on one line. */
.page-name .deck-example {{
  font-family: {FONT_STACK}; font-size: 15px; font-weight: 400; letter-spacing: 0;
  color: var(--text-dim); white-space: nowrap;
}}
.page-name .deck-example a {{ color: var(--accent-bright); text-decoration: none; }}
.page-name .deck-example a:hover {{ text-decoration: underline; }}
.page-descriptor {{ font-size: 15px; line-height: 1.5; color: var(--text-dim); margin: 0.2rem 0 0.9rem; }}
/* A row of tiles is as many across as it holds (`--n`): four on a card's page, three
   on an archetype's and two on a pair's (#445). */
.tiles {{ display: grid; grid-template-columns: repeat(var(--n), minmax(0, 1fr)); gap: 0.75rem; }}
.tile {{
  min-width: 0; background: var(--surface); border: 1px solid var(--border);
  border-radius: 12px; padding: 0.7rem 1rem 0.8rem;
}}
.tile-value {{
  font-family: {FONT_STACK}; font-size: 26px; font-weight: 600; line-height: 1.2;
  color: var(--text); margin-top: 0.15rem; overflow-wrap: anywhere;
}}
.tile-note {{ font-size: 13px; line-height: 1.4; color: var(--text-mute); }}
/* A tile's figure that is a name with a page: the one thing in a tile in the accent. */
.tile-value a {{ color: var(--accent-bright); text-decoration: none; }}
.tile-value a:hover {{ text-decoration: underline; }}
/* A pilot's head (#412): its tiles are led by the leaderboard's box (`parts.Lead`),
   wider than a tile, five across, or four where the Specialisation card is on the
   page and the head has three tiles (#419): the row states how many (`--n`).
   Under 1100px that leaves a tile too narrow for its label, so the box takes a
   row of its own over the tiles. On a phone they are two across, and the third of
   three takes the row under them whole. A pilot
   with one or two events has the box alone, no wider than its text needs.
   Inside it: the rank in the tile's own figure role, "of N ranked players" beside
   it, and the standings' track (below) between its two ends, as long as the box
   leaves room for. A pilot who is not ranked has five pips, filled for the major
   events they hold. Each line states its ink, since Gradio gives every element
   inside an HTML block the main one. */
.tiles.led {{ grid-template-columns: minmax(0, 1.7fr) repeat(var(--n), minmax(0, 1fr)); }}
.tiles.led.alone {{ grid-template-columns: minmax(0, 34rem); }}
@media (max-width: 1100px) {{
  .tiles.led {{ grid-template-columns: repeat(var(--n), minmax(0, 1fr)); }}
  .tiles.led .lead {{ grid-column: 1 / -1; }}
}}
.lb-rank {{ font-size: 15px; line-height: 1.2; color: var(--text-dim); margin-top: 0.15rem; }}
.lb-rank .tile-value {{ margin: 0; }}
.lb-track {{
  display: flex; align-items: center; gap: 0.6rem; margin-top: 0.45rem;
  font-size: 12px; color: var(--text-mute);
}}
.lb-track > span {{ color: inherit; }}
.lb-track .rank-track {{ flex: 1 1 auto; }}
.lb-short {{
  display: flex; align-items: center; gap: 0.5rem; margin-top: 0.45rem;
  font-size: 13px; line-height: 1.4; color: var(--text-mute);
}}
.pips {{ display: inline-flex; gap: 4px; }}
.pip {{
  width: 10px; height: 10px; border-radius: 999px; box-sizing: border-box;
  border: 1.5px solid var(--text-mute);
}}
.pip.on {{ background: var(--text); border-color: var(--text); }}

/* The caption rule (#329): a caption is ordinary text in the text colour, and never
   in the accent, which is kept for what can be clicked. At most one figure in it is
   set apart, in the blue the charts draw with (§5). */
.caption {{ font-size: 14px; font-weight: 400; line-height: 1.5; color: var(--text); }}
.caption .figure {{ color: {FIGURE_BLUE}; font-weight: 650; font-variant-numeric: tabular-nums; }}

/* The one table. It sits inside a card, so it carries no surface or frame of its
   own: a hairline under each row in the card's border token and nothing else, the
   header in the control-label role, and numbers right-aligned in tabular figures so
   a column of them reads down. Text breaks wherever it must, so a table is never
   wider than the card it is in; a number never breaks.
   `margin-top` and `padding` are zeroed because Gradio 6 gives a table in an HTML
   block both. It also frames the table, every row and every cell with a 1px line in
   the text colour, all cleared first so the one line a cell draws is the hairline
   under it (issue #324). */
.data-table {{ width: 100%; border-collapse: collapse; font-size: 14px; margin-top: 0; padding: 0; }}
.data-table, .data-table tr, .data-table th, .data-table td {{ border: 0; }}
.data-table th {{
  padding: 0.4rem 0.5rem; text-align: left; vertical-align: bottom;
  border-bottom: 1px solid var(--border);
  font-size: 11px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;
  color: var(--text-mute);
}}
.data-table td {{
  padding: 0.4rem 0.5rem; border-bottom: 1px solid var(--border); color: var(--text);
  overflow-wrap: anywhere;
}}
.data-table tbody tr:last-child td {{ border-bottom: none; }}
.data-table .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
.data-table td.num {{ white-space: nowrap; }}
/* A figure that qualifies the one beside it is set back, so the eye reads the
   name and the main figure first. */
.data-table td.quiet {{ color: var(--text-mute); }}
/* A link is the one thing in a table in the accent. A link out, to a decklist, is
   one short word and stays on its line; a name breaks wherever a name in plain text
   would, so that a table of names is still no wider than its card. */
.data-table a {{ color: var(--accent-bright); text-decoration: none; white-space: nowrap; }}
.data-table a:hover {{ text-decoration: underline; }}
.data-table a[data-opens] {{ white-space: normal; }}
/* A line that heads the rows under it: the group's name at a title's weight, a size
   up from a row, so it reads as a heading over them and not as one more row (the
   titles on the page are set so, and nothing else in a table is). Any figures
   of its own sit under the columns they belong to. Space over it is what parts one
   group from the last. */
.data-table .group th {{
  font-family: {FONT_STACK}; font-size: 16px; font-weight: 600; letter-spacing: 0;
  text-transform: none; color: var(--text);
}}
.data-table .group th, .data-table .group td {{ padding-top: 1.1rem; vertical-align: bottom; }}
/* The standings' rank range, drawn beside its numbers (#336). The track is every
   place in the field, first at its left edge and last at its right, and the bar
   covers the places from the row's low rank to its high one: a place is one
   `--places`th of the track, so a range of a single place still shows. `--low`,
   `--high` and `--rank` are set on each row's track, and `--places` once, on the
   element the table sits in, so every row is on the one scale. The numbers take a
   set width, or the tracks would start at a
   different point in each row. Neutral, not a hue: the one colour in this table
   is a link's. The track is as long as the eight columns leave room for (#417).
   What makes a bar readable: the header names the track's two ends (`.rank-ends`,
   as wide as a track and set where one is, so each end sits over the end it names),
   and a tick marks the pilot's own rank, at the middle of its place. A tick and not
   a dot: a top rank's bar is a few pixels long, and a dot hid it. The bar is set
   back behind the tick, which is the one bright thing on the track. The ends are
   told to take their header's ink: left alone they take the main ink, which Gradio
   gives every element inside an HTML block (see `.rank-numbers` below).
   A pilot's head draws its rank on the same track (`.lb-track`, #412): the same
   bar and tick on the same scale, as long as its box leaves room for. */
.standings {{ --track: clamp(5rem, 13vw, 12rem); --rank-column: 2.75rem; margin-top: 0.8rem; }}
.standings .rank-track, .standings .rank-ends {{
  display: inline-block; vertical-align: middle; width: var(--track); margin-right: 0.6rem;
}}
.standings .rank-track, .lb-track .rank-track {{
  position: relative; height: 8px; border-radius: 2px; background: var(--border);
}}
.standings .rank-ends {{ display: inline-flex; justify-content: space-between; }}
.standings .rank-ends, .standings .rank-ends span {{ color: inherit; }}
.standings .rank-bar, .lb-track .rank-bar {{
  position: absolute; top: 0; bottom: 0; border-radius: 2px;
  left: calc((var(--low) - 1) / var(--places) * 100%);
  width: calc((var(--high) - var(--low) + 1) / var(--places) * 100%);
  background: var(--text-mute);
}}
.standings .rank-mark, .lb-track .rank-mark {{
  position: absolute; top: 50%; width: 2px; height: 14px; border-radius: 1px;
  left: calc((var(--rank) - 0.5) / var(--places) * 100%);
  transform: translate(-50%, -50%);
  background: var(--text);
}}
/* `color: inherit`, or the numbers lose the set-back ink of their column: Gradio
   colours every element inside an HTML block, this one included. The width is in
   rem and not ch, since the header's label wears this class too, in a smaller face:
   in ch its box was 8px narrower than a row's, and the ends sat 8px off the tracks. */
.standings .rank-numbers {{ display: inline-block; min-width: 4rem; color: inherit; }}
/* The standings as one sortable table of eight columns (#417). A hundred rows, so a
   row is a little tighter than the one table's.
   A row is one line, so the table is never narrower than its columns need (left to
   wrap, 78 of the 100 rows took two lines at 390px), and where the card is, on a
   phone, it scrolls sideways inside its own box and the page does not: the rank and
   the name are held at the box's left edge as the other six pass under them. A held
   cell is painted in its row's ground (`--ground`: the card's surface, or a lit
   row's tint over it), or the columns would show through it, and the rank's
   column takes a set width, which is where the name's is held from. */
.standings-box {{ overflow-x: auto; }}
.standings .data-table :is(th, td, a[data-opens]) {{ white-space: nowrap; }}
.standings .data-table td {{ padding-top: 0.28rem; padding-bottom: 0.28rem; }}
.standings tr {{ --ground: var(--surface); }}
.standings tr:not(.over):not(.group) > :nth-child(-n+2) {{
  position: sticky; z-index: 1; background: var(--ground);
}}
.standings tr:not(.over):not(.group) > :nth-child(1) {{
  left: 0; box-sizing: border-box;
  width: var(--rank-column); min-width: var(--rank-column); max-width: var(--rank-column);
}}
.standings tr:not(.over):not(.group) > :nth-child(2) {{ left: var(--rank-column); }}
/* A line at the held columns' edge, at the widths where the table is wider than
   its card and there is something to pass under them (measured: 21px wider at
   900px, and it fits at 1000px). */
@media (max-width: 1000px) {{
  .standings tr:not(.over):not(.group) > :nth-child(2) {{
    box-shadow: inset -1px 0 0 var(--border);
  }}
}}
/* A heading sorts its column: a button, so it is reached and pressed from the
   keyboard, set as the heading it is. The sorted column's says which way. A card's
   Usage table (#432), its Played with table (#436, below) and Metagame's table
   (#441) sort the same way. */
:is(.standings, .usage-table, .played-table, .field) th button {{
  margin: 0; padding: 0; border: 0; background: none; font: inherit; color: inherit;
  letter-spacing: inherit; text-transform: inherit; text-align: inherit;
  white-space: nowrap; cursor: pointer;
}}
:is(.standings, .usage-table, .played-table, .field) th button:hover {{ color: var(--text); }}
:is(.standings, .usage-table, .played-table, .field) th[aria-sort="ascending"] button::after {{ content: " ↑"; }}
:is(.standings, .usage-table, .played-table, .field) th[aria-sort="descending"] button::after {{ content: " ↓"; }}
/* What the last four columns are counted over, said once over them, with a rule
   under it as wide as the four. */
.standings tr.over > * {{ border-bottom: 0; padding-bottom: 0; }}
.standings tr.over th {{
  text-align: center; padding-bottom: 0.25rem; box-shadow: inset 0 -1px 0 var(--border);
}}
/* The score is the figure the order is read off. What qualifies a figure is set
   back beside it: the sense of the score in its heading, how often a best finish
   was reached, and the events an archetype was played at. */
.standings td.score {{ font-weight: 650; }}
:is(.standings, .field) .sense {{
  margin-left: 0.35rem; font-weight: 400; letter-spacing: 0; text-transform: none;
  color: inherit;
}}
.standings .times {{ color: var(--text-mute); }}
/* A player found by name: their own row over the board, and their row in the board
   where it lists them, both lit in the accent's tint with a bar at the left edge.
   The tint is mixed into one solid colour, since a held cell has to hide the
   columns passing under it. The set-back inks go up a step on it, where the muted
   one measured 3.76:1. The headings over the two bodies keep their place as the
   table scrolls sideways. */
.standings tr.found, .standings tr.lit {{
  --ground: {_tint("var(--accent)", 0.15, "var(--surface)")};
}}
.standings tr.found > td, .standings tr.lit > td {{ background: var(--ground); }}
.standings tr.found > td:first-child, .standings tr.lit > td:first-child {{
  box-shadow: inset 3px 0 0 var(--accent); padding-left: 0.5rem;
}}
.standings tr.found td.quiet, .standings tr.lit td.quiet,
.standings tr.found .times, .standings tr.lit .times {{ color: var(--text-dim); }}
.standings .group th span {{ position: sticky; left: 0; color: inherit; }}
/* A pilot found who is not ranked: what they hold of what the board asks, at the
   far end of their row, with the pips a pilot's head draws (`.pips`, #412). */
.standings td.short {{ text-align: right; color: var(--text-dim); }}
.standings .short-of {{
  display: inline-flex; align-items: center; gap: 0.5rem; margin-left: 0.75rem;
  font-size: 13px; color: var(--text-dim); vertical-align: middle;
}}
/* The card's second caption, who is ranked at all, is set back under its first.
   So is Metagame's, the cut and the season (#441). */
:is(.standings-card, .field-card) .caption + .caption {{
  margin-top: 0.15rem; font-size: 13px; color: var(--text-mute);
}}
/* On a narrow screen the track is shorter, and what a pilot who is not ranked is
   short of starts beside their name, where it is on screen without scrolling. */
@media (max-width: 640px) {{
  .standings {{ --track: 6rem; --rank-column: 2.4rem; }}
  .standings td.short {{ text-align: left; }}
}}
/* Metagame's one table, the field in a year (#441). A row draws its share twice: as
   a bar on a track, and as the lit one of a bar per year on record, the share
   trend. Both are placed by what the markup states (`--share` on each), on two
   scales set once on the element the table sits in, so every row is on the same
   ones: `--leader`, the first row's share, is a full track, and `--tallest`, the
   largest share any listed archetype took in any year, is a full bar. The picked
   year is in the blue the charts draw with, in the track and in its bar, and the
   other years are set back. The bars stand on a hairline, so a year with no deck
   reads as an empty place and not as a missing one; it is a shadow and not a
   border, so the frame's height is the bars' own scale.
   Every heading is on one line, and a note in one ("1 = first", the years the
   trend spans) is in the heading's own ink (`.sense`, with the standings'). */
.field {{ --track: clamp(3rem, 8vw, 6.5rem); margin-top: 0.6rem; }}
.field td {{ vertical-align: middle; }}
.field th {{ white-space: nowrap; }}
/* A name breaks between its words and never inside one. The one table breaks a
   name anywhere so as never to be wider than its card; this one has the room at
   every width (measured over the four years on record at 1280, 1440 and 1920px:
   the range's track gives up 4.5px, and at 390px the five columns left fit). Inter
   (#456) sets the headings 47px wider at 1280, so the range's track may narrow to
   7rem there, from 10rem: the table is 18px short of its card, as it was 17px in
   the faces before. From 1440 the column's 22% is wider than either floor. */
.field a[data-opens] {{ overflow-wrap: normal; }}
.field .share-track {{
  display: inline-block; vertical-align: middle; position: relative;
  width: var(--track); height: 8px; margin-right: 0.7rem;
  border-radius: 2px; background: var(--border);
}}
.field .share-bar {{
  position: absolute; left: 0; top: 0; bottom: 0; border-radius: 2px;
  width: calc(var(--share) / var(--leader) * 100%); background: {FIGURE_BLUE};
}}
/* The share takes a set width, or the tracks would end at a different point in each
   row. */
.field .share-now {{ display: inline-block; min-width: 3.4rem; }}
.field :is(th, td).trend {{ text-align: left; padding-left: 1.4rem; }}
.field .share-history {{
  display: inline-flex; width: 6rem; height: 28px; align-items: flex-end; gap: 4px;
  vertical-align: middle; box-shadow: 0 1px 0 var(--border);
}}
.field .share-lane {{ flex: 1 1 0; height: 100%; display: flex; align-items: flex-end; }}
.field .share-year {{
  flex: 1 1 0; border-radius: 1px 1px 0 0; background: var(--text-mute);
  height: calc(var(--share) / var(--tallest) * 100%);
}}
.field .share-year.now {{ background: {FIGURE_BLUE}; }}
/* How an archetype finished, in three states read from its range: above the middle
   of the field in the palette's third hue, below it in the eighth, and otherwise in
   the inks of the table, the figure's own and the range set back. The figure
   states its ink, since Gradio gives every element inside an HTML block the main
   one. The mark before a figure in a state says it without the hue. */
.field .finish {{ color: inherit; }}
.field .finish.above {{ color: {palette.CATEGORICAL[2]}; font-weight: 650; }}
.field .finish.below {{ color: {palette.CATEGORICAL[7]}; font-weight: 650; }}
/* A mean and its 90% range on a track from last, at its left edge, to first, the
   same in every row and every year. The middle of the field is a line down the
   track, the range a bar between the two ends its markup states (`--lo`, `--hi`),
   and the mean a dot (`--at`), ringed in the card's surface so it reads over its
   bar. A mean with no range is the dot alone. The heading names the track's two
   ends over them, and the range over its middle (`.range-ends`, as wide as a
   track), in its own ink. */
.field .finish-range {{
  position: relative; display: block; height: 20px; min-width: 7rem;
  background: linear-gradient(var(--text-mute), var(--text-mute)) 50% 0 / 1px 100% no-repeat;
  --ink: var(--text-mute); --dot: var(--text-dim);
}}
.field .finish-range.above {{ --ink: {palette.CATEGORICAL[2]}; --dot: var(--ink); }}
.field .finish-range.below {{ --ink: {palette.CATEGORICAL[7]}; --dot: var(--ink); }}
.field .finish-range i {{
  position: absolute; top: 50%; height: 6px; margin-top: -3px; border-radius: 3px;
  left: calc(var(--lo) * 100%); width: calc((var(--hi) - var(--lo)) * 100%);
  background: var(--ink); opacity: 0.45;
}}
.field .finish-range b {{
  position: absolute; top: 50%; left: calc(var(--at) * 100%);
  width: 10px; height: 10px; margin: -5px 0 0 -5px; border-radius: 50%;
  background: var(--dot); box-shadow: 0 0 0 1.5px var(--surface);
}}
.field :is(th, td).range {{ padding-left: 0.75rem; padding-right: 0.75rem; }}
.field th.range {{ width: 22%; min-width: 8rem; }}
.field .range-ends {{
  display: flex; justify-content: space-between; align-items: baseline; min-width: 7rem;
  font-weight: 400; letter-spacing: 0; text-transform: none;
}}
.field .range-ends, .field .range-ends span {{ color: inherit; }}
.field .range-ends > span {{ flex: 1 1 0; text-align: center; }}
.field .range-ends > span:first-child {{ text-align: left; }}
.field .range-ends > span:last-child {{ text-align: right; }}
.field .range-ends > span:nth-child(2) {{
  font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;
}}
/* On a narrow screen five columns are left: the rank, the name, the share, the
   change and the mean. The track sits over its share, as wide as the cell, and
   a heading may take two lines with its note under it. */
@media (max-width: 640px) {{
  .field .share-track {{ display: block; width: 100%; margin: 0 0 4px; }}
  .field .share-now {{ min-width: 0; }}
  .field th {{ letter-spacing: 0.02em; white-space: normal; }}
  .field th button {{ white-space: normal; text-align: right; }}
  .field th:nth-child(2) button {{ text-align: left; }}
  .field .sense {{ display: block; margin-left: 0; }}
}}
/* A cell's second line, and a column left out, both for a narrow screen (below). */
.data-table .sub {{ display: none; }}
/* What a figure rests on, after it in its cell (`parts.with_base`): set back as a
   quiet column is. */
.data-table .base {{ color: var(--text-mute); }}
@media (max-width: 640px) {{
  .page-name {{ font-size: 24px; }}
  .tiles {{ grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.5rem; }}
  .tiles.led {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
  .tiles.led .tile:last-child:nth-child(even) {{ grid-column: 1 / -1; }}
  .tiles:not(.led) .tile:last-child:nth-child(odd) {{ grid-column: 1 / -1; }}
  .tile {{ padding: 0.6rem 0.75rem 0.7rem; }}
  .tile-value {{ font-size: 22px; }}
  .data-table {{ font-size: 13px; }}
  .data-table th, .data-table td {{ padding: 0.35rem 0.3rem; }}
  .data-table th:first-child, .data-table td:first-child {{ padding-left: 0; }}
  .data-table th:last-child, .data-table td:last-child {{ padding-right: 0; }}
  .data-table .wide-only {{ display: none; }}
  .data-table .sub {{ display: block; font-size: 12px; color: var(--text-mute); }}
}}

/* A panel beside a chart (a pilot's Finishes card, #411): what it is set in. The
   eyebrow over a part of it, the colour key, and the facts of what is selected. */
.panel-eyebrow {{
  margin: 0 0 0.5rem; font-size: 11px; font-weight: 600; letter-spacing: 0.06em;
  text-transform: uppercase; color: var(--text-mute);
}}
/* The colour key: a swatch beside each name, so colour is never the only thing
   saying what a node is (§7). A chip is the size a node's label settles to. */
.key-chips {{ display: flex; flex-wrap: wrap; gap: 0.35rem 0.85rem; }}
.key-chip {{
  display: inline-flex; align-items: center; gap: 0.4rem;
  font-size: 12px; color: var(--text-dim);
}}
.key-dot {{
  flex: 0 0 auto; display: inline-block; width: 10px; height: 10px; border-radius: 50%;
}}
/* The facts of what is selected: its name at a title's weight, then label and value
   rows, the labels set as a table's header is, a weight lighter since they sit beside
   their values and not over a column of them. */
.node-name {{
  margin: 0.15rem 0 0.6rem; font-family: {FONT_STACK}; font-size: 20px;
  font-weight: 600; line-height: 1.2; color: var(--text); overflow-wrap: anywhere;
}}
.facts {{
  display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 0.3rem 0.9rem;
  margin: 0; font-size: 14px;
}}
.facts dt {{
  font-size: 11px; font-weight: 400; letter-spacing: 0.06em; text-transform: uppercase;
  line-height: 1.9; color: var(--text-mute);
}}
.facts dd {{
  margin: 0; color: var(--text); font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}}
/* What a mark beside one of the facts means, under the facts that carry it. */
.facts-note {{ margin-top: 0.6rem; font-size: 12px; line-height: 1.45; color: var(--text-mute); }}
/* A pilot's Finishes card (#411): a dot an event beside the panel that answers a
   dot, the chart taking the room and the panel a set column. The chart is placed by
   what its markup states, as the standings' track is: the chart's `--n` events, a
   dot's or a year's place among them (`--at`) and the share of the field a dot or
   a line is as high as (`--score`). The plot keeps 10px clear above the top line
   and under the bottom one, so a win and a last place are whole dots inside it.
   The plot takes its whole side of the card at any number of events (the owner's
   look of 2026-12-13): capped by its dots, four events sat in a third of the box. */
.finishes {{
  display: grid; grid-template-columns: minmax(0, 1fr) 18rem; gap: 0 1.5rem;
  margin-top: 0.9rem; align-items: start;
}}
.fin-chart, .count-chart {{ padding-left: 4.4rem; }}
.fin-ytitle, .fin-xtitle {{
  font-size: 12px; font-weight: 600; letter-spacing: 0.06em; text-transform: uppercase;
  color: var(--text-mute);
}}
.fin-ytitle {{ margin: 0 0 0.5rem -4.4rem; }}
.fin-xtitle {{ text-align: center; margin-top: 0.15rem; }}
.fin-plot {{
  position: relative; isolation: isolate; height: 280px;
  border-left: 1px solid var(--text-mute); border-bottom: 1px solid var(--text-mute);
}}
/* A deck with no finish on record has a row of its own under the axis (ADR 0024),
   and the plot makes the room for it only where there is one. */
.fin-plot.has-unplaced {{ margin-bottom: 34px; }}
.fin-grid {{
  position: absolute; left: 0; right: 0; height: 0;
  bottom: calc(10px + var(--score) * (100% - 20px));
  border-top: 1px solid var(--border); pointer-events: none;
}}
.fin-grid.quarter {{ border-top-style: dotted; }}
.fin-grid.none {{ bottom: -24px; border-top-style: dashed; }}
.fin-grid i {{
  position: absolute; right: calc(100% + 0.6rem); top: 0; transform: translateY(-50%);
  white-space: nowrap; font-style: normal; font-size: 12px; color: var(--text-mute);
}}
/* Where a year starts: a dashed rule up the plot and a tick under the axis. */
.fin-rule, .fin-tick {{
  position: absolute; left: calc(var(--at) / var(--n) * 100%); width: 0;
}}
.fin-rule {{ top: 0; bottom: 0; border-left: 1px dashed var(--border); pointer-events: none; }}
.fin-tick {{ top: 100%; height: 7px; border-left: 1px solid var(--text-mute); }}
/* A dot is a button, drawn at 11px (`--d`) and answering a pointer over 25px. The
   wider area is under every dot of the plot and not only under its own: over its
   own, a dot's centre answered for the dot drawn after it wherever that one's
   area reached it. So a dot is set by its corner with no transform, which would
   make it a layer of its own and carry the area up with it, and the selected
   dot, raised over its neighbours, has none. The margin is stated because Gradio
   gives a button in an HTML block 4px under it (`.prose button`), which drew a
   dot 4px over its place.
   A dot at a major event is a diamond: the same square, turned on its corner. A
   part of the dot is turned and not the dot, for the reason above, and the ring
   of a dot under the pointer or selected (`--ring`) goes round that part. */
.fin-dot {{
  --d: 11px;
  position: absolute; left: calc((var(--at) + 0.5) / var(--n) * 100% - var(--d) / 2);
  bottom: calc(10px + var(--score) * (100% - 20px) - var(--d) / 2);
  width: var(--d); height: var(--d); min-width: 0; margin: 0; padding: 0; border: 0;
  border-radius: 999px; cursor: pointer; background: var(--c); box-shadow: var(--ring, none);
}}
.fin-dot::after {{ content: ""; position: absolute; inset: -7px; z-index: -1; }}
.fin-dot.unplaced {{
  bottom: calc(-24px - var(--d) / 2); background: transparent; border: 1.5px solid var(--c);
}}
.fin-dot.major {{ background: transparent; box-shadow: none; }}
.fin-dot.major::before {{
  content: ""; position: absolute; inset: 0; border-radius: 1px;
  background: var(--c); box-shadow: var(--ring, none); transform: rotate(45deg);
}}
.fin-dot:hover {{ --ring: 0 0 0 3px var(--surface), 0 0 0 4px var(--text-mute); }}
.fin-dot.picked {{ --ring: 0 0 0 3px var(--surface), 0 0 0 5px var(--text); z-index: 1; }}
.fin-dot.picked::after {{ content: none; }}
.fin-years {{ position: relative; height: 1.6rem; margin-top: 0.35rem; }}
.fin-year {{
  position: absolute; left: calc(var(--at) / var(--n) * 100%); transform: translateX(-50%);
  font-size: 13px; font-weight: 600; color: var(--text-dim);
  font-variant-numeric: tabular-nums;
}}
.fin-key {{ margin-top: 0.6rem; }}
.fin-key .key-dot.major {{
  width: 8px; height: 8px; margin: 0 2px; border-radius: 1px;
  background: var(--text-mute); transform: rotate(45deg);
}}
.fin-panel {{ min-width: 0; border-left: 1px solid var(--border); padding-left: 1.25rem; }}
.finishes .facts a {{ color: var(--accent-bright); text-decoration: none; }}
.finishes .facts a:hover {{ text-decoration: underline; }}
.fin-step {{
  display: flex; align-items: center; justify-content: space-between; gap: 0.5rem;
  margin-top: 1rem; padding-top: 0.75rem; border-top: 1px solid var(--border);
}}
.fin-step button {{
  margin: 0; padding: 0.3rem 0.7rem; border: 1px solid var(--border); border-radius: 8px;
  background: var(--surface-2); color: var(--text); font: inherit; font-size: 13px;
  cursor: pointer;
}}
/* A step with nowhere to go loses its fill and keeps its ink whole: faded on the
   well, as a disabled button is by default, "Newer" measured 2.05:1. */
.fin-step button:disabled {{
  background: transparent; color: var(--text-mute); opacity: 1; cursor: default;
}}
.fin-at {{ font-size: 13px; color: var(--text-mute); font-variant-numeric: tabular-nums; }}
/* One or two events are no chart: each event's facts in a block of its own, on the
   card's own surface: the labels are in the muted ink, which misses AA on a well
   (4.23:1, design doc §2). */
.finishes.few {{
  grid-template-columns: repeat(auto-fit, minmax(15rem, 22rem)); gap: 0.75rem;
}}
.few .fin-facts {{
  border: 1px solid var(--border); border-radius: 10px;
  padding: 0.75rem 1rem 0.9rem;
}}
/* Two pilots' head-to-head (#422): the Finishes card's chart with two dots an
   event, and over it a head of three boxes built alike.
   An event's two dots are joined by a thin line, under them. Two finishes too close
   to part are each half a dot, the first pilot's the left: the half is cut from
   the dot with room for its ring. */
.h2h-join {{
  position: absolute; left: calc((var(--at) + 0.5) / var(--n) * 100%); width: 0;
  bottom: calc(10px + var(--lo) * (100% - 20px));
  height: calc((var(--hi) - var(--lo)) * (100% - 20px));
  border-left: 1px solid var(--text-mute); pointer-events: none; z-index: -1;
}}
.fin-dot.level-a {{ clip-path: inset(-6px 50% -6px -6px); }}
.fin-dot.level-b {{ clip-path: inset(-6px -6px -6px 50%); }}
/* The selected event: a band up its column. */
.h2h-band {{
  position: absolute; top: 0; bottom: 0; z-index: -2; pointer-events: none;
  left: calc(var(--at) / var(--n) * 100%); width: calc(100% / var(--n));
  background: var(--surface-2); border-left: 1px solid var(--border);
  border-right: 1px solid var(--border); box-sizing: border-box;
}}
.h2h-about {{
  display: flex; align-items: center; gap: 0.4rem; margin: 0.75rem 0 0.3rem;
  font-size: 14px; font-weight: 600; color: var(--text);
}}
.h2h-when {{ margin: -0.4rem 0 0.6rem; font-size: 12px; color: var(--text-mute); }}
/* The head: each pilot's leaderboard box and between them the share of events the
   first finished ahead of the second. A box is a column whose figure and track
   keep to its foot, so the figures and the tracks share their lines whatever wraps
   above them. Three across need about 300px a box: under 1000px "66th of 169
   ranked players" broke onto a second line in each (measured at 800px on #397),
   so the boxes stack. */
.tiles.h2h-head {{ grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 16px; }}
.tiles.h2h-head.two {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
.h2h-head .tile {{ display: flex; flex-direction: column; }}
.h2h-head .h2h-about {{ margin: 0 0 0.45rem; font-size: 16px; }}
.h2h-head .lb-rank {{ margin-top: auto; padding-top: 0.15rem; }}
.h2h-head .lb-track, .h2h-head .lb-short {{ min-height: 1.1rem; }}
.h2h-head .lb-track {{ font-variant-numeric: tabular-nums; }}
@media (max-width: 1000px) {{
  .tiles.h2h-head, .tiles.h2h-head.two {{ grid-template-columns: minmax(0, 1fr); }}
}}
/* The bar: the first pilot's events at its left in their hue, the second's at its
   right in theirs, a level finish the ground between. */
.h2h-split {{
  flex: 1 1 auto; display: flex; justify-content: space-between; height: 8px;
  border-radius: 4px; overflow: hidden; background: var(--border);
}}
.h2h-split i {{ display: block; height: 100%; }}
.h2h-split i:first-child {{ width: calc(var(--a) / var(--n) * 100%); background: {palette.CATEGORICAL[0]}; }}
.h2h-split i:last-child {{ width: calc(var(--b) / var(--n) * 100%); background: {palette.CATEGORICAL[1]}; }}
/* The head is held 20px over the Finishes card and its boxes 16px apart, as the
   Community page's are (#433). A margin on the head itself never reached the page
   (1px measured), so the block it is drawn in takes it: Gradio puts the class on
   the block and on the text inside it, and only the block is held. */
.block.pair-head {{ margin-bottom: 20px; }}

/* A head-to-head's running count (#433), a card of its own under the Finishes card:
   a line an event up or down from level, on the chart's axis of events evenly spaced
   and with its year marks. The plot keeps a 30px band clear above and under the
   data, where the two pilots are named in the right corners. The scale is
   symmetric, so level is the middle of the data, on a solid rule. */
.count-chart {{ margin-top: 0.9rem; }}
.count-plot {{
  position: relative; height: 200px;
  border-left: 1px solid var(--text-mute); border-bottom: 1px solid var(--text-mute);
}}
.count-data {{ position: absolute; left: 0; right: 0; top: 30px; bottom: 30px; }}
.count-data::before {{
  content: ""; position: absolute; left: 0; right: 0; top: 50%;
  border-top: 1px solid var(--text-mute);
}}
.count-data svg {{ position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }}
.count-line {{
  fill: none; stroke: var(--text); stroke-width: 1.5; stroke-linejoin: round;
  vector-effect: non-scaling-stroke;
}}
.count-data i {{
  position: absolute; right: calc(100% + 0.6rem); transform: translateY(-50%);
  white-space: nowrap; font-style: normal; font-size: 12px; color: var(--text-mute);
  font-variant-numeric: tabular-nums;
}}
.count-top {{ top: 0; }}
.count-level {{ top: 50%; }}
.count-foot {{ top: 100%; }}
.count-who {{
  position: absolute; right: 0.6rem; display: inline-flex; align-items: center; gap: 0.4rem;
  font-size: 13px; font-weight: 600; color: var(--text); white-space: nowrap;
}}
.count-who.first {{ top: 6px; }}
.count-who.second {{ bottom: 6px; }}
/* A step's lane (#448): its column of the plot, the whole height, answers the
   pointer with the step's value, and lights the step's point while it does. */
.count-step {{
  position: absolute; top: 0; bottom: 0;
  left: calc(var(--at) / var(--n) * 100%); width: calc(100% / var(--n));
}}
.count-step b {{
  position: absolute; left: 50%; top: calc(30px + var(--y) * (100% - 60px));
  width: 8px; height: 8px; margin: -4px 0 0 -4px; border-radius: 50%;
  background: var(--text); box-shadow: 0 0 0 2px var(--surface); visibility: hidden;
}}
.count-step.hot b {{ visibility: visible; }}
/* An archetype's running count (#442) carries a ▽ on a step drawn at a bound (ADR
   0024), set at a fixed size over the stretched plot, and a key line over the plot
   where one is drawn. */
.count-data .count-bound {{
  position: absolute; transform: translate(-50%, -60%); font-size: 12px;
  line-height: 1; color: var(--text); pointer-events: none;
}}
.count-key {{
  display: flex; flex-wrap: wrap; align-items: center; gap: 0.3rem 1.1rem;
  margin-top: 0.6rem; font-size: 13px; color: var(--text-dim);
}}

/* An archetype's Share over time (#445), in the running count's frame: a column a
   quarter, four slots a year and each year an equal share of the plot, with a
   dashed rule where each later year starts. The scale is three lines (`--top`, half
   of it, 0%). A quarter of fewer than 50 decks is drawn in outline; one past the
   top is cut open at the plot's top, its two sides and no cap. A slot with no event
   draws nothing and says so. Under each year its share and decks, centred on its
   four slots. On a phone the columns carry no figure and the slots no label, and
   the year lines are the reading. Each line states its ink, since Gradio gives
   every element inside an HTML block the main one. */
.share-key {{
  display: flex; flex-wrap: wrap; align-items: center; gap: 0.3rem 1.1rem;
  margin-top: 0.6rem; font-size: 13px; color: var(--text-dim);
}}
.share-who {{ display: inline-flex; align-items: center; gap: 0.4rem; color: var(--text-dim); }}
.key-hollow {{
  display: inline-block; width: 10px; height: 12px; border-radius: 2px 2px 0 0;
  box-shadow: inset 0 0 0 1.5px var(--text-dim);
}}
.share-chart {{ padding-left: 4.4rem; margin-top: 0.9rem; }}
.share-plot {{
  position: relative; height: 220px;
  border-left: 1px solid var(--text-mute); border-bottom: 1px solid var(--text-mute);
}}
.share-data {{ position: absolute; inset: 24px 0 0 0; }}
.share-tick {{
  position: absolute; left: 0; right: 0; height: 0; border-top: 1px solid var(--border);
  font-style: normal; font-size: 12px; line-height: 0; color: var(--text-mute);
  font-variant-numeric: tabular-nums; text-indent: -4.4rem; white-space: nowrap;
}}
.share-tick:last-of-type {{ border-top-color: transparent; }}
.share-years {{ position: absolute; inset: 0; display: flex; }}
.share-year {{ flex: 1 1 0; min-width: 0; display: flex; padding: 0 0.5rem; }}
.share-year + .share-year {{ border-left: 1px dashed var(--border); }}
.share-q {{
  position: relative; flex: 1 1 0; min-width: 0; display: flex; align-items: flex-end;
  justify-content: center; gap: 2px; padding: 0 3px;
}}
/* A column's fill is its own layer, so the figure over it, a child of the column,
   sits on the card's ground and is measured there. */
.share-col {{
  position: relative; flex: 1 1 0; min-width: 0;
  height: calc(var(--share) / var(--top) * 100%); min-height: 2px;
}}
.share-col::before {{
  content: ""; position: absolute; inset: 0; background: var(--hue);
  border-radius: 2px 2px 0 0;
}}
.share-col.zero::before {{ background: var(--text-mute); opacity: 0.6; border-radius: 0; }}
/* The column whose value the box is saying (#447). */
.share-col.hot::before {{ filter: brightness(1.25); }}
.share-q.thin .share-col:not(.zero)::before {{
  background: transparent; box-shadow: inset 0 0 0 1.5px var(--hue);
}}
.share-q.thin .share-col.cut {{ height: calc(100% + 9px); }}
.share-q.thin .share-col.cut::before {{
  border-radius: 0; box-shadow: inset 1.5px 0 0 var(--hue), inset -1.5px 0 0 var(--hue);
}}
.share-col em {{
  position: absolute; left: 50%; bottom: calc(100% + 3px); transform: translateX(-50%);
  font-style: normal; font-size: 11px; line-height: 1; color: var(--text-dim);
  font-variant-numeric: tabular-nums; white-space: nowrap;
}}
.share-gone {{
  position: absolute; bottom: 6px; left: 50%; transform: translateX(-50%);
  font-size: 10px; line-height: 1.1; text-align: center; color: var(--text-mute);
}}
.share-qn {{
  position: absolute; top: calc(100% + 5px); left: 50%; transform: translateX(-50%);
  font-size: 11px; color: var(--text-mute);
}}
.share-ynames {{ display: flex; margin-top: 1.5rem; }}
.share-yname {{
  flex: 1 1 0; min-width: 0; display: flex; flex-wrap: wrap; justify-content: center;
  align-items: baseline; gap: 0 0.6rem; text-align: center; font-size: 13px;
  color: var(--text-dim); font-variant-numeric: tabular-nums;
}}
.share-yname b {{ flex: 1 0 100%; font-weight: 600; color: var(--text-dim); }}
.share-sofar {{ font-weight: 400; color: var(--text-mute); }}
.share-side {{ display: inline-flex; align-items: center; gap: 0.3rem; font-weight: 600; color: var(--text); }}
.share-n {{ font-weight: 400; color: var(--text-mute); }}
.share-of {{ font-size: 12px; color: var(--text-mute); }}
.share-chart.paired .share-of {{ flex: 1 0 100%; }}
.share-unit {{ color: var(--text-mute); }}
@media (max-width: 640px) {{
  .share-chart {{ padding-left: 2.6rem; }}
  .share-chart .fin-ytitle {{ margin-left: -2.6rem; }}
  .share-tick {{ text-indent: -2.6rem; }}
  .share-plot {{ height: 170px; }}
  .share-data {{ inset: 8px 0 0 0; }}
  .share-year {{ padding: 0 2px; }}
  .share-q {{ padding: 0 1px; gap: 1px; }}
  .share-col em, .share-qn, .share-gone {{ display: none; }}
  /* A cut column's height is not its share, so it says it on a phone too, with the
     desktop's headroom over the plot for it. */
  .share-q.thin .share-col.cut em {{ display: block; }}
  .share-data:has(.cut) {{ inset: 24px 0 0 0; }}
  .share-ynames {{ margin-top: 0.4rem; }}
  .share-yname {{ font-size: 12px; gap: 0 0.35rem; }}
  .share-of {{ flex: 1 0 100%; font-size: 11px; }}
  .share-sofar {{ font-size: 10px; }}
  .share-unit {{ display: none; }}
  /* A pair of cards (#447): its three shares one to a line, with no decks. */
  .share-chart.three .share-n {{ display: none; }}
  .share-chart.three .share-side {{ flex: 1 0 100%; justify-content: center; }}
}}

/* On a narrow screen the panel goes under the chart. */
@media (max-width: {PANEL_STACK_PX}px) {{
  .finishes {{ grid-template-columns: minmax(0, 1fr); gap: 1rem 0; }}
  .fin-panel {{
    border-left: 0; padding-left: 0; border-top: 1px solid var(--border);
    padding-top: 0.85rem;
  }}
  /* Room at the right for the ring round the newest dot, which is selected first
     and stands at the plot's edge: the block the card is set in cuts off what
     runs past it. */
  .fin-chart, .count-chart {{ padding-left: 3.9rem; padding-right: 10px; }}
  .fin-ytitle {{ margin-left: -3.9rem; }}
  .fin-plot {{ height: 220px; }}
  .count-plot {{ height: 160px; }}
  .fin-dot {{ --d: 9px; }}
}}

/* A pilot's Specialisation card (#419), under the Finishes card: the answer as a
   sentence with its figure a step larger, a quieter line on how wide the record
   is, then the strip and the table beside the box of broad classes. Under 900px
   the box goes under the table. Each line states its ink, since Gradio gives
   every element inside an HTML block the main one. */
.specialisation > .caption .figure {{ font-size: 1.15em; }}
.spec-breadth {{ font-size: 13px; line-height: 1.5; color: var(--text-mute); margin-top: 0.1rem; }}
.spec-split {{
  display: grid; grid-template-columns: minmax(0, 1fr) 20rem; gap: 0 1.5rem;
  margin-top: 1.1rem; align-items: start;
}}
/* The strip: the record cut by archetype, a segment as wide as its events (`--w`),
   in the Finishes chart's own hues (`--c`). A segment names itself where it has the
   room, in the ink that reads on its fill (`--ink`): the name is a flex item after
   an empty first one as tall as the strip, so when it no longer fits beside that
   one it drops to a second line, which the segment cuts off. A name is whole or
   not there, never cut short. */
.spec-strip {{ display: flex; gap: 2px; height: 34px; margin-bottom: 1rem; }}
.spec-seg {{
  flex: var(--w) 0 0; min-width: 3px; height: 34px; border-radius: 2px;
  background: var(--c); overflow: hidden; cursor: default; transition: opacity 0.12s;
  display: flex; flex-wrap: wrap; align-content: flex-start;
}}
.spec-seg b {{ flex: 0 0 0; width: 0; height: 34px; }}
.spec-seg span {{
  height: 34px; line-height: 34px; margin: 0 0.3rem 0 0.55rem; white-space: nowrap;
  font-size: 12px; font-weight: 650; color: var(--ink);
}}
/* The table, in the one table's styles: a row an archetype, the name with a swatch
   in its segment's colour, and one number a column, each column a set width so the
   name takes the rest. A row under three events is set smaller and dimmer. */
.spec-table {{ table-layout: fixed; }}
.spec-table th.num {{ width: 5rem; }}
.spec-table :is(th, td):first-child {{ padding-left: 0; }}
.spec-table tbody tr {{ cursor: default; }}
.spec-name {{ display: flex; align-items: baseline; gap: 0.5rem; min-width: 0; }}
.spec-name > span:last-child {{ min-width: 0; color: var(--text); }}
.spec-table tr.thin td {{ padding-top: 0.3rem; padding-bottom: 0.3rem; font-size: 13px; }}
.spec-table tr.thin td.num {{ color: var(--text-dim); }}
/* What the card's script sets (`specialisation_js`): a pointer over a segment or a
   row lights both and dims the rest of the strip, and every dot of another
   archetype in the chart above. A name with no page is in the muted ink, which
   misses AA on the lit row's well (4.23:1, design doc §2), so it steps up there. */
.spec-seg.off {{ opacity: 0.25; }}
.spec-table tr.on td {{ background: var(--surface-2); }}
.spec-table tr.on .no-page {{ color: var(--text-dim); }}
.fin-dot.dim {{ opacity: 0.14; }}
/* The broad classes, in a box of their own: the same question asked one level up.
   A bar for every class, as long as its share of the pilot's events (`--w`), then
   a pie of the three largest in the bars' own steps of violet (`--c`) and one grey
   slice for the rest. The pie is drawn on a disc of radius 1 and sized here. */
.spec-classes {{
  min-width: 0; border: 1px solid var(--border); border-radius: 10px;
  padding: 0.85rem 1rem 1rem;
}}
.spec-classes .panel-eyebrow {{ margin: 0 0 0.35rem; }}
.spec-classes .caption {{ font-size: 13px; margin-bottom: 0.85rem; }}
.spec-bars {{
  display: grid; grid-template-columns: auto minmax(0, 1fr) auto; gap: 0.5rem 0.7rem;
  align-items: center; font-size: 13px;
}}
/* A class's row is one mark (#448) that leaves its three cells on the grid. */
.spec-row {{ display: contents; }}
.spec-row > span {{ color: var(--text-dim); font-variant-numeric: tabular-nums; }}
.spec-row > span:nth-child(3) {{ text-align: right; }}
.spec-row > span i {{ font-style: normal; color: var(--text-mute); }}
.spec-bar {{ height: 10px; }}
.spec-bar i {{
  display: block; height: 100%; width: calc(var(--w) * 100%); min-width: 2px;
  border-radius: 2px; background: var(--c);
}}
.spec-pie {{ display: block; width: 100%; max-width: 18rem; margin: 0.9rem auto 0; }}
.spec-pie path {{ stroke: var(--surface); stroke-width: 0.03; stroke-linejoin: round; }}
.spec-pie line {{ stroke: var(--text-mute); stroke-width: 0.012; }}
.spec-pie text {{ font-size: 0.17px; fill: var(--text-dim); }}
@media (max-width: 899px) {{
  .spec-split {{ grid-template-columns: minmax(0, 1fr); gap: 1.25rem 0; }}
}}
/* On a phone the table keeps its five columns in the card's width: narrower
   numbers, so the name has the room. The one table's text is a step smaller
   there, so a row under three events is a step under that. */
@media (max-width: 640px) {{
  .spec-table th.num {{ width: 3.4rem; letter-spacing: 0.02em; }}
  .spec-table th.num:nth-child(3) {{ width: 3rem; }}
  .spec-table th.num:nth-child(5) {{ width: 2.8rem; }}
  .spec-table tr.thin td {{ font-size: 12px; }}
}}

/* A card's Usage card (#432): a table of the archetypes running the card beside
   the box of broad classes, in the Specialisation card's own split, box, bars and
   pie (above), so under 900px the box goes under the table. The table is the one
   table's, each number's column a set width so the name takes the rest. On a
   phone the class's column goes and the class is a line under the name (`.sub`),
   and each number's column is as wide as its heading needs with the arrow of the
   sorted one beside it (at 390px the three need 83, 58 and 52px and are given 90,
   62 and 56), which leaves the name 124px.
   Beside a bar its count is in the main ink, the figure the bar draws. */
.usage-table {{ table-layout: fixed; }}
.usage-table :is(th, td):first-child {{ padding-left: 0; }}
.usage-table th.num {{ width: 6.4rem; }}
.usage-table th.wide-only {{ width: 7.5rem; }}
/* A row's deck example (#430) is a column of its own where the table has room for
   it, and elsewhere the link is the last line under the name. With it the name's
   column is the table's width less 554px of set columns, so it keeps the 100px a
   phone gives it from a 760px window with the box under the table and from 1104px
   with the box beside it (measured), and the column shows from 776px to 899px and
   from 1120px. Its 8rem leave its heading 112px, for the 101px it needs on a Mac
   and the wider setting CI's Linux gives the same text. */
.usage-table th.example {{ width: 8rem; }}
.usage-table .sub-example {{ display: none; }}
@media (max-width: 775px), (min-width: 900px) and (max-width: 1119px) {{
  .usage-table .example {{ display: none; }}
  .usage-table .sub-example {{ display: block; font-size: 12px; }}
}}
.usage .spec-row > span:nth-child(3) {{ color: var(--text); }}
@media (max-width: 640px) {{
  .usage-table th.num {{ width: 3.9rem; letter-spacing: 0.02em; }}
  .usage-table th.num:nth-child(3) {{ width: 5.6rem; }}
  .usage-table th.num:nth-child(5) {{ width: 3.5rem; }}
}}

/* A card's Played with card (#436): a table of the cards the decks running it also
   run. Each count's column is as wide as its two-line heading, each share's and the
   difference's a step narrower, and the last column draws the row's two shares on
   one track from 0 to 100%, under the scale its heading writes: the share with the
   subject in the chart blue over the share without in the muted ink. Each count's
   heading wears a swatch of its bar's colour. On a phone the counts and the bars go
   (`.wide-only`), the count is a line under the name (`.sub`), and each share is
   headed for its side ("With it", "Without it"). */
.played .caption {{ margin-bottom: 0.2rem; }}
.played-table {{ margin-top: 0.7rem; }}
.played-table :is(th, td):first-child {{ padding-left: 0; }}
.played-table th.num {{ width: 5.2rem; }}
.played-table th.num.wide-only {{ width: 9.2rem; }}
.played-table th.wide-only button {{ white-space: normal; }}
.played-table .bar {{ width: 26%; padding-right: 0; vertical-align: middle; }}
.played-table .scale {{
  display: flex; justify-content: space-between; font-weight: 400; letter-spacing: 0;
  font-variant-numeric: tabular-nums; color: inherit;
}}
.played-table .scale span {{ color: inherit; }}
.both-bars {{
  display: grid; gap: 2px; padding: 2px 0; border-radius: 2px; background: var(--surface-2);
}}
.both-bars i {{
  display: block; height: 7px; width: calc(var(--w) * 100%); min-width: 2px;
  border-radius: 2px; background: {FIGURE_BLUE};
}}
.both-bars i.without, .played-table .swatch.without {{ background: var(--text-mute); }}
.played-table .swatch {{
  display: inline-block; width: 9px; height: 9px; border-radius: 2px; margin-right: 0.35rem;
  background: {FIGURE_BLUE};
}}
.played-table .short {{ display: none; }}
@media (max-width: 640px) {{
  .played-table .long {{ display: none; }}
  .played-table .short {{ display: inline; }}
  .played-table th.num {{ width: 4.3rem; letter-spacing: 0; white-space: normal; }}
  .played-table th.num:nth-child(6) {{ width: 5.4rem; }}
  .played-table th button {{ text-align: right; white-space: normal; }}
}}

/* The results stack wraps a view's insight cards and is toggled as a whole: hidden
   before a Draw (so the view opens as controls over empty ground, the guidance living
   in the control's help text, not a row of duplicated "nothing yet" cards), shown once
   a Draw fills it. It is a bare container: no surface of its own, so only the cards
   inside it read as objects. So is the view body round it, the group that holds one
   view's subject line and its results stack and is shown while that view is picked.

   Gradio 6 fills a group twice with the border colour, so the 1px gaps between its
   children read as dividers: on the group, and on an unclassed `.styler` inside it
   that `elem_classes` never reaches. Cleared on the group alone, the fill showed
   behind the subject line, between the cards and under the last one, and an empty
   view body drew its own edge as a 2px strip (issue #324). Held on the running page
   by `tests/test_explorer_page.py`. */
.view-body, .results-stack, .view-body > .styler, .results-stack > .styler {{
  background: transparent; border: 0; box-shadow: none; padding: 0;
}}

/* §13 control panel: the controls for a view read as one raised input surface, one
   step lighter than the cards below so it reads as more prominent, obviously the
   place to drive from.

   One row (#328). The panel was a stack of full-width rows, each control on a line
   of its own whatever its size: 334px tall on Cards, with a Draw 1,174px wide. Its
   controls now sit side by side on one line and wrap only where there is no room,
   which on a phone is one control per line (below).

   Gradio draws a group as two nested elements and lays the controls out in a
   `.styler` inside the second, wrapping each run of form controls in a `.form` of
   its own. The styler is the row. The forms are taken out of the layout so that
   every control is an item of that one row, whichever form Gradio put it in. */
.control-panel {{
  background: var(--surface-2); border: 1px solid var(--border);
  border-radius: 12px; padding: 0.6rem 1rem 0.8rem; margin-bottom: 1rem;
  /* Every field, chip and button in the row is this tall, so they share a top and a
     bottom edge. It is the height Gradio builds a dropdown's input at. */
  --control-size: 38px;
}}
/* Lined up on their tops, so every label is on one line whatever is under it. */
.control-panel .styler {{
  display: flex; flex-flow: row wrap; align-items: flex-start; gap: 0.6rem 1.25rem;
  background: transparent;
}}
/* Cleared as well as taken out of the layout: Gradio fills a form with the border
   colour, and though one that lays nothing out paints nothing, the acceptance
   pass reads a text's ground off its ancestors' fills and took that one for it. */
.control-panel .form {{ display: contents; background: transparent; }}
/* A control is its label over its field, with no surface, edge or inset of its own:
   the panel is the surface. Chips and buttons take the width of their words. */
.control-panel .block {{
  flex: 0 0 auto; width: auto; margin: 0; padding: 0; border: 0; border-radius: 0;
  background: transparent; box-shadow: none; overflow: visible;
}}
/* A label sits on the panel now, where it sat on its control's own darker surface.
   The muted ink every other label takes is 4.23 on the panel's well, under the 4.5
   of WCAG AA, so a label here takes the dim ink one step up, which is 7.2. */
.control-panel span[data-testid="block-info"] {{
  margin-bottom: 0.3rem; color: var(--text-dim);
}}
/* A chip: an option of a chip selector, or the one checkbox. The picked chip's fill,
   edge and ink are the theme's (`dark_theme`). */
.control-panel .block .wrap {{ gap: 0.4rem; }}
.control-panel fieldset.block label, .control-panel .checkbox-container {{
  box-sizing: border-box; height: var(--control-size); padding: 0 0.75rem;
  align-items: center;
}}
/* A chip selector's chips carry no radio mark. The mark costs 24px a chip. Measured
   at 1440 on the Cards co-occurrence view, the row with the most in it: with the
   marks the Card search is 222px beside View chips of 292px, so the subject's search
   is not the widest thing in its row, and the second card's search is on its 160px
   floor. Without them the two searches are 282px and 183px and the View chips 244px.
   The picked chip is told apart by its fill, its edge and its ink. The mark stays in
   the page for the keyboard and a screen reader, and the ring a focused mark would
   wear is drawn on its chip instead. */
.control-panel fieldset.block label input[type="radio"] {{
  position: absolute; width: 0; height: 0; margin: 0; opacity: 0;
}}
.control-panel fieldset.block label input[type="radio"] + span {{ margin-left: 0; }}
.control-panel fieldset.block label:has(input:focus-visible) {{
  outline: 2px solid var(--accent-bright); outline-offset: 2px;
}}
/* The checkbox is a chip of the same kind, with its box kept: a lone chip has no
   neighbours to be told apart from, so the box is what says it is on or off. */
.control-panel .checkbox-container {{
  display: flex; gap: 0.5rem; border: 1px solid var(--border); border-radius: var(--radius-sm);
  background: var(--surface); color: var(--text-dim); font-size: 14px;
}}
.control-panel .checkbox-container:has(input:checked) {{
  background: {_translucent("var(--accent)", 0.14)}; border-color: {_translucent("var(--accent)", 0.55)};
  color: var(--accent-bright);
}}
.control-panel .checkbox-container .label-text {{ color: inherit; font-size: inherit; margin: 0; }}
.control-panel button.primary {{
  flex: 0 0 auto; width: auto; min-width: 5.5rem; height: var(--control-size);
  padding: 0 1.1rem; font-size: 15px;
}}
/* The two controls with no label over them sit on the fields' line, not the labels'. */
.control-panel button.primary, .control-panel .block:has(> .checkbox-container) {{
  align-self: flex-end;
}}
/* A search takes the room that is left, and the subject's search (`.primary-control`,
   the control everything else in a tab hangs off) twice the share of any other, so
   it is the first and the widest thing in the row, and the row always runs out to
   the panel's far edge. That is what marks it primary.
   The class used to draw an accent edge down the field's left side and inset the
   field from it; the edge had not been drawn since the move to Gradio 6, which left
   the inset alone, and in a row the inset only put the first label off the panel's
   edge. A search's input is the app's one search field (`SEARCH`, below); the
   label sits on the panel. */
.gradio-container .control-panel .row.clearable {{
  flex: 1 1 12rem; width: auto; background: transparent; --clear-size: var(--control-size);
}}
.gradio-container .control-panel .row.clearable:has(.primary-control) {{ flex: 2 1 16rem; }}
/* The second pilot of a head-to-head is a subject as much as the first: the view
   needs both. While it is on show the two take even shares of the room, where the
   first was 448px beside 266px for the second. */
.gradio-container .control-panel:has(#second-pilot-search) .row.clearable {{
  flex: 1 1 12rem;
}}
.control-panel .row.clearable .block {{ flex: 1 1 0; min-width: 0; }}
/* A search is the row's height whether it holds a name or nothing: the field's
   floor is the row's height. */
.control-panel .row.clearable .wrap-inner {{
  box-sizing: border-box; min-height: var(--control-size);
  padding-top: 3px; padding-bottom: 3px;
}}
/* The clear button's tint is over the panel's well too, where its resting ink is
   4.29. It takes the bright accent, 5.5 there: the step up the picked chip already
   takes for the same reason (`dark_theme`). */
.gradio-container .control-panel .row.clearable .clear-btn {{
  margin: 0; color: var(--accent-bright);
}}
.control-panel input::placeholder {{ color: var(--text-dim); opacity: 1; }}

/* The examples a tab offers before a first pick (#328): a quiet line under the
   panel, each chip an unpicked chip of the panel's own, since taking one is a pick. */
.gradio-container .row.examples {{
  align-items: center; gap: 0.5rem; flex-wrap: wrap; margin: -0.25rem 0 1rem;
}}
.gradio-container .row.examples > * {{ flex: 0 0 auto; width: auto; min-width: 0; }}
.gradio-container .row.examples .example-chip {{
  padding: 0.3rem 0.7rem; border: 1px solid var(--border); border-radius: 8px;
  background: var(--surface); color: var(--text-dim); box-shadow: none;
  font-size: 14px; font-weight: 400;
  transition: color 120ms ease, border-color 120ms ease, background 120ms ease;
}}
.gradio-container .row.examples .example-chip:hover {{
  background: {_translucent("var(--accent)", 0.08)}; border-color: {_translucent("var(--accent)", 0.55)};
  color: var(--accent-bright);
}}

/* A data control and its clear (×) button read as one field: the button on the input's
   own baseline (bottom-aligned, since the label and any help text push the input down),
   carrying a quiet accent square of its own.

   Every rule here is anchored on `.gradio-container .row.clearable` on purpose. Gradio's
   own row and button rules are class-scoped (`.stretch`, `.secondary`) and load after
   this stylesheet, so a plain `.clearable` selector ties on specificity and loses on
   order: the button would keep its variant surface and stretch to the row's full height.
   Out-specifying is what makes these rules land, not an accident of nesting.

   The row also carries the field's surface. Gradio paints that surface on the block it
   wraps a dropdown in, and that block stops at the field's edge, so the strip the button
   sits in showed the lighter control-panel surface behind it: a pale full-height slab
   beside every control, which reads as the button and is not. */
.gradio-container .row.clearable {{
  align-items: flex-end; gap: 0.4rem; flex-wrap: nowrap;
  background: var(--surface); border-radius: 8px;
  /* The button is square and exactly as tall as the input beside it, so the two share a
     top and a bottom edge. Gradio builds that input as `--spacing-md` of padding above
     and below a single line: 4px of input margin around ~17px of 14px text. */
  --clear-size: 37px;
}}
/* Descendant rather than child: Gradio wraps a dropdown in a `.form` div of its own and
   is free to wrap the button too, so a `>` here would depend on a nesting it does not
   promise. The field keeps its width; only the button shrinks. */
.gradio-container .row.clearable .clear-btn {{
  flex: 0 0 auto; align-self: flex-end; min-width: 0;
  /* Level with the input, not with the field's whole block: the label and any help text
     sit above the input, and `--spacing-xl` is the block's own bottom padding, so the
     button's lower edge lands on the input's rather than below it. Square and the same
     height, so the two read as one field, and Gradio's button centres the glyph in it.
     `border-box` so the declared size is the outer edge the eye lines up, borders in. */
  box-sizing: border-box; width: var(--clear-size); height: var(--clear-size);
  /* And inset from the panel's edge by the same amount every field is: Gradio wraps a
     field in a block padded by `--block-padding`, whose horizontal half holds the input
     clear of the panel wall. The button is bare, so without this its right edge overhung
     every input box in the panel by those 12px, which reads as the button sitting too
     far right rather than as the column of fields it belongs to. */
  margin-bottom: var(--spacing-xl); margin-right: calc(var(--spacing-xl) + 2px);
  padding: 0;
  /* Its own quiet accent square, so the one control in the panel that undoes something
     is visible as a control rather than as a glyph floating beside the field. The
     resting state is the hover state at lower strength, so hovering brightens what is
     already there instead of introducing a box that was not there a moment ago. */
  background: {_translucent("var(--accent)", 0.10)}; box-shadow: none;
  border: 1px solid {_translucent("var(--accent)", 0.30)}; border-radius: 8px;
  color: var(--accent); font-weight: 400; line-height: 1;
  transition: color 120ms ease, border-color 120ms ease, background 120ms ease;
  /* The label ("Clear") is the button's accessible name and must stay in the DOM;
     zeroing the type collapses it without hiding it from the accessibility tree, the
     way `display: none` would. The glyph is drawn beside it at its own size. */
  font-size: 0;
}}
.gradio-container .row.clearable .clear-btn::before {{
  content: "\\00d7"; font-size: 20px; line-height: 1;
}}
.gradio-container .row.clearable .clear-btn:hover {{
  background: {_translucent("var(--accent)", 0.22)}; border-color: var(--accent);
  color: var(--accent-bright); transform: none;
}}

/* The subject stated once for a whole result set (§14), above the cards: named at a
   title's weight so it reads as the heading of the answer, not another control label. */
.subject-line {{
  font-family: {FONT_STACK}; font-size: 18px; font-weight: 600; color: var(--text-dim);
  margin: 0.25rem 0 1rem;
}}
.subject-line .subject-name {{ color: var(--text); }}

/* The phone floor (#327). Of a 390px screen a chart's plot area had 217px: the page
   kept 32px a side, a card 21px more, and the axis labels the rest. The page's margin
   is halved and a card's inset cut to 12px, which is 48px back to the chart. The
   control panel is inset as the cards are, so their contents stay on one edge. After
   the card and panel rules above, which these outrank by order alone. */
@media (max-width: 640px) {{
  .gradio-container .app {{ padding-left: 16px; padding-right: 16px; }}
  .insight-card {{ padding: 0.75rem 0.75rem 1rem; }}
  .control-panel {{ padding: 0.5rem 0.75rem 0.75rem; }}
  /* The row stacks (#328): one control under another, each the width of the panel. */
  .control-panel .styler {{ flex-flow: column nowrap; align-items: stretch; }}
  .gradio-container .control-panel .row.clearable,
  .gradio-container .control-panel .row.clearable:has(.primary-control),
  .gradio-container .control-panel:has(#second-pilot-search) .row.clearable {{
    flex: 0 0 auto;
  }}
  .control-panel button.primary, .control-panel .block:has(> .checkbox-container) {{
    align-self: stretch;
  }}
  /* The strip scrolls sideways here, and a tab cut at its edge is what says so
     (#172). A tab kept Gradio's own 16px a side to put a label under that edge:
     with the pilots' two tabs second and third (#394) it fell through "Metagame",
     19.7px in at 390px (13px on Linux), and at 375, 412 and 430px too. Until
     then a tab took 9px a side here (#346), which in this order leaves the edge
     at 390px in the gap after "Metagame". Inter (#456) sets the labels wider, and
     at 16px a side the edge fell 8.9px into "Metagame" at 390px and in the gap
     before it at 375px; at 14px it is 7.9, 22.9, 44.9 and 62.9px in at 375, 390,
     412 and 430px. "Players" for "Pilots" (#464) set the labels wider again, and
     at 14px the edge fell in the gap before "Metagame" at 360 and 375px.

     No one padding cuts a tab at every width, so a tab's padding follows the
     screen's (#470). Seven paddings stand before the "Metagame" label, so each
     pixel of screen is a seventh of one: the label then starts the same 27.5px
     short of the strip's edge at every width from 358px, where a tab has 7px a
     side, to 407px, where it has the 14px it keeps from there up. The 309px is
     that 27.5px, the page's two 16px margins and the 249.5px the three labels
     before it take in Inter in Chromium on macOS. */
  .gradio-container .tabs > .tab-wrapper > .tab-container[role="tablist"] > button {{
    padding-left: clamp(7px, calc((100vw - 309px) / 7), 14px);
    padding-right: clamp(7px, calc((100vw - 309px) / 7), 14px);
    /* The shortest label, "FAQ", stays a finger wide at the least padding. */
    min-width: 44px;
  }}
}}

/* Quiet quality floor (§ quality): a visible keyboard focus ring on the accent, and
   motion stilled for readers who ask for it. */
:focus-visible {{ outline: 2px solid var(--accent-bright); outline-offset: 2px; }}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    animation-duration: 0.01ms !important; transition-duration: 0.01ms !important;
    scroll-behavior: auto !important;
  }}
}}

/* Retire the default-Gradio footer ("Built with Gradio / Use via API / Settings"),
   one of #132's observed default-furniture tells (#115). */
footer {{ display: none !important; }}

/* Every tab reachable at phone width (#172), the same kind of override one more level
   down. Gradio renders the tab strip twice: a `visually-hidden` mirror it measures, and
   the real `role="tablist"` it paints. Its overflow pass walks the MIRROR's buttons and
   slices everything past the container's width into a "..." menu, and the seven tabs
   need 607px against 326px of container at 390px, so four of them go behind that menu.
   Worse, when a hidden tab is the selected one, no button on the real strip carries
   `.selected` or `aria-selected`: four of seven tabs show no "you are here" on the
   device most of the reading happens on. Giving the mirror's buttons no width leaves the
   pass with nothing overflowing, so the menu hides itself and all seven render on the
   real strip. No width, because Gradio 6 decides the slice by summing those buttons'
   widths. Gradio 5 asked where each one's right edge fell, and a mirror left to wrap was
   the answer to that; on Gradio 6 it sliced five tabs away with every stylesheet test
   green (#307), so what holds this now is a measurement of the running page
   (`tests/test_page_style.py`). Gradio 6 also offers `overflow_behavior="wrap"` on the
   tabs themselves, which is the wrapping measured and turned down in the next paragraph.

   The real strip then scrolls sideways rather than wrapping, measured both ways: wrapping
   the visible strip costs 39px off the top of every phone page for a ragged three-row
   block of chrome, and needs a media query to keep it off desktop. Scrolling costs
   nothing at any width (the first `.t-lede` stays at 210.1 on phone and 167.6 on desktop,
   and at 1440 scrollWidth equals clientWidth at 1216, so no scroll region exists there at
   all). The hairline is taken off Gradio's absolutely-positioned `::after`, which would
   scroll out from under the buttons with them. It sat on the strip's own border box
   until #327, and is now the header row's, drawn by the page's column (above).

   Every selector here is (0,4,1) or higher out of necessity, the trap the clearable row
   documents above: this stylesheet is emitted BEFORE Gradio's bundle and its own tab
   rules are (0,3,0), so anything at or below that ties and loses on order. None of them
   names the `svelte-` hash, deliberately, so a Gradio upgrade that rehashes cannot
   silently drop them. */
.gradio-container .tabs > .tab-wrapper > .tab-container.visually-hidden > button {{
  width: 0; min-width: 0; padding: 0; border: 0; overflow: hidden;
}}
.gradio-container .tabs > .tab-wrapper > .tab-container[role="tablist"] {{
  overflow-x: auto; overflow-y: hidden; scrollbar-width: none; height: auto;
}}
.gradio-container .tabs > .tab-wrapper > .tab-container[role="tablist"]::after {{ content: none; }}
.gradio-container .tabs > .tab-wrapper > .tab-container[role="tablist"]::-webkit-scrollbar {{ display: none; }}
.gradio-container .tabs > .tab-wrapper > .tab-container[role="tablist"] > button {{
  flex: 0 0 auto; height: {TAB_PX}px;
}}

/* The app's own credit surface in place of that footer (#115): coverage, the build
   snapshot, and who to reach, set apart from the tabs by a hairline and centred as a
   page footer. The coverage counts read a step up from the caption below them, the
   figures themselves in the primary ink so the numbers land first. The repo /
   7phstats / licence links this also carried were dropped at the maintainer's request
   during an app walkthrough, re-confirmed against #85's criterion 13 on 2026-07-26:
   no link, no credit, no licence in the app. That credit lives in `README.md` alone. */
.provenance {{
  border-top: 1px solid var(--border); margin-top: 2.5rem; padding-top: 1.25rem;
  text-align: center;
}}
.provenance .coverage {{
  font-size: 14px; color: var(--text-dim); margin-bottom: 0.4rem;
}}
.provenance .coverage b {{ color: var(--text); font-weight: 650; }}
.provenance .t-caption {{ color: var(--text-mute); }}

/* The Community page (#346, `graph7ph.community`): the landing page. The title and
   one line over a pilot search (#463), six figures in a panel, three cards of
   hand-drawn charts, and a doorway to each content tab. The cards, their titles and
   their captions are the app's own (§12, the caption rule); what is set here is
   what only this page has.

   Every element states its own colour: Gradio colours everything inside an HTML
   block (`.prose *`), so one left to inherit takes the main ink. A paragraph is
   named with the page as well, or the body rule (`.prose p`) outranks it and gives
   it the body's ink and measure. A hue arrives on the element as `--k`, since
   which hue is the graph's to say (`render`). */
.community {{ padding-top: 0; }}
/* The head (#463, the look picked on #462): the title and one line, centred over
   the pilot search, the three no wider than 720px. The title is the site's landing
   title, a step over what it was (34px). */
.cm-intro {{ max-width: 720px; margin: 3.5rem auto 0; text-align: center; }}
.cm-intro .page-name {{ font-size: 44px; line-height: 1.1; text-wrap: balance; }}
.cm-intro p.cm-finds {{
  font-size: 17px; line-height: 1.5; color: var(--text-dim);
  margin: 0.6rem auto 0.4rem; max-width: none;
}}
/* The search is the app's own search, drawn as the page's first control: no block
   round it, a field 60px tall with the accent's edge, and no arrow, since it is
   typed into and holds nothing once a name is picked. */
.gradio-container #find-a-pilot {{
  max-width: 720px; margin: 0 auto; padding: 0; border: 0; background: transparent;
  overflow: visible;
}}
/* Gradio sets a lone field in a `.form` of its own, filled with the border colour
   and clipped: the fill showed as a band across the page. */
.gradio-container .form:has(> #find-a-pilot) {{
  background: transparent; border: 0; overflow: visible;
}}
#find-a-pilot .wrap-inner {{ min-height: 60px; padding: 0 20px; }}
#find-a-pilot input {{ font-size: 18px; }}
/* Every search in the app is one field: the surface, the accent's edge, a 10px
   corner and a magnifier, with no arrow, since it is typed into. A field being
   typed into takes a heavier, brighter edge and no ring outside it: the frame is
   already the emphasis, and a ring was cut off by the panel round the field. Only
   the size is a page's own. The three kinds: the Community search, the
   leaderboard's finder, and a search with a clear button beside it. */
.gradio-container :is(#find-a-pilot, #find-players, .row.clearable) .container > .wrap {{
  background: var(--surface); border-radius: 10px;
  box-shadow: inset 0 0 0 1.5px var(--accent);
}}
.gradio-container :is(#find-a-pilot, #find-players, .row.clearable) .container > .wrap:focus-within {{
  outline: none; box-shadow: inset 0 0 0 2px var(--accent-bright);
}}
.gradio-container :is(#find-a-pilot, #find-players, .row.clearable) .wrap-inner {{
  box-sizing: border-box; align-items: center; gap: 0.6rem;
}}
.gradio-container :is(#find-a-pilot, #find-players, .row.clearable) .wrap-inner::before {{
  content: ""; flex: none; width: 18px; height: 18px; background: var(--accent);
  -webkit-mask: {_MAGNIFIER} center / contain no-repeat;
  mask: {_MAGNIFIER} center / contain no-repeat;
}}
/* A line too long for a narrow field ends in an ellipsis, not mid-letter. */
.gradio-container :is(#find-a-pilot, #find-players, .row.clearable) input {{
  color: var(--text); outline: none; text-overflow: ellipsis;
}}
.gradio-container :is(#find-a-pilot, #find-players, .row.clearable) input::placeholder {{
  color: var(--text-dim); opacity: 1;
}}
.gradio-container :is(#find-a-pilot, #find-players, .row.clearable) .icon-wrap {{ display: none; }}
/* The leaderboard's finder is the tab's one control, so it stands alone above the
   standings: no panel round it, and its label kept for a screen reader only, since
   the field says what it searches and how many it holds. */
.gradio-container .control-panel:has(#find-players) {{
  background: transparent; border: 0; padding: 0;
}}
.gradio-container .control-panel #find-players {{ max-width: 40rem; overflow: visible; }}
/* Its width is a share of a row. On a phone the panel is a column, where a flex
   basis would be a height. */
@media (min-width: 641px) {{ .control-panel #find-players {{ flex: 0 1 40rem; }} }}
#find-players span[data-testid="block-info"] {{
  position: absolute; width: 1px; height: 1px; margin: 0; overflow: hidden;
  clip-path: inset(50%);
}}
#find-players .wrap-inner {{ min-height: 50px; padding: 4px 16px; }}
#find-players input {{ font-size: 16px; }}
/* A name with no match says so where the names would be listed. */
#find-a-pilot .option-list:not(:has([role=option]))::after {{
  content: "No player on record by that name."; display: block;
  padding: 0.75rem 24px; font-size: 15px; color: var(--text-dim);
}}
/* Six figures in one panel (#465): a card as wide as the cards under it, in six
   cells parted by hairlines. Each cell is centred: the figure, its name, then the
   newest year's. The edges are named with the page, since Gradio takes the width
   off every edge inside an HTML block. */
.community .cm-figures {{
  display: grid; grid-template-columns: repeat(6, minmax(0, 1fr));
  margin: 2rem 0 0.85rem; padding: 1.4rem 0 1.3rem;
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
  font-variant-numeric: tabular-nums;
}}
.cm-fig {{ min-width: 0; padding: 0 1.25rem; text-align: center; }}
.community .cm-fig + .cm-fig {{ border-left: 1px solid var(--border); }}
.cm-value {{
  font-size: 34px; font-weight: 600; line-height: 1.1; letter-spacing: -0.02em;
  color: var(--text);
}}
.cm-label {{
  font-size: 15px; font-weight: 500; line-height: 1.4; color: var(--text-dim);
  margin-top: 0.3rem;
}}
.cm-beneath, .community .cm-source {{ font-size: 13px; line-height: 1.5; color: var(--text-mute); }}
.community .cm-source {{ margin: 0 0 1.75rem; max-width: none; }}

.cm-card .caption {{ margin-top: 0.15rem; }}
.cm-plot {{ margin-top: 1.1rem; }}
.cm-plot svg {{ display: block; overflow: visible; }}
.cm-plot text {{
  font-family: {FONT_STACK}; font-size: 12px; fill: var(--text-mute);
  font-variant-numeric: tabular-nums;
}}
.cm-plot text.cm-ink {{ fill: var(--text); font-weight: 600; font-size: 13px; }}
/* A dot's own number, on the dot, in whichever ink reads better on the event green
   (`ink_on`). In the dark palette that is white and not the main ink, which is 4.25
   to 1 on the green at a size that needs 4.5: white is 4.95. */
.cm-plot text.cm-on {{ fill: {ink_on(palette.KIND_COLOURS['Event'])}; font-weight: 600; font-size: 11px; pointer-events: none; }}
.cm-grid {{ stroke: var(--border); stroke-width: 1; }}
/* A dot: solid where the event is a major, a ring where it is not, and edged in
   the main ink while it is the one speaking. */
.cm-event {{ fill: var(--k); }}
.cm-event:not(.cm-major) {{ fill-opacity: 0.28; stroke: var(--k); stroke-width: 1.2; }}
.cm-event.cm-hot {{ stroke: var(--text); stroke-width: 1.5; }}
.cm-hair {{ stroke: var(--text-mute); stroke-width: 1; }}
.cm-month.cm-hot {{ filter: brightness(1.4); }}
.cm-sub {{ line-height: 1; margin: 1.4rem 0 0.5rem; }}
.cm-pair .cm-plot {{ margin-top: 0; }}

.cm-key {{
  display: flex; flex-wrap: wrap; gap: 6px 18px; margin-top: 0.9rem;
  font-size: 13px; line-height: 1.5; color: var(--text-dim);
}}
.cm-key span {{ color: var(--text-dim); }}
.cm-key i {{
  display: inline-block; width: 10px; height: 10px; border-radius: 50%;
  margin-right: 7px; vertical-align: -1px; background: var(--k);
}}
.cm-key i.cm-square {{ border-radius: 2px; }}
/* An event that is no major: a ring, as its dot is. */
.cm-key i.cm-ring {{
  background: color-mix(in srgb, var(--k) 28%, transparent);
  box-shadow: inset 0 0 0 1.2px var(--k);
}}

/* A bar per year. Its length is the year's share of the fullest year's, less the
   room the total takes at its end, and each part's is its pilots'. */
.cm-years {{ display: grid; gap: 12px; margin-top: 1.25rem; }}
.cm-row {{ display: grid; grid-template-columns: 76px minmax(0, 1fr); align-items: center; gap: 12px; }}
.cm-year {{ font-size: 14px; font-weight: 600; line-height: 1.2; color: var(--text); }}
.cm-year small {{ display: block; font-size: 12px; font-weight: 400; color: var(--text-mute); }}
.cm-track {{ display: flex; align-items: center; gap: 10px; min-width: 0; }}
.cm-bar {{
  display: flex; gap: 2px; height: 28px; min-width: 0;
  flex: 0 1 calc((100% - 56px) * var(--share));
}}
.cm-seg {{
  min-width: 3px; border-radius: 4px; background: var(--k); padding-left: 8px;
  font-size: 13px; font-weight: 600; line-height: 28px; white-space: nowrap;
}}
.cm-seg span {{ color: inherit; }}
/* A part too short for its number keeps the number for the hover. */
.cm-seg.cm-tight span {{ visibility: hidden; }}
.cm-seg:hover, .cm-seg:focus-visible {{ filter: brightness(1.12); }}
.cm-seg:focus-visible {{ outline: 2px solid var(--accent-bright); outline-offset: 2px; }}
.cm-total {{ font-size: 14px; font-weight: 600; line-height: 1; color: var(--text); }}
.community .cm-note {{
  font-size: 15px; line-height: 1.6; color: var(--text-dim); margin: 1.25rem 0 0; max-width: none;
}}
.community .cm-note b {{ color: var(--text); font-weight: 600; }}

/* The doorways: a tab's name and what it answers, the whole box the link. */
.cm-doors {{ display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 1rem; margin-top: 0.5rem; }}
.cm-doors a.cm-door {{
  position: relative; display: block; padding: 1.2rem 1.4rem; text-decoration: none;
  text-align: left;
  background: var(--surface); border: 1px solid var(--border); border-radius: 12px;
  transition: border-color 0.15s, background 0.15s;
}}
.cm-doors a.cm-door:hover {{ border-color: var(--accent); background: var(--surface-2); }}
.cm-door h3 {{
  font-family: {FONT_STACK}; font-size: 20px; font-weight: 600; line-height: 1.25;
  color: var(--text); margin: 0 0 0.35rem; padding: 0 1.5rem 0 0;
}}
.community .cm-door p {{
  font-size: 14px; line-height: 1.5; color: var(--text-dim); margin: 0; max-width: none;
}}
.cm-arrow {{
  position: absolute; top: 1.1rem; right: 1.25rem; color: var(--text-mute);
  transition: color 0.15s, transform 0.15s;
}}
.cm-door:hover .cm-arrow {{ color: var(--accent-bright); transform: translateX(3px); }}

/* What a mark says under the pointer, a finger or the keyboard's focus. */
.cm-tip {{
  position: fixed; z-index: 20; display: none; pointer-events: none; max-width: 240px;
  white-space: pre-line;
  padding: 8px 11px; border-radius: 8px; background: var(--surface-2);
  border: 1px solid var(--border); box-shadow: 0 8px 24px var(--shadow);
  font-size: 13px; line-height: 1.4; color: var(--text-dim);
  font-variant-numeric: tabular-nums;
}}
.cm-tip b {{ display: block; font-size: 14px; font-weight: 600; color: var(--text); }}

@media (min-width: 641px) and (max-width: 1000px) {{
  .community .cm-figures {{ grid-template-columns: repeat(3, minmax(0, 1fr)); row-gap: 1.4rem; }}
  .community .cm-fig:nth-child(3n + 1) {{ border-left: 0; }}
}}
@media (max-width: 900px) {{
  .cm-doors {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
}}
@media (max-width: 640px) {{
  .cm-intro {{ margin-top: 2rem; }}
  .cm-intro .page-name {{ font-size: 31px; }}
  #find-a-pilot .wrap-inner {{ min-height: 54px; padding: 0 14px; }}
  #find-a-pilot input {{ font-size: 17px; }}
  /* At the size of a panel's search, so the finder's whole line (what it searches,
     and the limit) fits a 390px phone. */
  #find-players .wrap-inner {{ padding: 4px 12px; }}
  #find-players input {{ font-size: 14px; }}
  #find-a-pilot .option-list:not(:has([role=option]))::after {{ padding: 0.75rem 18px; }}
  .community .cm-figures {{
    grid-template-columns: repeat(2, minmax(0, 1fr)); row-gap: 1.2rem;
    margin-top: 1.25rem; padding: 1.1rem 0;
  }}
  .cm-fig {{ padding: 0 0.6rem; }}
  .community .cm-fig:nth-child(odd) {{ border-left: 0; }}
  .cm-value {{ font-size: 26px; }}
  .cm-row {{ grid-template-columns: 52px minmax(0, 1fr); gap: 8px; }}
  .cm-doors {{ gap: 0.6rem; }}
  .cm-doors a.cm-door {{ padding: 1rem; }}
  .cm-door h3 {{ font-size: 18px; }}
}}

}}
"""


def dark_theme():
    """A Gradio theme that binds the chrome to the tokens, in both of Gradio's modes.

    Every colour var points at a ``--token`` (defined by :func:`build_css`), so the
    tokens stay the single source and the palette on the page is the one painted;
    Gradio's light and dark variants are set to the same tokens, so its mode decides
    only which of its own component rules apply, and the head's script holds that to
    the palette (``theme_head``, issue #451). The name is the one it had when the app
    was dark only.
    """
    import gradio as gr

    # The one stack is Gradio's own `--font` and `--font-mono` too: its defaults are
    # IBM Plex Sans and Mono, whose files a visit fetched though no text was set in
    # them (#456). A string is passed through as written, so the stack is not quoted.
    return gr.themes.Base(font=FONT_STACK, font_mono=FONT_STACK).set(
        body_background_fill="var(--bg)", body_background_fill_dark="var(--bg)",
        background_fill_primary="var(--surface)", background_fill_primary_dark="var(--surface)",
        background_fill_secondary="var(--surface-2)", background_fill_secondary_dark="var(--surface-2)",
        block_background_fill="var(--surface)", block_background_fill_dark="var(--surface)",
        border_color_primary="var(--border)", border_color_primary_dark="var(--border)",
        block_border_color="var(--border)", block_border_color_dark="var(--border)",
        body_text_color="var(--text)", body_text_color_dark="var(--text)",
        body_text_color_subdued="var(--text-mute)", body_text_color_subdued_dark="var(--text-mute)",
        body_text_size="15px",
        block_label_text_color="var(--text-mute)", block_label_text_color_dark="var(--text-mute)",
        block_title_text_color="var(--text-mute)", block_title_text_color_dark="var(--text-mute)",
        block_label_text_size="12px", block_title_text_size="12px",
        block_label_text_weight="600", block_title_text_weight="600",
        input_background_fill="var(--surface-2)", input_background_fill_dark="var(--surface-2)",
        input_border_color="var(--border)", input_border_color_dark="var(--border)",
        panel_background_fill="var(--surface)", panel_background_fill_dark="var(--surface)",
        panel_border_color="var(--border)", panel_border_color_dark="var(--border)",
        link_text_color="var(--accent-bright)", link_text_color_dark="var(--accent-bright)",
        link_text_color_hover="var(--accent-bright)", link_text_color_hover_dark="var(--accent-bright)",
        link_text_color_active="var(--accent-bright)", link_text_color_active_dark="var(--accent-bright)",
        link_text_color_visited="var(--accent-bright)", link_text_color_visited_dark="var(--accent-bright)",
        button_primary_background_fill="var(--accent)", button_primary_background_fill_dark="var(--accent)",
        button_primary_background_fill_hover="var(--accent-bright)",
        button_primary_background_fill_hover_dark="var(--accent-bright)",
        button_primary_border_color="var(--accent)", button_primary_border_color_dark="var(--accent)",
        button_primary_text_color="var(--bg)", button_primary_text_color_dark="var(--bg)",
        # Gradio's own accent (`*primary_500`, #3b82f6) onto the app's on-surface accent.
        # This one kwarg carries the selected tab's ink, the 2px `::after` bar under it
        # (the largest blue object on the page, and one the #118 text-node audit never
        # counted because it is not text), the "..." dots, the radio mark and the checkbox
        # tick, since `checkbox_background_color_selected` and both accent border colours
        # default to `*color_accent`. `--accent-bright` rather than `--accent` on
        # measurement, not taste: `--accent` was built and measured and it drops the
        # selected chip's label to 4.40 on its own composited ground, a new WCAG AA
        # failure and the only one either candidate produced, where `--accent-bright`
        # gives 7.27 on the ground and 5.64 on the chip. It is also how this codebase
        # already splits the two: `--accent` is a fill or an edge, `--accent-bright` is
        # ink on a surface (#163 made the same call for the range slider, which wore the
        # accent until #366).
        color_accent="var(--accent-bright)",
        # The radio/checkbox chip, redesigned in the same change because the accent is
        # what was holding it up. Gradio chains `..._fill_selected` straight back to
        # `checkbox_label_background_fill` and takes its border width from the input's,
        # which is 0px here, so a picked chip and an unpicked one were byte-identical
        # (all three of Top 25% / Top 50% / Top 75% measured bg rgb(82,82,91), ink
        # rgb(242,237,230), border 0px) and the blue dot was the only cue that one was
        # picked: retiring the blue alone would have left the control with no selected
        # state. So a picked chip takes the quiet accent square `.clear-btn` already
        # establishes in `build_css` (and `_faq_tag_tints` one hue over) and reads as the
        # same kind of object, on a hairline-bordered well when it is not picked. Its ink
        # is the bright accent where `.clear-btn` rests on `--accent`, because `--accent`
        # measures 4.40 on the chip's tinted ground, under AA, against 5.64 for the bright
        # one: the same accent, one step up in strength. `--text-mute` is used nowhere
        # here on purpose (3.83 on the chip, 3.32 on `--surface-2`, which §2 already rules
        # out).
        checkbox_label_background_fill="var(--surface)",
        checkbox_label_background_fill_dark="var(--surface)",
        checkbox_label_background_fill_hover=_translucent("var(--accent)", 0.08),
        checkbox_label_background_fill_hover_dark=_translucent("var(--accent)", 0.08),
        checkbox_label_background_fill_selected=_translucent("var(--accent)", 0.14),
        checkbox_label_background_fill_selected_dark=_translucent("var(--accent)", 0.14),
        checkbox_label_border_width="1px", checkbox_label_border_width_dark="1px",
        checkbox_label_border_color="var(--border)", checkbox_label_border_color_dark="var(--border)",
        checkbox_label_border_color_selected=_translucent("var(--accent)", 0.55),
        checkbox_label_border_color_selected_dark=_translucent("var(--accent)", 0.55),
        checkbox_label_text_color="var(--text-dim)", checkbox_label_text_color_dark="var(--text-dim)",
        checkbox_label_text_color_selected="var(--accent-bright)",
        checkbox_label_text_color_selected_dark="var(--accent-bright)",
        checkbox_background_color="var(--surface-2)", checkbox_background_color_dark="var(--surface-2)",
        # The one place the accent above must not reach. Gradio draws the picked radio
        # dot and the checkbox tick as a hardcoded `#fff` glyph on this fill, and white
        # on `--accent-bright` is 2.59, under the 3:1 WCAG 1.4.11 asks of a non-text
        # control: worse than the Gradio blue being retired (3.68), which is the one
        # way this change could have gone backwards. `--accent` gives 3.32 and passes,
        # and it is the same split the comment above draws: this is a fill, not ink.
        # The #118 audit walks text nodes, so it cannot see a glyph like this one.
        checkbox_background_color_selected="var(--accent)",
        checkbox_background_color_selected_dark="var(--accent)",
        checkbox_border_color="var(--border)", checkbox_border_color_dark="var(--border)",
        # The neighbouring zincs, each one component away from being painted: a secondary
        # or a stop button, an accent border, a stat panel. Bound here rather than left to
        # be discovered, since `--button-secondary-*` is also what the chip fill chained
        # to and what `--button-cancel-*` chains to in turn, so the stop button follows
        # from these three with no kwargs of its own. `stat_background_fill` reads the
        # primary ramp rather than `*color_accent`, so the accent above does not carry it.
        button_secondary_background_fill="var(--surface-2)", button_secondary_background_fill_dark="var(--surface-2)",
        button_secondary_background_fill_hover="var(--surface)", button_secondary_background_fill_hover_dark="var(--surface)",
        button_secondary_border_color="var(--border)", button_secondary_border_color_dark="var(--border)",
        button_secondary_text_color="var(--text)", button_secondary_text_color_dark="var(--text)",
        border_color_accent="var(--accent)", border_color_accent_dark="var(--accent)",
        stat_background_fill="var(--accent)", stat_background_fill_dark="var(--accent)",
    )


# The share surface (issue #115). Fixed copy, so the preview a link unfurls reads as
# something the project chose rather than Gradio's default furniture. The URL is the
# custom domain the README points people to, not the Space it runs on: the Space is
# protected, so its Hub page answers only to its owner and would unfurl as nothing.
_APP_TITLE = "7 Point Highlander Graph"
_APP_DESCRIPTION = (
    "An interactive knowledge graph of the Australian 7 Point Highlander metagame: "
    "events, players, decks, and cards, for exploration and analytics."
)
_APP_URL = "https://www.7phgraph.com"

# The name in the browser tab and the page's header, shorter than the share card's
# because a tab strip truncates hard (the reasoning is at ``gr.Blocks`` in ``app``).
# Held here so the title the page is served with, the one its script sets and the
# one in the header are the same words.
TAB_TITLE = "7PH Graph"

# The switch between the two palettes at the end of the header (issue #451): the
# portfolio's sun and moon. Both are drawn and the stylesheet shows one, the sun while
# the page is dark and the moon while it is light, so the markup is the same in either
# palette and the server need not know which the reader has. The head's script
# answers the press (``theme_head``).
_ICON = ("<svg class='{}' viewBox='0 0 24 24' fill='none' stroke='currentColor' "
         "stroke-width='2' stroke-linecap='round' stroke-linejoin='round' "
         "aria-hidden='true'>{}</svg>")
SWITCH_HTML = (
    "<button type='button' class='theme-switch' "
    "aria-label='Switch between the light and dark theme'>"
    + _ICON.format("sun", "<circle cx='12' cy='12' r='4'/><path d='M12 2v2M12 20v2"
                   "M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4"
                   "M17.7 6.3l1.4-1.4'/>")
    + _ICON.format("moon", "<path d='M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z'/>")
    + "</button>"
)

# The graph mark: three nodes joined in a triad, which is the least a node-link diagram
# can be and still read as one, so the favicon says what the app is. It replaces the
# 7-pip mark, which §15 had already dropped from the page for reading as an ambiguous
# "dot dot dot"; the same ambiguity was worse at icon size, where seven dots blur into a
# smudge while three nodes and three edges still resolve at 16px. Drawn from the tokens,
# so an accent change carries into the icon.
_NODES = [(16, 7.5), (23.5, 21), (8.5, 21)]


def mark_svg(accent: str = TOKENS["accent-bright"], ground: str = TOKENS["bg"]) -> str:
    """The graph mark as SVG source: the favicon, and the mark in the page's header.

    The favicon is the dark palette's, in hexes, since an icon file reads no
    stylesheet. The header's is drawn from the variables (issue #451), so it follows
    the palette on the page."""
    # Edges first, so the nodes cap their ends rather than the strokes crossing them.
    edges = "".join(
        f"<line x1='{x1}' y1='{y1}' x2='{x2}' y2='{y2}' stroke='{accent}' "
        f"stroke-width='1.5' stroke-opacity='0.75' stroke-linecap='round'/>"
        for (x1, y1), (x2, y2) in zip(_NODES, _NODES[1:] + _NODES[:1])
    )
    nodes = "".join(
        f"<circle cx='{x}' cy='{y}' r='3.2' fill='{accent}'/>" for x, y in _NODES
    )
    return (
        "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'>"
        f"<rect width='32' height='32' rx='7' fill='{ground}'/>"
        f"{edges}{nodes}</svg>"
    )


def _favicon_data_uri() -> str:
    """The graph mark as a base64 ``image/svg+xml`` data URI.

    Self-hosted like the fonts: the whole icon travels in the head, so the Space
    serves no external favicon request and needs no static-file route.
    """
    b64 = base64.b64encode(mark_svg().encode("utf-8")).decode("ascii")
    return f"data:image/svg+xml;base64,{b64}"


def favicon_file() -> Path:
    """The graph mark on disk, for ``Blocks.launch(favicon_path=...)``.

    The ``<link rel="icon">`` in the head is not enough by itself. The head this app
    passes is not in the page Gradio serves: it arrives afterwards from the config,
    once the page's script runs, by which point the browser has asked for
    ``/favicon.ico`` and taken the answer. So the icon has to be what ``/favicon.ico``
    itself answers with, and ``favicon_path`` is what sets that: ``gradio.routes``
    serves that route from this file, falling back to Gradio's own logo when it is
    unset, which is the logo the Space wore. Written out at launch rather than shipped
    as a checked-in file, so the mark stays derived from the tokens.
    """
    path = Path(tempfile.gettempdir()) / "graph7ph-icon.svg"
    path.write_text(mark_svg(), encoding="utf-8")
    return path


def build_head() -> str:
    """The HTML injected into ``<head>`` at the ``gr.Blocks`` level (issue #115).

    The favicon (the graph mark), in place of Gradio's. The preview card a shared link
    unfurls from is not here: Gradio hands this head to the page's script, and a
    preview fetcher runs no script, so the card is written into the page as it is
    served instead (:func:`preview_tags`).
    """
    return f'<link rel="icon" href="{_favicon_data_uri()}">'


def title_tag() -> str:
    """The page's ``<title>`` (issue #341).

    Gradio's page template has none: the tab is named by the page's script once it
    runs. ``serve`` writes this into the page as served, so a reader that runs no
    script finds the name, and a tab has it before the script arrives.
    """
    return f"<title>{html.escape(TAB_TITLE)}</title>"


# Where a press of the switch is kept, in the reader's own browser (issue #451).
THEME_KEY = "theme"

# The page's script for its palette (issue #451), run in the head before the page
# draws. It puts back a palette the reader pressed the switch for on an earlier
# visit, flips the palette at a press and keeps it, and holds Gradio's `dark` class to
# the palette on the page: Gradio's own dark rules hang off that class on the body,
# which Gradio sets from the system's setting when it mounts and again when the
# setting changes, so it would undo a press. The body is not there yet when this
# runs, so its class is watched from the moment it is.
_THEME_SCRIPT = """(function () {
  var root = document.documentElement;
  try {
    var kept = localStorage.getItem("%(key)s");
    if (kept === "light" || kept === "dark") root.setAttribute("data-theme", kept);
  } catch (blocked) {}
  var light = matchMedia("(prefers-color-scheme: light)");
  function current() {
    return root.getAttribute("data-theme") || (light.matches ? "light" : "dark");
  }
  function align() {
    var dark = current() === "dark";
    if (document.body.classList.contains("dark") !== dark)
      document.body.classList.toggle("dark", dark);
  }
  function watch() {
    align();
    new MutationObserver(align).observe(document.body,
      { attributes: true, attributeFilter: ["class"] });
  }
  if (document.body) watch();
  else new MutationObserver(function (_, waiting) {
    if (document.body) { waiting.disconnect(); watch(); }
  }).observe(root, { childList: true });
  document.addEventListener("click", function (event) {
    if (!event.target.closest || !event.target.closest(".theme-switch")) return;
    var next = current() === "dark" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    try { localStorage.setItem("%(key)s", next); } catch (blocked) {}
    align();
  });
})();"""


def theme_head() -> str:
    """The ground, the ink and the palette's script as the page is served, ahead of
    the stylesheet (#327, #451).

    The stylesheet reaches the page through its script. Until that runs, the page is
    painted by a rule in Gradio's own template, which reads the theme's body fill and
    text colour. This theme points both at tokens (``var(--bg)``, ``var(--text)``),
    and the template stores them in variables of its own, one of them also named
    ``--bg``: so it wrote ``--bg: var(--bg)``, a variable defined as itself, and the
    page was painted with nothing. The two tokens are defined here as well, for each
    palette, on selectors that outrank the template's, so its rule paints the ground
    the reader's system asks for, or the one they pressed the switch for, with no
    script deciding it.
    """
    # The dark ground on a `:root:root`, which outranks the template's `:root`.
    grounds = _themed({name: {"bg": tokens["bg"], "text": tokens["text"]}
                       for name, tokens in PALETTES.items()}, root=":root:root")
    return f"<style>{grounds}</style><script>{_THEME_SCRIPT % {'key': THEME_KEY}}</script>"


def preview_tags() -> str:
    """The Open Graph / Twitter card a shared link unfurls from (issues #115, #320).

    The app's own, in place of Gradio's default furniture. ``serve`` writes it into
    the page as served, which is the only copy a preview fetcher reads.
    No preview image yet (deferred): a ``summary`` card carries the title and
    description, which is the honest card to declare until a real image is authored.
    """
    title, desc = html.escape(_APP_TITLE), html.escape(_APP_DESCRIPTION)
    return "\n".join([
        '<meta property="og:type" content="website">',
        f'<meta property="og:title" content="{title}">',
        f'<meta property="og:description" content="{desc}">',
        f'<meta property="og:url" content="{_APP_URL}">',
        '<meta name="twitter:card" content="summary">',
        f'<meta name="twitter:title" content="{title}">',
        f'<meta name="twitter:description" content="{desc}">',
    ])


# A pilot's Finishes card (issue #411), as the card's own script (`js_on_load`): a
# click on a dot, or a step along the dots, shows that event's facts in the panel.
# The card's markup has its newest event selected, and a pick of another pilot
# writes that markup over whatever this script had selected (measured on Gradio
# 6.32, and held by `tests/test_explorer_page.py`), so nothing here resets it.
FINISHES_JS = """
const dots = () => [...element.querySelectorAll('.fin-dot')];
const pick = (dot) => {
  const all = dots(), now = all.indexOf(dot);
  all.forEach((other) => other.classList.toggle('picked', other === dot));
  element.querySelectorAll('.fin-panel .fin-facts').forEach((facts) => {
    facts.hidden = facts.dataset.deck !== dot.dataset.deck;
  });
  element.querySelector('.fin-at').textContent = (now + 1) + ' of ' + all.length;
  const [older, newer] = element.querySelectorAll('.fin-step button');
  older.disabled = now === 0;
  newer.disabled = now === all.length - 1;
};
element.addEventListener('click', (event) => {
  const dot = event.target.closest('.fin-dot');
  if (dot) return pick(dot);
  const step = event.target.closest('.fin-step button');
  if (!step) return;
  const all = dots();
  pick(all[all.findIndex((other) => other.classList.contains('picked'))
           + Number(step.dataset.step)]);
});
"""


def specialisation_js(hues: int) -> str:
    """A pilot's Specialisation card's own script (``js_on_load``, issue #419).

    A pointer over a segment of the strip or a row of the table lights the other,
    dims the rest of the strip and dims every dot of another archetype in the
    Finishes chart above. Leaving restores. A click or a tap holds it and a second
    lets go; a click on a name is its link's and holds nothing. Each says which
    archetype it is by its place among the pilot's own (``data-spec``, and
    ``data-arch`` on a dot), and "tail" is the one grey segment every archetype
    past the last hue shares: ``hues`` is how many archetypes have a segment of
    their own. What is held is kept on the card's own markup, so a pick of another
    pilot writes over it. It happens in the page, with no request to the server.
    """
    return _SPECIALISATION_JS.replace("__HUES__", str(hues))


_SPECIALISATION_JS = """
const HUES = __HUES__;
const same = (a, b) => a === b || (a === 'tail' && Number(b) >= HUES)
  || (b === 'tail' && Number(a) >= HUES);
const light = (lit) => {
  element.querySelectorAll('[data-spec]').forEach((el) => {
    el.classList.toggle('on', lit !== '' && same(lit, el.dataset.spec));
    el.classList.toggle('off', lit !== '' && !same(lit, el.dataset.spec));
  });
  document.querySelectorAll('#pilot-overview .fin-dot').forEach((dot) =>
    dot.classList.toggle('dim', lit !== '' && !same(lit, dot.dataset.arch)));
};
const held = () => element.querySelector('.spec-split').dataset.held || '';
const over = (event) => event.target.closest('[data-spec]');
element.addEventListener('mouseover', (event) => {
  const el = over(event);
  if (el) light(el.dataset.spec);
});
element.addEventListener('mouseout', (event) => {
  if (over(event)) light(held());
});
element.addEventListener('click', (event) => {
  const el = over(event);
  if (!el || event.target.closest('a')) return;
  const split = element.querySelector('.spec-split');
  split.dataset.held = held() === el.dataset.spec ? '' : el.dataset.spec;
  light(held());
});
"""


# Two pilots' head-to-head (issue #422), as its card's own script (`js_on_load`): a
# click on a dot selects its event, and so does a step along the events. Both of
# the event's dots are marked, the band moves to its column and the panel shows
# its facts. The card's markup has its newest event selected and a new pair writes
# that markup over this script's selection, as on the Finishes card.
HEAD_TO_HEAD_JS = """
const pick = (now) => {
  const chart = element.querySelector('.finishes[data-n]'), n = Number(chart.dataset.n);
  chart.querySelectorAll('.fin-dot').forEach((dot) =>
    dot.classList.toggle('picked', Number(dot.dataset.at) === now));
  chart.querySelector('.h2h-band').style.setProperty('--at', now);
  chart.querySelectorAll('.fin-panel .fin-facts').forEach((facts) => {
    facts.hidden = Number(facts.dataset.at) !== now;
  });
  chart.querySelector('.fin-at').textContent = (now + 1) + ' of ' + n;
  const [older, newer] = chart.querySelectorAll('.fin-step button');
  older.disabled = now === 0;
  newer.disabled = now === n - 1;
};
element.addEventListener('click', (event) => {
  const dot = event.target.closest('.fin-dot');
  if (dot) return pick(Number(dot.dataset.at));
  const step = event.target.closest('.fin-step button');
  if (!step) return;
  pick(Number(element.querySelector('.fin-dot.picked').dataset.at) + Number(step.dataset.step));
});
"""


# The standings table (issue #417), as the table's own script (`js_on_load`), and a
# card's Usage table's (issue #432): a click
# on a column's heading sorts the listed rows by that column, and a second click
# turns the order round. Each heading says whether its column is a number or text
# (`data-sort`) and which end a first click puts first (`data-first`), each cell what
# it sorts by (`data-v`), and each row its place in the standing order (`data-at`),
# which rows level on the column keep. The board is the table's last body: the rows
# found by name are in one of their own before it and stay where they are. It
# happens here, with no request to the server.
STANDINGS_JS = """
element.addEventListener('click', (event) => {
  const button = event.target.closest('th[data-sort] button');
  if (!button) return;
  const heading = button.parentNode, table = heading.closest('table');
  const column = [...heading.parentNode.children].indexOf(heading);
  const was = heading.getAttribute('aria-sort');
  const down = was ? was === 'ascending' : heading.dataset.first === 'high';
  table.querySelectorAll('th[aria-sort]').forEach((other) => other.removeAttribute('aria-sort'));
  heading.setAttribute('aria-sort', down ? 'descending' : 'ascending');
  const text = heading.dataset.sort === 'text';
  const key = (row) => text ? row.cells[column].dataset.v : Number(row.cells[column].dataset.v);
  const board = table.tBodies[table.tBodies.length - 1];
  board.append(...[...board.rows].sort((a, b) => {
    const order = text ? key(a).localeCompare(key(b)) : key(a) - key(b);
    return (down ? -order : order) || a.dataset.at - b.dataset.at;
  }));
});
"""


def tip_js(marks: str) -> str:
    """The one box a mark says its value in (``.cm-tip``), as the start of a block's
    own script (``js_on_load``): the Community page's (#340), shared with the share
    charts (#447).

    It defines ``say(x, y, strong, more, undo)``, which sets the box over the point
    ``x, y`` of the window with ``strong`` over ``more`` (``undo`` takes down
    whatever the mark lit), ``hush()``, which takes it down, ``leaving``, a
    pointer's leave handler that a lifted finger does not fire, and ``focused``,
    the keyboard's mark, set again on a scroll. A tap leaves the box up until the
    next tap off the ``marks`` (a CSS selector) or a scroll.
    """
    return """
const tip = document.createElement('div');
tip.className = 'cm-tip';
tip.setAttribute('role', 'status');
element.appendChild(tip);
let settle = () => {};
const hush = () => { settle(); settle = () => {}; tip.style.display = 'none'; };
const say = (x, y, strong, more, undo) => {
  settle();
  settle = undo || (() => {});
  tip.textContent = '';
  tip.appendChild(document.createElement('b')).textContent = strong;
  if (more) tip.appendChild(document.createTextNode(more));
  tip.style.display = 'block';
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = Math.max(8, Math.min(x - w / 2, innerWidth - w - 8)) + 'px';
  tip.style.top = (y - h - 14 < 8 ? y + 18 : y - h - 14) + 'px';
};
// A finger lifted leaves the box up; a pointer moved off takes it down.
const leaving = (ev) => { if (ev.pointerType !== 'touch') hush(); };
// A tap on another block's mark takes this one's box down too: one box is up.
document.addEventListener('pointerdown', (ev) => {
  const hit = ev.target.closest && ev.target.closest(__MARKS__);
  if (!hit || !element.contains(hit)) hush();
});
// A scroll takes the box down, since it is set where the mark was. Not the box of
// the part the keyboard is on: focus is what scrolled the page to it, so that one
// is set again where the part now is.
let focused = null;
addEventListener('scroll', () => (focused ? focused() : hush()), {passive: true});
""".replace("__MARKS__", json.dumps(marks))


# A share chart's own script (`js_on_load`, issue #447): a column says its value in
# the one box (`tip_js`) under the pointer at once, and under a finger. The whole
# height of a quarter's lane answers, for the column nearest the pointer across it,
# so a flat stub and a cut column answer as a tall one does, and a slot with no
# event says so. Delegated from the block, since a pick writes the chart anew.
SHARE_JS = tip_js(".share-q") + """
let hot = null;
const point = (ev) => {
  const slot = ev.target.closest && ev.target.closest('.share-q');
  if (!slot) { if (ev.pointerType !== 'touch') hush(); return; }
  const columns = [...slot.querySelectorAll('.share-col')];
  const away = (col) => {
    const box = col.getBoundingClientRect();
    return Math.abs(ev.clientX - (box.left + box.width / 2));
  };
  const mark = columns.length ? columns.reduce((best, col) => (away(col) < away(best) ? col : best))
                              : slot;
  if (mark === hot) return;
  const box = mark.getBoundingClientRect();
  say(box.left + box.width / 2, columns.length ? box.top : box.bottom - 40,
      mark.dataset.tip, mark.dataset.tipMore,
      () => { mark.classList.remove('hot'); hot = null; });
  mark.classList.add('hot');
  hot = mark;
};
element.addEventListener('pointermove', point);
element.addEventListener('pointerdown', point);
element.addEventListener('pointerleave', leaving);
"""


# Every other chart's marks (issue #448), as the end of a block's own script: a mark
# is an element with ``data-tip`` (the box's strong line) and ``data-tip-more`` (the
# rest), and says them in the one box (`tip_js`) under the pointer at once, under a
# finger, and on the keyboard's focus where it is a button. A mark too small to point
# at is drawn inside a larger one that carries the tip, its lane or its row, and the
# box is set over the part marked ``data-tip-at`` where there is one. Delegated from
# the block, since a pick writes the chart anew.
MARKS_JS = tip_js("[data-tip]") + """
let hot = null;
const speak = (mark) => {
  if (mark === hot) return;
  const box = (mark.querySelector('[data-tip-at]') || mark).getBoundingClientRect();
  say(box.left + box.width / 2, box.top, mark.dataset.tip, mark.dataset.tipMore,
      () => { mark.classList.remove('hot'); hot = null; });
  mark.classList.add('hot');
  hot = mark;
};
const point = (ev) => {
  const mark = ev.target.closest && ev.target.closest('[data-tip]');
  if (mark) speak(mark);
  else if (ev.pointerType !== 'touch') hush();
};
element.addEventListener('pointermove', point);
element.addEventListener('pointerdown', point);
element.addEventListener('pointerleave', leaving);
element.addEventListener('focusin', (ev) => {
  const mark = ev.target.closest('[data-tip]');
  // The keyboard's focus, not a click's: a dot clicked keeps its focus.
  if (!mark || !mark.matches(':focus-visible')) return;
  focused = () => { hot = null; speak(mark); };
  focused();
});
element.addEventListener('focusout', () => { focused = null; hush(); });
"""


def placeholders_js(texts: dict[str, str]) -> str:
    """The page script that gives each search field its placeholder (issue #328).

    ``texts`` is the placeholder for each field, by the field's element id. Gradio's
    dropdown has no placeholder of its own to set, so the text is written onto the
    field's input once the page has loaded. A field that is hidden is not in the
    page at all, and is built afresh each time its view is picked, so the page is
    watched and a field is given its text whenever it arrives.
    """
    return f"""
() => {{
  const texts = {json.dumps(texts)};
  const write = () => {{
    for (const [id, text] of Object.entries(texts)) {{
      const field = document.querySelector(`#${{id}} input`);
      if (field && field.placeholder !== text) field.placeholder = text;
    }}
  }};
  write();
  new MutationObserver(write).observe(document.body, {{childList: true, subtree: true}});
}}
"""


def into_view_js(*ids: str) -> str:
    """The page script that brings a result into view once a pick has drawn it
    (issue #328).

    ``ids`` are the element ids a pick can draw into; the one on show is the result.
    A focus archetype on Meta drew its chart 965px down a 900px window and an
    archetype's timeline 1,330px down, so the pick looked like it had done nothing.

    The page moves the least that shows the result: its top is brought up to the
    middle of the window, and only when it starts below that or above the window. A
    result that lands under its controls stays where it is. One that lands lower
    comes up with whatever is above it, which on a phone is the stacked controls the
    reader is still using: putting the result at the top of the window took them off
    the screen, an open list of options with them.

    The result is waited for, a frame at a time, because the step that runs this
    follows the query and not the drawing of what it returned. A pick that draws
    nothing (a cleared field) is given up on after two seconds. The move is smooth
    unless the reader has asked for less motion.
    """
    return f"""
() => {{
  const ids = {json.dumps(ids)};
  const until = performance.now() + 2000;
  const look = () => {{
    const result = ids.map(id => document.getElementById(id))
      .find(el => el && el.getBoundingClientRect().height > 0);
    if (!result) {{ if (performance.now() < until) requestAnimationFrame(look); return; }}
    const top = result.getBoundingClientRect().top;
    const middle = window.innerHeight / 2;
    if (top >= 0 && top <= middle) return;
    const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    window.scrollBy({{top: top - middle, behavior: still ? 'auto' : 'smooth'}});
  }};
  requestAnimationFrame(look);
}}
"""
