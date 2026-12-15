"""PROTOTYPE for issue #410. Throwaway: no tests, never merged into main.

The question: what should this app look like in a light theme? Three light palettes
on the real app and the real record, beside the dark one it has today, switched in
the page by ``?variant=`` and by the pill at the foot of the page (the arrow keys
work too). Nothing is stored: the variant lives in the address, for this prototype
only.

    GRADIO_SERVER_PORT=7410 uv run graph7ph app

- ``today``: the dark theme as it is on main.
- ``a`` Paper: a warm paper ground with near-white cards raised on it, and the house
  clay as the accent. The portfolio's and anzrcdata.com's light, carried here.
- ``b`` Daylight: a white page with cool grey cards set into it, and the dark theme's
  own orange. The most contrast of the three, for a phone outdoors.
- ``c`` Sand: a sand ground a full step darker with cream cards, deep brown ink and a
  rust accent. The least glare of the three, and the nearest in mood to the dark.

Held in all three: the same nine roles and the same eight hue families, typography,
cards, spacing and copy untouched. Every ink role is at WCAG AA or better on all
three of its palette's grounds (the dark theme's muted ink misses it on the well),
the accent ink is at AA on the picked chip's tint as well, and each set of eight
hues passes the ``dataviz`` skill's validator on its own card surface, with the
worst adjacent pair for a colour-blind reader at 8.6 or more (the dark set: 8.4).

How it is bolted on. The app already draws nearly everything from the stylesheet's
variables, so a palette is a second set of values for the same names, and switching
is one attribute on the page's root (``data-p410``). What was written as a hex on
the server is written as a variable instead, for this prototype:

- ``palette.py`` hands out ``var(--hue-3)`` where it handed out ``#199e70``, and the
  same for the class steps and the first-played ramp.
- ``theme.ink_on``, ``theme._rgba`` and ``theme._tint`` answer in variables, and
  ``theme.mark_svg`` can draw the header's mark from them.
- ``app.py`` and ``community.py`` name the muted ink and a bar label's ink by
  variable, and the three Plotly charts still on main get their hexes back
  (``palette.hex_of``) with a stylesheet override over their drawn SVG.

Each of those lines is marked ``PROTOTYPE #410``.
"""

from graph7ph import palette

VARIANTS = [("today", "Dark (today)"), ("a", "Paper"), ("b", "Daylight"), ("c", "Sand")]

# The nine roles of ``theme.TOKENS``, a value a palette. The inks were solved, not
# picked: the lightest step of the palette's neutral that holds 4.6 (muted) and 7.0
# (dim) on all three grounds, and for the two accents the lightest step of the
# accent's hue that holds 4.6 on the three grounds (accent) and on the tints the
# stylesheet lays the accent over a card or a well in as well (accent-bright). Sand's
# main ink is the one value set by hand: near black, because its hues sit on a darker
# ground, and a name set on one of them needs that much ink to reach AA.
TOKENS: dict[str, dict[str, str]] = {
    "a": {
        "bg": "#f5f2ea", "surface": "#fdfcf9", "surface-2": "#f0ece2",
        "border": "#dcd6c9", "text": "#1e1a14", "text-dim": "#534d45",
        "text-mute": "#6f6860", "accent": "#ac4d25", "accent-bright": "#95390a",
    },
    "b": {
        "bg": "#ffffff", "surface": "#f4f5f7", "surface-2": "#e9ebef",
        "border": "#d3d7de", "text": "#101419", "text-dim": "#484e56",
        "text-mute": "#626972", "accent": "#b04900", "accent-bright": "#8f3b02",
    },
    "c": {
        "bg": "#e8dfcf", "surface": "#f3ede1", "surface-2": "#e1d7c4",
        "border": "#cbbfa9", "text": "#150e06", "text-dim": "#4c4033",
        "text-mute": "#675b4e", "accent": "#a53913", "accent-bright": "#882700",
    },
}

