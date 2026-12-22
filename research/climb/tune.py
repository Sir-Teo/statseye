"""Search settings on development games. Random steps in log space, best of a batch kept."""

import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from math import log
from pathlib import Path

import numpy as np

from . import data
from .decades import ready
from .extra import GROUPS, enrich
from .model import prepared, run
from .rotation import RATES, attach
from .signs import attach as tell

OUT = Path(".data/climb")
GAMES = {}


def setup(leagues, rotation=None, more=False, signs=False):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    for k in leagues:
        if k.endswith("-old"):
            GAMES[k] = prepared(ready(k[:3]))
            continue
        rows = (data.soccer(k) if k in ("D1", "E0", "F1") else data.tennis(k) if k == "atp"
                else attach(**rotation or {}) if k == "nba" else getattr(data, k)())
        if more:
            enrich(rows, k)
        if signs:
            tell(rows, k)
        GAMES[k] = prepared(rows)


def score(v):
    """Mean over leagues of the loss against what came and against the closing chance."""
    came, near, size = 0.0, 0.0, 0
    each = {}
    for k, rows in GAMES.items():
        try:
            p = run(rows, v)
        except (ValueError, ZeroDivisionError, OverflowError, FloatingPointError):
            return 9.0, 9.0, 9.0, {}
        a = b = n = 0
        for (m, *_), q in zip(rows, p, strict=True):
            if not data.scored(m, k) or m.close is None:
                continue
            c = m.close
            if len(c) == 3 and len(q) == 2:
                raise ValueError("classes")
            a += data.logloss(q, data.outcome(m, len(q)))
            b -= sum(x * log(max(1e-12, y)) for x, y in zip(c, q, strict=True))
            n += 1
        each[k] = a / n
        came, near, size = came + a, near + b, size + n
    came, near = came / size, near / size
    return (came + near) / 2, came, near, each


def climb(name, leagues, start, free, rounds=60, seed=0, step=0.35, workers=18, rotation=None, more=False,
          signs=False):
    rng = np.random.default_rng(seed)
    began = time.time()
    with ProcessPoolExecutor(workers, initializer=setup, initargs=(leagues, rotation, more, signs)) as pool:
        best, at = list(pool.map(score, [start]))[0], dict(start)
        print(name, "start", [round(x, 5) for x in best[:3]], flush=True)
        dry = 0
        for _r in range(rounds):
            tries = []
            for _ in range(workers):
                v = dict(at)
                for k in rng.choice(free, size=min(len(free), rng.integers(1, 4)), replace=False):
                    if k.endswith("_carry"):
                        v[k] = float(np.clip(v[k] + rng.normal(0, step * 0.5), 0, 1))
                    elif k.endswith("_new") or k.startswith("m_") or k == "home":
                        v[k] = float(v[k] + rng.normal(0, step * 0.3))
                    else:
                        v[k] = float(v[k] * np.exp(rng.normal(0, step)))
                if "out" in free and v["classes"] == 2:
                    v["stray"] = v["out"]  # Only the margin's own spread, which is not scored.
                tries.append(v)
            got = list(pool.map(score, tries))
            i = min(range(len(got)), key=lambda j: got[j][0])
            if got[i][0] < best[0] - 1e-7:
                best, at, dry = got[i], tries[i], 0
            else:
                dry += 1
                step = max(0.04, step * 0.85)
            if dry > 14:
                break
    print(name, "end", [round(x, 5) for x in best[:3]],
          {k: round(x, 5) for k, x in best[3].items()}, f"{time.time() - began:.0f}s", flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.json").write_text(json.dumps(dict(
        settings=at, objective=best[0], outcome=best[1], closing=best[2], each=best[3]), indent=1))
    return at, best


# The home prior is fixed at a plain value. Warm-up seasons leave nothing to tune it by.
NBA = dict(scale=13, noise=0.9, line=0.25, cap=2, home=0.17, home_sd=0.1, home_drift=0.002,
           out=0.9, classes=2, team_sd=0.36, team_drift=0.03, team_carry=0.55,
           f_back_to_back=0.1, f_short_rest=0.05)
