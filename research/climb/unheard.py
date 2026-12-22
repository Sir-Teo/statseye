"""W615: facts that past prices already held, for whoever has no odds.

Box scores, players ruled out, a new quarterback, points won, past meetings and late form were
tried before beside past closing lines and gave little, since the lines had read them. Here no
line is told, so they are asked again, each sport beside an equal search without them.
"""

import functools
import json
import os
import sys
from dataclasses import replace
from math import log
from pathlib import Path

import numpy as np

from statseye.football import Form
from statseye.recall import Recall
from statseye.skill import Skill

from . import blind, data, decades, diamond, gridiron, signs, tune
from .blend import interval
from .extra import enrich
from .model import prepared, settings
from .score import games as load

HERE = Path(__file__).parent
FROZEN, RESULT = HERE / "frozen20.json", HERE / "results22.json"
LEVEL = 1 - 0.05 / 6
BASE = json.loads((HERE / "frozen19.json").read_text())
PAST = dict(f_met=0.2, f_lately=0.1, f_longer=0.1, live=1)
FACTS = {
    "nba": tune.GONE | tune.LATE | tune.RECORD | tune.PLAY | PAST,
    "nfl-passer": tune.LOST | tune.STARTERS | tune.PLAY | dict(f_rest=0.05) | PAST,
    "soccer": tune.RECORD | dict(f_worth=0.1, f_fresh=0.05) | PAST,
    "tennis": dict(s_points=1.0, g_points=0.3, f_host=0.1, f_tired=0.03) | PAST,
}
LEAN = {"nba": tune.GONE | tune.PLAY, "soccer": dict(f_worth=0.228),
        "tennis": dict(s_points=1.078, g_points=0.489)}
"""What was left once each fact that cost under .0004 to take away was taken away."""
FIXED = (*blind.FIXED, "live")
STATE = {}


def known(sport, league, sealed=False, key=None):
    """Games with every fact, what the settings do not name being left unread. No price."""
    did = {}
    if sport == "nfl-passer":
        did = {m.event: d for m, _, d in gridiron.games(sealed, key)}
        rows = data.nfl(sealed, key)
        enrich(rows, "nfl")
    else:
        rows = load(league, sealed, key)
        if sport == "soccer":
            enrich(rows, league)
    for m in rows:
        if sport in ("nfl-passer", "soccer"):  # Only who is missing, or what they are worth.
            m.home, m.away = ([p for p in side if not p[0].startswith("p:")] for side in (m.home, m.away))
    if sport in ("nba", "nfl-passer"):
        signs.attach(rows, sport[:3], json.loads((HERE / "signs.json").read_text())[sport[:3]])
    return [(*r, did.get(r[0].event, [])) for r in prepared(blind.without(rows))]


def run(rows, v):
    """As ``model.forecasts``, with quarterbacks' records and with no closing price anywhere."""
    model, book, live = Skill(settings(v)), Recall() if v.get("live") else None, {}
    form = Form(v["half"], v["prior"]) if "f_record" in v and "half" in v else None
    waiting, out, first = sorted(rows, key=lambda r: (r[0].ready, r[0].event)), [], 0
    for m, ask, _, _ in rows:
        while waiting[first][0].ready <= m.cut:
            r, _, came, did = waiting[first]
            first += 1
            if r.event in live:
                came = replace(came, factors={**came.factors, **live.pop(r.event)})
            model.learn(came, r.margin, None, r.measures)
            if form:
                form.add(r.tip, did)
        more = book.factors(m.home[0][0], m.away[0][0], m.tip, m.cut) if book else {}
        if form:
            more |= form.factors(m.cut, (m.home[1][0], m.away[1][0]))
        if more:
            ask, live[m.event] = replace(ask, factors={**ask.factors, **more}), more
        out.append(model.forecast(ask))
        if book:
            p = out[-1].chances
            book.add(m.home[0][0], m.away[0][0], min(1.0, p[-1] + (p[1] / 2 if len(p) == 3 else 0)),
                     0.5 + 0.5 * ((m.margin > 0) - (m.margin < 0)), m.tip, m.ready)
    return out


def setup(sport):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    STATE.update({k: known(sport, k) for k in blind.LEAGUES[sport]})


def score(v):
    if v["classes"] == 2:
        v["stray"] = v["out"]
    x = []
    try:
        for k, rows in STATE.items():
            for (m, *_), f in zip(rows, run(rows, v), strict=True):
                if data.scored(m, k) and m.close is not None:
                    x.append((data.logloss(f.chances, data.outcome(m, len(f.chances))), -sum(
                        a * log(max(1e-12, b)) for a, b in zip(m.close, f.chances, strict=True)), m.tip))
    except (ValueError, ZeroDivisionError, OverflowError, FloatingPointError):
        return 9.0, 9.0, {}
    x = np.array(x)
    half, both = x[:, 2] < np.median(x[:, 2]), x[:, :2].mean(1)
    return float(both.mean()), float(x[:, 0].mean()), {
        "near": float(x[:, 1].mean()), "early": float(both[half].mean()), "late": float(both[~half].mean())}


def held(sport, league):
    """The held-out games of a league, whole, and which of them count."""
    if league.endswith("-old"):
        rows = decades.load(league[:3], True, data.KEY)[0]
        rows = [(*r, []) for r in prepared(blind.without(rows))]
        return rows, [i for i, (m, *_) in enumerate(rows) if m.close and m.tip >= decades.SEALED]
    rows = known(sport, league, True, data.KEY)
    return rows, [i for i, (m, *_) in enumerate(rows) if data.scored(m, league, True) and m.close]