# The eight hues, the dark set's families stepped for each palette's grounds: a mark
# holds 3.1 to 1 on the ground and on a card, and the three hues the stylesheet also
# sets text in (blue, aqua, red) hold 4.6 on all three grounds. The violet is deeper
# than that asks, so that its third class step still clears 3 to 1.
HUES: dict[str, tuple[str, ...]] = {
    "a": ("#0568ca", "#e65f0d", "#00785d", "#ad8308", "#e8538a", "#299e1f", "#5e4eb3", "#be3a40"),
    "b": ("#0267c9", "#e96112", "#057756", "#af8505", "#ea558c", "#2ba021", "#5b4ab0", "#bd393f"),
    "c": ("#015cb5", "#d05904", "#016541", "#9d7705", "#d9447e", "#149106", "#5846ab", "#ae2933"),
}

# The first-played ramp's deep stop and its two pale ones (the second stop is the
# palette's orange, as on main). Deep to pale as on main, and the palest still 2 to
# 1 on the card, where main's palest would be 1.5.
FIRST_PLAYED: dict[str, tuple[str, str, str]] = {
    "a": ("#9f3200", "#e28555", "#ddaa8a"),
    "b": ("#9e3302", "#de8253", "#d7a584"),
    "c": ("#8a2b01", "#d47849", "#d19f7f"),
}

# The most years the Community page can draw a first-played ramp for here.
_MOST_YEARS = 8


def _mix(colour: str, ground: str, share: float) -> str:
    over, under = ([int(c[i:i + 2], 16) for i in (1, 3, 5)] for c in (colour, ground))
    return "#" + "".join(f"{round(g + (c - g) * share):02x}" for c, g in zip(over, under))


def _ramp(stops: tuple[str, ...], years: int) -> list[str]:
    """``palette.first_played`` as it is on main, over any four stops."""
    deep, *later = stops
    channels = [[int(stop[i:i + 2], 16) for i in (1, 3, 5)] for stop in later]
    colours = [deep]
    for step in range(years - 1):
        at = step * (len(channels) - 1) / max(years - 2, 1)
        low = min(int(at), len(channels) - 2)
        mixed = [round(a + (b - a) * (at - low))
                 for a, b in zip(channels[low], channels[low + 1])]
        colours.append("#{:02x}{:02x}{:02x}".format(*mixed))
    return colours


def _values(key: str) -> dict[str, str]:
    """Every variable of one palette: the nine roles, and each colour the server
    used to write as a hex."""
    from graph7ph import theme

    if key == "today":
        tokens, hues = dict(theme.TOKENS), palette.HEX_CATEGORICAL
        classes, card_classes = palette.HEX_CLASS_STEPS, palette.HEX_CARD_CLASS_STEPS
        stops = palette.FIRST_PLAYED
        # Main's two pairs of inks: a name on a hue is in the ground or in white
        # (`theme.ink_on`), a number on a first-played bar in the ink or the ground.
        on_hue, on_bar = (tokens["bg"], "#ffffff"), (tokens["text"], tokens["bg"])
    else:
        tokens, hues = TOKENS[key], HUES[key]
        violet, card = hues[6], tokens["surface"]
        classes = (violet, _mix(violet, card, 0.83), _mix(violet, card, 0.66))
        card_classes = tuple(_mix(violet, card, 1 - 0.34 * step / 3) for step in range(4))
        deep, mid, pale = FIRST_PLAYED[key]
        stops = (deep, hues[1], mid, pale)
        # On a light page both are the ink or white: the ground is no longer the
        # dark one of the pair.
        on_hue = on_bar = (tokens["text"], "#ffffff")

    def ink(fill: str, inks: tuple[str, str]) -> str:
        return max(inks, key=lambda candidate: theme.contrast_ratio(candidate, fill))

    values = dict(tokens)
    for n, hue in enumerate(hues, start=1):
        values[f"hue-{n}"] = hue
        values[f"ink-on-hue-{n}"] = ink(hue, on_hue)
    values["ink-on-text-mute"] = ink(tokens["text-mute"], on_hue)
    for n, step in enumerate(classes, start=1):
        values[f"class-{n}"] = step
    for n, step in enumerate(card_classes, start=1):
        values[f"cclass-{n}"] = step
    for years in range(1, _MOST_YEARS + 1):
        for at, colour in enumerate(_ramp(stops, years)):
            values[f"fp-{years}-{at}"] = colour
            values[f"ink-on-fp-{years}-{at}"] = ink(colour, on_bar)
    # A menu's shadow: main's is 45% black, which on a light page is a smudge.
    values["shadow"] = "rgba(0, 0, 0, 0.45)" if key == "today" else "rgba(40, 30, 20, 0.16)"
    return values