NFL = dict(scale=14, noise=0.95, line=0.15, cap=3, home=0.14, home_sd=0.1, home_drift=0.002,
           out=0.9, classes=3, band=0.005, team_sd=0.4, team_drift=0.02, team_carry=0.6)
QB = dict(qb_sd=0.25, qb_drift=0.002, qb_carry=0.95, qb_new=-0.2)
SOCCER = dict(scale=1.65, noise=1.0, line=0.12, cap=3, home=0.18, home_sd=0.1, home_drift=0.002,
              out=1.0, classes=3, band=0.325, team_sd=0.45, team_drift=0.01, team_carry=0.8,
              team_new=-0.3)
SHOTS = dict(s_shots=3.0, g_shots=0.05, s_target=2.0, g_target=0.1)
ATP = dict(scale=1.0, noise=1.2, line=0.25, cap=3, home=0.0, home_sd=0.0, out=1.0, classes=2,
           team_sd=0.6, team_drift=0.01, surface_sd=0.2, surface_drift=0.002)
CORE = ["noise", "line", "cap", "home_drift", "out", "team_sd", "team_drift", "team_carry"]
BOX = {f"f_r_{k}": 0.05 for k in RATES}
REST = ["f_back_to_back", "f_short_rest"]
SOCCERS = ["D1", "E0", "F1"]

EDGE = dict(edge_sd=0.04, edge_carry=0.9, edge_drift=0.0005)
STUDIES = {
    "nba-edge": (["nba"], NBA | EDGE | {"rates": 1.5} | dict(
        player_sd=0.2, player_carry=0.95, player_drift=0.001),
        [*CORE, *REST, *EDGE, "rates", "player_sd", "player_carry", "player_drift"]),
    "nfl-edge": (["nfl"], NFL | QB | EDGE | dict(f_rest=0.05), [*CORE, *QB, *EDGE, "f_rest"]),
    "soccer-edge": (SOCCERS, SOCCER | SHOTS | EDGE,
                    [*CORE, "band", "team_new", *SHOTS, *EDGE]),
    "nba-box": (["nba"], NBA | {"rates": 0.05}, [*CORE, *REST, "rates"]),
    "nba-players": (["nba"], NBA | {"rates": 0.05} | dict(player_sd=0.1, player_carry=0.95,
                                                         player_drift=0.001),
                    [*CORE, *REST, "rates", "player_sd", "player_carry", "player_drift"]),
    "nfl-qb": (["nfl"], NFL | QB, [*CORE, *QB]),
    "nfl-all": (["nfl"], NFL | QB | dict(f_rest=0.05, f_division=0.05),
                [*CORE, *QB, "f_rest", "f_division"]),
    "soccer-core": (SOCCERS, SOCCER, [*CORE, "band", "team_new"]),
    "soccer-shots": (SOCCERS, SOCCER | SHOTS, [*CORE, "band", "team_new", *SHOTS]),
    "soccer-rest": (SOCCERS, SOCCER | SHOTS | dict(f_rest=0.05),
                    [*CORE, "band", "team_new", *SHOTS, "f_rest"]),
    "atp-long": (["atp"], ATP | dict(long=1.2, team_new=-0.1),
                 ["noise", "line", "out", "team_sd", "team_drift", "surface_sd", "surface_drift",
                  "long", "team_new"]),
    "atp-age": (["atp"], ATP | dict(long=1.2, team_new=-0.1, f_youth=0.1, f_older=0.1, f_rest=0.1),
                ["noise", "line", "out", "team_sd", "team_drift", "surface_sd", "surface_drift",
                 "long", "team_new", "f_youth", "f_older", "f_rest"]),
    "atp-surface": (["atp"], ATP, ["noise", "line", "out", "team_sd", "team_drift", "surface_sd",
                                   "surface_drift"]),
}

