"""The one categorical colour vocabulary (v1 visual direction §5), as data.

The one eight-hue set the pages' own charts and figures draw their series and
kinds from, so a Deck is the same blue wherever it is drawn (the Plotly charts did
until #447 removed the last, and the pyvis graph its node kinds until #436). Wiring
the call sites onto it was the graph and chart child issues (#111, #112, #117).
This is presentation hue, distinct from the domain ``Colour`` (the Magic W/U/B/R/G
of a card): entities here are chart series and the kinds of things a page names.

The single source of truth is ``docs/design/v1-visual-direction.md`` §5. There are
two sets of the eight, one a palette (issue #451): the dark one, validated
colour-blind-safe on the dark card (``#1c1917``, worst adjacent CVD ΔE 8.4), and
Paper's, the same families stepped for the light card (``#fdfcf9``, worst adjacent
9.1). Each clears 3:1 on its own card. Re-validate after any hue change with the
``dataviz`` skill's CVD checker (the ΔE half this repo does not reimplement); the
``validate_palette.js`` it names ships with that skill, not this repo, so run it from
the skill's own directory::

    node validate_palette.js "#3987e5,#d95926,#199e70,#c98500,#d55181,#008300,#9085e9,#e66767" --mode dark --surface "#1c1917"
    node validate_palette.js "#0568ca,#e65f0d,#00785d,#ad8308,#e8538a,#299e1f,#5e4eb3,#be3a40" --mode light --surface "#fdfcf9"

and the contrast half is guarded in-repo by ``test_palette``.

What this module hands out is a stylesheet variable, never a hex: the server draws a
card before it can know which palette the reader's page is in, so it writes
``var(--hue-3)`` and the stylesheet gives that a value a palette (``values``).
"""

from collections.abc import Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Hues:
    """One palette's colours for marks: the eight series hues, the first-played
    ramp's four stops, and the two sets of broad-class steps."""

    categorical: tuple[str, ...]
    first_played: tuple[str, ...]
    class_steps: tuple[str, ...]
    card_class_steps: tuple[str, ...]


HUES: dict[str, Hues] = {
    "dark": Hues(
        # §5, slot order = index: slot 1 blue, slot 2 orange, ... slot 8 red.
        categorical=(
            "#3987e5",  # 1 blue
            "#d95926",  # 2 orange
            "#199e70",  # 3 aqua
            "#c98500",  # 4 yellow
            "#d55181",  # 5 magenta
            "#008300",  # 6 green
            "#9085e9",  # 7 violet
            "#e66767",  # 8 red
        ),
        # The first-played ramp (issue #346, the design doc's "The Community page"):
        # one hue stepped from deep to pale, for a quantity with an order, the year a
        # pilot first played, oldest first. The pilot orange (slot 2) is its second
        # stop, so the ramp reads as the pilots' own colour. Not a ninth categorical
        # hue: these are steps of one, and are only ever drawn touching each other in
        # a bar.
        first_played=("#9c3a12", "#d95926", "#ee8f5f", "#f6c3a3"),
        # The broad classes of a pilot's Specialisation card (issue #419): three steps
        # of the violet (slot 7), the largest class the fullest, each a further 17% of
        # the way to the card's surface (``#1c1917``). Violet, since no archetype on
        # the card has it: they take the first five slots. Steps of one hue and not
        # three hues, as the first-played ramp is: they are only ever drawn touching,
        # in share order, on the bars and in the pie. The deepest is 3.2:1 on the card
        # (``test_palette``).
        class_steps=("#9085e9", "#7c73c5", "#6960a2"),
        # The broad classes of a card's Usage card (issue #432), which names four where
        # a pilot's names three: four steps spaced evenly between the fullest and the
        # deepest of the three, so the fourth goes between them and not below the one
        # already at the floor. On the card they are 5.59, 4.68, 3.85 and 3.16 to 1.
        card_class_steps=("#9085e9", "#8379d1", "#766cba", "#6960a2"),
    ),
    # Paper (issue #451, the pick on #410): the same eight families in the same slots,
    # stepped for a light card, each at least 3.1 to 1 on the ground and the card. The
    # violet is deeper than that asks, so that its palest class step still clears 3 to
    # 1 (3.06): the steps are mixed toward the near-white card as the dark ones are
    # toward the dark card. The ramp's palest stop is 2.0 to 1 on the card, where the
    # dark one's would be 1.5.
    "light": Hues(
        categorical=("#0568ca", "#e65f0d", "#00785d", "#ad8308", "#e8538a", "#299e1f",
                     "#5e4eb3", "#be3a40"),
        first_played=("#9f3200", "#e65f0d", "#e28555", "#ddaa8a"),
        class_steps=("#5e4eb3", "#796cbf", "#9489cb"),
        card_class_steps=("#5e4eb3", "#7062bb", "#8275c3", "#9489cb"),
    ),
}


