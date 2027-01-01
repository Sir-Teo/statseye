"""Test recent Friday wins in Australian football. See football_weekday.md."""

from .afl_shared import run
from .football_weekday import Baseline, Trial

if __name__ == "__main__":
    run(__file__, __doc__, (Baseline, Trial), limit=0.15, expected=[True, False])
