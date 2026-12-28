"""The v1 acceptance pass (issue #118): the screenshot matrix and the WCAG AA
contrast check, captured from the running app rather than asserted about the tokens.

Every tab and state is driven to on a real browser at phone, desktop and wide desktop
width, and each one is both photographed and measured: the screenshot is the visual
evidence #85 asks for, and the same visit walks every rendered text node (page and
Plotly SVG alike) and computes its contrast against the background it is
actually painted on. Measuring the live document is what makes the pass an
acceptance check rather than a restatement of ``theme.TOKENS``: it covers the
Gradio chrome the app does not author, the composited translucent surfaces, and
the SVG chart text no stylesheet rule can be read off.

Every state is visited in each of the app's two palettes as well (issue #451), by
the setting a reader's system hands the page (a context's ``color_scheme``), so a
first visit in each is what is photographed and measured.

Phone width is a real narrow viewport (Chromium device emulation), not a resized
window: the page reflows exactly as it does on a phone, which the screenshot tool
in the maintainer's browser cannot do (see #118).

Usage (from the repo root, with the artifact at ``data/graph``)::

    uv run --with playwright python scripts/acceptance_shots.py

Requires a one-off ``uv run --with playwright python -m playwright install chromium``.
"""

import argparse
import itertools
import json
import socket
import weakref
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

# The two widths #85 asks for, a phone and a desktop, and the wide desktop the
# refurbish is also checked at (#324). The phone is emulated as a device (touch,
# mobile UA, 2x pixels), so the page reflows at 390 CSS pixels the way it does in a
# hand; the desktops are captured at 1x, since a 2x full-page shot of a 1440-wide
# page is four times the bytes for evidence read at a glance.
VIEWPORTS = {
    "phone": dict(viewport={"width": 390, "height": 844}, device_scale_factor=2,
                  is_mobile=True, has_touch=True),
    "desktop": dict(viewport={"width": 1440, "height": 900}, device_scale_factor=1),
    "wide": dict(viewport={"width": 1920, "height": 1080}, device_scale_factor=1),
}

# The two palettes, by the setting a reader's system asks the page for (#451).
THEMES = ("dark", "light")

# Entities picked off the shipped artifact for states that need one, so each shot
# shows a real answer rather than a contrived one. Chosen for shape: a pilot with
# four scored years, a pair who met four times and a pair who never met, a card
# whose usage draws inside the limit.
PILOT = "Ariel M"
PILOT_THIN = "Aaron C"          # played, but too few events to chart
PILOT_B = "Alex V"              # four events shared with Adam D
PILOT_RIVAL = "Adam D"
PILOT_STRANGER = "Alex B"       # never met Adam D
CARD = "Snapcaster Mage"
CARD_B = "Lightning Bolt"
ARCHETYPE = "Grixis"
ARCHETYPE_B = "Walks"


def refused_pair(artifact: Path) -> tuple[str, str]:
    """Two archetypes the picker offers that the build at ``artifact`` will not compare.

    Read off the build and not named here (#408). A named pair went stale twice over on
    one build: "Jeskai Ascendancy" left the picker when a ruling grouped it under
    "Ascendancy", which stopped the pass at this state, and "Bogles" and "Ascendancy"
    had by then been placed at one event together, one short of drawing a chart under
    a file named for a refusal. So nothing here needs re-picking when a build renames
    an archetype or adds an event.

    The pair is asked of ``archetype_timeline``, the function the app draws the pair's
    finishes with, so it is refused here exactly when the page refuses it. The
    archetypes with the fewest events are tried first, since two of those rarely met:
    the first pair tried is the answer on the 2026-12-12 build.
    """
    from graph7ph.db import open_for_reading
    from graph7ph.trends import NotEnoughHistory, archetype_timeline, archetypes_with_history

    conn = open_for_reading(artifact)
    thinnest = sorted(archetypes_with_history(conn), key=lambda row: (row[2], row[0]))
    for (name_a, tag_a, _), (name_b, tag_b, _) in combinations(thinnest, 2):
        try:
            archetype_timeline(conn, tag_a, tag_b)
        except NotEnoughHistory:
            return name_a, name_b
    raise SystemExit(f"The build at {artifact} offers no two archetypes the page "
                     "refuses to compare, so there is no refusal to photograph")


