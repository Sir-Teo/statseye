"""Compare season margins and Quick by team experience. See nfl_experience.md."""

from statseye.league_blend import _clip

from . import nfl_form
from .nfl_history import SeasonMargins
from .paired import VerifyTrial
from .sports import VERSIONS

Baseline, Current = VERSIONS["v33"]


class Trial(SeasonMargins, Baseline):
    def shift(self, home, away, season, quick, z):
        games = min(self.count[home], self.count[away])
        prior = min(self.counts[key[1]] - self.count[key] for key in (home, away))
        target = (16 * season + prior * quick) / (16 + prior)
        if target * z <= 0:
            return 0.0
        weight = 0.15 * games / (games + 4)
        return _clip(weight * (target - z), 0.30) * min(1, abs(z) / 0.40)


class Verified(VerifyTrial, Current):
    trial = Trial


if __name__ == "__main__":
    nfl_form.run((Baseline, Verified), __file__, __doc__, expected=[True] * 3, slopes=True)
