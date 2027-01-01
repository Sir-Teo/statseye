"""Test opponent-adjusted margins and recent surprises for Other. See other_schedule.md."""

import argparse
import csv
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from math import copysign, fsum, log
from pathlib import Path

import numpy as np

from research.adaptive.simulation import league
from statseye.any_sport import DAY, names
from statseye.league_blend import _clip

from . import stability
from .records import season_check
from .replay import jobs as archive_jobs
from .report import scores
from .sports import SEASONS, VERSIONS, inputs
from .strength import adjusted
from .unknown import HISTORIES

Baseline, Current = VERSIONS["v49"]
BANKS = {**stability.SAMPLES, "holdout": range(22200, 22584)}
DEVELOPMENT = {"development": (*range(48), *range(12600, 12792))}


class Trial(Baseline):
    """Keep the full record alongside the unchanged v48 fit."""

    def __init__(self, **options):
        super().__init__(**options)
        self.margins = Counter()
        self.venues = Counter()
        self.last = {}
        self.opponents = defaultdict(Counter)

    def learn_day(self, games):
        super().learn_day(games)
        if self._other_scoring is None:
            return
        for g in games:
            c = g.contest
            home, away = names(c)
            for team, other, side in ((home, away, 1), (away, home, -1)):
                self.margins[team] += side * g.margin
                self.venues[team] += 0 if c.neutral else side
                self.last[team] = c.at
                self.opponents[team][other] += 1

    def offset(self, game, p):
        if self._other_scoring is None or game.neutral:
            return 0.0
        home, away = names(game)
        seen = min(self.counts[home], self.counts[away])
        scale = self._adaptive._scale
        if not seen or not scale:
            return 0.0

        def total(team):
            return 2.25 * self.margins[team] / scale - 0.25 * self.venues[team]

        def strength(team):
            schedule = fsum(
                count * total(opponent) / (4 + self.counts[opponent])
                for opponent, count in self.opponents[team].items()
            )
            recent = self._mix.recent.get(team)
            change = recent.before(game) if recent else 0.0
            excess = copysign(max(0, abs(change) - 1.8), change)
            return (total(team) + schedule) / (4 + self.counts[team]) + 0.5 * excess

        days = max(0, (game.at - max(self.last[home], self.last[away])) / DAY)
        weight = 100 / (400 + self.prior) * min(1, days / 14) * min(1, seen / 5)
        z = log(p.home / p.away)
        target = 0.25 + strength(home) - strength(away)
        cap = min(0.25, abs(z) / 2) if days < 7 else 0.25
        return _clip(weight * (target - z), cap)


class Verified(Trial):
    """Replay the production model independently alongside the frozen rule."""

    def __init__(self, **options):
        super().__init__(**options)
        self.current = Current(**options)

    def learn_day(self, games):
        super().learn_day(games)
        self.current.learn_day(games)


def predict(model, game):
    quick, adaptive, p = model.components(game)
    trial = adjusted(p, model.offset(game, p))
    if isinstance(model, Verified):
        q, a, result = model.current.components(game)
        if (q, a, result) != (quick, adaptive, trial):
            raise ValueError("Production forecasts differ from the fixed trial")
    return p, trial


def evaluate(job, *, trial=Trial, verified=Verified):
    mode, key, development, verify = job
    if mode in HISTORIES:
        first, cutoff, end = SEASONS[key]
        if development:
            cutoff, end = first, cutoff - 1
        label, seasons = inputs(key, cutoff if mode == "restart" else first, end)
        recent = ()
    elif mode == "archive":
        name, _, years = key
        cutoff = years[0]
        _, seasons = inputs(name, cutoff, years[-1])
        if list(seasons) != list(years) or not all(seasons.values()):
            raise ValueError("Changed archive coverage")
        label = "nba" if name == "nba_recent" else name
        recent = ()
    else:
        games, recent = league(key)
        seasons, label, cutoff = {0: games}, key, 0
    meta, p = stability.replay(
        seasons,
        cutoff,
        mode == "restart",
        minimum=2 if mode in HISTORIES else 20,
        recent=recent,
        factory=verified if verify else trial,
        predict=predict,
    )
    if (abs(np.diff(np.log(p[:, :, 0] / p[:, :, 2]), axis=1)) > 0.25 + 1e-12).any():
        raise ValueError("Exceeded winner adjustment limit")
    return mode, label, meta[:, 0], scores(p, meta[:, 1])