def wait(page: Page, ms: int = 700) -> None:
    page.wait_for_timeout(ms)


def tab(page: Page, name: str) -> None:
    """Open a tab off the tab bar, at either width.

    One path since #172: the bar scrolls horizontally, so all seven tabs render on
    the strip at 390px and Gradio's "..." overflow menu (which held four of them
    there before the fix) hides itself, leaving nothing to fall through to."""
    page.locator("div.tab-container[role=tablist]").get_by_role(
        "tab", name=name, exact=True).first.click()
    wait(page, 900)


# Keyed by the page itself and dropped with it: a closed page's `id` is handed to a
# new page, which then got the closed one's session (#455).
_SESSIONS: weakref.WeakKeyDictionary[Page, object] = weakref.WeakKeyDictionary()


def throttle(page: Page, latency_ms: int) -> None:
    """Hold the page's requests back by ``latency_ms``, or release them at 0.

    One CDP session per page, reused: emulation is state on the session, so a second
    session's "no latency" does not reliably undo the first's, and a mid-query shot
    would leave every state captured after it loading over a slow link (which is how
    the graph came up missing on the state that follows it).
    """
    session = _SESSIONS.get(page)
    if session is None:
        session = page.context.new_cdp_session(page)
        session.send("Network.enable")
        _SESSIONS[page] = session
    session.send("Network.emulateNetworkConditions", {
        "offline": False, "latency": latency_ms,
        "downloadThroughput": -1, "uploadThroughput": -1,
    })


def field(page: Page, label: str):
    """The visible dropdown carrying ``label``.

    Gradio puts the label on the input's ``aria-label``. Every tab's controls stay
    in the DOM, so the visible filter is what keeps a selector from matching the
    same-named control on a hidden tab.

    Raises on a label the app no longer carries rather than handing back a locator
    that matches nothing: #156's copy sweep renamed three of the labels driven here,
    and the symptom was a 30s Playwright timeout on the click that came next, which
    names the selector but never the state that was being captured."""
    by_aria = page.locator(f'input[aria-label="{label}"]').locator("visible=true")
    if not by_aria.count():
        raise SystemExit(f"No visible control labelled {label!r}")
    return by_aria.first


def pick(page: Page, label: str, text: str) -> None:
    """Type into a dropdown and take the option whose label starts with what was typed.

    Prefix, not equality: the archetype timeline's options carry an event count
    (``Grixis (85 events)``) and a duplicate display name carries its key, so the
    caller names the entity and this takes the row it opens.

    Typed as keystrokes, over whatever the field holds. Gradio 6 filters a dropdown's
    options on key events, which ``fill`` does not send, and a single-select that
    already has a pick opens with that pick as its text. The options are found by
    role and read by ``aria-label``, which is where Gradio 6 puts both: the list is no
    longer a ``ul.options`` and an option's text now leads with its tick mark."""
    box = field(page, label)
    box.click()
    box.press("ControlOrMeta+a")
    box.press_sequentially(text)
    wait(page, 500)
    options = page.locator('[role="option"]').locator("visible=true")
    for i in range(options.count()):
        option = options.nth(i)
        if (option.get_attribute("aria-label") or "").startswith(text):
            option.click()
            wait(page, 400)
            return
    raise SystemExit(f"No option starting with {text!r} for {label!r}")


def chip(page: Page, label: str, text: str) -> None:
    """Take one chip of the visible chip selector carrying ``label``.

    The small options (View, Board, Year, Cards to show) are chips since #328: a
    group of radio marks, each inside the label a reader clicks."""
    group = page.locator("fieldset").filter(
        has=page.locator(f'span[data-testid="block-info"]:text-is("{label}")')
    ).locator("visible=true")
    if not group.count():
        raise SystemExit(f"No visible chips labelled {label!r}")
    group.first.locator("label").filter(
        has=page.get_by_text(text, exact=True)).click()
    wait(page, 400)


