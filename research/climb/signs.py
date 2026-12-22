"""W595: what a box score says of who was better, beside the score itself.

Each statistic, home less away, is weighed by how well it tells the closing gap of the same
game over development seasons. The sum is one more measurement of that game's gap for the
filter to learn from once the game is over. No statistic is read before its own game is out.
"""

import json
from collections import defaultdict

import duckdb
import numpy as np

from . import data
from .extra import ROOT, TEAMS

OUT = data.ROOT / "climb"
NBA = ("threes", "three_tries", "twos", "two_tries", "frees", "free_tries", "oreb", "dreb",
       "ast", "tov", "stl", "blk", "pf")
NFL = ("pass_epa", "rush_epa", "picks", "fumbles", "sacks", "first_downs", "yards", "kicks",
       "kicks_missed", "penalty_yards", "plays", "scores_other", "cpoe", "returns")


def nba():
    """By game and team."""
    out = {}
    for year in range(2017, 2028):
        folder = data.ROOT / ("arena/earlier" if year < 2022 else "nba")
        with duckdb.connect() as db:
            for g, t, *x in db.sql(f"""select game_id, team_id, sum(fg3m), sum(fg3a),
                sum(fgm-fg3m), sum(fga-fg3a), sum(ftm), sum(fta), sum(oreb), sum(dreb), sum(ast),
                sum(tov), sum(stl), sum(blk), sum(pf) from
                '{folder}/player_game_logs-{year}.parquet' where game_id like '002%'
                group by 1, 2""").fetchall():
                out[str(g), str(t)] = np.array(x, float)
    return out


def nfl():
    with duckdb.connect() as db:
        rows = db.sql(f"""select season, week, team, passing_epa, rushing_epa,
            passing_interceptions, coalesce(fumbles_lost_total, rushing_fumbles_lost
            + receiving_fumbles_lost + sack_fumbles_lost), sacks_suffered,
            passing_first_downs + rushing_first_downs, passing_yards + rushing_yards,
            fg_made, fg_missed, penalty_yards, attempts + carries + sacks_suffered,
            special_teams_tds + def_tds, passing_cpoe * attempts / 100,
            punt_return_yards + kickoff_return_yards
            from read_parquet('{ROOT}/nflteam/*.parquet', union_by_name=true)""").fetchall()
    return {(int(s), int(w), TEAMS.get(t, t)): np.array([v or 0 for v in x], float)
            for s, w, t, *x in rows}


def differences(rows, league):
    """The statistics of each game, home less away, with its margin last. None if missing."""
    box, out = (nba if league == "nba" else nfl)(), []
    for m in rows:
        key = ((m.event,) if league == "nba" else
               tuple(int(x) for x in m.event.split("_")[:2]))
        h, a = (box.get((*key, s[0][0])) for s in (m.home, m.away))
        out.append(None if h is None or a is None else np.array([*(h - a), m.margin]))
    return out


def weigh(rows, league, scale, use=None):
    """Least squares of the closing line on the statistics, over development games."""
    found = differences(rows, league)
    kept = [(x, m) for x, m in zip(found, rows, strict=True)
            if x is not None and data.scored(m, league) and m.line == m.line]
    x, y = np.array([x for x, _ in kept]), np.array([m.line for _, m in kept]) / scale
    home = np.array([float(not m.neutral) for _, m in kept])
    spread = x.std(0)
    a = np.column_stack([x / spread, home])
    ridge = np.eye(a.shape[1]) * len(a) * 0.001
    w = np.linalg.solve(a.T @ a + ridge, a.T @ y)
    fit = 1 - ((y - a @ w) ** 2).sum() / ((y - home * y.mean()) ** 2).sum()
    b = np.column_stack([x[:, -1] / spread[-1], home])
    only = np.linalg.lstsq(b, y, rcond=None)[0]
    names = [*(NBA if league == "nba" else NFL), "margin"]
    print(league, len(y), "tells", round(fit, 3), "margin alone",
          round(1 - ((y - b @ only) ** 2).sum() / ((y - home * y.mean()) ** 2).sum(), 3),
          {n: round(v, 3) for n, v in zip(names, w, strict=False)})
    return dict(weights=[float(v) for v in w[:-1] / spread], names=names)


def attach(rows, league, body=None):
    body = body or json.loads((OUT / f"signs-{league}.json").read_text())
    v = np.array(body["weights"])
    held = defaultdict(int)
    for m, x in zip(rows, differences(rows, league), strict=True):
        held[x is not None] += 1
        if x is not None:
            m.measures["play"] = float(v @ x)
    return dict(held)


if __name__ == "__main__":
    for league, scale in (("nba", 13), ("nfl", 14)):
        rows = getattr(data, league)()
        (OUT / f"signs-{league}.json").write_text(json.dumps(weigh(rows, league, scale), indent=1))
        print(attach(rows, league))
