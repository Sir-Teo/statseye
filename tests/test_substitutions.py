from collections import Counter

import pytest

from statseye_lab.substitutions import Change, substitutions


def test_overlap_and_continuation_are_distinct():
    stints = [("A", 0, 4), ("A", 4, 10), ("B", 0, 3), ("C", 3, 4), ("D", 4, 10)]
    assert substitutions(stints, slots=2, end=10) == (
        Change(3, ("B",), ("C",)),
        Change(4, ("C",), ("D",)),
    )
    assert substitutions(reversed(stints), slots=2, end=10, breaks=[3]) == (
        Change(4, ("C",), ("D",)),
    )


def test_joint_changes_conserve_both_sides():
    shifts = [(x, 0, 5) for x in "ABC"] + [(x, 5, 10) for x in "DEF"]
    (change,) = substitutions(shifts, slots=3, end=10)
    leaving = Counter()
    entering = Counter()
    for i, j, w in change.credits():
        leaving[i] += w
        entering[j] += w
    assert leaving == dict.fromkeys("ABC", 1.0)
    assert entering == dict.fromkeys("DEF", 1.0)


def test_clips_overtime_and_zero_length():
    assert substitutions([("A", 0, 9), ("B", 9, 10), ("C", 1, 1)], slots=1, end=8) == ()


@pytest.mark.parametrize(
    "rows",
    [
        [],
        [("A", 0, 3)],
        [("A", 1, 5)],
        [("A", 0, 5), ("B", 1, 4)],
        [("A", 0, 3), ("A", 2, 5)],
        [("A", 0, 3), ("A", 0, 5)],
        [("A", 0, 5), ("A", 1, 5)],
        [("A", 0, 5), ("A", 4, 3)],
        [("A", 0, float("nan"))],
        [("A", -1, 5)],
        [("", 0, 5)],
    ],
)
def test_bad_clock_or_participant(rows):
    with pytest.raises(ValueError):
        substitutions(rows, slots=1, end=5)


@pytest.mark.parametrize(
    "args", [dict(end=0), dict(slots=True), dict(slots=0), dict(breaks=[5]), dict(breaks=[0])]
)
def test_invalid_frame(args):
    with pytest.raises(ValueError):
        substitutions([("A", 0, 5)], **dict(dict(slots=1, end=5), **args))