# W592. Each starts from the settings W591 froze.
FROZEN = json.loads((Path(__file__).parent / "frozen.json").read_text())["settings"]
FREE = ["noise", "line", "cap", "out", "team_sd", "team_drift", "team_carry"]
TENNIS = ["noise", "line", "out", "team_sd", "team_drift", "surface_sd", "long", "team_new"]
STUDIES |= {
    "atp-condition": (["atp"], FROZEN["tennis"] | dict(f_tired=0.1, f_hurt=0.3),
                      [*TENNIS, "f_tired", "f_hurt"]),
}
POOL = dict(pool_sd=0.4, pool_drift=0.002)
KNOWN = dict(f_busy=0.1, f_new=0.2, f_host=0.1, f_hurt=0.2, f_tired=0.05)
STUDIES |= {
    "atp-pool": (["atp"], FROZEN["tennis"] | POOL, [*TENNIS, "pool_sd"]),
    "atp-known": (["atp"], FROZEN["tennis"] | KNOWN, [*TENNIS, *KNOWN]),
    "atp-both": (["atp"], FROZEN["tennis"] | KNOWN | POOL, [*TENNIS, *KNOWN, "pool_sd"]),
    "nfl-rest": (["nfl"], FROZEN["nfl"] | dict(f_rest=0.1), [*FREE, "qb_sd", "f_rest"]),
    "soccer-rest2": (SOCCERS, FROZEN["soccer"] | dict(f_rest=0.1), [*FREE, "band", "f_rest"]),
}
STARTERS = dict(f_switched=0.2, f_coach=0.05, f_bye=0.1)
RECORD = dict(f_record=0.2, f_last=0.05)
STUDIES |= {
    "nfl-starters": (["nfl"], FROZEN["nfl"] | STARTERS,
                     [*FREE, "qb_sd", "qb_drift", "qb_new", *STARTERS]),
    "nba-record": (["nba"], FROZEN["nba"] | RECORD,
                   [*FREE, "rates", "player_sd", "player_drift", *RECORD]),
    "soccer-record": (SOCCERS, FROZEN["soccer"] | RECORD, [*FREE, "band", *SHOTS, *RECORD]),
    "nba-again": (["nba"], FROZEN["nba"], [*FREE, "rates", "player_sd", "player_drift"]),
}
LEAN = {k: v for k, v in KNOWN.items() if k in ("f_busy", "f_new", "f_hurt")}
OPEN = dict(s_open=0.2, g_open=1.0)
STUDIES |= {
    "atp-lean": (["atp"], FROZEN["tennis"] | LEAN | POOL, [*TENNIS, *LEAN, "pool_sd"]),
    "atp-open": (["atp"], FROZEN["tennis"] | LEAN | POOL | OPEN,
                 [*TENNIS, *LEAN, "pool_sd", *OPEN]),
    "soccer-open": (SOCCERS, FROZEN["soccer"] | OPEN, [*FREE, "band", *SHOTS, *OPEN]),
    "nba-rotation": (["nba"], FROZEN["nba"] | RECORD,
                     [*FREE, "rates", "player_sd", "player_drift", *RECORD]),
}
ROTATION = {"nba-rotation": dict(memory=0.16, half=600.0, prior=450.0)}
# The same search with nothing added, so that more searching is not taken for a better model.
STUDIES |= {
    "atp-again": (["atp"], FROZEN["tennis"], TENNIS),
    "nfl-again": (["nfl"], FROZEN["nfl"], [*FREE, "qb_sd"]),
    "soccer-again": (SOCCERS, FROZEN["soccer"], [*FREE, "band", "team_new", *SHOTS]),
}


# W593. New information, from the settings that shipped, each beside the same search without it.
SHIPPED = FROZEN | {"tennis": json.loads(
    (Path(__file__).parent / "frozen2.json").read_text())["settings"]["tennis"]}
