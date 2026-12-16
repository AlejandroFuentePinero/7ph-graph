import base64
import re

import pytest

from graph7ph import palette, theme


def test_every_shell_text_role_clears_wcag_aa_on_the_ground():
    # Each palette commits to a known ground, so every text role the shell sets must
    # be legible on it: WCAG AA body text is a 4.5:1 contrast ratio. A token edited to
    # an illegible value fails here rather than in someone's eyes.
    for name, tokens in theme.PALETTES.items():
        for role in ("text", "text-dim", "text-mute"):
            assert theme.contrast_ratio(tokens[role], tokens["bg"]) >= 4.5, (name, role)


def test_every_shell_text_role_clears_wcag_aa_on_the_card_surface():
    # Most of the app's text is not on the ground: an insight card, a chart, and the
    # graph all paint `--surface` underneath, so a role legible on the ground and not
    # on the card would pass the test above and fail the reader. The #118 acceptance
    # pass measures the rendered page and finds the dark muted role at its tightest
    # here (4.57:1), so this is the pair with no headroom to spare.
    for name, tokens in theme.PALETTES.items():
        for role in ("text", "text-dim", "text-mute"):
            assert theme.contrast_ratio(tokens[role], tokens["surface"]) >= 4.5, (name, role)


def test_papers_muted_ink_clears_aa_on_the_well_where_the_dark_ones_does_not():
    # Issue #451: Paper's muted ink was solved to hold 4.6 on all three of its grounds
    # (4.65 on the well, measured on #410). The dark one is 4.23 on its well, which is
    # why that pairing is banned (§2); the stylesheet is shared, so the ban stands.
    paper = theme.PALETTES["light"]
    for ground in ("bg", "surface", "surface-2"):
        assert theme.contrast_ratio(paper["text-mute"], paper[ground]) >= 4.6, ground
    assert round(theme.contrast_ratio(theme.TOKENS["text-mute"],
                                      theme.TOKENS["surface-2"]), 2) == 4.23


def test_the_accents_clear_the_ui_contrast_floor_on_the_ground():
    # The accent carries action and active state, the bright accent carries links and
    # on-surface emphasis; both must clear the 3:1 floor WCAG sets for UI and large
    # text on the ground they sit on.
    for name, tokens in theme.PALETTES.items():
        for role in ("accent", "accent-bright"):
            assert theme.contrast_ratio(tokens[role], tokens["bg"]) >= 3.0, (name, role)


def test_papers_primary_button_and_checkbox_tick_read_on_the_accent():
    # Issue #451: the primary button sets the ground on the accent, and Gradio draws
    # the checkbox tick in white on it. On Paper both are body-sized: 4.89 and 5.47
    # as measured on #410.
    paper = theme.PALETTES["light"]
    assert round(theme.contrast_ratio(paper["bg"], paper["accent"]), 2) == 4.89
    assert round(theme.contrast_ratio(theme.WHITE, paper["accent"]), 2) == 5.47


def test_the_hues_set_as_text_are_readable_on_every_ground():
    # A caption's figure (the blue), a finish above the middle (the aqua) and one
    # below it (the red) are body-sized text set in hues chosen for chart marks, so
    # they are held to AA body contrast (4.5:1), not the 3:1 UI floor, on the ground
    # and the card of each palette: a slot re-ordered must not quietly dim them.
    assert theme.FIGURE_BLUE == palette.CATEGORICAL[0]
    for name, tokens in theme.PALETTES.items():
        hues = palette.HUES[name].categorical
        for hue in (hues[0], hues[2], hues[7]):
            for ground in ("bg", "surface"):
                assert theme.contrast_ratio(hue, tokens[ground]) >= 4.5, (name, hue, ground)


