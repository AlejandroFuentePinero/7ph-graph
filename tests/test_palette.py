"""The one categorical vocabulary (v1 visual direction §5), tested on its mapping."""

import pytest

from graph7ph import palette, theme


def test_distinct_entities_take_the_palette_in_fixed_slot_order():
    # §5: assigned in fixed slot order, the first entity slot 1 (blue), the
    # second slot 2 (orange), keyed by the entity so a chart or the graph looks a
    # series up by name, not by its position on screen.
    slots = palette.assign(["aggro", "control", "midrange"])
    assert slots == {
        "aggro": palette.CATEGORICAL[0],
        "control": palette.CATEGORICAL[1],
        "midrange": palette.CATEGORICAL[2],
    }


def test_a_repeated_entity_shares_one_slot():
    # An entity that appears twice is one entity, one hue: the repeat must not burn
    # a second slot and shove the next entity onto slot 3.
    slots = palette.assign(["aggro", "aggro", "control"])
    assert slots == {
        "aggro": palette.CATEGORICAL[0],
        "control": palette.CATEGORICAL[1],
    }


def test_past_eight_entities_the_ninth_gets_no_hue_never_a_cycle():
    # §5: colour tops out at eight distinguishable series. Past eight assign never
    # generates a ninth hue and never cycles back to slot 1, so an overflow entity
    # maps to None, not to blue.
    entities = [f"e{n}" for n in range(10)]
    slots = palette.assign(entities)
    assert [slots[e] for e in entities[:8]] == list(palette.CATEGORICAL)
    assert slots["e8"] is None
    assert slots["e9"] is None
    assert palette.MAX_SLOTS == 8


def test_a_recut_never_repaints_the_surviving_entities():
    # §5, the ADR-0013 reversal: colour follows the entity, never its rank. Because
    # the mapping is keyed by entity, a filter that changes the series count is a
    # filter over this map, not a re-rank of the drawn set, so dropping a middle
    # entity leaves every survivor on its own hue instead of sliding it up a slot.
    universe = ["aggro", "burn", "control", "midrange"]
    scale = palette.assign(universe)
    recut = ["aggro", "control", "midrange"]  # a filter drops "burn"
    drawn = {e: scale[e] for e in recut}
    assert drawn == {
        "aggro": palette.CATEGORICAL[0],
        "control": palette.CATEGORICAL[2],  # still slot 3, not repainted to slot 2
        "midrange": palette.CATEGORICAL[3],
    }


def test_every_hue_clears_the_contrast_floor_on_its_own_palettes_grounds():
    # The in-repo half of the §5 re-check (the ΔE half stays the dataviz validator's
    # job): every hue must clear the 3:1 floor on the card it is drawn on, in each
    # palette, so a hue edited to an illegible value fails here rather than on the
    # chart. Paper's (#451) also clear it on the ground, at 3.1 or more as measured
    # on #410: on a light page a mark is as often on the ground as on a card.
    for name, hues in palette.HUES.items():
        tokens = theme.PALETTES[name]
        assert len(hues.categorical) == palette.MAX_SLOTS
        for hue in hues.categorical:
            assert theme.contrast_ratio(hue, tokens["surface"]) >= 3.0, (name, hue)
    paper = theme.PALETTES["light"]
    assert min(theme.contrast_ratio(hue, ground)
               for hue in palette.HUES["light"].categorical
               for ground in (paper["bg"], paper["surface"])) >= 3.1


def test_a_hue_is_handed_out_as_the_variable_both_palettes_define():
    # Issue #451: the server draws a card before it can know which palette the reader
    # has, so a hue it writes is the stylesheet's variable for that slot, and each
    # palette gives the slot its own value. Slot order is the same in both.
    assert palette.CATEGORICAL[0] == "var(--hue-1)"
    assert palette.CATEGORICAL[7] == "var(--hue-8)"
    for name in ("dark", "light"):
        values = palette.values(name)
        assert [values[f"hue-{n}"] for n in range(1, 9)] == list(
            palette.HUES[name].categorical)
    # The dark set is main's, slot for slot; Paper's is the pick on #410.
    assert palette.HUES["dark"].categorical[0] == "#3987e5"
    assert palette.HUES["light"].categorical == (
        "#0568ca", "#e65f0d", "#00785d", "#ad8308", "#e8538a", "#299e1f", "#5e4eb3",
        "#be3a40")


