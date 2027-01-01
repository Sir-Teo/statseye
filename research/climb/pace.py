"""W624, a look: does how much two sides score tell how far to trust a gap between them?

The spread of a margin is multiplied by (expected total / usual total) ** power.
"""

import csv
import json
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
from scipy.optimize import minimize

from statseye.adapt import fit, replay, surprise
from statseye_lab.totals import Totals

from . import kin, newcomers, relations, windows
from .newcomers import ROOT

RESULT = Path(__file__).parent / "pace.json"
POWERS = (-1.0, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0, 1.5)
SPORTS = ("nba-old", "internationals", "wnba", "college-basketball", "college-football",
          "australian football", "women's college basketball", "women's internationals", *(f"soccer {k}" for k in kin.KNOWN["soccer"]))


def load(sport):
    """The games of a sport, and what was scored in each, by the loaders that are there."""
    if sport.startswith("soccer"):
        league = sport.split()[1]
        rows, _ = windows.games((league, True))
        totals = {}
        for path in sorted((ROOT / "leagues").glob(f"{league}-*.csv")):
            with path.open(encoding="utf-8-sig", errors="replace") as f:
                for r in csv.DictReader(f):
                    if r.get("FTR") in ("H", "D", "A"):
                        totals[f"{path.stem.split('-')[1]}-{r['HomeTeam']}-{r['AwayTeam']}-{r['Date']}"] = (
                            float(r["FTHG"]) + float(r["FTAG"]))
        return rows, totals
    totals, plain = {}, newcomers._game

    def keep(event, at, season, home, away, neutral, margin):
        import inspect
        v = inspect.currentframe().f_back.f_locals
        r, t = v.get("r") or {}, None
        if isinstance(r, tuple):
            t = float(r[6]) + float(r[7])
        elif "_iscopy" in r:
            t = float(r["pts"]) + float(r["opp_pts"])
        elif "team_1_team_name" in r:
            t = v["a"] + v["b"]
        elif "home_points" in r:
            t = float(v["p"][0]) + float(v["p"][1])
        elif "tournament" in r:
            t = float(r["home_score"]) + float(r["away_score"])
        g = plain(event, at, season, home, away, neutral, margin)
        totals[g.contest.event] = t
        return g

    newcomers._game = relations._game = keep
    try:
        rows = relations.games(sport) if sport in relations.SPORTS else newcomers.games(sport)
    finally:
        newcomers._game = relations._game = plain
    return rows, totals


def look(sport):
    rows, totals = load(sport)
    rows = [g for g in rows if totals.get(g.contest.event) is not None][-12000:]
    if len(rows) < 1000:
        return sport, None
    cut = len(rows) // 3
    s = fit(rows[:cut]).settings
    t = np.array([totals[g.contest.event] for g in rows])
    usual, scale = float(t[:cut].mean()), float(t[:cut].std())
    model, due, told = Totals(usual, scale), [], []
    for g in rows:
        c = g.contest
        while due and due[0].ready <= c.at:
            d = due.pop(0)
            k = d.contest
            model.learn(k.event, k.at, k.season, *(_side(x) for x in (k.home, k.away)), totals[k.event])
        told.append(model.forecast(c.event, c.at, c.season, _side(c.home), _side(c.away)).mean)
        due.append(g)
    guess = dict(zip((g.contest.event for g in rows), told, strict=True))
    out = {p: [] for p in POWERS}
    ratio, went, kept = [], [], []
    for g, f in replay(rows, s)[0][cut:]:
        r = max(0.3, guess[g.contest.event] / usual)
        ratio.append(r)
        kept.append((g, f, np.log(r), abs(f.mean) / f.spread))
        went.append(totals[g.contest.event] / usual)
        for p in POWERS:
            out[p].append(surprise(g, replace(f, spread=f.spread * r**p, close=f.close * r**p)))
    x = {p: float(np.mean(v)) for p, v in out.items()}
    half = len(kept) // 2

    def lost(x, some):
        w = [float(np.exp(np.clip(x[0] + x[1] * a + x[2] * b, -1, 1))) for _, _, a, b in some]
        return np.array([surprise(g, replace(f, spread=f.spread * k, close=f.close * k))
                         for (g, f, _, _), k in zip(some, w, strict=True)])

    base, fair = lost((0, 0, 0), kept[half:]), {}
    for name, on in (("flat", (1, 0, 0)), ("total", (1, 1, 0)), ("lopsided", (1, 0, 1)), ("both", (1, 1, 1))):
        at = np.flatnonzero(on)

        def full(v, at=at):
            x = np.zeros(3)
            x[at] = v
            return x

        got = minimize(lambda v: lost(full(v), kept[:half]).mean() + 1e-4 * float(np.square(v).sum()),
                       np.zeros(len(at)), method="Nelder-Mead", options=dict(maxiter=90, xatol=0.01, fatol=1e-6)).x
        d = lost(full(got), kept[half:]) - base
        fair[name] = dict(delta=float(d.mean()), error=float(d.std() / len(d) ** 0.5), at=full(got).tolist())
    return sport, dict(fair=fair, games=len(ratio), corr=float(np.corrcoef(ratio, went)[0, 1]), sd=float(np.std(ratio)),
                       plain=x[0.0], change={str(p): v - x[0.0] for p, v in x.items()})


def _side(parts):
    return next(k for k in (parts if isinstance(parts, dict) else dict(parts)) if k.startswith("team:"))[5:]


if __name__ == "__main__":
    body = {}
    with ProcessPoolExecutor(16) as pool:
        for sport, r in pool.map(look, SPORTS):
            if r is None:
                print(sport, "no totals")
                continue
            body[sport] = r
            print(f"{sport:27}{r['games']:6} corr {r['corr']:.2f} sd {r['sd']:.2f} loss {r['plain']:.4f} half "
                  f"{1e4 * r['change']['0.5']:+.0f} |", "  ".join(
                      f"{k} {1e4 * v['delta']:+.1f}±{1e4 * v['error']:.1f} {np.round(v['at'], 2).tolist()}"
                      for k, v in r["fair"].items()), flush=True)
    RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
