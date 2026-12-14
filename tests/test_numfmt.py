"""The one numeric convention (v1 visual direction §4), tested on its strings."""

from graph7ph import numfmt
from graph7ph.numfmt import count_of, score, share


def test_share_is_written_to_the_whole_percent():
    # Issue #399's examples from the 2026-12-12 build: two decimals on counts this
    # size claim a precision the count cannot carry.
    assert share(33 / 170) == "19%"  # a pilot's events
    assert share(48 / 87) == "55%"  # an archetype pair's lead
    assert share(17 / 24) == "71%"  # a card pair table cell
    assert share(35 / 97) == "36%"  # a card's archetypes


def test_share_keeps_two_decimals_below_one_percent():
    # The fringe case the .2~% axis format exists for: a card in a handful of a
    # 2000-deck year sits under 1%, and a whole-percent rounding would floor it to
    # "0%" or a "<1%" that erases the ratio.
    assert share(0.0012) == "0.12%"
    assert share(1 / 170) == "0.59%"  # a one-event pilot


def test_share_keeps_two_decimals_above_ninety_nine_percent():
    # The same at the other end (ruled 2026-12-14, #399): 1,814 of Baleful Strix's
    # 1,818 decks run Polluted Delta, and a whole "100%" beside "1,814 / 1,818"
    # claims every one of them.
    assert share(1814 / 1818) == "99.78%"


def test_share_rounds_a_half_up():
    # One deck of eight reads as a reader rounds it, not to the even neighbour.
    assert share(1 / 8) == "13%"


def test_share_trims_insignificant_trailing_zeros():
    assert share(0.005) == "0.5%"
    assert share(0.1) == "10%"
    assert share(1.0) == "100%"
    assert share(0.0) == "0%"


def test_count_of_total_is_thousands_commad_with_a_unit():
    assert count_of(134, 2000, "decks") == "134 / 2,000 decks"


def test_count_of_total_takes_no_unit_when_the_denominator_has_none():
    # The head-to-head field size is teams or ranking slots, not decks, so the
    # placement-over-field reads without a unit: "5 / 143", not "5 / 143 decks".
    assert count_of(5, 143, "") == "5 / 143"


def test_count_of_marks_each_half_on_its_own_provenance():
    # An imputed value is one a rule here produced, not one the source supplied
    # (issue #166): Pats Birthday Brawl's field of 24 is MIN_CUT_FIELD's floor and
    # SSWam's 88 is the source's own, and unmarked they read alike. The halves are
    # marked apart because they are decided apart: 27 decks carry a placement read
    # off a deck title or derived from a cut, against fields the source counted.
    assert count_of(3, 24, total_imputed=True) == "3 / 24*"
    assert count_of(3, 88, count_imputed=True) == "3* / 88"
    assert count_of(3, 24, count_imputed=True, total_imputed=True) == "3* / 24*"
    assert count_of(5, 88) == "5 / 88"


def test_score_is_two_decimals_carrying_the_sense_once():
    assert score(0.62) == "0.62 (1 = 1st)"


def test_score_keeps_both_decimals_and_rounds_to_two():
    assert score(1.0) == "1.00 (1 = 1st)"
    assert score(0.617) == "0.62 (1 = 1st)"


def test_score_marks_a_finish_the_project_decided():
    # The other half of issue #166's disclosure: a minted or rescaled norm is a
    # finish a pass here produced, and the mark sits on the number rather than
    # after the parenthetical, which belongs to every score alike.
    assert score(0.62, imputed=True) == "0.62* (1 = 1st)"
    assert score(0.62, sense=False, imputed=True) == "0.62*"


def test_score_drops_the_sense_where_the_reader_is_already_told_it():
    # The sense is stated once, not once per number: a readout that sits beside its own
    # labelled axis would print it twice, which is the "same quantity two ways" this
    # module exists to prevent. The value is unchanged, only the parenthetical goes.
    assert score(0.62, sense=False) == "0.62"
    assert score(0.617, places=3, sense=False) == "0.617"


def test_a_change_in_a_share_is_signed_and_written_as_the_share_is():
    # Issue #329: a card's adoption against last year's. The difference of two
    # shares, in the form the shares themselves take, so 32% up to 34% reads +2%.
    # The sign is always there, since the direction is the figure.
    assert numfmt.share_change(0.3412, 0.3181) == "+2%"
    assert numfmt.share_change(0.05, 0.062) == "\u22121%"
    assert numfmt.share_change(0.2, 0.2) == "0%"
    # Too small to write is no change, not a signed nothing.
    assert numfmt.share_change(0.20001, 0.2) == "0%"
    # The difference of the two shares as they are written: 34.49% and 31.51% read
    # 34% and 32%, which are 2 apart, where the fractions are 2.98 apart and would
    # print +3% beside two numbers a reader can subtract.
    assert numfmt.share_change(0.3449, 0.3151) == "+2%"


def test_a_change_keeps_the_decimals_of_the_shares_it_sits_between():
    # Issue #399: a share under 1% or over 99% keeps two decimals, so a change from
    # or to one is written exactly, or it stops adding up: 0.59% and +1.41% make 2%,
    # where a whole "+1%" would not.
    assert numfmt.share_change(0.02, 1 / 170) == "+1.41%"
    assert numfmt.share_change(1814 / 1818, 0.995) == "+0.28%"
