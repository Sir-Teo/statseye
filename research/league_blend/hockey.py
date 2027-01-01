"""Two independent changes to hockey draw probabilities. See hockey.md."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial

import numpy as np

from statseye.adaptive import Chances

from .report import scores
from .sports import VERSIONS, inputs, paired_models

Baseline = VERSIONS["v7"][1]

BLOCKS = {
    "primary": (1980, 1992, 1998),
    "seventies": (1970, 1970, 1979),
    "later": (1999, 1999, 2003),
    "modern": (2005, 2010, 2015),
    "early": (1917, 1917, 1949),
}
DEV = {str(y): (y, y, last) for y, last in [(1980, 1991), (1950, 1969), (2005, 2009)]}


class Trial(Baseline):
    def __init__(self, *, flags, sport, promotion):
        self.flags = flags
        super().__init__(sport=sport, promotion=promotion)
        self.count = self.level = 0.0

    def learn_day(self, games):
        super().learn_day(games)
        keep = 0.5 ** (len(games) / 400)
        self.count = keep * self.count + len(games)
        self.level = keep * self.level + sum(g.margin == 0 for g in games)

    def forecast(self, game):
        self.flags.append(self.draws == 0)
        p = super().forecast(game)
        if self.draws:
            _, _, win = self._mix._project(self._match(game))
            shape = (
                (1 - 0.65 * (2 * win - 1) ** 2) * (self._mix.games + 32) / (self._mix.balance + 32)
            )
            target = min(0.99, (self.level + 21) / (self.count + 150) * (0.5 + 0.5 * shape))
            draw = p.draw + 0.6 * min(1, 12 * self.draws / self.prior) * (target - p.draw)
        elif self.prior > 60:
            draw = p.draw * (0.1 + 0.9 * 0.5 ** ((self.prior - 60) / 10))
        else:
            return p
        weight = (1 - draw) / (1 - p.draw)
        return Chances(p.home * weight, draw, p.away * weight)


def compare(job):
    label, (start, cutoff, end), restart = job
    sport, seasons = inputs("nhl", cutoff if restart else start, end)
    flags = []
    p, y, _ = paired_models(
        sport, seasons, cutoff, restart, Baseline, partial(Trial, flags=flags), draw_change=True
    )
    # No update uses the revised draw mass. Masking one branch reproduces
    # the other trial with the same learning history.
    first = np.array(flags)
    values = []
    for mask in (~first, first):
        trial = p.copy()
        trial[~mask, 1] = p[~mask, 0]
        errors = (trial[:, :, 1] - (y == 1)[:, None]) ** 2
        values.append(np.dstack((scores(trial, y), errors)))
    return label, restart, np.array(values), (p[:, 0, 1] != p[:, 1, 1]) & first, y == 1


def decisions(samples):
    expected = {
        "primary": (6982, 7029),
        "seventies": (6687, 6735),
        "later": (6051, 6066),
        "transfer": (12738, 12801),
        "modern": (6838, 6870),
        "early": (4974, 5055),
    }
    for name, counts in expected.items():
        for restart, n in zip((True, False), counts, strict=True):
            if samples[name, restart].shape != (2, n, 2, 4):
                raise ValueError(f"Unexpected coverage for {name}")

    def delta(name, restart, rule):
        before, after = samples[name, restart][rule].mean(0)
        return (after - before)[[0, 1, 3]]

    pooling = all(
        np.all(delta(k, r, 0) < 0) for k in ("primary", "transfer") for r in (True, False)
    )
    decisive = all(
        np.all(delta("modern", r, 1) < 0)
        and all(np.all(delta(k, r, 1) <= 0) for k in ("primary", "transfer"))
        for r in (True, False)
    )
    return pooling, decisive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--development", action="store_true")
    args = parser.parse_args()
    jobs = [
        (label, block, r)
        for label, block in (DEV if args.development else BLOCKS).items()
        for r in (False, True)
    ]
    samples = {}
    with ProcessPoolExecutor(args.workers) as pool:
        for label, restart, v, changed, draw in pool.map(compare, jobs):
            samples[label, restart] = v
            print(
                label,
                restart,
                "no draw adjustments",
                changed.sum(),
                "level",
                (changed & draw).sum(),
                flush=True,
            )
    if not args.development:
        for r in (False, True):
            samples["transfer", r] = np.concatenate(
                [samples[k, r] for k in ("seventies", "later")], axis=1
            )
        print("Passed after a tie and before the first tie", decisions(samples))
    for (name, restart), v in samples.items():
        for action, values in zip(("tied", "none"), v, strict=True):
            old, new = values.mean(0)
            print(
                name,
                "restart" if restart else "continuous",
                action,
                len(values),
                *(f"{x:.9f}" for x in (*old, *new)),
                "picks",
                (values[:, 1, 2] - values[:, 0, 2]).sum(),
            )


if __name__ == "__main__":
    main()