def drawn(page: Page, settle: int = 6000) -> None:
    """Wait for the answer to the last pick, and let it settle.

    A pick draws since #328, with no button between it and the answer. Waited for
    rather than slept through: a view's results are hidden until its callback
    returns, so their appearing is the signal the query is done, and a fixed sleep is
    a guess that comes up short exactly when the machine is busy. The settle on top
    is for what happens after the DOM lands: Plotly laying out on its own frame.
    """
    page.locator(".results-stack, .insight-card").locator("visible=true").first.wait_for(
        timeout=60_000)
    wait(page, settle)


def draw(page: Page, settle: int = 6000) -> None:
    """Press the visible Draw, wait for the answer, and let it settle.

    The head-to-head's, the one view that keeps a Draw: it needs two pilots, so
    picking the first cannot draw it."""
    page.get_by_role("button", name="Draw", exact=True).locator("visible=true").first.click()
    drawn(page, settle)


@dataclass
class Shot:
    name: str
    caption: str
    steps: object  # Callable[[Page], None]


def recipes() -> list[Shot]:
    """Every tab and state, in the order the matrix reads."""
    def community(page):
        # The tab the site opens on (#346): its charts are drawn by its own script.
        page.locator("circle.cm-event").first.wait_for()

    def meta_default(page):
        tab(page, "Metagame")
        page.locator(".field tbody tr").locator("visible=true").first.wait_for()
        wait(page, 600)

    def meta_first_year(page):
        # The first year on record, read off the chips: it has no year before it,
        # so the table has no change column and lights the first bar of each trend.
        tab(page, "Metagame")
        years = page.locator("fieldset").filter(
            has=page.locator('span[data-testid="block-info"]:text-is("Year")')
        ).locator("visible=true").first.locator("label")
        first = years.last.inner_text().strip()
        chip(page, "Year", first)
        page.locator(".field-card .t-result-title", has_text=first).locator(
            "visible=true").wait_for()
        wait(page, 600)

    def archetypes_nothing_picked(page):
        tab(page, "Archetypes")

    def archetypes_timeline(page):
        tab(page, "Archetypes")
        pick(page, "Archetype", ARCHETYPE)
        wait(page, 3000)

    def archetypes_head_to_head(page):
        tab(page, "Archetypes")
        pick(page, "Archetype", ARCHETYPE)
        pick(page, "Second archetype (optional)", ARCHETYPE_B)
        wait(page, 3500)

    def archetypes_refused(page):
        from graph7ph.db import artifact_path

        tab(page, "Archetypes")
        first, second = refused_pair(artifact_path())
        pick(page, "Archetype", first)
        pick(page, "Second archetype (optional)", second)
        # Waited for, so a pair the page drew after all stops the pass here and is
        # never photographed as the refusal.
        page.get_by_text("so there is no run to compare").locator("visible=true").wait_for()
        wait(page, 2500)

    def cards_nothing_picked(page):
        tab(page, "Cards")

    def cards_overview(page):
        tab(page, "Cards")
        pick(page, "Card", CARD)
        drawn(page)

    def cards_cooccurrence(page):
        tab(page, "Cards")
        pick(page, "Card", CARD)
        chip(page, "View", "Co-occurrence")
        pick(page, "Second card (optional)", CARD_B)
        drawn(page)

    def pilots_nothing_picked(page):
        tab(page, "Players")

    def pilots_running(page):
        tab(page, "Players")
        # Held open with a second of emulated latency, since the shot is of the app
        # mid-query and a local query answers faster than a screenshot can be taken.
        # The latency is the reader's connection, not the app: the state photographed
        # is the one a phone on a slow network actually sits in.
        throttle(page, 1000)
        pick(page, "Player", PILOT)
        # Waited for, not slept through: the line is itself an answer from the app,
        # so it is a round trip behind the pick.
        page.locator(".t-state", has_text="Drawing…").locator("visible=true").wait_for(
            timeout=15_000)

    def pilots_overview(page):
        tab(page, "Players")
        pick(page, "Player", PILOT)
        drawn(page, settle=8000)

    def pilots_thin_history(page):
        tab(page, "Players")
        pick(page, "Player", PILOT_THIN)
        drawn(page)

    def pilots_head_to_head(page):
        tab(page, "Players")
        chip(page, "View", "Head-to-head")
        pick(page, "Player", PILOT_RIVAL)
        pick(page, "Second player (required)", PILOT_B)
        draw(page, settle=8000)

    def pilots_same_pilot(page):
        tab(page, "Players")
        chip(page, "View", "Head-to-head")
        pick(page, "Player", PILOT_RIVAL)
        pick(page, "Second player (required)", PILOT_RIVAL)
        draw(page, settle=3000)

    def pilots_never_met(page):
        tab(page, "Players")
        chip(page, "View", "Head-to-head")
        pick(page, "Player", PILOT_RIVAL)
        pick(page, "Second player (required)", PILOT_STRANGER)
        draw(page, settle=6000)

    def leaderboard(page):
        # Fixed at build time: the standings, and nothing under them since #396.
        tab(page, "Player leaderboard")
        wait(page, 2000)

    def faq(page):
        tab(page, "FAQ")
        wait(page, 600)

    return [
        Shot("community", "Community, cold start: the figures, the three charts and the doorways", community),
        Shot("meta-default", "Metagame, on open: the table of the latest year's field", meta_default),
        Shot("meta-first-year", "Metagame, the first year on record picked: no change column", meta_first_year),
        Shot("archetypes-nothing-picked", "Archetypes, nothing picked: the picker", archetypes_nothing_picked),
        Shot("archetypes-timeline", "Archetypes, one archetype's page: tiles, share and running count", archetypes_timeline),
        Shot("archetypes-head-to-head", "Archetypes, two archetypes compared on both charts", archetypes_head_to_head),
        Shot("archetypes-refused", "Archetypes, a pair placed together at fewer than two events (refusal)", archetypes_refused),
        Shot("cards-nothing-picked", "Cards, nothing picked yet: the examples to try", cards_nothing_picked),
        Shot("cards-overview", "Cards, a card's usage table, its broad classes and adoption trend", cards_overview),
        Shot("cards-cooccurrence", "Cards, co-occurrence of a pair: what the pair is played with, its adoption and its years", cards_cooccurrence),
        Shot("pilots-nothing-picked", "Players, nothing picked yet", pilots_nothing_picked),
        Shot("pilots-running", "Players, mid-query: progress while a pick draws", pilots_running),
        Shot("pilots-overview", "Players, a player's card, finishes and specialisation", pilots_overview),
        Shot("pilots-thin-history", "Players, a player with too little history to chart", pilots_thin_history),
        Shot("pilots-head-to-head", "Players, two players' finishes at the events both entered", pilots_head_to_head),
        Shot("pilots-same-pilot", "Players, the same player picked twice", pilots_same_pilot),
        Shot("pilots-never-met", "Players, a pair who never met (refusal)", pilots_never_met),
        Shot("leaderboard", "Player leaderboard, the standings", leaderboard),
        Shot("faq", "FAQ", faq),
    ]


