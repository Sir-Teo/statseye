"""Recent margins relative to earlier NFL predictions. See nfl_form.md."""

import argparse
import csv
from collections import defaultdict, deque
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from math import exp, fsum, log
from pathlib import Path

import numpy as np

from statseye import any_sport
from statseye.adaptive import Chances, league_days
from statseye.gui.history import _outcome
from statseye.league_blend import _clip

from .data import blocks
from .paired import adjustment_slopes, changed_picks
from .records import season_check
from .report import scores
from .sports import SEASONS, VERSIONS, inputs

Baseline = VERSIONS["v19"][1]


class Trial(Baseline):
    def __init__(self, *, sport, **options):
        super().__init__(sport=sport, **options)
        self.recent = (
            defaultdict(lambda: deque(maxlen=10)) if sport == "american-football" else None
        )
        self.season = None

    def components(self, game):
        q, a, p = super().components(game)
        if self.recent is None or self.season != game.season or p.draw >= 1 / 3:
            return q, a, p
        if not min(self._match(game).seen):
            return q, a, p

        def rate(team):
            values = self.recent.get(team, ())
            return fsum(values) / (len(values) + 4)

        home, away = any_sport.names(game)
        z = log(p.home / p.away)
        shift = _clip(0.30 * (rate(home) - rate(away)), 0.30) * min(1, abs(z) / 0.40)
        if not shift:
            return q, a, p
        w = p.home / (p.home + p.away * exp(-shift))
        return q, a, Chances((1 - p.draw) * w, p.draw, (1 - p.draw) * (1 - w))

    def learn_day(self, today):
        if self.recent is None:
            return super().learn_day(today)
        updates = []
        if self.prior >= 2 and self.prior > self.draws:
            for g in today:
                m = self._match(g.contest)
                p = self._mix.forecast(m)
                error = _clip(g.margin / m.scale, 1) - (p.home - p.away)
                updates.append((*any_sport.names(m.game), error))
        super().learn_day(today)
        season = today[0].contest.season
        if season != self.season:
            self.recent.clear()
            self.season = season
        for home, away, error in updates:
            self.recent[home].append(error)
            self.recent[away].append(-error)


def evaluate(job, *, models=(Baseline, Trial), slopes=False):
    mode, development, partial = job
    first, cutoff, end = SEASONS["nfl"]
    if development:
        cutoff, end = first, cutoff - 1
    if partial:
        first = cutoff = end = 2026
    sport, seasons = inputs("nfl", first if mode == "continuous" else cutoff, end)
    width = {"restart": 1, "pairs": 2, "continuous": 0}[mode]
    minimum = 20 if mode == "pairs" or (partial and mode == "continuous") else 2
    return replay(sport, seasons, cutoff, width, minimum, models, slopes=slopes)


def replay(sport, seasons, cutoff, width, minimum, models, *, slopes=False, score_dates=None):
    """Learn every date in order, optionally scoring just a subset of dates."""
    rows = []
    for block in blocks(sorted(seasons), width):
        old, new = (cls(sport=sport) for cls in models)
        for year in block:
            days = defaultdict(list)
            for row in seasons[year]:
                days[row["date"]].append(row)
            for day in league_days(days):
                if (
                    year >= cutoff
                    and old.prior > old.draws
                    and old.prior >= minimum
                    and (score_dates is None or day.date in score_dates)
                ):
                    for g in day.games:
                        c = g.contest
                        q, a, p = old.components(c)
                        quick, adaptive, trial = new.components(c)
                        if (q, a, p.draw) != (quick, adaptive, trial.draw):
                            raise ValueError("Input model or draw probability changed")
                        rows.append((year, old.prior, _outcome(g.margin), p, trial))
                old.learn_day(day.games)
                new.learn_day(day.games)
    years, prior, y, p, t = map(np.asarray, zip(*rows, strict=True))
    pair = np.stack((p, t), axis=1)
    if not np.isfinite(pair).all() or (pair < 0).any() or (abs(pair.sum(2) - 1) > 1e-12).any():
        raise ValueError("Invalid probabilities")
    if (
        changed_picks(pair).any()
        or (abs(np.diff(np.log(pair[:, :, 0] / pair[:, :, 2]), axis=1)) > 0.30 + 1e-12).any()
    ):
        raise ValueError("Changed picks or exceeded odds limit")
    data = years, prior, scores(pair, y), abs(p[:, 0] - t[:, 0]) > 1e-12
    return (*data, adjustment_slopes(pair, y)) if slopes else data


