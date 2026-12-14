"""The one numeric convention (v1 visual direction §4), as pure functions.

Every share, count-plus-sample-size, and inverted-finish score the app prints is
written one way, produced here so the strings cannot drift chart to chart. Pure
string functions: no Plotly, no HTML, so the convention is tested on its output
and the renderers only interpolate what these return.
"""

from decimal import ROUND_HALF_UP, Decimal


# The one mark for an imputed value (CONTEXT.md's term, v1 visual direction §4),
# appended to the number the project decided rather than the source supplying it. A
# single glyph carrying a single meaning, so one legend line beside the surface
# explains every one of them (issue #166); the rule that produced the value stays
# queryable rather than drawn, since a reader is being told the number is ours, not
# which pass minted it.
IMPUTED_MARK = "*"


def percent(fraction: float) -> Decimal:
    """The percent a share is written as: whole, except within a point of either
    end, where two decimals keep it from reading as all or nothing.

    Rounded half up, as a reader rounds (one deck of eight is 13%). The float is
    cut to nine places first so its binary noise cannot push a half below the line.
    Public so an order can key on a share at the resolution it is written.
    """
    pct = Decimal(f"{fraction * 100:.9f}")
    step = Decimal("1") if 1 <= pct <= 99 else Decimal("0.01")
    return pct.quantize(step, rounding=ROUND_HALF_UP)


def _written(pct: Decimal) -> str:
    """A percent with insignificant trailing zeros trimmed: ``6.70`` -> ``"6.7%"``."""
    text = f"{pct:f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return f"{text}%"


def share(fraction: float) -> str:
    """A share as a whole percent: ``0.1941`` -> ``"19%"``.

    A count of a few hundred cannot carry two decimals (issue #399), so a share is
    written to the whole percent. Within a point of either end it keeps two
    decimals, trimmed: a sub-1% share reads its real value (``0.12%``) rather than a
    rounded ``0%`` or a ``<1%`` that erases the ratio, and 1,814 of 1,818 reads
    ``99.78%`` rather than a ``100%`` that claims every one.
    """
    return _written(percent(fraction))


def share_change(now: float, before: float) -> str:
    """How far a share moved, signed, in the form the shares take:
    ``share_change(0.3412, 0.3181)`` -> ``"+2%"``.

    The difference of the two shares as :func:`share` writes them, not of the
    fractions behind them, so the three numbers a reader sees add up: 32% and +2%
    make 34%, where the unrounded gap would print +3%. Written exactly, not rounded
    again, so a change from a share that keeps its decimals keeps them too: 0.59%
    and +1.41% make 2%. Read beside the share it started from, so it reads as the
    points between two shares and not as a rate of growth. No movement at that
    precision is ``"0%"`` with no sign, since a signed nothing claims a direction.
    """
    moved = percent(now) - percent(before)
    if moved == 0:
        return "0%"
    return ("+" if moved > 0 else "\u2212") + _written(abs(moved))


def count_of(
    count: int,
    total: int,
    unit: str = "",
    *,
    count_imputed: bool = False,
    total_imputed: bool = False,
) -> str:
    """A count against its sample size: ``count_of(134, 2000, "decks")`` ->
    ``"134 / 2,000 decks"``.

    The one sample-size form, retiring the ``n=12`` / ``12/2000 decks`` split:
    both numbers thousands-comma'd, a spaced slash, the unit appended when the
    denominator names one (``"decks"``) and omitted when it does not.

    The two flags mark either half as a number the project decided rather than the
    source supplying it (:data:`IMPUTED_MARK`, issue #166). Marked separately
    because the halves have separate provenance and a reader is being told which
    number is ours: a head-to-head's ``3 / 24*`` is a 3rd the source recorded
    against a field Rule B floored, and ``3* / 24`` is a placement recovered from a
    deck title against a field the source counted. Each mark rides its own number
    rather than the unit behind it or the string as a whole.
    """
    numerator = f"{count:,}{IMPUTED_MARK if count_imputed else ''}"
    ratio = f"{numerator} / {total:,}{IMPUTED_MARK if total_imputed else ''}"
    return f"{ratio} {unit}" if unit else ratio


def score(value: float, places: int = 2, sense: bool = True, imputed: bool = False) -> str:
    """An inverted-finish score, with the sense once: ``0.62`` -> ``"0.62 (1 = 1st)"``.

    The finish flipped so higher is better (1 a win); the parenthetical states
    which end is good once, rather than spelling out both ends on every readout.

    Two decimals suit a readout of one pilot's own finish, which is all most of
    these are. ``places`` exists for the one surface that reads as a comparison:
    the race hover, where the running score puts the leaderboard's own numbers on
    the chart's right edge (ADR 0017) and the board is separated by thousandths.
    At two decimals half the drawn eight print as ties they are not, so a reader
    hovering two lines to tell them apart is shown one number.

    ``sense=False`` drops the parenthetical for a readout whose own axis already
    carries it (``app._SCORE_DIRECTION``), which is the same rule stated from the
    other side: once, and in the place a reader is already looking. The landscape's
    hover takes it, since it labels its two halves and repeating the sense inside
    one of them costs the label its shape.

    ``imputed`` marks the number as one the project decided (:data:`IMPUTED_MARK`,
    issue #166), which for a finish means the norm behind it was minted or rescaled
    here rather than scored by the source. It sits on the number, ahead of the
    parenthetical, which qualifies every score alike and is nobody's provenance.
    """
    mark = IMPUTED_MARK if imputed else ""
    return f"{value:.{places}f}{mark}" + (" (1 = 1st)" if sense else "")


# The chart axes generate their own ticks client-side, so they carry the same
# conventions as the functions above in d3's format language, kept here beside them
# so an axis and a readout can never state the same quantity two ways.
# A share axis: two decimals with trailing zeros trimmed. Not share()'s whole
# percent: a tick is an exact round value, and a 2.5% gridline labelled "3%" would
# misplace every point read against it.
SHARE_TICKFORMAT = ".2~%"
# A 0-1 score axis: two fixed decimals for a tabular tick column (unlike the
# trimmed readout); score() carries the sense on the hover.
SCORE_TICKFORMAT = ".2f"
