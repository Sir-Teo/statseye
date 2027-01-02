"""The rest of a season from a file of its scores: where everybody may end up, in any sport of two sides.

    statseye season                         # an invented league
    statseye season games.csv               # yours: a point for a win
    statseye season games.csv 3-1-0         # points for a win, a level game and a loss
    statseye season games.csv 3-1-0 Cup     # one competition of several

The file is that of ``statseye sport``, see there. Its games without a score are those to come, and are played out
many times. Seasons before this one in the file help. The season is told by the column season, or else by the year
of the date. Give that column where a season runs over New Year.

The table uses results through the last date listed for this season and competition.
Unscored games on or before the last result still count as games to play.

For lower scores use home_low_score and away_low_score. For faster times use home_elapsed
and away_elapsed. Both formats count wins, draws and losses only, as in a file of 1-0 results.

The table goes by points, then by the sum of the margins, then by lot. It is one table of all who play in the
season. Where some of them never meet the others in it, neither in its past games nor in those to come, that is
told first: such groups mostly have a table each. What else looks wrong in the file is told as by ``statseye
sport``. Nothing is changed.
"""

import sys
from datetime import UTC, datetime

from . import _fast, duels
from .adapt import fit
from .any_sport import decided, games_of, look_at, read, read_csv, score
from .any_sport import invented as games
from .check import doubts
from .starter import settler
from .table import play_out


