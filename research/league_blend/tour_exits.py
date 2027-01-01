"""Adjust tennis confidence using run lengths before losses. See tour_exits.md."""

from math import log

from .paired import VerifyTrial
from .sports import VERSIONS
from .strength import adjusted
from .tour_dates import run_study
from .tour_runs import RunHistory

Baseline, Current = VERSIONS["v51"]


class Trial(RunHistory, Baseline):
    def include(self, margin):
        return margin < 0

    def adjust(self, p, gap, seen):
        if p.draw >= 1 / 3 or abs(p.home - p.away) <= 1e-15:
            return p
        limit = min(0.15, abs(log(p.home / p.away)) / 2)
        shift = max(-limit, min(limit, 0.25 * gap * 40 / (40 + seen)))
        new = adjusted(p, shift)
        if any((x == max(p)) != (y == max(new)) for x, y in zip(p, new, strict=True)):
            raise ValueError("Tennis confidence changed a favorite")
        return new


class Verified(VerifyTrial, Current):
    trial = Trial


if __name__ == "__main__":
    run_study(
        __file__,
        __doc__,
        Trial,
        [True, True],
        months=(7, 3, 5, 9),
        baseline=Baseline,
        verified=Verified,
        control="v48",
        previous="tour_follow.csv",
    )
