"""Save Blend v7, Blend v56 and Quick before play, then score them on the same games.

    python -m research.freeze.compare nfl nflverse-games.csv nfl.csv
    python -m research.freeze.compare power nfl.csv --sport american-football
    python -m research.freeze.compare issue nfl.csv --sport american-football --output round.json
    python -m research.freeze.compare grade nfl.csv round.json [more.json ...]

The rules were fixed in plan.md before the first round was saved. To fetch results and save
tomorrow's games in every league of the plan, use research.freeze.matchday.
"""

import argparse
import csv
import hashlib
import random
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from math import log
from pathlib import Path

import numpy as np

from research.league_blend.replay import RecordBlend
from statseye import any_sport
from statseye.adaptive import league_days
from statseye.core import canonical, digest, instant, parse_json, stamp
from statseye.league_blend import SPORTS, Blend

FORMAT = "statseye-freeze-v1"
MODELS = {"v7": RecordBlend, "v56": Blend}
ROOT = Path(__file__).resolve().parents[2]
# Every file that decides a probability of either version.
CODE = (
    "research/league_blend/replay.py",
    "src/statseye/adapt.py",
    "src/statseye/adaptive.py",
    "src/statseye/football_ratings.py",
    "src/statseye/league_blend.py",
    "src/statseye/skill.py",
)
FIELDS = ("date", "season", "home", "away", "home_score", "away_score", "neutral")
PAIRS = (("v7", "v56"), ("quick", "v7"), ("quick", "v56"))
RESAMPLES = 20_000


def code():
    return {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in CODE}


