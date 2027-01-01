"""Reduce the influence of very recent head-to-head baseball margins. See rematches.md."""

import argparse
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from math import exp, fsum, log

from statseye import any_sport
from statseye.adaptive import Chances
from statseye.league_blend import _clip

from .form import report
from .paired import Comparison, changed_picks
from .records import PRIMARY, TRANSFER
from .report import scores
from .sports import VERSIONS, inputs, paired_models

Baseline = VERSIONS["v16"][1]
SPLIT = {"recent": PRIMARY["mlb"], "transfer": TRANSFER["mlb"]}


class Trial(Baseline):
    def __init__(self, **options):
        super().__init__(**options)
        self.week = defaultdict(deque)

    def learn_day(self, games):
        super().learn_day(games)
        for result in games:
            c = result.contest
            home, away = any_sport.names(c)
            for key, margin in [((home, away), result.margin), ((away, home), -result.margin)]:
                history = self.week[key]
                while history and c.at - history[0][0] > 7 * any_sport.DAY:
                    history.popleft()
                history.append((c.at, c.season, margin))

    def components(self, game):
        quick, adaptive, old = super().components(game)
        scale = self._adaptive._scale
        signal = fsum(
            _clip(margin / scale, 2.5)
            for at, season, margin in self.week.get(any_sport.names(game), ())
            if season == game.season and 0 < game.at - at <= 7 * any_sport.DAY
        )
        if not signal:
            return quick, adaptive, old
        z = log(old.home / old.away)
        delta = _clip(-0.02 * signal, min(0.12, abs(z) / 2))
        win = old.home / (old.home + old.away * exp(-delta))
        new = Chances((1 - old.draw) * win, old.draw, (1 - old.draw) * (1 - win))
        if any((a == max(old)) != (b == max(new)) for a, b in zip(old, new, strict=True)):
            return quick, adaptive, old
        return quick, adaptive, new


def evaluate(job):
    key, restart, development = job
    first, cutoff, last = SPLIT[key]
    if development:
        cutoff, last = first, cutoff - 1
    sport, seasons = inputs("mlb", cutoff if restart else first, last)
    p, y, years = paired_models(sport, seasons, cutoff, restart, Baseline, Trial)
    if changed_picks(p).any():
        raise ValueError("Rematch adjustment changed a favorite")
    return scores(p, y), years, (p[:, 0, 0] != p[:, 1, 0]).sum()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    jobs = [(key, restart, args.development) for key in SPLIT for restart in (True, False)]
    results = Comparison()
    results.rows[0].append("affected")
    decisions = []
    with ProcessPoolExecutor(args.workers) as pool:
        for (key, restart, _), data in zip(jobs, pool.map(evaluate, jobs), strict=True):
            values, years, affected = data
            decisions.append(report(results, key, restart, values, years))
            results.rows[-1].append(str(affected))
    print("Required comparisons", decisions)
    if args.check:
        results.check(__file__)
        if decisions != [True, True, True, False]:
            parser.exit(1, "Unexpected baseball result\n")
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
