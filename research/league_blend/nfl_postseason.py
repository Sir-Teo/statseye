"""Score NFL playoff dates separately from the regular season. See nfl_breaks.md."""

import argparse
import csv
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date
from functools import partial
from pathlib import Path

import numpy as np

from research.owned import data
from statseye.any_sport import day_order

from .nfl_breaks import Baseline, Trial
from .nfl_form import replay
from .paired import Comparison
from .sports import SEASONS, inputs


def postseason(path, seasons):
    """Read only playoff scores after the regular season in each pinned year."""
    by_year = defaultdict(list)
    rounds = defaultdict(Counter)
    dates = {}
    with path.open(encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            year = int(row["season"])
            if year not in seasons or row["game_type"] == "REG":
                continue
            day = date.fromisoformat(row["gameday"])
            h, a = (data.MOVED.get(row[k], row[k]) for k in ("home_team", "away_team"))
            by_year[year].append(
                data._row(
                    day,
                    year,
                    h,
                    a,
                    row["home_score"],
                    row["away_score"],
                    row["location"] == "Neutral",
                )
            )
            stage = row["game_type"]
            rounds[year][stage] += 1
            if dates.setdefault(row["gameday"], stage) != stage:
                raise ValueError("Different rounds on the same date")
    for year, games in seasons.items():
        if rounds[year] != Counter(WC=4 if year < 2020 else 6, DIV=4, CON=2, SB=1):
            raise ValueError("Unexpected NFL playoff rounds")
        days = {r["date"] for r in by_year[year]}
        if min(days) <= max(r["date"] for r in games):
            raise ValueError("Overlapping playoff and regular season dates")
    return {year: games + by_year[year] for year, games in seasons.items()}, dates


def evaluate(width, *, models=(Baseline, Trial)):
    first, cutoff, end = SEASONS["nfl"]
    # inputs verifies the NFL file pin before we read the playoff rows.
    sport, seasons = inputs("nfl", cutoff if width else first, end)
    seasons, dates = postseason(Path(".data/nfl.csv"), seasons)
    years, _, values, affected = replay(
        sport, seasons, cutoff, width, 20 if width == 2 else 2, models, score_dates=dates
    )
    # Build round and bye labels after forecasting. Use the same within-date
    # ordering as league_days, including when several games share a date.
    labels = []
    for year in sorted(seasons):
        if year < cutoff:
            continue
        wild_card = {
            row[side]
            for row in seasons[year]
            if dates.get(row["date"]) == "WC"
            for side in ("home", "away")
        }
        for row in sorted(seasons[year], key=lambda r: (r["date"], day_order(r))):
            stage = dates.get(row["date"])
            if stage:
                labels.append((year, stage, row["home"] not in wild_card))
    if not np.array_equal(years, [label[0] for label in labels]):
        raise ValueError("Missing postseason forecasts")
    return (
        years,
        np.array([label[1] for label in labels]),
        np.array([label[2] for label in labels]),
        values,
        affected,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--workers", type=int, default=3)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--venue", action="store_true", help="Check the venue totals trial")
    mode.add_argument("--points", action="store_true", help="Check the scoring matchup trial")
    mode.add_argument("--weekday", action="store_true", help="Check the Monday wins trial")
    args = parser.parse_args()
    run = evaluate
    source = Path(__file__)
    if args.weekday:
        from . import football_weekday

        run = partial(evaluate, models=(football_weekday.Baseline, football_weekday.VerifiedNFL))
        source = source.with_name("nfl_weekday_postseason.csv")
    elif args.venue:
        from . import nfl_venue

        run = partial(evaluate, models=(nfl_venue.Baseline, nfl_venue.Trial))
        source = source.with_name("nfl_venue_postseason.csv")
    elif args.points:
        from . import nfl_points

        run = partial(evaluate, models=(nfl_points.Baseline, nfl_points.Trial))
        source = source.with_name("nfl_points_postseason.csv")
    modes = {"restart": 1, "pairs": 2, "continuous": 0}
    results = Comparison()
    results.rows[0][1] = "mode"
    results.rows[0].append("affected")
    with ProcessPoolExecutor(args.workers) as pool:
        for mode, record in zip(modes, pool.map(run, modes.values()), strict=True):
            years, rounds, skipped, values, affected = record
            if len(values) != 133:
                raise ValueError("Unexpected playoff coverage")
            groups = {"all": np.ones(len(years), bool)}
            groups.update({str(year): years == year for year in np.unique(years)})
            groups.update({stage: rounds == stage for stage in ("WC", "DIV", "CON", "SB")})
            groups["DIV-home-bye"] = groups["DIV"] & skipped
            groups["DIV-home-played"] = groups["DIV"] & ~skipped
            for label, mask in groups.items():
                paired = values[mask]
                picks = (paired[:, 1, 2] - paired[:, 0, 2]).sum()
                results.rows.append(
                    [
                        label,
                        mode,
                        str(len(paired)),
                        *(f"{v:.9f}" for v in paired.mean(0).flat),
                        f"{picks:g}",
                        str(affected[mask].sum()),
                    ]
                )
    if args.points or args.venue or args.weekday:
        with Path(__file__).with_suffix(".csv").open(newline="") as f:
            if [r[:6] for r in csv.reader(f)] != [r[:6] for r in results.rows]:
                raise ValueError("Unexpected NFL postseason coverage or controls")
    if args.check:
        results.check(source)
    else:
        for row in results.rows:
            print(",".join(row))


if __name__ == "__main__":
    main()
