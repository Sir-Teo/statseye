"""Any sport from a file of its scores: it finds its own settings, then forecasts.

    python examples/any_sport.py                                    # an invented league
    python examples/any_sport.py games.csv "Home side" "Away side"  # yours
    python examples/any_sport.py games.csv "Home side" "Away side" "FA Cup"
    python examples/any_sport.py matches.csv "Ann Lee" "Cy Roy" "" clay

The file has the columns date (2026-12-22), home, away, home_score and away_score, and may have
season and neutral (1 where nobody is at home). Without a season, the year of the date is used.
Where sides play in more than one competition, add a column competition, put all the games in, and
name the one you ask about. The others are learned from where that has helped. Columns home_league
and away_league may tell which league each side comes from.

Whatever else was counted may come in pairs of columns, such as home_shots and away_shots. It is
learned from once the game is over, where that would have told past games clearly better.

The closing line of each past game teaches more than its score. Give it as a column line, the margin
expected for the home side (4.5 where it is the favourite by that), or as the decimal odds home_odds
and away_odds, with draw_odds where a game may end level. The game you ask about needs none.

A column on may tell what each game was played on, such as clay or grass, where that suits some sides
more than others. Then name last what the next one is played on.

What looks wrong in the file, such as one side under two names, is told first. Nothing is changed.
"""

import csv
import random
import sys
from datetime import UTC, date, datetime, timedelta
from math import sqrt
from statistics import NormalDist

from statseye.adapt import Played, fit
from statseye.check import doubts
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


def side(name, league=None):
    return {"team:" + name: 1.0} | ({"league:" + league: 1.0} if league else {})


def counted(r):
    """Every other pair of numbers, home less away."""
    out = {}
    for key, value in r.items():
        name = (key or "").removeprefix("home_")
        if name != key and name not in ("score", "league", "odds") and "away_" + name in r:
            try:
                out[name] = float(value) - float(r["away_" + name])
            except (TypeError, ValueError):
                pass  # A blank, or a word.
    return out or None


def number(r, key):
    try:
        return float(r.get(key) or "")
    except ValueError:
        return None  # A blank, or a word.


def lines(rows):
    """The margin that was expected of each game, from its line or its odds."""
    gaps = [float(r["home_score"]) - float(r["away_score"]) for r in rows]
    # Where only who won is told, a line is in units of that.
    wide = sqrt(sum(x * x for x in gaps) / max(1, len(gaps)))
    for r in rows:
        home, away, draw = (number(r, k + "_odds") for k in ("home", "away", "draw"))
        if (line := number(r, "line")) is None and home and away and min(home, away, draw or 2) > 1:
            level = 1 / draw if draw else 0
            line = wide * NormalDist().inv_cdf((1 / home + level / 2) / (1 / home + 1 / away + level))
        yield line


def read(rows):
    rows = list(rows)
    for i, (r, line) in enumerate(zip(rows, lines(rows), strict=True)):
        at = datetime.fromisoformat(r["date"]).replace(tzinfo=UTC).timestamp()
        game = Contest(f"{r['date']}-{i}", at, r.get("season") or r["date"][:4],
                       side(r["home"], r.get("home_league")), side(r["away"], r.get("away_league")),
                       r.get("neutral") in ("1", "TRUE", "True", "true"), where=r.get("competition") or "",
                       on=(r["on"],) if r.get("on") else ())
        # Only the day is known, so a result teaches from the next day on.
        yield Played(game, float(r["home_score"]) - float(r["away_score"]), at + DAY, line, counted(r))


def main(path=None, home="Reds", away="Blues", about="", on=""):
    if path:
        with open(path, encoding="utf8", newline="") as f:
            past = list(read(csv.DictReader(f)))
    else:
        past = list(read(invented()))
    for d in (wrong := doubts(past))[:20]:
        print("Look at", (" and ".join(x.removeprefix("team:") for x in d.about) or "the closing lines") + ":", d.why)
    if len(wrong) > 20:
        print(f"and {len(wrong) - 20} more, see statseye.check.doubts")
    found = fit(past, about=about)
    print(f"{len(past):,} games, {found.tries} settings tried")
    print(f"Log loss of who won: {found.before:.4f} at the start, {found.after:.4f} with its own settings")
    if not about and any(g.measures for g in past):
        print("Strength is learned from the margin and " + ", ".join(found.settings.box.worth) if found.settings.box else
              "What else was counted did not clearly help, and is left out")
    if about:
        print("The other competitions are learned from" if found.settings.apart else
              "The other competitions did not help, and are left out")
    if any(on in g.contest.on for g in past) and "on" in found.settings.kinds:
        own, all_over = (found.settings.kinds[k].sd for k in ("on", "team"))
        print(f"{own**2 / (own**2 + all_over**2):.0%} of how sides differ goes by what they play on")
    elif on:
        print(f"What they play on is left out: {'it did not help' if any(on in g.contest.on for g in past) else 'no game was on ' + on}")
    model, last = found.model(), max(past, key=lambda g: g.contest.at).contest
    # Each side as it was last seen, with its league if the file tells it.
    seen = {next(p for p in s if p.startswith("team:")): s for g in past for s in (g.contest.home, g.contest.away)}
    sides = [seen.get("team:" + x, side(x)) for x in (home, away)]
    if missing := [s for s in (home, away) if "team:" + s not in model.strengths("team")]:
        raise SystemExit(f"not in the file: {', '.join(missing)}")
    told = model.forecast(Contest("next", last.at + DAY, last.season, *sides, where=about, on=(on,) if on else ()))
    low, high = told.range(0.8)
    level = f", level {told.draw:.0%}" if told.level else ""
    print(f"{home} beat {away}: {told.home:.0%}{level}, by {told.mean:+.1f} (80%: {low:+.0f} to {high:+.0f})")


if __name__ == "__main__":
    main(*sys.argv[1:])
