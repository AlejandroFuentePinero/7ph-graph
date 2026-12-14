"""The one categorical vocabulary (v1 visual direction §5), tested on its mapping."""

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


def test_every_hue_clears_the_contrast_floor_on_the_surface():
    # The in-repo half of the §5 re-check (the ΔE half stays the dataviz validator's
    # job): every hue must clear the 3:1 floor on the dark surface it is drawn on, so
    # a hue edited to an illegible value fails here rather than on the chart.
    surface = theme.TOKENS["surface"]
    for hue in palette.CATEGORICAL:
        assert theme.contrast_ratio(hue, surface) >= 3.0, hue


def test_the_broad_class_steps_are_steps_of_the_violet_that_clear_the_floor_on_the_card():
    # Issue #419: the broad classes of a pilot's Specialisation card take three steps
    # of one hue, on bars and slices that are graphics, so each is held to the 3:1
    # floor on the card it is drawn on (the deepest is the tightest, at 3.2:1). The
    # fullest is the palette's violet itself, and each later step is 17% further to
    # the card's surface, channel by channel.
    surface = theme.TOKENS["surface"]
    violet = palette.CATEGORICAL[6]

    assert palette.CLASS_STEPS[0] == violet and len(palette.CLASS_STEPS) == 3
    for at, step in enumerate(palette.CLASS_STEPS):
        assert theme.contrast_ratio(step, surface) >= 3.0, step
        toward = [round(int(violet[i:i + 2], 16)
                        + (int(surface[i:i + 2], 16) - int(violet[i:i + 2], 16)) * 0.17 * at)
                  for i in (1, 3, 5)]
        assert step == "#{:02x}{:02x}{:02x}".format(*toward), step
    ratios = [theme.contrast_ratio(step, surface) for step in palette.CLASS_STEPS]
    assert ratios == sorted(ratios, reverse=True) and round(ratios[-1], 1) == 3.2
    # No archetype on the card is a class's colour: they take the first five slots.
    assert not set(palette.CLASS_STEPS) & set(palette.CATEGORICAL[:5])


def test_a_cards_broad_classes_take_four_steps_of_the_violet_that_clear_the_floor():
    # Issue #432: a card's Usage card names four broad classes where a pilot's names
    # three. The four are spaced evenly between the fullest and the deepest of the
    # pilot card's steps, so the fourth goes between and not below the one already
    # held to the floor. Written out from the pick on #401, with each step's contrast
    # on the card's surface as measured there.
    surface = theme.TOKENS["surface"]

    assert palette.CARD_CLASS_STEPS == ("#9085e9", "#8379d1", "#766cba", "#6960a2")
    assert (palette.CARD_CLASS_STEPS[0], palette.CARD_CLASS_STEPS[-1]) == (
        palette.CLASS_STEPS[0], palette.CLASS_STEPS[-1])
    assert [round(theme.contrast_ratio(step, surface), 2)
            for step in palette.CARD_CLASS_STEPS] == [5.59, 4.68, 3.85, 3.16]
