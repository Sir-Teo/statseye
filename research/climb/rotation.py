"""Who is expected on an NBA floor, from what was public 30 minutes before the start.

A player's healthy minutes are averaged over the games they were not ruled out of, so an
injured star keeps their weight for the day they return. When a finished game is learned
from, the players who did not appear are taken out and the rest share the floor. Actual
minutes are not used, since a rout changes them.
"""

from collections import defaultdict

import duckdb
import numpy as np

from statseye.squad import Squad

from .data import KEY, ROOT, nba, unlock

RATES = ("pts", "fga", "fta", "fg3m", "ast", "oreb", "dreb", "tov", "stl", "blk", "pf",
         "plus_minus")
MEAN = dict(pts=.47, fga=.37, fta=.092, fg3m=.053, ast=.11, oreb=.044, dreb=.14, tov=.057,
            stl=.032, blk=.021, pf=.084, plus_minus=0.0)
CHANCE = {"Out": 0.0, "Doubtful": 0.02, "Questionable": 0.57, "Probable": 0.92, "Available": 1.0}
"""How often each played, over the development seasons, by the last report before the cutoff.
Healthy minutes already count the nights an available player sat."""
DAY = 86400
KEPT = ("back_to_back", "short_rest", "record", "last", "lost_points", "lost_minutes",
        "largest_loss", "spent", "chasing")
"""Facts of a game that stay beside its rotations. What the settings do not name is not used."""


def _read(folder, year):
    with duckdb.connect(config={"threads": 2}) as db:
        logs = db.sql(f"""select game_id, player_id, team_id, epoch(game_date::timestamp),
            coalesce(min,0), {','.join(f'coalesce({k},0)' for k in RATES)}
            from '{folder}/player_game_logs-{year}.parquet'
            where game_id like '001%' or game_id like '002%' order by 4,1,2""").fetchall()
        try:
            news = db.sql(f"""select game_id, epoch(report_time), player_id, team_id, status
                from '{folder}/injury_report-{year}.parquet'
                where player_id is not null and game_id like '002%' order by 2""").fetchall()
        except duckdb.IOException:
            news = []
    return logs, news


def _factors(book, h, a):
    return {f"r_{k}": v / 5 for k, v in book.factors(h, a).items()}


def squad(**settings):
    return Squad(240.0, 40.0, MEAN, **settings)


def attach(sealed=False, key=None, stops=(), seen=None, late=1800, **settings):
    """Give each game its rotations. ``seen`` is told the squads as they stood at each stop.

    ``late`` is how many seconds before the start its last report may come. Results of other
    games are still learned only up to the usual cutoff.
    """
    unlock(sealed, key)
    rows = nba(sealed, key)
    book = squad(**settings)
    logs, news = {}, defaultdict(list)
    seasons = range(2017, 2028) if sealed else range(2022, 2027)
    extra = []
    for year in seasons:
        folder = ROOT / ("arena/earlier" if year < 2022 else "nba")
        for g, p, t, at, *line in _read(folder, year)[0]:
            if g.startswith("001"):
                extra.append((at + 1.5 * DAY, g, str(p), str(t), line))
            else:
                logs.setdefault(g, {}).setdefault(str(t), {})[str(p)] = np.array(line, float)
        for g, at, p, t, status in _read(folder, year)[1]:
            news[g].append((at, str(p), str(t), status))
    # Preseason only says which team a player is with. Its boxes teach nothing else.
    camps = defaultdict(dict)
    for at, g, p, t, line in extra:
        camps[at, g, t][p] = np.array(line, float)
    camps = sorted(camps.items(), key=lambda kv: kv[0])
    done = sorted(rows, key=lambda m: (m.ready, m.event))
    i = j = 0
    stops = sorted(stops)

    def until(at):
        nonlocal i, j
        while (i < len(done) and done[i].ready <= at) or (
            j < len(camps) and camps[j][0][0] <= at):
            first = done[i].ready if i < len(done) else np.inf
            if j < len(camps) and camps[j][0][0] <= min(first, at):
                (_, _, t), lines = camps[j]
                book.camped(t, lines)
                j += 1
                continue
            r = done[i]
            i += 1
            _finish(book, r, logs[r.event], news[r.event])

    for m in rows:
        while stops and stops[0] <= m.cut:
            until(stops[0])
            seen(stops.pop(0), book, news)
        until(m.cut)
        h, a = m.home[0][0], m.away[0][0]
        status = {}
        for at, p, t, s in news[m.event]:
            if at <= m.tip - late and t in (h, a):
                status[p] = CHANCE.get(s, 1.0)
                book.join(p, t)
        sides = [book.expected(t, status) for t in (h, a)]
        rest = {k: m.factors[k] for k in KEPT if k in m.factors}
        edge = [x for x in m.home if x[1] == "edge"]
        m.home, m.away = ([(t, "team", 1.0), *((f"p:{p}", "player", x / 48)
                          for p, x in side.items())]
                          for t, side in zip((h, a), sides, strict=True))
        m.home += edge
        m.factors = rest | _factors(book, *sides)
    for stop in stops:  # Asked for after the last game on file.
        until(stop)
        seen(stop, book, news)
    return rows


def _finish(book, r, box, news):
    h, a = r.home[0][0], r.away[0][0]
    final = {}
    for _, p, _t, s in news:
        final[p] = s
    sides = []
    for t in (h, a):
        sides.append(book.usual(t, {p: x[0] for p, x in box[t].items() if x[0] > 0}))
    rest = {k: r.factors[k] for k in KEPT if k in r.factors}
    edge = [x for x in r.home if x[1] == "edge"]
    r.then = (*([(t, "team", 1.0), *((f"p:{p}", "player", x / 48) for p, x in side.items())]
                + (edge if t == h else []) for t, side in zip((h, a), sides, strict=True)),
              rest | _factors(book, *sides))
    for t in (h, a):
        lines = {p: (x[0], x[1:]) for p, x in box[t].items() if x[0] > 0}
        out = {p for p, s in final.items() if s in ("Out", "Doubtful", "Questionable")}
        book.played(t, lines, out)


__all__ = ["attach", "KEY"]
