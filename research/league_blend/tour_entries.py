"""Test differences in opponents' run lengths across all matches. See tour_entries.md."""

from .sports import VERSIONS
from .tour_dates import run_study
from .tour_runs import RunHistory

Baseline = VERSIONS["v50"][1]


class Trial(RunHistory, Baseline):
    def include(self, margin):
        return True


if __name__ == "__main__":
    run_study(
        __file__,
        __doc__,
        Trial,
        [False, False],
        months=(7, 3, 5, 9),
        baseline=Baseline,
        control="v48",
        previous="tour_follow.csv",
    )