HURT = {f"f_out_{g}": 0.03 for g in GROUPS}
LOST = {f"f_lost_{g}": 0.08 for g in GROUPS}
RANK = dict(f_points=0.15, f_peak=0.1, f_unranked=0.3)
ELEVEN = dict(player_sd=0.5, player_drift=0.005, player_carry=0.9)
KNOWS = [*TENNIS, "f_busy", "f_new", "f_hurt", "pool_sd"]
NEW = {
    "nfl-injuries": (["nfl"], SHIPPED["nfl"] | HURT, [*FREE, "qb_sd", "qb_drift", *HURT]),
    "nfl-snaps": (["nfl"], SHIPPED["nfl"] | LOST, [*FREE, "qb_sd", "qb_drift", *LOST]),
    "nfl-lost": (["nfl"], SHIPPED["nfl"] | LOST | STARTERS,
                 [*FREE, "qb_sd", "qb_drift", *LOST, *STARTERS]),
    "nfl-players": (["nfl"], SHIPPED["nfl"] | LOST | STARTERS | dict(
        player_sd=1.0, player_drift=0.003, player_carry=0.95),
        [*FREE, "qb_sd", "qb_drift", *LOST, *STARTERS, "player_sd", "player_drift"]),
    "soccer-worth": (SOCCERS, SHIPPED["soccer"] | dict(f_worth=0.3),
                     [*FREE, "band", *SHOTS, "f_worth"]),
    "soccer-both": (SOCCERS, SHIPPED["soccer"] | ELEVEN | dict(f_worth=0.3),
                    [*FREE, "band", *SHOTS, *ELEVEN, "f_worth"]),
    "atp-rank": (["atp"], SHIPPED["tennis"] | RANK, [*KNOWS, *RANK]),
    "soccer-rested": (SOCCERS, SHIPPED["soccer"] | ELEVEN | dict(f_worth=0.3, f_fresh=0.05),
                      [*FREE, "band", *SHOTS, *ELEVEN, "f_worth", "f_fresh"]),
    "atp-rating": (["atp"], SHIPPED["tennis"] | dict(f_rating=0.5), [*KNOWS, "f_rating"]),
    "atp-all": (["atp"], SHIPPED["tennis"] | RANK | dict(f_rating=0.5),
                [*KNOWS, *RANK, "f_rating"]),
    "soccer-eleven": (SOCCERS, SHIPPED["soccer"] | ELEVEN, [*FREE, "band", *SHOTS, *ELEVEN]),
}
STUDIES |= NEW | {
    "nfl-again3": (["nfl"], SHIPPED["nfl"], [*FREE, "qb_sd", "qb_drift"]),
    "atp-again3": (["atp"], SHIPPED["tennis"], KNOWS),
    "soccer-again3": (SOCCERS, SHIPPED["soccer"], [*FREE, "band", *SHOTS]),
}

# W594. Tour tennis of 2011 to 2016, both tours together.
OLD = ["atp-old", "wta-old"]
LIGHT = dict(forget=400)  # Players unseen for longer are set aside, for speed.
GAMES_WON = dict(s_games=1.2, g_games=0.5)
SERVE = dict(s_points=1.0, g_points=0.6)
PAST = dict(f_met=0.3, f_lately=0.2, f_longer=0.1, f_played=0.05, f_layoff=0.03, f_tired=0.03)
BODY = dict(f_tall=0.05, f_left=0.05)
PRICED = dict(f_priced_met=0.3, f_priced_lately=0.3, f_priced_longer=0.3, f_court=0.05)
MORE_OF = lambda n: json.loads((OUT / f"{n}.json").read_text())["settings"]  # noqa: E731
if (OUT / "old-all.json").exists():  # Both searches go on from where the first ones stopped.
    STUDIES |= {
        "old-again2": (OLD, MORE_OF("old-again"), [*KNOWS, "out"]),
        "old-priced": (OLD, MORE_OF("old-all") | PRICED | dict(live=1),
                       [*KNOWS, "out", "f_points", "f_unranked", "f_rating", *GAMES_WON, *SERVE,
                        *BODY, *PAST, *PRICED]),
    }