def test_a_name_on_a_strip_segment_is_set_in_the_ink_that_reads_on_its_fill():
    # Issue #419: a segment of the Specialisation strip carries its archetype's
    # name on its fill, one of the chart's five hues or the grey every other
    # archetype shares. The name is body-sized text, so AA's 4.5:1, in whichever of
    # two inks reads better there. In the dark palette the two are the page's dark
    # ground and white, and the ground wins on all six, the tightest on the magenta at
    # 4.77:1. On Paper the ground is light, so the two are the ink and white (#451).
    fills = [*palette.CATEGORICAL[:5], "var(--text-mute)"]
    assert [theme.ink_on(fill) for fill in fills] == [
        f"var(--ink-on-hue-{n})" for n in range(1, 6)] + ["var(--ink-on-text-mute)"]

    dark = theme.variables("dark")
    fill_values = [dark[fill[6:-1]] for fill in fills]
    inks = [dark[theme.ink_on(fill)[6:-1]] for fill in fills]
    assert set(inks) == {theme.TOKENS["bg"]}
    ratios = [theme.contrast_ratio(ink, fill) for ink, fill in zip(inks, fill_values)]
    assert round(min(ratios), 2) == 4.77

    paper = theme.variables("light")
    for fill in fills:
        ink = paper[theme.ink_on(fill)[6:-1]]
        assert ink in (paper["text"], theme.WHITE)
        assert theme.contrast_ratio(ink, paper[fill[6:-1]]) >= 4.5, fill


def test_a_fill_with_no_ink_of_its_own_is_refused():
    # The ink on a fill is a variable a palette defines; a fill it was never defined
    # for (a hex, or a variable of another kind) would draw a name in no ink at all.
    for fill in ("#123456", "var(--border)"):
        with pytest.raises(ValueError, match="no ink is defined"):
            theme.ink_on(fill)


def test_the_two_faces_are_embedded_as_woff2_data_uris():
    # AC (#132, §3): the type system is two self-hosted faces, base64-embedded so the
    # Space serves no external font request. The stylesheet carries an @font-face for
    # each family with a woff2 data URI, and the fallback stacks name each family first.
    css = theme.build_css()

    for spec in theme.FONTS.values():
        assert f"font-family: '{spec['family']}'" in css
    assert css.count("src: url(data:font/woff2;base64,") == len(theme.FONTS)
    # No external font request: the faces travel in the CSS, never a gstatic link.
    assert "fonts.gstatic.com" not in css
    assert "fonts.googleapis.com" not in css
    # The display roles name the serif, the container the sans, each face first.
    assert theme.FONTS["display"]["family"] in theme.DISPLAY_STACK
    assert theme.FONTS["body"]["family"] in theme.FONT_STACK


def test_insight_card_and_control_panel_read_the_surface_tokens():
    # AC (#132, §12/§13): each plot is bounded in an insight card on the surface token,
    # and the controls sit in a raised control panel on the surface-2 well, one step
    # lighter. Both are defined once in the stylesheet, reading the tokens by role so a
    # hardcoded colour cannot creep in.
    css = theme.build_css()

    assert ".insight-card" in css
    assert ".control-panel" in css
    # The card is the surface; the panel is the raised well one step lighter.
    card = re.search(r"\.insight-card\s*\{(.*?)\}", css, re.DOTALL).group(1)
    panel = re.search(r"\.control-panel\s*\{(.*?)\}", css, re.DOTALL).group(1)
    assert "var(--surface)" in card
    assert "var(--surface-2)" in panel


def test_every_prose_role_takes_the_reading_measure_and_the_faq_is_the_exception():
    # AC (#85, criterion 4): "no line exceeds a comfortable measure at any viewport
    # width". Every prose role takes the measure directly, so the criterion holds
    # everywhere the app sets prose.
    css = theme.build_css()

    prose = re.search(r"\.prose p, \.prose li, \.t-lede, \.t-body\s*\{(.*?)\}", css, re.DOTALL)
    assert prose and f"max-width: {theme.MEASURE_CH}ch" in prose.group(1)

    # The full-width note boxes are the deliberate exceptions, held here so they read as
    # a decision rather than an oversight: the maintainer wants full-width boxes one
    # question per row, and a measure-bound paragraph inside a wide box was rejected
    # twice (2026-07-26). Their prose therefore runs the width of its box, which on a
    # wide monitor is longer than the measure. Criterion 4 is answered against that
    # layout, not the reverse. The privacy line on Pilots and the player leaderboard
    # is outside the measure as well: it is one line (#327), which the measure would
    # break in three.
    assert re.search(
        r"\.faq-card p, \.faq-card li, \.privacy-line \.t-body\s*\{[^}]*max-width: none",
        css,
    )
    # And no bound has crept back onto the card or a grid onto its container, either of
    # which would quietly undo the layout that was asked for. The card's one rule of
    # its own is where a jump to it stops (#338), which bounds nothing.
    assert not re.search(r"\.faq-card\s*\{[^}]*width", css)
    assert ".faq-grid" not in css