def archive(workers, replay=evaluate, previous_file="other_steps.csv", offset=3):
    """Additional continuous-history diagnostic, outside the selection rule."""
    jobs = [("archive", key, False, True) for key in archive_jobs("continuous")]
    with ProcessPoolExecutor(workers) as pool:
        records = list(pool.map(replay, jobs))
    values = np.concatenate([v for _, _, _, v in records])
    labels = np.concatenate([np.repeat(key, len(v)) for _, key, _, v in records])
    with Path(__file__).with_name(previous_file).open(newline="") as stream:
        previous = next(row for row in csv.reader(stream) if row[:2] == ["full", "all"])
    if [str(len(values)), *(f"{x:.9f}" for x in values[:, 0].mean(0))] != [
        previous[2],
        *previous[offset : offset + 3],
    ]:
        raise ValueError("Changed 213-season control")
    for key in np.unique(labels):
        v = values[labels == key]
        print(key, len(v), "total changes", *(v[:, 1] - v[:, 0]).sum(0))
    wins, interval = season_check(values, labels)
    print("All", len(values), "means", *values.mean(0).flat)
    print("Net picks", (values[:, 1, 2] - values[:, 0, 2]).sum())
    print("Improved", *wins, "intervals", *interval.flat)


def run(
    source,
    description,
    *,
    replay=evaluate,
    samples=BANKS,
    baseline="v48",
    control="v45",
    expected_failed=(),
    previous_file="other_steps.csv",
    offset=3,
):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--workers", type=int, default=5)
    sample = parser.add_mutually_exclusive_group()
    sample.add_argument("--development", action="store_true")
    sample.add_argument("--archive", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.archive:
        archive(args.workers, replay, previous_file, offset)
        return
    banks = DEVELOPMENT if args.development else samples
    jobs = [(mode, key, args.development, args.check) for mode in HISTORIES for key in SEASONS]
    jobs += [
        (mode, seed, args.development, args.check)
        for mode, seeds in banks.items()
        if mode != "pooled"
        for seed in seeds
    ]
    results = defaultdict(list)
    with ProcessPoolExecutor(args.workers) as pool:
        for mode, label, meta, values in pool.map(replay, jobs):
            results[mode].append((label, meta, values))
    if not args.development:
        results["pooled"] = results["validation"] + results["fresh"]
    columns = [
        f"{model}_{metric}"
        for model in (baseline, "trial")
        for metric in ("half_brier", "log_loss", "correct")
    ]
    rows = [["sample", "group", "games", *columns, "net_picks"]]
    failed = []
    for mode, groups in results.items():
        passed = stability.report(
            mode, groups, rows, control=None if args.development else control, samples=banks
        )
        # During evaluation, keep the first development seeds descriptive.
        # Validation and fresh are reported separately and required together.
        required = args.development or mode not in ("development", "validation", "fresh")
        if required and not passed:
            failed.append(mode)
    print("Failed comparisons", failed)
    if args.check:
        source = Path(source)
        path = (
            source.with_name(source.stem + "_development.csv")
            if args.development
            else source.with_suffix(".csv")
        )
        with path.open(newline="") as f:
            if rows != list(csv.reader(f)) or failed != (
                [] if args.development else list(expected_failed)
            ):
                parser.exit(1, "Changed comparison or decision\n")
    else:
        for row in rows:
            print(",".join(row))


def main():
    run(__file__, __doc__)


if __name__ == "__main__":
    main()