def summarize(job, data, *, version="v19"):
    mode, development, partial = job
    years, prior, values, affected, *diagnostics = data
    samples = [("partial-2026" if partial else "all", prior >= 2)]
    if not partial:
        samples.extend((str(y), years == y) for y in np.unique(years))
        samples.extend(
            [("2-19", prior < 20), ("20-99", (prior >= 20) & (prior < 100)), ("100+", prior >= 100)]
        )
        wins, bounds = season_check(values, years)
        print(mode, "Improved", *wins, "intervals", *bounds.flat)
    rows = []
    for label, mask in samples:
        if not mask.any():
            continue
        old, new = values[mask].mean(0)
        rows.append(
            [
                label,
                mode,
                str(mask.sum()),
                str(affected[mask].sum()),
                *(f"{v:.9f}" for v in (*old, *new)),
            ]
        )
        if diagnostics:
            rows[-1].extend(f"{x:.12f}" for x in diagnostics[0][mask].mean(0))
        if label == "all" and not development and mode != "pairs":
            with Path(__file__).with_name(f"{version}.csv").open(newline="") as f:
                control = next(r[2:] for r in csv.reader(f) if r[:2] == [mode, "american-football"])
            if [str(mask.sum()), *(f"{v:.7f}" for v in old)] != control:
                raise ValueError(f"Unexpected {version} control")
    old, new = values.mean(0)
    return rows, bool((new[:2] < old[:2]).all())


def run(models, source, description, *, expected, slopes=False, version="v19", previous=None):
    parser = argparse.ArgumentParser(description=description)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    parser.add_argument("--workers", type=int, default=3)
    args = parser.parse_args()
    jobs = [(name, args.development, False) for name in ("restart", "pairs", "continuous")]
    if not args.development:
        jobs.extend((name, False, True) for name in ("restart", "continuous"))
    rows = [
        [
            "sample",
            "history",
            "games",
            "affected",
            *(
                f"{tag}_{name}"
                for tag in ("base", "trial")
                for name in ("half_brier", "log_loss", "correct")
            ),
        ]
    ]
    if slopes:
        rows[0].extend(["half_brier_slope", "log_loss_slope", "log_loss_logit_slope"])
    compute = partial(evaluate, models=models, slopes=slopes)
    decisions = []
    with ProcessPoolExecutor(args.workers) as pool:
        for job, data in zip(jobs, pool.map(compute, jobs), strict=True):
            result, ok = summarize(job, data, version=version)
            rows.extend(result)
            if not job[-1]:
                decisions.append(ok)
    if not args.development and source != __file__:
        reference = (
            Path(__file__).with_name(previous) if previous else Path(__file__).with_suffix(".csv")
        )
        control = slice(7, 10) if previous else slice(4, 7)
        with reference.open(newline="") as f:
            for old, new in zip(csv.reader(f), rows, strict=True):
                if (
                    old[:3] != new[:3]
                    or (old[4:7] if old[0] == "sample" else old[control]) != new[4:7]
                ):
                    raise ValueError("Unexpected NFL coverage or baseline")
    print("Required comparisons", decisions)
    if args.check:
        if decisions != expected:
            parser.exit(1, "Unexpected NFL decision\n")
        with Path(source).with_suffix(".csv").open(newline="") as f:
            if rows != list(csv.reader(f)):
                raise ValueError("Unexpected NFL scores")
    else:
        for row in rows:
            print(",".join(row))


def main():
    run((Baseline, Trial), __file__, __doc__, expected=[False] * 3)


if __name__ == "__main__":
    main()
