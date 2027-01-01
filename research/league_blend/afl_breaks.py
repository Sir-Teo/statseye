"""Compare a gradual break adjustment with unchanged Australian football odds."""

import argparse
from functools import partial
from math import exp

import numpy as np

from statseye.adaptive import Chances
from statseye.any_sport import names

from .afl import check_control, summarize
from .paired import Comparison
from .sports import SEASONS, VERSIONS, inputs, paired_models
from .strength import shift as previous_shift

Baseline = VERSIONS["v22"][1]


def adjustment(home, away):
    if home is None or away is None or not (0 < home <= 18 and 0 < away <= 18):
        return 0.0
    return 0.025 * (min(13, max(8, away)) - min(13, max(8, home)))


class Trial(Baseline):
    def __init__(self, *, sport, breaks=None, **options):
        super().__init__(sport=sport, **options)
        self.breaks = breaks
        self.afl = sport == "australian-football"

    def components(self, game):
        q, a, p = super().components(game)
        if not self.afl:
            return q, a, p
        days = tuple(self._adaptive.days_since(t, game) for t in names(game))
        if self.breaks is not None:
            previous = previous_shift(self, self._match(game), "afl") != 0
            self.breaks.append((*days, previous))
        shift = adjustment(*days)
        if not shift:
            return q, a, p
        home = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * home, p.draw, (1 - p.draw) * (1 - home))


def evaluate(results, seasons, cutoff, restart):
    breaks = []
    p, y, years = paired_models(
        "australian-football",
        seasons,
        cutoff,
        restart,
        Baseline,
        partial(Trial, breaks=breaks),
        check_inputs=True,
    )
    home, away, previous = np.asarray(breaks, dtype=float).T
    earlier = previous.astype(bool)
    affected = np.any(abs(p[:, 1] - p[:, 0]) > 1e-12, axis=1)
    if earlier.shape != affected.shape or (earlier & ~affected).any():
        raise ValueError("Unexpected coverage of the previous break rule")
    # Compare the predicted and observed win rates for teams returning
    # after 12–18 days against teams that played less than 12 days ago.
    longer, shorter = np.maximum(home, away), np.minimum(home, away)
    long = (longer >= 12) & (longer <= 18) & (shorter > 0) & (shorter < 12) & (y != 1)
    side = np.where(home[long] > away[long], 0, 2)
    conditional = p[long, 0, side] / (1 - p[long, 0, 1])
    if len(side):
        print(
            "Longer break",
            len(side),
            "wins",
            (y[long] == side).sum(),
            "expected",
            conditional.mean(),
        )
    groups = {"previous": earlier, "additional": affected & ~earlier}
    losses, net_picks = summarize(results, restart, p, y, years, groups=groups)
    return losses and bool(net_picks >= 0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    first, cutoff, last = SEASONS["afl"]
    if args.development:
        cutoff, last = first, cutoff - 1
    _, seasons = inputs("afl", first, last)
    results = Comparison()
    results.rows[0].extend(["changed_picks", "affected"])
    passed = [evaluate(results, seasons, cutoff, r) for r in (True, False)]
    if not args.development:
        check_control([r for r in results.rows if r[0] not in ("previous", "additional")])
    print("Passed", passed)
    if args.check:
        results.check(__file__)
        if passed != [False, False]:
            parser.exit(1, "Unexpected AFL break decision\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