STUDIES |= {
    "old-again": (OLD, SHIPPED["tennis"] | LIGHT, KNOWS),
    "old-rating": (OLD, SHIPPED["tennis"] | LIGHT | RANK | dict(f_rating=0.65),
                   [*KNOWS, "f_points", "f_unranked", "f_rating"]),
    "old-games": (OLD, SHIPPED["tennis"] | LIGHT | GAMES_WON, [*KNOWS, *GAMES_WON]),
    "old-recall": (OLD, SHIPPED["tennis"] | LIGHT | RANK | dict(f_rating=0.65) | PAST,
                   [*KNOWS, "f_points", "f_unranked", "f_rating", *PAST]),
    "old-all": (OLD, SHIPPED["tennis"] | LIGHT | RANK | dict(f_rating=0.65) | GAMES_WON | SERVE | BODY
                | PAST, [*KNOWS, "f_points", "f_unranked", "f_rating", *GAMES_WON, *SERVE, *BODY,
                         *PAST]),
}

# W595. How well each side played, from the box score, beside the margin.
PLAY = dict(s_play=0.7, g_play=3.0)
NBA_FREE = [*FREE, "rates", "player_sd", "player_drift", "f_back_to_back"]
SIGNS = {
    "nba-play": (["nba"], SHIPPED["nba"] | PLAY, [*NBA_FREE, *PLAY]),
    "nfl-play": (["nfl"], SHIPPED["nfl"] | PLAY, [*FREE, "qb_sd", "qb_drift", *PLAY]),
}
GONE = dict(f_lost_points=0.1, f_lost_minutes=0.1, f_largest_loss=0.1)
LATE = dict(f_spent=0.05, f_chasing=0.05)
MOVED = dict(live=1, f_priced_lately=0.5, f_priced_longer=0.5)
LONGER = json.loads((Path(__file__).parent / "frozen2.json").read_text())["settings"]["nba"]
STUDIES |= SIGNS | {
    "nba-again5": (["nba"], SHIPPED["nba"], NBA_FREE),
    "nba-gone": (["nba"], SHIPPED["nba"] | GONE, [*NBA_FREE, *GONE]),
    "nba-late": (["nba"], SHIPPED["nba"] | GONE | LATE, [*NBA_FREE, *GONE, *LATE]),
    "nba-moved": (["nba"], SHIPPED["nba"] | GONE | LATE | MOVED,
                  [*NBA_FREE, *GONE, *LATE, "f_priced_lately", "f_priced_longer"]),
}

PRICES = ["f_priced_lately", "f_priced_longer"]
SIGNS["nba-both"] = (["nba"], SHIPPED["nba"] | GONE | LATE | MOVED | PLAY,
                     [*NBA_FREE, *GONE, *LATE, *PRICES, *PLAY])
NEW["nfl-moved"] = (["nfl"], SHIPPED["nfl"] | LOST | STARTERS | MOVED,
                    [*FREE, "qb_sd", "qb_drift", *LOST, *STARTERS, *PRICES])
SIGNS["nfl-both"] = NEW["nfl-both"] = (
    ["nfl"], SHIPPED["nfl"] | LOST | STARTERS | MOVED | PLAY,
    [*FREE, "qb_sd", "qb_drift", *LOST, *STARTERS, *PRICES, *PLAY])
NEW["soccer-moved"] = (SOCCERS, SHIPPED["soccer"] | ELEVEN | dict(f_worth=0.3) | MOVED,
                       [*FREE, "band", *SHOTS, *ELEVEN, "f_worth", *PRICES])
STUDIES |= {k: v for k, v in (NEW | SIGNS).items() if k not in STUDIES}

if __name__ == "__main__":
    for name in sys.argv[1:] or STUDIES:
        leagues, start, free = STUDIES[name]
        climb(name, leagues, start, free, rotation=ROTATION.get(name), more=name in NEW, signs=name in SIGNS)
