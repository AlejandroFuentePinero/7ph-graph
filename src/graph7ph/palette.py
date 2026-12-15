"""The one categorical colour vocabulary (v1 visual direction §5), as data.

The one eight-hue set the Plotly charts and the pages' own figures draw their
series and kinds from, so a Deck is the same blue wherever it is drawn (the pyvis
graph drew its node kinds from it too, until #436 removed the last graph). Wiring
the call sites onto it was the graph and chart child issues (#111, #112, #117).
This is presentation hue, distinct from the domain ``Colour`` (the Magic W/U/B/R/G
of a card): entities here are chart series and the kinds of things a page names.

The single source of truth is ``docs/design/v1-visual-direction.md`` §5. The hues
are validated colour-blind-safe on the dark surface (``#1c1917``): worst adjacent
CVD ΔE 8.4, all eight clear 3:1 contrast. Re-validate after any hue change with the
``dataviz`` skill's CVD checker (the ΔE half this repo does not reimplement); the
``validate_palette.js`` it names ships with that skill, not this repo, so run it from
the skill's own directory::

    node validate_palette.js "#3987e5,#d95926,#199e70,#c98500,#d55181,#008300,#9085e9,#e66767" --mode dark --surface "#1c1917"

and the contrast half is guarded in-repo by ``test_palette``.
"""

from collections.abc import Iterable

# §5, slot order = index: slot 1 blue, slot 2 orange, ... slot 8 red.
CATEGORICAL: tuple[str, ...] = (
    "#3987e5",  # 1 blue
    "#d95926",  # 2 orange
    "#199e70",  # 3 aqua
    "#c98500",  # 4 yellow
    "#d55181",  # 5 magenta
    "#008300",  # 6 green
    "#9085e9",  # 7 violet
    "#e66767",  # 8 red
)


# The first-played ramp (issue #346, the design doc's "The Community page"): one hue
# stepped from deep to pale, for a quantity with an order, the year a pilot first
# played, oldest first. The pilot orange (slot 2) is its second stop, so the ramp
# reads as the pilots' own colour. Not a ninth categorical hue: these are steps of
# one, and are only ever drawn touching each other in a bar.
FIRST_PLAYED: tuple[str, ...] = ("#9c3a12", CATEGORICAL[1], "#ee8f5f", "#f6c3a3")


def first_played(years: int) -> list[str]:
    """``years`` colours along :data:`FIRST_PLAYED`, oldest first. The oldest takes
    the deep stop as it is, and the later years are spread from the pilot orange to
    the pale end along the line through the stops, so four take the four stops
    (and two, the deep stop and the orange).

    No step is read off between the deep stop and the orange: a shade there is too
    light for the page's light ink and too dark for its dark one (issue #363)."""
    deep, *later = FIRST_PLAYED
    stops = [[int(stop[i:i + 2], 16) for i in (1, 3, 5)] for stop in later]
    colours = [deep]
    for step in range(years - 1):
        at = step * (len(stops) - 1) / max(years - 2, 1)
        low = min(int(at), len(stops) - 2)
        mix = [round(a + (b - a) * (at - low)) for a, b in zip(stops[low], stops[low + 1])]
        colours.append("#{:02x}{:02x}{:02x}".format(*mix))
    return colours


# The broad classes of a pilot's Specialisation card (issue #419): three steps of the
# violet (slot 7), the largest class the fullest, each a further 17% of the way to
# the card's surface (``#1c1917``). Violet, since no archetype on the card has it:
# they take the first five slots. Steps of one hue and not three hues, as
# :data:`FIRST_PLAYED` is: they are only ever drawn touching, in share order, on the
# bars and in the pie. The deepest is 3.2:1 on the card (``test_palette``).
CLASS_STEPS: tuple[str, ...] = (CATEGORICAL[6], "#7c73c5", "#6960a2")

# The broad classes of a card's Usage card (issue #432), which names four where a
# pilot's names three: four steps spaced evenly between the fullest and the deepest
# of :data:`CLASS_STEPS`, so the fourth goes between them and not below the one
# already at the floor. On the card they are 5.59, 4.68, 3.85 and 3.16 to 1
# (``test_palette``).
CARD_CLASS_STEPS: tuple[str, ...] = (CATEGORICAL[6], "#8379d1", "#766cba", "#6960a2")


# §5: colour tops out at eight distinguishable series; past this there is no hue to
# give, never a ninth and never a cycle back to slot 1.
MAX_SLOTS = len(CATEGORICAL)


def assign(entities: Iterable[str]) -> dict[str, str | None]:
    """Map entities to hues in fixed slot order, keyed by entity (§5).

    The first :data:`MAX_SLOTS` distinct entities take :data:`CATEGORICAL` slots
    1..8 in the order given; a repeat shares its first slot. Past the eighth, an
    entity maps to ``None`` rather than a ninth hue or a cycle back to slot 1 (§5):
    the caller has more series than direct colour can tell apart.

    Keyed by entity so colour follows the entity, not its rank (the ADR-0013
    reversal, §9). Survivors keep their hue across a re-cut only when the caller
    assigns over the stable entity universe once and *filters* this map for the
    drawn series; re-calling ``assign`` on the filtered subset re-ranks it and
    repaints, the exact behaviour §5 forbids.
    """
    return {
        e: CATEGORICAL[i] if i < MAX_SLOTS else None
        for i, e in enumerate(dict.fromkeys(entities))
    }


# Each kind of thing on record takes a slot of the shared set in this fixed order,
# so it is drawn in one hue wherever it is drawn: the Community page's figures and
# the FAQ's category tags. It was the graph's colour by node kind until the app drew
# no graph (#436); the order is kept so every hue stays the one it was. Deck leads,
# so it lands on slot 1 (blue), the one worked example §5 names.
KIND_COLOURS = assign(("Deck", "Pilot", "Card", "Archetype", "Macro", "Event"))


# PROTOTYPE #410, to the end of the file. Every colour this module hands out is a
# stylesheet variable, so that a page drawn on the server follows the palette picked
# in the browser. The hexes above are kept as the dark palette's values
# (`prototype_410._values`) and for the three Plotly charts, which cannot read a
# variable (`hex_of`).
HEX_CATEGORICAL, HEX_CLASS_STEPS, HEX_CARD_CLASS_STEPS = CATEGORICAL, CLASS_STEPS, CARD_CLASS_STEPS
CATEGORICAL = tuple(f"var(--hue-{n})" for n in range(1, len(HEX_CATEGORICAL) + 1))
CLASS_STEPS = tuple(f"var(--class-{n})" for n in range(1, len(HEX_CLASS_STEPS) + 1))
CARD_CLASS_STEPS = tuple(f"var(--cclass-{n})" for n in range(1, len(HEX_CARD_CLASS_STEPS) + 1))
KIND_COLOURS = assign(("Deck", "Pilot", "Card", "Archetype", "Macro", "Event"))


def first_played(years: int) -> list[str]:  # noqa: F811
    return [f"var(--fp-{years}-{at})" for at in range(years)]


def hex_of(colour: str) -> str:
    """The dark theme's hex for one of the hue variables above."""
    return HEX_CATEGORICAL[CATEGORICAL.index(colour)]
