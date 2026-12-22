"""What is left between the model and the closing price, on development games only.

The residual is the closing gap less the model's, in margin scales, home less away.
"""

import csv
import sys
from collections import defaultdict

import numpy as np

from statseye.skill import _phi

from . import data
from .model import forecasts
from .score import SPORT, games
from .tune import FROZEN


def left(league, v=None):
    rows = games(league)
    v = v or FROZEN[SPORT[league]]
    out = []
    for m, f in zip(rows, forecasts(rows, v), strict=True):
        if data.scored(m, league) and m.close is not None:
            c = m.close
            close = data.norm.inv_cdf(min(1 - 1e-6, max(1e-6, c[-1] + (c[1] / 2 if len(c) == 3 else 0))))
            out.append((m, f, close - data.norm.inv_cdf(_phi(f.mean / f.close)), close))
    return out


def raw(league):
    if league in ("atp", "wta"):
        return {r["match_id"]: r for y in (2025, 2026) for r in csv.DictReader(
            (data.universal.ROOT / f"{league}_matches_{y}.csv").open(encoding="utf8"))}
    return {}


if __name__ == "__main__":
    for k in sys.argv[1:]:
        x = left(k)
        r = np.array([a[2] for a in x])
        close = np.array([a[3] for a in x])
        mine = close - r
        doubt = np.array([a[1].doubt for a in x])
        print(f"== {k} n {len(x)}  residual sd {r.std():.3f}  mean {r.mean():+.3f}  "
              f"slope of close on mine {np.polyfit(mine, close, 1)[0]:.3f}")
        q = np.quantile(doubt, [0.25, 0.5, 0.75])
        print("  sd by quarter of doubt", [round(float(r[np.digitize(doubt, q) == i].std()), 3)
                                           for i in range(4)])
        # Does the same side's last residual say something of its next?
        last, pairs = {}, defaultdict(list)
        for (m, _, e, _), _d in zip(x, doubt, strict=True):
            for side, sign in ((m.home, 1), (m.away, -1)):
                who = side[0][0]
                if who in last:
                    gap = (m.tip - last[who][1]) / 86400
                    pairs[min(4, int(np.digitize(gap, [3, 6, 11, 25])))].append(
                        (last[who][0], sign * e))
                last[who] = (sign * e, m.tip)
        for g in sorted(pairs):
            a = np.array(pairs[g])
            print("  carry to next, days bin", g, len(a), round(float(np.corrcoef(a.T)[0, 1]), 3))
        cols = {n: np.array([a[0].factors.get(n, 0.0) for a in x]) for n in x[0][0].factors
                if not n.startswith("r_")}
        table = raw(k)
        if table:
            for name in ("ht", "ioc", "hand", "age"):
                w = []
                for a in x:
                    t = table[a[0].event]
                    won = a[0].margin > 0
                    h, o = (t["winner_" + name], t["loser_" + name])
                    h, o = (h, o) if won else (o, h)
                    if name in ("ht", "age"):
                        w.append((float(h) - float(o)) / 10 if h and o else 0.0)
                    elif name == "hand":
                        w.append((h == "L") - (o == "L"))
                    else:
                        w.append(0.0)
                cols[name] = np.array(w, float)
        for n, c in cols.items():
            if c.std() > 0:
                t = np.corrcoef(c, r)[0, 1] * len(r) ** 0.5
                print(f"  {n:14s} t {t:+.1f}  slope {np.polyfit(c, r, 1)[0]:+.3f}")