def css() -> str:
    """The palettes as variables, the overrides the light ones need, and the pill."""
    blocks = []
    for key, _ in VARIANTS:
        selector = ":root" if key == "today" else f':root:root[data-p410="{key}"]'
        body = "\n".join(f"  --{name}: {value};" for name, value in _values(key).items())
        scheme = "dark" if key == "today" else "light"
        blocks.append(f"{selector} {{\n  color-scheme: {scheme};\n{body}\n}}")
    light = ':root:root:root[data-p410]:not([data-p410="today"])'
    return "\n".join(blocks) + f"""

/* The two shadows and the one white ink main writes as literals. */
:root:root:root .faq-index a.faq-up, :root:root:root .cm-tip {{
  box-shadow: 0 8px 24px var(--shadow);
}}
:root:root:root .cm-plot text.cm-on {{ fill: var(--ink-on-hue-6); }}

/* The three Plotly charts still on main (#445 and #447 replace them): their SVG is
   drawn with the dark theme's hexes, and these rules repaint it from the variables.
   A trace takes its hue by its place, which is how `palette.assign` gave it one. */
{light} .js-plotly-plot .xtick text, {light} .js-plotly-plot .ytick text,
{light} .js-plotly-plot .g-xtitle text, {light} .js-plotly-plot .g-ytitle text,
{light} .js-plotly-plot .legend text {{ fill: var(--text-mute) !important; }}
{light} .js-plotly-plot .gridlayer path {{ stroke: var(--border) !important; }}
{light} .js-plotly-plot .zerolinelayer path, {light} .js-plotly-plot .xlines-above,
{light} .js-plotly-plot .ylines-above {{ stroke: var(--text-mute) !important; }}
{light} .js-plotly-plot .hoverlayer .hovertext path {{
  fill: var(--surface) !important; stroke: var(--border) !important;
}}
{light} .js-plotly-plot .hoverlayer .hovertext text {{ fill: var(--text) !important; }}
{light} .js-plotly-plot .scatterlayer .points path,
{light} .js-plotly-plot .legend .legendpoints path {{ fill: var(--surface) !important; }}
""" + "\n".join(
        f"{light} .js-plotly-plot .scatterlayer .trace:nth-of-type({n}) .js-line,\n"
        f"{light} .js-plotly-plot .scatterlayer .trace:nth-of-type({n}) .points path,\n"
        f"{light} .js-plotly-plot .legend .traces:nth-of-type({n}) .js-line,\n"
        f"{light} .js-plotly-plot .legend .traces:nth-of-type({n}) .legendpoints path "
        f"{{ stroke: var(--hue-{n}) !important; }}"
        for n in range(1, 9)
    ) + """

/* The pill: not part of any design, so it is drawn to look like none of them. */
#p410-pill {
  position: fixed; z-index: 1000; left: 50%; bottom: 14px; transform: translateX(-50%);
  display: flex; align-items: center; gap: 2px; padding: 4px;
  background: #111827; color: #f9fafb; border: 1px solid #f9fafb; border-radius: 999px;
  box-shadow: 0 6px 24px rgba(0, 0, 0, 0.45);
  font: 600 13px/1 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
}
#p410-pill button {
  all: unset; cursor: pointer; width: 34px; height: 34px; border-radius: 999px;
  text-align: center; font-size: 16px;
}
#p410-pill button:hover { background: #374151; }
#p410-pill span { min-width: 9.5rem; text-align: center; white-space: nowrap; }

/* A switch in the header, at the far end of its row: one of the places the real
   control could sit. Sun while the page is dark, moon while it is light. */
.p410-switch {
  all: unset; cursor: pointer; box-sizing: border-box; width: 36px; height: 36px;
  display: inline-flex; align-items: center; justify-content: center;
  flex: none; border: 1px solid var(--border); border-radius: 999px; color: var(--text-dim);
}
:root:root:root .freshness { display: flex; align-items: center; gap: 0.75rem; }
/* On a phone the name, the freshness line and the switch do not fit one row
   (measured at 390px: the line ran 24px under the name), so the line takes two.
   Nested in the lift and not the other way round: Gradio prefixes a top-level
   @media rule's selectors with its container, which no `:root` sits inside. */
:root:root:root {
  @media (max-width: 480px) {
    .freshness { white-space: normal; text-align: right; line-height: 1.3; }
  }
}
.p410-switch:hover { color: var(--accent-bright); border-color: var(--accent); }
.p410-switch:focus-visible { outline: 2px solid var(--accent-bright); outline-offset: 2px; }
.p410-switch svg { width: 18px; height: 18px; }
.p410-switch .p410-moon { display: none; }
:root[data-p410]:not([data-p410="today"]) .p410-switch .p410-moon { display: block; }
:root[data-p410]:not([data-p410="today"]) .p410-switch .p410-sun { display: none; }
"""


