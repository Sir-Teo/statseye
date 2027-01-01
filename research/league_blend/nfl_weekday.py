"""Test recent Monday wins in the NFL. See football_weekday.md."""

from . import nfl_form
from .football_weekday import Baseline, VerifiedNFL

if __name__ == "__main__":
    nfl_form.run(
        (Baseline, VerifiedNFL),
        __file__,
        __doc__,
        expected=[True] * 3,
        slopes=True,
        version="v51",
        previous="nfl_experience.csv",
    )