def behaviour():
    """A name for what both versions predict, on an invented league in every sport.

    Unlike the hash of the code, it stays the same when only wording or layout changes.
    """
    rng, sides = random.Random(7), [f"Side {i}" for i in range(8)]
    days = defaultdict(list)
    for n in range(100):
        home, away = rng.sample(sides, 2)
        a, b = rng.randint(0, 5), rng.randint(0, 4)
        # Two seasons, with a second game on some dates.
        day = date(2024 + n // 50, 1, 1) + timedelta(days=(n % 50) * 2 - n % 3)
        row = dict(date=day.isoformat(), season=str(2024 + n // 50), home=home, away=away)
        days[row["date"]].append(row | dict(home_score=a + (a == b and n % 4 > 0), away_score=b))
    told = []
    for sport in SPORTS:
        for name, cls in MODELS.items():
            # Ties are counted as home wins where the sport has none.
            model = cls(sport=sport)
            for day in league_days(days):
                games = day.games
                if sport in ("tennis", "basketball"):
                    games = [g._replace(margin=g.margin or 1) for g in games]
                if model.prior > 2:
                    ps = [model.forecast(g.contest) for g in games]
                    told += [[sport, name, *(f"{x:.9f}" for x in p)] for p in ps]
                model.learn_day(games)
    return digest(canonical(told))


def nfl(source, output, since=2015):
    """Convert the nflverse schedule, keeping its team abbreviations."""
    with source.open(encoding="utf-8-sig", newline="") as f:
        rows = [r for r in csv.DictReader(f) if int(r["season"]) >= since]
    rows.sort(key=lambda r: (r["gameday"], r["game_id"]))
    with output.open("x", encoding="utf-8", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(FIELDS)
        for r in rows:
            neutral = int(r["location"] == "Neutral")
            sides = r["home_team"], r["away_team"], r["home_score"], r["away_score"]
            writer.writerow((r["gameday"], r["season"], *sides, neutral))


def _days(rows):
    """Finished games by date, and the games without a score."""
    days, ahead = defaultdict(list), []
    for row in rows:
        if any_sport.score(row) is None:
            ahead.append(row)
        else:
            days[row["date"]].append(row)
    return days, sorted(ahead, key=lambda r: (r["date"], r["home"], r["away"]))


def _half_brier(p, outcome):
    return sum((x - (i == outcome)) ** 2 for i, x in enumerate(p)) / 2


def _log_loss(p, outcome):
    return -log(max(p[outcome], 1e-9))


def _outcome(margin):
    return 0 if margin > 0 else 2 if margin < 0 else 1


def _forecasts(models, contest):
    """Both versions, and the Quick forecast that each of them starts from."""
    ps = {name: list(model.forecast(contest)) for name, model in models.items()}
    return ps | {"quick": list(models["v56"].components(contest)[0])}


def issue(rows, sport, now, last=None):
    """Forecast every fixture after today in UTC, up to the date `last`, from earlier results."""
    today = now.date().isoformat()
    days, ahead = _days(rows)
    if days and max(days) > today:
        raise ValueError("A result is dated in the future")
    # Results from today may still be partial, so leave the whole date out.
    days.pop(today, None)
    overdue = sum(r["date"] < today for r in ahead)
    ahead = [r for r in ahead if r["date"] > today and (last is None or r["date"] <= last)]
    if not days or not ahead:
        raise ValueError("Give earlier results and at least one game after today (UTC)")
    models = {name: cls(sport=sport) for name, cls in MODELS.items()}
    for day in league_days(days):
        for model in models.values():
            model.learn_day(day.games)
    games, seen = [], set()
    for i, row in enumerate(ahead):
        key = row["date"], row["home"], row["away"]
        if key in seen:
            raise ValueError(f"Two games have the same date and sides {key}")
        seen.add(key)
        contest = any_sport.day_game(row["date"], row, i).contest
        ps = _forecasts(models, contest)
        games.append(dict(date=key[0], home=key[1], away=key[2], probabilities=ps))
    record = dict(
        format=FORMAT,
        sport=sport,
        saved_at=stamp(now),
        through=max(days),
        prior=sum(map(len, days.values())),
        overdue=overdue,
        behaviour=behaviour(),
        code=code(),
        games=games,
    )
    return record | {"id": digest(canonical(record))}


def load(text):
    record = parse_json(text)
    if record.get("format") != FORMAT:
        raise ValueError("Choose a round saved by research.freeze.compare")
    if record["id"] != digest(canonical({k: v for k, v in record.items() if k != "id"})):
        raise ValueError("This round has changed since it was saved")
    day = instant(record["saved_at"]).date().isoformat()
    if record["through"] >= day or any(g["date"] <= day for g in record["games"]):
        raise ValueError("A round must use earlier dates and forecast later ones only")
    return record


def paired(pairs):
    """Mean of the second forecast minus the first, resampling whole dates."""
    by_day = defaultdict(list)
    for day, old, new, outcome in pairs:
        by_day[day].append(
            (
                _half_brier(new, outcome) - _half_brier(old, outcome),
                _log_loss(new, outcome) - _log_loss(old, outcome),
            )
        )
    sums = np.array([np.sum(x, axis=0) for x in by_day.values()])
    sizes = np.array([len(x) for x in by_day.values()])
    draw = np.random.default_rng(56).integers(len(sizes), size=(RESAMPLES, len(sizes)))
    means = sums[draw].sum(axis=1) / sizes[draw].sum(axis=1)[:, None]
    low, high = np.quantile(means, (0.025, 0.975), axis=0)
    mean = sums.sum(axis=0) / sizes.sum()
    return dict(
        games=int(sizes.sum()),
        dates=len(sizes),
        half_brier=[float(mean[0]), float(low[0]), float(high[0])],
        log_loss=[float(mean[1]), float(low[1]), float(high[1])],
    )


def _compared(scored):
    """Every pair of the plan. The first NFL round was saved without Quick."""
    report = {"games": len(scored)}
    for old, new in PAIRS:
        pairs = [(day, p[old], p[new], y) for day, p, y in scored if old in p]
        if pairs:
            report[f"{new} minus {old}"] = paired(pairs)
    return report


def grade(rows, records):
    """Score the earliest saved forecast of each game that has a result."""
    if len({r["sport"] for r in records}) != 1:
        raise ValueError("Grade each sport separately")
    if len({r["behaviour"] for r in records}) != 1:
        raise ValueError("These rounds were not saved by the same frozen models")
    results = {}
    for row in rows:
        score = any_sport.score(row)
        if score is not None:
            key = row["date"], row["home"], row["away"]
            if key in results:
                raise ValueError(f"Two results have the same date and sides {key}")
            results[key] = _outcome(score)
    first = {}
    for record in sorted(records, key=lambda r: (instant(r["saved_at"]), r["id"])):
        for g in record["games"]:
            first.setdefault((g["date"], g["home"], g["away"]), g["probabilities"])
    scored = [(k[0], p, results[k]) for k, p in first.items() if k in results]
    return _compared(scored) | {"waiting": len(first) - len(scored)}


def power(rows, sport, since):
    """How many games are needed to see a gain of the size found in the past."""
    days, _ = _days(rows)
    models = {name: cls(sport=sport) for name, cls in MODELS.items()}
    scored = []
    for day in league_days(days):
        for g in day.games if day.games[0].contest.season >= since else ():
            scored.append((day.date, _forecasts(models, g.contest), _outcome(g.margin)))
        for model in models.values():
            model.learn_day(day.games)
    report = _compared(scored)
    for old, new in PAIRS:
        gaps = [_half_brier(p[new], y) - _half_brier(p[old], y) for _, p, y in scored]
        sd, mean = float(np.std(gaps, ddof=1)), float(np.mean(gaps))
        # 80% power for a two-sided 5% test, taking games as independent.
        needed = round(((1.96 + 0.84) * sd / mean) ** 2) if mean else None
        report[f"{new} minus {old}"] |= dict(sd=sd, games_needed=needed)
    return report


def _read(path):
    rows, _ = any_sport.read_csv(path)
    for r in rows:
        r["date"] = date.fromisoformat(r["date"]).isoformat()
    return rows


def _show(report):
    for pair, found in report.items():
        if not isinstance(found, dict):
            print(f"{pair} {found}")
            continue
        print(f"\n{pair} · {found['games']} games on {found['dates']} dates")
        for name in ("half_brier", "log_loss"):
            mean, low, high = found[name]
            print(f"  {name:10} {mean:+.6f}   95% interval {low:+.6f} to {high:+.6f}")
        if "games_needed" in found:
            print(f"  games needed to see this half Brier gap {found['games_needed']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("nfl", "power", "issue", "grade"):
        cmd = commands.add_parser(name)
        cmd.add_argument("path", type=Path)
        if name == "nfl":
            cmd.add_argument("output", type=Path)
        elif name == "grade":
            cmd.add_argument("rounds", type=Path, nargs="+")
        else:
            cmd.add_argument("--sport", choices=SPORTS, required=True)
        if name == "issue":
            cmd.add_argument("--output", type=Path, required=True)
        if name == "power":
            cmd.add_argument("--since", default="", help="first season to score")
    args = parser.parse_args()
    if args.command == "nfl":
        nfl(args.path, args.output)
    elif args.command == "power":
        _show(power(_read(args.path), args.sport, args.since))
    elif args.command == "issue":
        record = issue(_read(args.path), args.sport, datetime.now(UTC))
        with args.output.open("x", encoding="utf-8") as f:
            f.write(canonical(record) + "\n")
        print(f"Saved {len(record['games'])} games through {record['through']} · {record['id']}")
    else:
        records = [load(p.read_text(encoding="utf-8")) for p in args.rounds]
        _show(grade(_read(args.path), records))


if __name__ == "__main__":
    main()
