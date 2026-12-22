"""Any sport from a file of its scores: it finds its own settings, then forecasts.

    python examples/any_sport.py                                    # an invented league
    python examples/any_sport.py games.csv "Home side" "Away side"  # yours

The file has the columns date (2026-12-22), home, away, home_score and away_score, and may have
season and neutral (1 where nobody is at home). Without a season, the year of the date is used.
"""

import csv
import random
import sys
from datetime import UTC, date, datetime, timedelta

from statseye.adapt import Played, fit
from statseye.skill import Contest

DAY = 86400


def invented():
    rng, day = random.Random(5), date(2023, 1, 1)
    true = {name: rng.gauss(0, 9) for name in ("Reds", "Blues", "Greens", "Golds", "Grays", "Pinks")}
    for i in range(1200):
        home, away = rng.sample(sorted(true), 2)
        gap = round(true[home] - true[away] + 3 + rng.gauss(0, 12)) or 1
        yield dict(date=str(day + timedelta(days=i)), home=home, away=away,
                   home_score=80 + max(0, gap), away_score=80 + max(0, -gap))


def read(rows):
    for i, r in enumerate(rows):
        at = datetime.fromisoformat(r["date"]).replace(tzinfo=UTC).timestamp()
        game = Contest(f"{r['date']}-{i}", at, r.get("season") or r["date"][:4],
                       {"team:" + r["home"]: 1.0}, {"team:" + r["away"]: 1.0},
                       r.get("neutral") in ("1", "TRUE", "True", "true"))
        # Only the day is known, so a result teaches from the next day on.
        yield Played(game, float(r["home_score"]) - float(r["away_score"]), at + DAY)


def main(path=None, home="Reds", away="Blues"):
    if path:
        with open(path, encoding="utf8", newline="") as f:
            past = list(read(csv.DictReader(f)))
    else:
        past = list(read(invented()))
    found = fit(past)
    print(f"{len(past):,} games, {found.tries} settings tried")
    print(f"Log loss of who won: {found.before:.4f} at the start, {found.after:.4f} with its own settings")
    model, last = found.model(), max(past, key=lambda g: g.contest.at).contest
    sides = [{"team:" + home: 1.0}, {"team:" + away: 1.0}]
    if missing := [s for s in (home, away) if "team:" + s not in model.strengths("team")]:
        raise SystemExit(f"not in the file: {', '.join(missing)}")
    told = model.forecast(Contest("next", last.at + DAY, last.season, *sides))
    low, high = told.range(0.8)
    level = f", level {told.draw:.0%}" if told.level else ""
    print(f"{home} beat {away}: {told.home:.0%}{level}, by {told.mean:+.1f} (80%: {low:+.0f} to {high:+.0f})")


if __name__ == "__main__":
    main(*sys.argv[1:])