# Walks every painted text node and measures it against the background it actually
# sits on: the composited stack of ancestor surfaces, not a token looked up. SVG text
# (the Plotly chart chrome) carries its colour on `fill`, so it is read there. Returns
# one row per text node with its ratio and the AA floor that applies to it, so the
# report can state what passed as well as what failed.
_AUDIT_JS = r"""
() => {
  // A computed colour as its numbers, channels 0 to 255. A colour mixed in the browser
  // (`color-mix()`, #451) is reported as `color(srgb r g b / a)`, channels 0 to 1, and
  // one caught mid-transition between two such colours as `oklab(L a b / alpha)`.
  const fromOklab = (L, a, b) => {
    const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
    const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
    const s = (L - 0.0894841775 * a - 1.2914855480 * b) ** 3;
    return [4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s]
      .map(v => 255 * Math.min(1, Math.max(0, v <= 0.0031308 ? 12.92 * v
                                              : 1.055 * Math.pow(v, 1 / 2.4) - 0.055)));
  };
  const rgb = s => {
    s = String(s);
    if (s.startsWith('url(')) return null;  // a gradient or pattern fill: not one colour
    const m = s.match(/-?[\d.]+(?:e-?\d+)?/g);
    if (!m) return null;
    const c = m.map(Number);
    if (s.startsWith('color(srgb')) for (let i = 0; i < 3; i++) c[i] *= 255;
    if (s.startsWith('oklab(')) c.splice(0, 3, ...fromOklab(c[0], c[1], c[2]));
    if (!/^(rgba?\(|color\(srgb |oklab\()/.test(s)) throw new Error('unread colour ' + s);
    return c;
  };
  const lum = c => { const f = v => { v /= 255; return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
                     return 0.2126 * f(c[0]) + 0.7152 * f(c[1]) + 0.0722 * f(c[2]); };
  const over = (fg, bg) => { const a = fg.length > 3 ? fg[3] : 1;
                             return [0, 1, 2].map(i => fg[i] * a + bg[i] * (1 - a)); };
  const ratio = (a, b) => { const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
                            return (hi + 0.05) / (lo + 0.05); };
  const hex = c => '#' + c.map(v => Math.round(v).toString(16).padStart(2, '0')).join('');

  function background(el) {
    // Every surface from the element up to the first opaque one, composited back down.
    const layers = [];
    let base = [255, 255, 255];
    for (let n = el; n; n = n.parentElement) {
      const c = rgb(getComputedStyle(n).backgroundColor);
      if (!c) continue;
      const a = c.length > 3 ? c[3] : 1;
      if (a >= 1) { base = c.slice(0, 3); break; }
      if (a > 0) layers.push(c);
    }
    return layers.reduceRight((bg, layer) => over(layer, bg), base);
  }

  function opacity(el) {
    let o = 1;
    for (let n = el; n; n = n.parentElement) o *= parseFloat(getComputedStyle(n).opacity || '1');
    return o;
  }

  const rows = [];
  for (const el of document.querySelectorAll('*')) {
    const text = Array.from(el.childNodes)
      .filter(n => n.nodeType === 3).map(n => n.textContent.trim()).join(' ').trim();
    if (!text) continue;
    const style = getComputedStyle(el);
    if (style.visibility === 'hidden' || style.display === 'none') continue;
    const box = el.getBoundingClientRect();
    if (box.width < 1 || box.height < 1) continue;
    const alpha = opacity(el);
    if (alpha < 0.05) continue;
    const svg = el.namespaceURI === 'http://www.w3.org/2000/svg';
    const colour = rgb(svg ? style.fill : style.color);
    if (!colour) continue;
    const bg = background(el);
    // The element's own inherited opacity fades the ink into its background.
    const ink = over([...colour.slice(0, 3), (colour.length > 3 ? colour[3] : 1) * alpha], bg);
    const size = parseFloat(style.fontSize);
    const weight = parseInt(style.fontWeight, 10) || 400;
    // WCAG AA: 4.5:1 for body text, 3:1 for large text (>=24px, or >=18.66px bold).
    const floor = (size >= 24 || (size >= 18.66 && weight >= 700)) ? 3.0 : 4.5;
    rows.push({
      text: text.slice(0, 60), tag: el.tagName.toLowerCase(),
      cls: (typeof el.className === 'string' ? el.className : '').slice(0, 60),
      size, weight, fg: hex(ink), bg: hex(bg),
      ratio: Math.round(ratio(ink, bg) * 100) / 100, floor,
    });
  }
  return rows;
}
"""


