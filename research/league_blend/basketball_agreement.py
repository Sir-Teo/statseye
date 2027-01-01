"""Basketball margin adjustments and agreement. See basketball_agreement.md."""

from . import basketball_venue, home_week
from .paired import VerifyTrial
from .sports import VERSIONS

Baseline, Current = VERSIONS["v35"]


class Trial(basketball_venue.Trial):
    @staticmethod
    def shift(combined, quick, adaptive):
        if all(combined * (p.home - p.away) > 0 for p in (quick, adaptive)):
            return 0.0
        return basketball_venue.Trial.shift(combined, quick, adaptive)


class Verified(VerifyTrial, Current):
    trial = Trial


if __name__ == "__main__":
    home_week.run(
        __file__,
        __doc__,
        (Baseline, Verified),
        "v34",
        0.15,
        expected=True,
        control="basketball_standings.csv",
        affected_tolerance=1e-12,
    )
