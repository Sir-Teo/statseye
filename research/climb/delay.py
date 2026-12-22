"""W621 and W622, looked at after the count: the filter not told of the last days before a game."""

import json
from pathlib import Path

import numpy as np

from statseye.adapt import replay
from statseye.skill import Settings

from . import carry, college, opening
from .adapt import history
from .blend import interval

RESULT = Path(__file__).parent / "delay.json"
DAY = 86400


def ask(games, settings, known, seasons, days):
    """Direction and share where every result is out ``days`` later than it was."""
    told, _ = replay([g._replace(ready=g.ready + days * DAY, line=None) for g in games], settings)
    t = np.array([(f.mean, *known[g.contest.event], int(g.contest.season), int((g.contest.at / DAY + 3) // 7))
                  for g, f in told if g.contest.event in known and int(g.contest.season) in seasons]).T
    ours, first, close, season, week = t
    gap, went = ours - first, close - first
    on = (abs(gap) >= 3) & (went != 0)
    way = (gap * went > 0)[on].astype(float)
    w = [(None, None, None, ("x", int(a), int(b))) for a, b in zip(season[on], week[on], strict=True)]
    return dict(games=int(on.sum()), our_way=float(way.mean()), interval=interval(w, way),
                move_per_point=float(gap @ went / (gap @ gap)))


if __name__ == "__main__":
    body = {}
    rows = carry.rows()
    sets = [("nfl", history(rows), json.loads(carry.FROZEN.read_text())["filter"], carry.lines(rows)[0],
             range(carry.FIRST, carry.LAST + 1))]
    past, known = college.history(2019)
    known = {k: (v["open spread"], v["close spread"]) for k, v in known.items()
             if "open spread" in v and "close spread" in v and abs(v["open spread"] - v["close spread"]) <= 10}
    sets.append(("college football", past, json.loads(opening.FROZEN.read_text())["filter"], known, college.HELD))
    for name, games, v, lines, seasons in sets:
        for days in (0, 3, 6, 8, 13, 20):
            r = body[f"{name}, {days} days"] = ask(games, Settings.from_dict(v), lines, seasons, days)
            print(f"{name:17} results held back {days:2} days:", r["games"], round(r["our_way"], 3),
                  [round(x, 3) for x in r["interval"]], "per point", round(r["move_per_point"], 3))
    RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