def audit(page: Page, state: str, width: str, theme: str) -> list[dict]:
    """Measure every text node on the page and inside any frame it holds."""
    rows = []
    for frame in page.frames:
        try:
            found = frame.evaluate(_AUDIT_JS)
        except Exception:  # a frame that navigated mid-audit has nothing to measure
            if frame is page.main_frame:  # the page itself does not: its failure is loud
                raise
            continue
        for row in found:
            rows.append({**row, "state": state, "width": width, "theme": theme,
                         "frame": "graph" if frame.parent_frame else "page"})
    return rows


def report(out: Path) -> str:
    """The contrast pass as markdown, written from every measurement in ``out``.

    Generated rather than transcribed: the numbers in the write-up are the ones the
    browser reported, and re-running the pass rewrites them. Groups the measurements
    by the ink-on-ground pair actually painted, since that is what a fix would change,
    and lists every pair below its AA floor with a state it appears in.
    """
    rows = [row for file in sorted(out.glob("contrast*.json"))
            for row in json.loads(file.read_text())]
    if not rows:
        return ""
    pairs: dict[tuple, dict] = {}
    for row in rows:
        key = (row["fg"], row["bg"], row["floor"])
        seen = pairs.setdefault(key, {"n": 0, "min": row, "example": row})
        seen["n"] += 1
        if row["ratio"] < seen["min"]["ratio"]:
            seen["min"] = row
    failures = {k: v for k, v in pairs.items() if v["min"]["ratio"] < k[2]}
    states = {(r["state"], r["width"], r.get("theme", "dark")) for r in rows}
    themes = sorted({r.get("theme", "dark") for r in rows})

    lines = [
        f"{len(rows):,} text nodes measured over {len(states)} state/width/theme visits, "
        f"{sum(1 for r in rows if r['ratio'] < r['floor']):,} below their WCAG AA floor.",
        "",
        *(f"- {theme}: {sum(1 for r in rows if r.get('theme', 'dark') == theme):,} nodes, "
          f"{sum(1 for r in rows if r.get('theme', 'dark') == theme and r['ratio'] < r['floor']):,}"
          " below AA" for theme in themes),
        "",
        "| ink | ground | ratio | floor | nodes | example |",
        "|---|---|---|---|---|---|",
    ]
    for (fg, bg, floor), seen in sorted(pairs.items(), key=lambda kv: kv[1]["min"]["ratio"]):
        mark = "**" if seen["min"]["ratio"] < floor else ""
        example = seen["example"]
        lines.append(
            f"| `{fg}` | `{bg}` | {mark}{seen['min']['ratio']:.2f}{mark} | {floor} | "
            f"{seen['n']} | {example['size']:g}px "
            f"{example['tag']} \"{example['text'][:28]}\" ({example['state']}) |"
        )
    lines += ["", f"{len(failures)} ink-on-ground pair below AA (in bold above)."
              if failures else "Every ink-on-ground pair clears AA."]
    return "\n".join(lines) + "\n"


