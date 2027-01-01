"""Replay basketball Blend with and without the consecutive-day adjustment."""

import argparse
from collections import defaultdict
from dataclasses import dataclass
from math import log
from pathlib import Path

import numpy as np

from research.arena.data import HERE, N, checksum, files
from statseye.adaptive import league_days
from statseye.gui.history import _error, _outcome

from .data import _nba_scores, recent
from .replay import RestBlend


def earlier(folder: Path, year: int) -> list[dict]:
    pins = files(HERE / "early.sha256")

    def checked(table):
        path = folder / f"{table}-{year}.parquet"
        if checksum(path) != pins[path.name]:
            raise ValueError(f"Archive mismatch: {path.name}")
        return str(path)

    return _nba_scores(checked("schedule"), checked("team_game_logs"), year, N[year])


@dataclass
class Score:
    day: str
    changed: bool
    before: tuple
    after: tuple


def measure(p, y):
    return _error(p, y), -log(max(1e-9, p[y])), (p[y] == max(p)) / p.count(max(p))


def replay(model, rows):
    days = defaultdict(list)
    for row in rows:
        days[row["date"]].append(row)
    for day in league_days(days):
        if model.prior >= 2 and model.prior > model.draws:
            for game in day.games:
                # The final adjustment doesn't feed back into learning.
                after = model.forecast(game.contest)
                before = model.before_rest(game.contest)
                y = _outcome(game.margin)
                yield Score(
                    day.date, before is not None, measure(before or after, y), measure(after, y)
                )
        model.learn_day(day.games)


def report(label: str, scores: list[Score]):
    before = np.array([row.before for row in scores])
    after = np.array([row.after for row in scores])
    _, days = np.unique([row.day for row in scores], return_inverse=True)
    change = np.bincount(days, weights=after[:, 0] - before[:, 0])
    counts = np.bincount(days)
    rng = np.random.default_rng(723)
    samples = []
    for _ in range(100):
        draw = rng.integers(len(counts), size=(100, len(counts)))
        samples.extend(change[draw].sum(1) / counts[draw].sum(1))
    interval = np.quantile(samples, [0.025, 0.975])
    print(label, len(scores), before.mean(0), after.mean(0), interval)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nba", type=Path, required=True)
    parser.add_argument("--earlier", type=Path)
    args = parser.parse_args()
    print("Games, old and new half Brier / log loss / top pick rate, paired 95% Brier interval")
    model = RestBlend(sport="basketball")
    held = []
    for year in range(2022, 2027):
        scores = list(replay(model, recent(args.nba, year)))
        report(str(year), scores)
        if year >= 2025:
            held.extend(scores)
    report("Holdout", held)
    report("Holdout affected", [s for s in held if s.changed])
    if args.earlier:
        model = RestBlend(sport="basketball")
        transfer = []
        for year in range(2017, 2022):
            scores = list(replay(model, earlier(args.earlier, year)))
            report(str(year), scores)
            transfer.extend(scores)
        report("Earlier", transfer)
        report("Earlier affected", [s for s in transfer if s.changed])


if __name__ == "__main__":
    main()