def test_the_default_gradio_footer_is_retired():
    # AC (#132 / #115): the "Built with Gradio / Use via API / Settings" footer is one
    # of the default-furniture tells; the stylesheet hides it so the app does not read
    # as a scaffold.
    css = theme.build_css()
    footer = re.search(r"footer\s*\{(.*?)\}", css, re.DOTALL)
    assert footer and "display: none" in footer.group(1)


def test_the_floating_component_label_over_a_plot_is_retired():
    # AC (#118): the same default furniture the footer rule retires, one level down.
    # Gradio floats a chip reading "Plot" over every `gr.Plot`, naming the component's
    # type over a card the app has already titled, and it was the one text in the
    # shipped theme that missed WCAG AA (`--text-mute` on `--surface-2` is 4.23:1). The
    # rule is scoped to the cards, so it cannot silently hide a label elsewhere.
    css = theme.build_css()
    rule = re.search(r"\.insight-card label\.float\s*\{(.*?)\}", css, re.DOTALL)
    assert rule and "display: none" in rule.group(1)


def test_the_head_carries_a_real_favicon():
    # AC (#115): a real favicon replaces Gradio's. The head fragment carries our own
    # icon as a self-hosted data URI (no external request, matching the embedded fonts).
    head = theme.build_head()

    icon = re.search(r"<link[^>]*rel=['\"]icon['\"][^>]*>", head)
    assert icon and "data:image/svg+xml" in icon.group(0)  # our own mark, self-hosted

    # And the same mark exists as a file, because the head alone does not reach the
    # browser in time: Gradio hands it to the page's script, by which point the
    # browser has asked for /favicon.ico, and that route is answered from
    # favicon_path. A mark that lives only in the head is the one the Space wore
    # Gradio's logo over.
    icon = theme.favicon_file()
    svg = icon.read_text()
    assert icon.suffix == ".svg"
    assert svg.count("<circle") == 3 and svg.count("<line") == 3  # the graph, not pips
    assert base64.b64encode(svg.encode()).decode() in head  # one mark, two carriers


def test_the_preview_card_names_the_tool_and_not_gradio():
    # AC (#115): the Open Graph / Twitter card a shared link unfurls from is the
    # app's own. It is not part of the head (#320): a preview fetcher runs no script,
    # and the head only reaches the page through one. `tests/test_serve.py` reads the
    # card off the page as served, which is where it has to be.
    card = theme.preview_tags()

    assert "og:title" not in theme.build_head()
    assert re.search(r"property=['\"]og:title['\"]", card)
    assert re.search(r"property=['\"]og:description['\"]", card)
    assert re.search(r"name=['\"]twitter:card['\"]", card)
    assert "7 Point Highlander" in card
    assert "gradio" not in card.lower()


def test_every_token_is_declared_exactly_once_in_each_palettes_block():
    # "Defined once and referenced by role" (AC): each palette's block declares each
    # token a single time, so no surface can quietly redefine --accent to its own
    # value and split the source of truth. Counts declarations, not formatting, so it
    # guards the property without pinning the exact CSS text.
    blocks = _palette_blocks(theme.build_css())
    for name, tokens in theme.PALETTES.items():
        for block in blocks[name]:
            for token, value in tokens.items():
                declared = re.findall(rf"(?m)^\s*--{re.escape(token)}\s*:\s*([^;]+);", block)
                assert declared == [value], f"{name}: --{token} declared as {declared}"


def _palette_blocks(css: str) -> dict[str, list[str]]:
    """Each palette's declarations, as the stylesheet writes them: the dark palette on
    a plain ``:root``, and Paper twice, once for a reader who pressed the switch and
    once for a first visit whose system asks for light."""
    dark = re.search(r"(?m)^:root \{(.*?)^\}", css, re.DOTALL)
    pressed = re.search(r'(?m)^:root:root\[data-theme="light"\] \{(.*?)^\}', css, re.DOTALL)
    system = re.search(
        r'(?m)^:root:root:not\(\[data-theme="dark"\]\) \{\s*'
        r"@media \(prefers-color-scheme: light\) \{(.*?)^  \}", css, re.DOTALL)
    assert dark and pressed and system, "the stylesheet defines both palettes"
    return {"dark": [dark.group(1)], "light": [pressed.group(1), system.group(1)]}