def gallery(out: Path) -> str:
    """The matrix as one local page: each state's shot at every width, side by side.

    Sign-off is a person looking at every state, and that is 63 files in three folders.
    The page puts each state on one row under its own caption, in matrix order, so the
    review is a scroll. Local and gitignored, like the shots it links.
    """
    rows = []
    for shot in recipes():
        pair = "".join(
            f'<figure><figcaption>{theme} {width}</figcaption>'
            f'<a href="{theme}/{width}/{shot.name}.png">'
            f'<img src="{theme}/{width}/{shot.name}.png"></a>'
            "</figure>"
            for theme in THEMES
            for width in VIEWPORTS
            if (out / theme / width / f"{shot.name}.png").exists()
        )
        if pair:
            rows.append(f"<section><h2>{shot.name}</h2><p>{shot.caption}</p>"
                        f'<div class="pair">{pair}</div></section>')
    return f"""<!doctype html>
<meta charset="utf-8"><title>v1 acceptance matrix</title>
<style>
  body {{ background: #131110; color: #f2ede6; font: 15px/1.5 system-ui, sans-serif;
         margin: 0 auto; padding: 2rem; max-width: 1400px; }}
  h1 {{ font-size: 28px; }}
  h2 {{ font-size: 20px; margin-bottom: 0.2rem; }}
  section {{ border-top: 1px solid #37312b; padding-top: 1.5rem; margin-top: 2rem; }}
  p {{ color: #b4aca2; margin-top: 0; }}
  .pair {{ display: flex; gap: 1.5rem; align-items: flex-start; }}
  figure {{ margin: 0; }}
  figcaption {{ color: #8a8178; font-size: 12px; letter-spacing: 0.06em;
                text-transform: uppercase; margin-bottom: 0.4rem; }}
  img {{ max-height: 900px; width: auto; border: 1px solid #37312b; border-radius: 8px; }}
</style>
<h1>v1 acceptance matrix (#118)</h1>
<p>Every tab and state at phone (390), desktop (1440) and wide desktop (1920) width,
in each of the two palettes. Click a shot for the full-size image.</p>
{"".join(rows)}
"""


