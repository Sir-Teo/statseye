"""Simultaneous lineup changes on a continuous elapsed game clock."""

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite
from numbers import Real

from statseye.core import identifier


@dataclass(frozen=True, slots=True)
class Change:
    at: float
    leaving: tuple[str, ...]
    entering: tuple[str, ...]

    def credits(self):
        """Yield leaving ID, entering ID and fractional pairing weight."""
        for a in self.leaving:
            for b in self.entering:
                yield a, b, 1.0 / len(self.entering)


def _time(t):
    if not isinstance(t, Real) or isinstance(t, bool) or not isfinite(t) or t < 0:
        raise ValueError("expected finite nonnegative elapsed time")
    return float(t)


def substitutions(
    intervals: Iterable[tuple[str, float, float]],
    *,
    slots: int,
    end: float,
    breaks: Iterable[float] = (),
) -> tuple[Change, ...]:
    """Identify changes for a single fixed-size side on [0, end).

    Intervals are half open. Adjacent shifts of the same participant
    are continuous. Breaks suppress reporting at those exact instants
    while preserving lineup validation. Ignore time beyond the horizon.
    """
    end = _time(end)
    if type(slots) is not int or slots < 1 or not end:
        raise ValueError("positive lineup size and duration required")
    omit = {_time(t) for t in breaks}
    if any(t <= 0 or t >= end for t in omit):
        raise ValueError("break outside open interval")
    events = defaultdict(lambda: (set(), set()))
    events[0.0]
    events[end]
    for player, start, stop in intervals:
        identifier(player)
        start, stop = _time(start), _time(stop)
        if stop < start:
            raise ValueError("reversed interval")
        if start >= end or start == stop:
            continue
        stop = min(stop, end)
        if player in events[start][1] or player in events[stop][0]:
            raise ValueError("duplicate endpoint")
        events[start][1].add(player)
        events[stop][0].add(player)
    present = set()
    changes = []
    for t, (out, enter) in sorted(events.items()):
        if not out <= present or enter & (present - out):
            raise ValueError("overlapping or unmatched interval")
        present = (present - out) | enter
        if len(present) != (slots if t < end else 0):
            raise ValueError("inconsistent lineup size")
        if t and t < end and t not in omit and out - enter:
            changes.append(Change(t, tuple(sorted(out - enter)), tuple(sorted(enter - out))))
    return tuple(changes)