def invented():
    """The invented league, stopped with games still to play."""
    rows = list(games())
    year = rows[-1]["date"][:4]
    left = [i for i, r in enumerate(rows) if r["date"].startswith(year)]
    for i, r in enumerate(rows):
        yield r | {"home_score": "", "away_score": ""} if i in left[len(left) // 2 :] else r


def groups(contests):
    """The sides, by who meets whom, straight or through others. The largest group comes first."""
    found = []
    for c in contests:
        one = {p.removeprefix("team:") for side in (c.home, c.away) for p in side if p.startswith("team:")}
        apart = []
        for some in found:
            if one.isdisjoint(some):
                apart.append(some)
            else:
                one |= some
        found = [*apart, one]
    return sorted(map(sorted, found), key=lambda some: (-len(some), some))


def apart(some):
    """Say that these groups never meet, with a side of each. Of more than five, the first five."""
    more = " and so on" if len(some) > 5 else ""
    sizes, ones = " and ".join(str(len(g)) for g in some[:5]), ", ".join(g[0] for g in some[:5])
    return (f"Look at who meets whom: the sides are {len(some)} groups that never meet this season, of {sizes}{more} sides. "
            f"One of each: {ones}{more}. All are in one table below. For a table each, name the group of every game in "
            "the column competition")


def tell_apart(some):
    print(apart(some))


def worth(points):
    """What a win, a level game and a loss give, from 3-1-0."""
    try:
        found = [float(x) for x in points.split("-")]
        if len(found) != 3:
            raise ValueError
    except ValueError:
        raise SystemExit("write points as 3-1-0, for a win, a level game and a loss") from None
    return found


def worth_after(points):
    """As :func:`worth`, and what a win after a level game gives on top: 3-2-1-0 is for a win, a win and a loss after
    extra time or penalties, and a loss."""
    parts = points.split("-")
    if len(parts) != 4:
        return worth(points), 0.0
    try:
        win, after, level, lose = map(float, parts)
    except ValueError:
        raise SystemExit("write points as 3-1-0, or as 3-2-1-0 where there is extra time") from None
    if not win >= after >= level >= lose:
        raise SystemExit("with four numbers the first is for a win and none is more than the one before it")
    return [win, level, lose], after - level


def _target(pending):
    """One competition and one season with games to come."""
    if not pending:
        raise SystemExit("no game to come: put those in the file too, with their scores left empty")
    if len(choices := {where for where, _ in pending}) > 1:
        raise SystemExit("name one competition: " + ", ".join(sorted(choices)))
    if len(pending) > 1:
        raise SystemExit("the games to come are of more than one season. Say which in a column season")
    return next(iter(pending))


def season_rows(rows, about=""):
    """Keep rows through the last day of the chosen season, including overlapping competitions.

    Choose before reading contests so later results cannot set the units of ranks or
    decide whether sides are pairs. Keep the original order within each day.
    """
    rows = list(rows)

    def key(row):
        return row.get("competition") or "", row.get("season") or row["date"][:4]

    target = _target(
        {key(r) for r in rows if (not about or r.get("competition") == about) and score(r) is None}
    )
    days = [datetime.fromisoformat(r["date"]).date() for r in rows]
    last = max(day for r, day in zip(rows, days, strict=True) if key(r) == target)
    return [r for r, day in zip(rows, days, strict=True) if day <= last]


def split(every, about=""):
    """The past games, those to come of one season and competition, and which competition is asked about."""
    past = [g for g in every if g.margin is not None]
    coming = [g.contest for g in every if g.margin is None and (not about or g.contest.where == about)]
    competition, _ = _target({(c.where, c.season) for c in coming})
    played = {g.contest.where for g in past}
    # The table counts only results under the exact name of the remaining fixtures.
    if not competition and any(played):
        raise SystemExit("Give the games to come a competition name matching their results")
    if competition and competition not in played:
        raise SystemExit(
            f"{competition} has no game with a score. Add results for this competition or check its name"
        )
    if not about and len(played) > 1:
        about = competition
    return past, coming, about


def postponed(past, coming):
    """Explain which unscored fixtures the season still plays after taking in the results."""

    def day(c):
        return datetime.fromtimestamp(c.at, UTC).date()

    last = max((day(g.contest) for g in past), default=None)
    if last is None:
        return ""
    dates = [day(c) for c in coming]
    before, same = sum(d < last for d in dates), dates.count(last)
    if not before and not same:
        return ""
    notes = []
    if before:
        notes.append(
            f"{before:,} {'game' if before == 1 else 'games'} before {last} "
            f"{'has' if before == 1 else 'have'} no score and "
            f"{'counts' if before == 1 else 'count'} as put off."
        )
    if same:
        notes.append(
            f"{same:,} {'game' if same == 1 else 'games'} on {last} "
            f"{'has' if same == 1 else 'have'} no score."
        )
    which = "it" if before + same == 1 else "them"
    notes.append(f"The season plays {which} out using results through {last}.")
    return " ".join(notes)


def meet(past, coming):
    """The groups of sides that meet in the season of these games to come."""
    this = (coming[0].season, coming[0].where)
    return groups([*(g.contest for g in past if (g.contest.season, g.contest.where) == this), *coming])


def table(past, coming, end):
    """The end of the season, line by line."""
    first, last = end.first, end.last
    yield f"{len(past):,} games past, {len(coming):,} to come"
    yield f"Strengths are taken to be {end.wider.times:.1f} times as unsure as the filter tells"
    wide = max(4, *map(len, end.teams))
    yield f"{'':{wide}}   now  left  at the end  80% range   first    last"
    for t in sorted(end.teams, key=lambda t: -end.points(t)[0]):
        mean, low, high = end.points(t)
        yield f"{t:{wide}}  {end.now[t]:4g}  {end.left[t]:4}  {mean:10.1f}  {f'{low:g} to {high:g}':>9}  {first[t]:6.1%}  {last[t]:6.1%}"


def main(path=None, points="1-0-0", about=""):
    each = worth(points)
    if path:
        rows, rule = read_csv(path)
        if rule:
            print("Only wins, draws and losses are used. Ties on points use model margins, "
                  "with completed wins counting as 1 and losses as -1.")
    else:
        rows = list(invented())
    past, coming, about = split(list(read(season_rows(rows, about))), about)
    if warning := postponed(past, coming):
        print(warning)
    # Who never met so far may do so yet, so that is judged by the whole season below.
    look_at([d for d in doubts(past) if d.what != "apart"])
    if len(some := meet(past, coming)) > 1:
        tell_apart(some)
    found = fit(past, about=about)
    end = play_out(past, coming, found, points=each, settle=settler(past, found, decided(duels.as_scores(rows))))
    if quicker := _fast.missing(len(past)):
        print(quicker, file=sys.stderr)
    for line in table(games_of(past, about), coming, end):
        print(line)
