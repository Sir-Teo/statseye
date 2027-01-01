"""Pregame American football replay using only the archived score calendars."""

import argparse
import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.field.campus import DIR, YEARS
from statseye.adaptive import league_days
from statseye.football_ratings import CollegeRatings, FootballOdds
from statseye.gui.history import _outcome

from .replay import DrawBlend
from .report import scores
from .sports import SEASONS, inputs

PINS = Path(__file__).parents[1] / "field" / "campus.json"
UNTIL = datetime(2026, 12, 11, tzinfo=UTC)
EASTERN = ZoneInfo("America/New_York")
CUTOFF = 2024


def college(last):
    files = json.loads(PINS.read_text())["files"]
    seasons = defaultdict(list)
    ids = set()
    with duckdb.connect() as db:
        for year in YEARS:
            if year > last:
                break
            path = DIR / f"calendar_{year}.parquet"
            require(checksum(path) == files[path.name], "college calendar changed")
            rows = db.execute(
                """
                SELECT game_id, season, game_date, neutral_site, home_id, away_id,
                       home_score, away_score
                FROM read_parquet(?) WHERE status = 'STATUS_FINAL'
                """,
                [str(path)],
            ).fetchall()
            for key, season, date, neutral, home, away, h, a in rows:
                at = datetime.fromisoformat(date)
                require(at.tzinfo is not None, "missing timezone")
                if at >= UNTIL:
                    continue
                require(
                    key not in ids
                    and None not in (key, neutral, home, away, h, a)
                    and home != away
                    and season == year,
                    "invalid fixture",
                )
                ids.add(key)
                seasons[year].append(
                    dict(
                        date=at.astimezone(EASTERN).date().isoformat(),
                        season=str(year),
                        home=str(home),
                        away=str(away),
                        neutral=str(int(neutral)),
                        home_score=h,
                        away_score=a,
                    )
                )
    return seasons


class _ProRatings(CollegeRatings):
    """Rejected NFL trial, kept here for reproduction only."""

    carry = 0.60
    penalty = 6
    cap = 2.5
    slope = 2.0

    def odds(self, game, scale, seen):
        return FootballOdds(self.rating(game, scale), 0.5, 0.0)


def compare(job):
    name, restart, development = job
    if name == "NFL":
        first, cutoff, last = SEASONS["nfl"]
        seasons = inputs("nfl", first, cutoff - 1 if development else last)[1]
        sport = "american-football"
    else:
        first, cutoff = min(YEARS), CUTOFF
        seasons = college(cutoff - 1 if development else max(YEARS))
        sport = "college-football"
    if development:
        cutoff = first
    values = {}
    for year, rows in sorted(seasons.items()):
        if restart and year < cutoff:
            continue
        if restart or year == first:
            old = DrawBlend(sport="american-football")
            new = DrawBlend(sport=sport)
            if name == "NFL":
                new._football = _ProRatings()
        days = defaultdict(list)
        for row in rows:
            days[row["date"]].append(row)
        predictions, outcomes = [], []
        for day in league_days(days):
            if year >= cutoff and old.prior >= 2 and old.prior > old.draws:
                for game in day.games:
                    quick, adaptive, before = old.components(game.contest)
                    q, a, after = new.components(game.contest)
                    require(
                        (quick, adaptive, before.draw) == (q, a, after.draw), "controls changed"
                    )
                    forecasts = [quick, adaptive, before, after]
                    if name == "College":
                        # Both additions affect only the final odds. Neither
                        # participates in fitting the next day's calibration.
                        m = new._match(game.contest)
                        require(
                            new._mix.forecast(m._replace(football=None)) == before,
                            "college baseline differs from v5",
                        )
                        for change in (dict(schedule=0.0), dict(weight=0.0)):
                            part = m._replace(football=m.football._replace(**change))
                            forecasts.append(new._mix.forecast(part))
                    predictions.append(forecasts)
                    outcomes.append(_outcome(game.margin))
            old.learn_day(day.games)
            new.learn_day(day.games)
        if year >= cutoff:
            p = np.asarray(predictions)
            require(
                np.isfinite(p).all()
                and p.min() >= 0
                and p.max() <= 1
                and np.max(abs(p.sum(axis=2) - 1)) < 1e-10,
                "invalid probabilities",
            )
            values[year] = scores(p, np.asarray(outcomes))
    return name, restart, values


def report(values):
    pooled = np.concatenate(list(values.values()))
    print(len(pooled), "games | Half Brier, log loss, correct")
    labels = ["Quick", "Adaptive", "v5", "candidate"]
    if pooled.shape[1] == 6:
        labels.extend(("rating only", "schedule only"))
    for name, metrics in zip(labels, pooled.mean(0), strict=True):
        print(name, *[f"{x:.7f}" for x in metrics])
    totals = []
    for year, games in values.items():
        change = (games[:, 3] - games[:, 2]).sum(0)
        totals.append(change)
        print(year, len(games), change / len(games), change[2])
    n = len(values)
    draws = np.random.default_rng(601).multinomial(n, np.full(n, 1 / n), size=20000)
    counts = np.array([len(v) for v in values.values()])
    print("Change in picks", sum(totals)[2])
    print(
        "95% intervals",
        np.quantile(draws @ totals / (draws @ counts)[:, None], [0.025, 0.975], axis=0),
    )


# Verify coverage, both candidate losses and the historical decisions.
EXPECTED = {
    ("NFL", True): (2763, 0.2282416, 0.6630453, 0.6145494),
    ("NFL", False): (2895, 0.2252893, 0.6596007, 0.6324698),
    ("College", True): (2823, 0.1836632, 0.5470447, 0.7219270),
    ("College", False): (2840, 0.1641775, 0.4887773, 0.7489437),
}


def check(results):
    require(results.keys() == EXPECTED.keys(), "missing competition or history")
    for key, (n, brier, loss, correct) in EXPECTED.items():
        games = np.concatenate(list(results[key].values()))
        require(len(games) == n, f"coverage changed for {key}")
        old, new = games.mean(0)[2:4]
        require(np.array_equal(new.round(7), [brier, loss, correct]), f"score changed for {key}")
        if key[0] == "College":
            require((new[:2] < old[:2]).all(), f"loss did not improve for {key}")
            require(new[2] >= old[2], f"fewer correct picks for {key}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--development", action="store_true")
    mode.add_argument("--check", action="store_true")
    args = parser.parse_args()
    jobs = [(name, r, args.development) for name in ("NFL", "College") for r in (True, False)]
    results = {}
    with ProcessPoolExecutor(args.workers) as pool:
        for name, restart, values in pool.map(compare, jobs):
            print(name, "restart" if restart else "continuous")
            report(values)
            results[name, restart] = values
    if args.check:
        check(results)


if __name__ == "__main__":
    main()