def _variables(prefix: str, count: int) -> tuple[str, ...]:
    return tuple(f"var(--{prefix}-{n})" for n in range(1, count + 1))


CATEGORICAL: tuple[str, ...] = _variables("hue", len(HUES["dark"].categorical))
CLASS_STEPS: tuple[str, ...] = _variables("class", len(HUES["dark"].class_steps))
CARD_CLASS_STEPS: tuple[str, ...] = _variables("card-class", len(HUES["dark"].card_class_steps))

# The longest first-played ramp the stylesheet defines. It is written before the
# record is read, so it defines one ramp for every length up to this, and a record
# with more years than this is refused (``first_played``). The record had four years
# when this was set (2026).
FIRST_PLAYED_MOST_YEARS = 8


def _ramp(stops: tuple[str, ...], years: int) -> list[str]:
    """``years`` colours along ``stops``, oldest first. The oldest takes the deep stop
    as it is, and the later years are spread from the second stop (the pilot orange)
    to the pale end along the line through the stops, so four take the four stops
    (and two, the deep stop and the orange).

    No step is read off between the deep stop and the orange: a shade there is too
    light for the page's light ink and too dark for its dark one (issue #363)."""
    deep, *later = stops
    channels = [[int(stop[i:i + 2], 16) for i in (1, 3, 5)] for stop in later]
    colours = [deep]
    for step in range(years - 1):
        at = step * (len(channels) - 1) / max(years - 2, 1)
        low = min(int(at), len(channels) - 2)
        mix = [round(a + (b - a) * (at - low))
               for a, b in zip(channels[low], channels[low + 1])]
        colours.append("#{:02x}{:02x}{:02x}".format(*mix))
    return colours


def first_played(years: int) -> list[str]:
    """``years`` colours of the first-played ramp, oldest first, as variables."""
    if years > FIRST_PLAYED_MOST_YEARS:
        raise ValueError(
            f"a first-played ramp of {years} years, past the {FIRST_PLAYED_MOST_YEARS} "
            "the stylesheet defines: raise palette.FIRST_PLAYED_MOST_YEARS")
    return [f"var(--first-played-{years}-{at})" for at in range(1, years + 1)]


def values(name: str) -> dict[str, str]:
    """Every variable this module hands out, as its value in the palette ``name``:
    the property name without its ``--``, to the hex."""
    hues = HUES[name]
    found = {f"hue-{n}": hue for n, hue in enumerate(hues.categorical, start=1)}
    found |= {f"class-{n}": step for n, step in enumerate(hues.class_steps, start=1)}
    found |= {f"card-class-{n}": step
              for n, step in enumerate(hues.card_class_steps, start=1)}
    for years in range(1, FIRST_PLAYED_MOST_YEARS + 1):
        for at, colour in enumerate(_ramp(hues.first_played, years), start=1):
            found[f"first-played-{years}-{at}"] = colour
    return found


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
