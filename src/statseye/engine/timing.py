"""When a showing still counts as one a forecast could have been made at.

One policy, held by a competition's registration and read by everything
that judges time: sightings, coverage, the warnings on a forecast, a
faithful replay or score, and the report on a feed's health. They used
to share only a number written in several places.
"""

from dataclasses import dataclass
from math import isfinite
from numbers import Real


@dataclass(frozen=True, slots=True)
class Timing:
    """How late a moment's showing may be and still count as observed.

    ``late`` bounds two things, in seconds: the time from the source's own
    stamp for the action that showed a moment to its receipt, and the time
    since the receipt before, when a record of receipts says how long
    nothing was asked. Two minutes is a choice and not a measurement.
    """

    late: float = 120.0

    def __post_init__(self):
        if (
            isinstance(self.late, bool)
            or not isinstance(self.late, Real)
            or not isfinite(self.late)
            or not self.late > 0
        ):
            raise ValueError("late is a positive number of seconds")

    def slow(self, lag: float | None, waited: float | None) -> bool:
        """Whether a showing came too late, by the source's stamp or after a gap."""
        return any(span is not None and span > self.late for span in (lag, waited))

    def to_dict(self) -> dict:
        return {"late": self.late}


TIMING = Timing()
"""The policy a competition has when its registration names none."""


def policy(timing: Timing, late: float | None) -> Timing:
    """A policy with its allowance replaced for one question, or as it is."""
    return timing if late is None else Timing(late)


__all__ = ["TIMING", "Timing", "policy"]
