"""Tell how often the play-off chances of the NFL came true.

    python -m research.playoffs.replay     # once, after plan.md was committed
"""

import csv
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta
from statistics import mean

from research.history.nfl import DATA
from statseye.gui import answer
from tools.leagues import TEAMS
from tools.playoffs import DIVISION, play_offs, seeds

WHAT = "makes the play-offs", "wins the division", "is the first seed", "wins the Super Bowl"
WEEKS = 5, 10, 14
PARTS = 0, 0.02, 0.1, 0.25, 0.5, 0.75, 0.9, 0.98, 1.01


def games():
    """By season: the regular season and the play-offs, as rows of the site."""
    out = defaultdict(lambda: ([], []))
    with DATA.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["home_score"] not in ("", "NA"):
                row = dict(date=r["gameday"], season=r["season"], home=TEAMS[r["home_team"]], away=TEAMS[r["away_team"]],
                           home_score=r["home_score"], away_score=r["away_score"], neutral=str(int(r["location"] == "Neutral")))  # fmt: skip
                out[int(r["season"])][r["game_type"] != "REG"].append(row | {"what": r["game_type"]})
    return out


def ended(r):
    by = int(r["home_score"]) - int(r["away_score"])
    return r["home"], r["away"], (by > 0) - (by < 0)


def told(given):
    year, weeks, before, regular, after = given
    places = 7 if year >= 2020 else 6
    day = f"{date.fromisoformat(min(r['date'] for r in regular)) + timedelta(weeks=weeks)}"
    rows = [*before, *(r if r["date"] < day else r | dict(home_score="", away_score="") for r in regular)]
    rows = [{k: v for k, v in r.items() if k != "what"} for r in sorted(rows, key=lambda r: r["date"])]
    chances = play_offs(answer.rest(rows), places=places)
    real = seeds([ended(r) for r in regular], places=places)
    (last,) = (ended(r) for r in after if r["what"] == "SB")
    champion = last[0] if last[2] > 0 else last[1]
    now = seeds([ended(r) for r in regular if r["date"] < day], places=places)
    out = []
    for s in DIVISION:
        some = next((x for x in real.values() if s in x), [])
        came = s in some, s in some[:4], some[:1] == [s], s == champion
        out.append((chances[s], came, any(s in x for x in now.values())))
    return year, weeks, out


def main():
    every = games()
    years = [y for y in range(2003, 2026) if y != 2022]
    work = [(y, w, [r for x in (y - 2, y - 1) for part in every[x] for r in part], *every[y]) for y in years for w in WEEKS]
    with ProcessPoolExecutor(4) as pool:
        held = list(pool.map(told, work))
    print(f"{len(years)} seasons")
    for w in (None, *WEEKS):
        sides = [(y, s) for y, week, out in held if w in (None, week) for s in out]
        print("all weeks" if w is None else f"after {w} weeks")
        for i, name in enumerate(WHAT):
            score = mean((s[0][i] - s[1][i]) ** 2 for _, s in sides) / 2
            alike = mean(((((14 if y >= 2020 else 12) / 32, 1 / 4, 1 / 16, 1 / 32)[i]) - s[1][i]) ** 2 for y, s in sides) / 2
            print(f"  {name}: half Brier {score:.4f}, the same for all {alike:.4f}" + (
                f", who is in today {mean((s[2] - s[1][0]) ** 2 for _, s in sides) / 2:.4f}" if i == 0 else ""))
            if w is None:
                for low, high in zip(PARTS, PARTS[1:], strict=False):
                    if some := [s for _, s in sides if low <= s[0][i] < high]:
                        print(f"    {low:.0%} to {min(high, 1):.0%}: told {mean(s[0][i] for s in some):.1%}, happened {mean(s[1][i] for s in some):.1%} of {len(some)}")


if __name__ == "__main__":
    main()
