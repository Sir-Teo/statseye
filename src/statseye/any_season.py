"""The rest of a season from a file of its scores: where everybody may end up, in any sport of two sides.

    statseye season                         # an invented league
    statseye season games.csv               # yours: a point for a win
    statseye season games.csv 3-1-0         # points for a win, a level game and a loss
    statseye season games.csv 3-1-0 Cup     # one competition of several

The file is that of ``statseye sport``, see there. Its games without a score are those to come, and are played out
many times. Seasons before this one in the file help. The season is told by the column season, or else by the year
of the date: give that column where a season runs over New Year.

The table goes by points, then by the sum of the margins, then by lot.
"""

import csv

from .adapt import fit
from .any_sport import invented as games
from .any_sport import read
from .table import play_out


def invented():
    """The invented league, stopped with games still to play."""
    rows = list(games())
    year = rows[-1]["date"][:4]
    left = [i for i, r in enumerate(rows) if r["date"].startswith(year)]
    for i, r in enumerate(rows):
        yield r | {"home_score": "", "away_score": ""} if i in left[len(left) // 2 :] else r


def main(path=None, points="1-0-0", about=""):
    try:
        worth = [float(x) for x in points.split("-")]
        if len(worth) != 3:
            raise ValueError
    except ValueError:
        raise SystemExit("write points as 3-1-0, for a win, a level game and a loss") from None
    if path:
        with open(path, encoding="utf8", newline="") as f:
            rows = list(csv.DictReader(f))
    else:
        rows = list(invented())
    every = list(read(rows))
    past = [g for g in every if g.margin is not None]
    coming = [g.contest for g in every if g.margin is None and (not about or g.contest.where == about)]
    if not coming:
        raise SystemExit("no game to come: put those in the file too, with their scores left empty")
    if not about and len({c.where for c in coming}) > 1:
        raise SystemExit("name one competition: " + ", ".join(sorted({c.where for c in coming})))
    if len({c.season for c in coming}) > 1:
        raise SystemExit("the games to come are of more than one season. Say which in a column season")
    if not about and len({g.contest.where for g in past}) > 1:
        about = coming[0].where
    end = play_out(past, coming, fit(past, about=about), points=worth)
    first, last = end.first, end.last
    print(f"{len(past):,} games past, {len(coming):,} to come")
    print(f"Strengths are taken to be {end.wider.times:.1f} times as unsure as the filter tells")
    wide = max(4, *map(len, end.teams))
    print(f"{'':{wide}}   now  left  at the end  80% range   first    last")
    for t in sorted(end.teams, key=lambda t: -end.points(t)[0]):
        mean, low, high = end.points(t)
        print(f"{t:{wide}}  {end.now[t]:4g}  {end.left[t]:4}  {mean:10.1f}  {f'{low:g} to {high:g}':>9}  {first[t]:6.1%}  {last[t]:6.1%}")
