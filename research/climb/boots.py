"""W607: soccer players' own records, for the eleven who start.

Goals and assists per ninety minutes, how much each has played lately, and how his sides did
with him, in every competition, from transfermarkt-datasets (CC0). A day's games are known
thirty hours after the day began. Everything else is the line-up model that ships.
"""

import json
import os
import pickle
import sys
from collections import defaultdict
from math import log
from pathlib import Path

import duckdb
import numpy as np

from statseye.record import Record
from statseye.skill import Skill

from . import data, diamond
from .extra import ROOT, enrich
from .model import prepared, settings

HERE = Path(__file__).parent
KEPT = Path(".data/climb/boots")
TUNED, HELD = ("D1", "E0", "F1"), ("I1", "SP1", *data.MORE)


def build(league, key=None):
    """The games of a league with their elevens, and all those players did, in time order."""
    rows = data.soccer(league, key is not None, key)
    enrich(rows, league)
    rows = prepared(rows)
    mine = {p[7:] for _, ask, _ in rows for side in (ask.home, ask.away) for p in side
            if p.startswith("player:")}
    with duckdb.connect() as db:
        db.execute("create table mine(id varchar)")
        db.executemany("insert into mine values (?)", [(p,) for p in sorted(mine)])
        did = db.sql(f"""select epoch(a.date::timestamp), a.player_id::varchar, a.goals, a.assists,
            least(a.minutes_played, 90),
            case when a.player_club_id = g.home_club_id then g.home_club_goals - g.away_club_goals
                 when a.player_club_id = g.away_club_id then g.away_club_goals - g.home_club_goals end,
            g.competition_type <> 'domestic_league'
            from read_csv_auto('{ROOT}/appearances/appearances.csv.gz') a
            join read_csv_auto('{ROOT}/soccer/games.csv.gz') g using (game_id)
            join mine on mine.id = a.player_id::varchar
            where a.minutes_played > 0 and a.date >= '2017-07-01' order by 1, 2, a.game_id""").fetchall()
    return rows, [(at + 30 * 3600, *rest) for at, *rest in did]


def games(league, key=None):
    if league not in TUNED and key != data.KEY:
        raise PermissionError("these leagues are scored once")
    path = KEPT / f"{league}{'-all' if key else ''}.pickle"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(pickle.dumps(build(league, key)))
    return pickle.loads(path.read_bytes())


class Form:
    """The records of the players, each averaged over an eleven."""

    def __init__(self, v):
        self.v = v
        self.scorer = Record(v["goal_half"], v["goal_prior"]) if "f_scorers" in v else None
        self.used = Record(v["used_half"], v["used_prior"]) if "f_rusty" in v else None
        self.sides = Record(v["side_half"], v["side_prior"]) if "f_sides" in v else None
        self.cups = Record(v["cup_half"], v["cup_prior"]) if "f_cups" in v else None

    def add(self, at, who, goals, assists, minutes, net, cup):
        share = minutes / 90
        if self.scorer:
            self.scorer.add(who, at, share, goals + self.v["w_assist"] * assists)
        if self.used:
            self.used.add(who, at, share, 0.0)
        if self.sides and net is not None:
            self.sides.add(who, at, share, share * max(-3, min(3, net)))
        if self.cups and cup and net is not None:
            self.cups.add(who, at, share, share * max(-3, min(3, net)))

    def factors(self, at, home, away):
        out = {}
        for record, i, name in ((self.scorer, 0, "scorers"), (self.used, 1, "rusty"),
                                (self.sides, 0, "sides"), (self.cups, 0, "cups")):
            if record:
                a, b = (sum(record.ask(p, at)[i] for p in side) / len(side) for side in (home, away))
                out[name] = a - b
        return out


def run(rows, did, v):
    model, form = Skill(settings(v)), Form(v)
    waiting = sorted(rows, key=lambda r: (r[0].ready, r[0].event))
    asked, out, first, then = {}, [], 0, 0
    for m, ask, _ in rows:
        while waiting[first][0].ready <= m.cut:
            r = waiting[first][0]
            model.learn(asked[r.event], r.margin, r.line, r.measures)
            first += 1
        while then < len(did) and did[then][0] <= m.cut:
            form.add(*did[then])
            then += 1
        for name in ("scorers", "rusty", "sides", "cups"):
            ask.factors.pop(name, None)
        elevens = [[p[7:] for p in side if p.startswith("player:")] for side in (ask.home, ask.away)]
        if all(elevens):
            ask.factors.update(form.factors(m.cut, *elevens))
        asked[m.event] = ask
        out.append(model.forecast(ask))
    return out


GAMES = {}


def setup():
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    for k in TUNED:
        GAMES[k] = games(k)


def score(v):
    came, near, size, early = 0.0, 0.0, 0, defaultdict(list)
    for k, (rows, did) in GAMES.items():
        try:
            told = run(rows, did, v)
        except (ValueError, ZeroDivisionError, OverflowError, FloatingPointError):
            return 9.0, 9.0, {}
        for (m, *_), f in zip(rows, told, strict=True):
            if data.scored(m, k) and m.close is not None:
                a = data.logloss(f.chances, data.outcome(m, 3))
                b = -sum(x * log(max(1e-12, y)) for x, y in zip(m.close, f.chances, strict=True))
                came, near, size = came + a, near + b, size + 1
                early[f"{k} {'22-23' if m.season < 2024 else '24-26'}"].append((a + b) / 2)
    return (came + near) / size / 2, came / size, {k: float(np.mean(x)) for k, x in early.items()}


BASE = json.loads((HERE / "frozen3.json").read_text())["settings"]["soccer"]
SCORERS = dict(f_scorers=1.0, goal_half=400.0, goal_prior=10.0, w_assist=0.7)
RUSTY = dict(f_rusty=0.5, used_half=40.0, used_prior=3.0)
SIDES = dict(f_sides=0.3, side_half=300.0, side_prior=10.0)
STEPS = {"again": BASE, "scorers": BASE | SCORERS, "rusty": BASE | SCORERS | RUSTY,
         "all": BASE | SCORERS | RUSTY | SIDES}
CUPS = dict(f_cups=0.2, cup_half=400.0, cup_prior=8.0)
"""How a player's sides did with him in cups and in Europe, which the filter never sees."""
FIXED = ("home", "home_sd", "scale", "classes", "stray")


if __name__ == "__main__":
    if sys.argv[1] == "tune":
        path = Path(".data/climb/boots.json")
        kept = json.loads(path.read_text()) if path.exists() else {}
        if sys.argv[2] == "more":  # The same number of further rounds for both, from their best.
            STEPS["again-more"] = kept["again"]["settings"]
            STEPS["all-more"] = kept["all"]["settings"]
            STEPS["cups-more"] = kept["all"]["settings"] | CUPS
            sys.argv[2:] = ["again-more", "all-more", "cups-more"]
        for name in sys.argv[2:]:
            tried = [diamond.search(STEPS[name], s, setup=setup, score=score, fixed=FIXED)
                     for s in (0, 1)]
            v, best = min(tried, key=lambda x: x[1][0])
            kept[name] = dict(settings=v, objective=best[0], win=best[1], each=best[2])
            print(name, "objective", round(best[0], 5), "came", round(best[1], 5),
                  {k: round(x, 5) for k, x in best[2].items()}, flush=True)
            print("    seeds", [round(x[1][0], 5) for x in tried],
                  {k: round(x, 3) for k, x in v.items()}, flush=True)
            path.write_text(json.dumps(kept, indent=1))