def shrink(image: Path) -> None:
    """Quantise a shot to a 256-colour palette in place.

    A screenshot of this app is flat dark surfaces, type and line art, so a palette
    holds it with no visible loss and about a fifth of the bytes. That is what makes
    a 46-shot matrix something the repo can carry beside the code it is evidence for.
    """
    from PIL import Image

    with Image.open(image) as shot:
        shot.convert("RGB").quantize(colors=256).save(image, optimize=True)


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("docs/design/acceptance/v1"))
    parser.add_argument("--only", help="capture only these states (comma-separated)")
    parser.add_argument("--gallery", action="store_true",
                        help="rebuild the review page from the shots already captured")
    args = parser.parse_args()

    if args.gallery:
        (args.out / "gallery.html").write_text(gallery(args.out))
        return

    from graph7ph import app as app_module
    from graph7ph.db import artifact_path

    shots = recipes()
    if args.only:
        wanted = args.only.split(",")
        shots = [s for s in shots if s.name in wanted]

    demo = app_module.build_app(artifact_path())

    port = free_port()
    # With the settings every real launch passes: Gradio 6 takes the theme and the
    # stylesheet at launch, so a page launched without them is not the shipped one.
    demo.launch(server_port=port, quiet=True, prevent_thread_lock=True, share=False,
                inbrowser=False, **app_module.launch_kwargs())
    url = f"http://127.0.0.1:{port}/"

    measurements: list[dict] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for theme, (width, options) in itertools.product(THEMES, VIEWPORTS.items()):
            directory = args.out / theme / width
            directory.mkdir(parents=True, exist_ok=True)
            context = browser.new_context(color_scheme=theme, **options)
            page = context.new_page()
            for shot in shots:
                throttle(page, 0)  # release any latency the state before emulated
                page.goto(url, wait_until="networkidle")
                # The opening page's charts are drawn by its script once it has its width.
                page.wait_for_timeout(1500)
                shot.steps(page)
                image = directory / f"{shot.name}.png"
                page.screenshot(path=image, full_page=True)
                shrink(image)
                measurements += audit(page, shot.name, width, theme)
                print(f"  {theme}/{width}/{shot.name}", flush=True)
            context.close()
        browser.close()

    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "contrast.json").write_text(json.dumps(measurements, indent=1) + "\n")
    (args.out / "contrast.md").write_text(report(args.out))
    (args.out / "gallery.html").write_text(gallery(args.out))
    for theme in THEMES:
        rows = [r for r in measurements if r["theme"] == theme]
        failures = [r for r in rows if r["ratio"] < r["floor"]]
        print(f"{theme}: {len(rows)} text nodes measured, {len(failures)} below AA")


if __name__ == "__main__":
    main()