def test_every_variable_the_server_writes_takes_a_value_in_each_palette():
    # Issue #451: a card drawn on the server writes a hue, a class step, a step of the
    # first-played ramp or the ink on one of them as a variable, so each palette's
    # block must give every one of them a value, its own.
    blocks = _palette_blocks(theme.build_css())
    for name in theme.PALETTES:
        for block in blocks[name]:
            declared = dict(re.findall(r"--([\w-]+):\s*([^;]+);", block))
            assert declared == theme.variables(name), name
    assert theme.variables("light")["hue-1"] == "#0568ca"
    assert theme.variables("dark")["ink-on-first-played-4-1"] == theme.TOKENS["text"]


def test_no_colour_is_written_outside_the_palettes():
    # Issue #451: the stylesheet is the same for both palettes, so a colour written
    # into it as a literal is one palette's colour on the other's page. Outside the
    # palette blocks every colour is a variable, or a mix of variables in the browser.
    css = theme.build_css()
    for blocks in _palette_blocks(css).values():
        for block in blocks:
            css = css.replace(block, "")
    css = re.sub(r"url\(data:[^)]*\)", "", css)  # the embedded faces
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.DOTALL)  # comments name issues: #327
    literals = re.findall(
        r"#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b(?![\w-])|\brgba?\(|\bhsla?\(|"
        r"\b(?:white|black)\b(?![-\w])", css)
    assert not literals


def test_the_gradio_chrome_the_app_paints_never_falls_back_to_gradios_palette():
    # AC (#172): the #118 audit walks text nodes, so it never counted the 2px accent bar
    # under the selected tab, the radio mark or the chip fill, and 50 painted surfaces
    # across 12 state/width visits were still Gradio's own #3b82f6 or #52525b. They all
    # traced to a handful of vars left on their defaults. Each one is bound to a token in
    # `dark_theme` now, and this holds them there: a Gradio var re-chained upstream, or a
    # kwarg dropped in a future edit, resurfaces the blue in the app rather than here.
    #
    # `_get_theme_css` is private, but it is the only view of what actually ships: the
    # public `to_dict` gives the declared spec, and the whole point of the check is the
    # resolved chain (`--checkbox-label-background-fill-selected` looked bound and led
    # back to Gradio's zinc two hops later). The dark block is emitted after the light
    # one, so the last declaration of each var wins here exactly as it does in the app.
    css = theme.dark_theme()._get_theme_css()
    declared = dict(re.findall(r"(--[\w-]+):\s*([^;]+);", css))

    def resolve(name, seen=()):
        value = declared.get(name, "").strip()
        ref = re.fullmatch(r"var\((--[\w-]+)\)", value)
        if ref and ref.group(1) in declared and ref.group(1) not in seen:
            return resolve(ref.group(1), seen + (name,))
        return value

    # Every hue Gradio's own three ramps carry, not just the two the audit happened to
    # photograph: the ramps are declared in this same sheet, so a chain always bottoms
    # out in a hex and a var-prefix test would never fire. A token that ever matched one
    # of these would make the check unfalsifiable, so that is asserted rather than hoped.
    gradio_own = {
        v.strip().lower() for k, v in declared.items()
        if re.fullmatch(r"--(primary|secondary|neutral)-\d+", k)
    }
    assert not gradio_own & {v.lower() for v in theme.TOKENS.values()}
    painted = [
        "--color-accent",
        "--checkbox-label-background-fill", "--checkbox-label-background-fill-selected",
        "--checkbox-label-text-color", "--checkbox-label-text-color-selected",
        "--checkbox-label-border-color", "--checkbox-label-border-color-selected",
        "--checkbox-background-color", "--checkbox-background-color-selected",
        "--checkbox-border-color",
        "--button-secondary-background-fill", "--button-secondary-background-fill-hover",
        "--button-secondary-border-color",
        "--button-cancel-background-fill", "--button-cancel-border-color",
        "--border-color-accent", "--stat-background-fill",
    ]
    # A var Gradio renames or stops emitting resolves to "", which matches nothing and
    # would retire the guard on the very drift it is here to catch, so it fails instead.
    missing = [name for name in painted if name not in declared]
    assert not missing, f"no longer emitted by Gradio, so unguarded: {missing}"
    leaks = {name: resolve(name) for name in painted if resolve(name).lower() in gradio_own}
    assert not leaks, f"these paint Gradio's palette, not a token: {leaks}"