def test_the_broad_class_steps_are_steps_of_the_violet_that_clear_the_floor_on_the_card():
    # Issue #419: the broad classes of a pilot's Specialisation card take three steps
    # of one hue, on bars and slices that are graphics, so each is held to the 3:1
    # floor on the card it is drawn on (the deepest is the tightest, at 3.2:1). The
    # fullest is the palette's violet itself, and each later step is 17% further to
    # the card's surface, channel by channel.
    dark = palette.HUES["dark"]
    surface = theme.TOKENS["surface"]
    violet = dark.categorical[6]

    assert palette.CLASS_STEPS == ("var(--class-1)", "var(--class-2)", "var(--class-3)")
    assert dark.class_steps[0] == violet and len(dark.class_steps) == 3
    for at, step in enumerate(dark.class_steps):
        assert theme.contrast_ratio(step, surface) >= 3.0, step
        toward = [round(int(violet[i:i + 2], 16)
                        + (int(surface[i:i + 2], 16) - int(violet[i:i + 2], 16)) * 0.17 * at)
                  for i in (1, 3, 5)]
        assert step == "#{:02x}{:02x}{:02x}".format(*toward), step
    ratios = [theme.contrast_ratio(step, surface) for step in dark.class_steps]
    assert ratios == sorted(ratios, reverse=True) and round(ratios[-1], 1) == 3.2
    # No archetype on the card is a class's colour: they take the first five slots.
    assert not set(dark.class_steps) & set(dark.categorical[:5])


def test_paper_steps_the_violet_toward_its_own_card_and_holds_the_floor():
    # Issue #451: Paper's class steps are its violet mixed toward its near-white card
    # as the dark ones are mixed toward the dark card, so on a light page they get
    # paler rather than darker, and the palest still clears 3:1 (3.06, measured on
    # #410). Written out from the issue.
    paper = palette.HUES["light"]
    card = theme.PALETTES["light"]["surface"]

    assert paper.class_steps == ("#5e4eb3", "#796cbf", "#9489cb")
    assert paper.card_class_steps == ("#5e4eb3", "#7062bb", "#8275c3", "#9489cb")
    for step in (*paper.class_steps, *paper.card_class_steps):
        assert theme.contrast_ratio(step, card) >= 3.0, step
    assert round(theme.contrast_ratio(paper.class_steps[-1], card), 2) == 3.06


def test_a_cards_broad_classes_take_four_steps_of_the_violet_that_clear_the_floor():
    # Issue #432: a card's Usage card names four broad classes where a pilot's names
    # three. The four are spaced evenly between the fullest and the deepest of the
    # pilot card's steps, so the fourth goes between and not below the one already
    # held to the floor. Written out from the pick on #401, with each step's contrast
    # on the card's surface as measured there.
    dark = palette.HUES["dark"]
    surface = theme.TOKENS["surface"]

    assert palette.CARD_CLASS_STEPS == tuple(f"var(--card-class-{n})" for n in range(1, 5))
    assert dark.card_class_steps == ("#9085e9", "#8379d1", "#766cba", "#6960a2")
    assert (dark.card_class_steps[0], dark.card_class_steps[-1]) == (
        dark.class_steps[0], dark.class_steps[-1])
    assert [round(theme.contrast_ratio(step, surface), 2)
            for step in dark.card_class_steps] == [5.59, 4.68, 3.85, 3.16]


def test_the_first_played_ramp_is_a_variable_a_step_with_each_palettes_own_stops():
    # Issue #451: a Community bar's colours are variables, one a step of a ramp of a
    # given length, so the bar follows the palette. The dark ramp is main's: four
    # years take its four stops. Paper's palest stop is 2.0 to 1 on its card, where
    # main's palest would be 1.5 (measured on #410).
    assert palette.first_played(3) == [
        "var(--first-played-3-1)", "var(--first-played-3-2)", "var(--first-played-3-3)"]
    dark, light = palette.values("dark"), palette.values("light")
    assert [dark[f"first-played-4-{at}"] for at in range(1, 5)] == [
        "#9c3a12", "#d95926", "#ee8f5f", "#f6c3a3"]
    assert [light[f"first-played-4-{at}"] for at in range(1, 5)] == [
        "#9f3200", "#e65f0d", "#e28555", "#ddaa8a"]
    # Two years take the deep stop and the orange, never a shade between (#363).
    assert [dark[f"first-played-2-{at}"] for at in (1, 2)] == ["#9c3a12", "#d95926"]
    card = theme.PALETTES["light"]["surface"]
    assert round(theme.contrast_ratio(light["first-played-4-4"], card), 1) == 2.0
    assert round(theme.contrast_ratio("#f6c3a3", card), 1) == 1.5


def test_a_ramp_longer_than_the_stylesheet_defines_is_refused():
    # The stylesheet defines a ramp for every length up to the cap, since it is written
    # before the record is read. A record with more years than that would draw bars
    # with no colour at all, so it fails here, loudly, instead.
    palette.first_played(palette.FIRST_PLAYED_MOST_YEARS)
    with pytest.raises(ValueError, match="FIRST_PLAYED_MOST_YEARS"):
        palette.first_played(palette.FIRST_PLAYED_MOST_YEARS + 1)