def tell(sport, leagues):
    v = {"before": BASE[sport]} | {n: x for k, x in json.loads(FROZEN.read_text()).items()
                                   for s, n in [k.split()] if s == sport}
    lost, weeks, league = {k: [] for k in (*v, "close")}, [], []
    for k in leagues:
        rows, late = held(sport, k)
        told = {n: run(rows, x) for n, x in v.items()}
        for i in late:
            m = rows[i][0]
            y = data.outcome(m, len(m.close))
            for n, f in told.items():
                lost[n].append(data.logloss(f[i].chances, y))
            lost["close"].append(data.logloss(m.close, y))
            year = m.season if not k.endswith("-old") else int(m.tip / 86400 / 365.25)
            weeks.append((None, None, None, (k, year, int((m.tip / 86400 + 3) // 7))))
            league.append(k)
    lost, league = {k: np.array(x) for k, x in lost.items()}, np.array(league)

    def less(a, b):
        d = lost[a] - lost[b]
        return dict(delta=float(d.mean()), interval=interval(weeks, d, level=LEVEL),
                    each={k: float(d[league == k].mean()) for k in leagues})

    return dict(games=len(league), loss={k: float(x.mean()) for k, x in lost.items()},
                lean_vs_before=less("lean", "before"), lean_vs_again=less("lean", "again"),
                lean_vs_close=less("lean", "close"))


def measure():
    return {"nba": tell("nba", ["nba"]), "soccer": tell("soccer", ["I1", "SP1", *data.MORE]),
            "tennis": tell("tennis", ["atp-old", "wta-old"]),
            "tennis from July 2025, looked at": tell("tennis", ["wta"])}


if __name__ == "__main__":
    if sys.argv[1] == "signs":  # The weights of the box score, from development games.
        (HERE / "signs.json").write_text(json.dumps({
            k: signs.weigh(getattr(data, k)(), k, s) for k, s in (("nba", 13), ("nfl", 14))}, indent=1) + "\n")
    elif sys.argv[1] == "look":
        for sport, more in FACTS.items():
            setup(sport)
            for name, v in (("base", BASE[sport]), ("facts", BASE[sport] | more)):
                s = score(dict(v))
                print(sport, name, [round(x, 5) for x in s[:2]], {k: round(x, 5) for k, x in s[2].items()},
                      flush=True)
            STATE.clear()
    elif sys.argv[1] == "tune":
        path = Path(".data/climb/unheard.json")
        kept = json.loads(path.read_text()) if path.exists() else {}
        for sport in sys.argv[2:]:
            starts = None
            if sport.startswith("lean:"):
                sport = sport[5:]  # noqa: PLW2901
                full = kept[f"{sport} facts"]["settings"]
                gone = (FACTS[sport].keys() | {"live"}) - LEAN[sport].keys()
                starts = {"lean": {k: x for k, x in full.items() if k not in gone}}
            starts = starts or {"again": BASE[sport], "facts": BASE[sport] | FACTS[sport]}
            for name, start in starts.items():
                tried = [diamond.search(start, s, setup=functools.partial(setup, sport), score=score,
                                        fixed=FIXED) for s in (0, 1)]
                v, best = min(tried, key=lambda x: x[1][0])
                kept[f"{sport} {name}"] = dict(settings=v, objective=best[0], win=best[1], each=best[2])
                path.write_text(json.dumps(kept, indent=1))
                print(sport, name, [round(x[1][0], 5) for x in tried], "came", round(best[1], 5),
                      {k: round(x, 5) for k, x in best[2].items()},
                      {k: round(x, 3) for k, x in v.items() if k not in FIXED}, flush=True)
    elif sys.argv[1] == "freeze":
        if FROZEN.exists():
            raise SystemExit("already frozen")
        kept, body = json.loads(Path(".data/climb/unheard.json").read_text()), {}
        for sport in LEAN:
            STATE.clear()
            setup(sport)
            for name in ("again", "lean"):
                v = body[f"{sport} {name}"] = kept[f"{sport} {name}"]["settings"]
                v.pop("live", None)
                print(sport, name, [round(x, 5) for x in score(dict(v))[:2]])
                v["stray"] = v["out"]
                if sport != "tennis":  # The margin's own spread, which is not scored.
                    x = [(m.margin - f.mean) ** 2 - f.doubt**2 for k, rows in STATE.items()
                         for (m, *_), f in zip(rows, run(rows, v), strict=True) if data.scored(m, k)]
                    v["stray"] = float(min(1.34, max(0.76, np.mean(x) ** 0.5 / v["scale"] / v["out"]))
                                       * v["out"])
        FROZEN.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
    elif sys.argv[1] == "score":
        if RESULT.exists():
            raise SystemExit("these games were already scored for W615")
        body = measure()
        RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
        for name, r in body.items():
            print(name, r["games"], {k: round(x, 5) for k, x in r["loss"].items()})
            for k in ("lean_vs_before", "lean_vs_again", "lean_vs_close"):
                print("  ", k, round(r[k]["delta"], 5), [round(x, 5) for x in r[k]["interval"]],
                      {a: round(x, 4) for a, x in r[k]["each"].items()})
    elif sys.argv[1] == "verify":
        from .score import _numbers

        kept, now = json.loads(RESULT.read_text()), json.loads(json.dumps(measure()))
        worst = max(abs(a - b) for a, b in zip(_numbers(now), _numbers(kept), strict=True))
        print("largest difference from the W615 count", worst)
        if worst > 1e-9:
            raise SystemExit("the W615 count is not reproduced")