_ICON = ("<svg viewBox='0 0 24 24' fill='none' stroke='currentColor' stroke-width='2' "
         "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true' class='{}'>{}</svg>")


def switch_html() -> str:
    """The header's switch: the portfolio's sun and moon."""
    sun = ("<circle cx='12' cy='12' r='4'/><path d='M12 2v2M12 20v2M4.9 4.9l1.4 1.4"
           "M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4'/>")
    moon = "<path d='M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z'/>"
    return ("<button type='button' class='p410-switch' aria-label='Switch theme'>"
            + _ICON.format("p410-sun", sun) + _ICON.format("p410-moon", moon) + "</button>")


def head() -> str:
    """Written into the page as it is served, beside the ground: each palette's
    ground and ink, and the script that reads the variant before the first paint
    and draws the pill once there is a page to draw it on."""
    from graph7ph import theme

    grounds = "".join(
        f':root:root[data-p410="{key}"] {{ --bg: {tokens["bg"]}; --text: {tokens["text"]}; }}'
        for key, tokens in TOKENS.items())
    names = ", ".join(f'["{key}", "{name}"]' for key, name in VARIANTS)
    return f"<style>{grounds}</style><script>(function () {{\n" + f"""
  var VARIANTS = [{names}];
  var root = document.documentElement;
  var asked = new URLSearchParams(location.search).get("variant");
  var at = Math.max(0, VARIANTS.findIndex(function (v) {{ return v[0] === asked; }}));
  var lastLight = at || 1;

  function draw() {{
    var key = VARIANTS[at][0];
    root.setAttribute("data-p410", key);
    // Gradio's own dark rules hang off this class; a light palette takes it off.
    if (document.body) document.body.classList.toggle("dark", key === "today");
    var label = document.getElementById("p410-label");
    if (label) label.textContent = key === "today" ? VARIANTS[at][1]
        : key.toUpperCase() + " (" + VARIANTS[at][1] + ")";
  }}
  function go(to) {{
    at = (to + VARIANTS.length) % VARIANTS.length;
    if (at) lastLight = at;
    var address = new URL(location.href);
    if (at) address.searchParams.set("variant", VARIANTS[at][0]);
    else address.searchParams.delete("variant");
    history.replaceState(null, "", address);
    draw();
  }}
  draw();

  document.addEventListener("DOMContentLoaded", function () {{
    var pill = document.createElement("div");
    pill.id = "p410-pill";
    pill.innerHTML = "<button type='button' aria-label='Previous palette'>&#8592;</button>"
        + "<span id='p410-label'></span>"
        + "<button type='button' aria-label='Next palette'>&#8594;</button>";
    var arrows = pill.querySelectorAll("button");
    arrows[0].addEventListener("click", function () {{ go(at - 1); }});
    arrows[1].addEventListener("click", function () {{ go(at + 1); }});
    document.body.appendChild(pill);
    draw();
    // Gradio puts the class back when it mounts and on some redraws.
    new MutationObserver(function () {{
      var dark = VARIANTS[at][0] === "today";
      if (document.body.classList.contains("dark") !== dark) draw();
    }}).observe(document.body, {{ attributes: true, attributeFilter: ["class"] }});
  }});
  document.addEventListener("keydown", function (event) {{
    // Only with nothing in focus: the tab strip and a chart's dots step by arrow too.
    if (event.target !== document.body) return;
    if (event.key === "ArrowLeft") go(at - 1);
    if (event.key === "ArrowRight") go(at + 1);
  }});
  // The header's switch: dark, or the light palette last looked at.
  document.addEventListener("click", function (event) {{
    if (event.target.closest && event.target.closest(".p410-switch")) go(at ? 0 : lastLight);
  }});
""" + "})();</script>"
