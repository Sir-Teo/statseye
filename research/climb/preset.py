"""W626, a look: do the ready-made settings gain from learning draws as results come?

Nothing is tuned: the numbers are those frozen for W625. With past closing lines and without.
"""

import json
import os
from concurrent.futures import ProcessPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np

from statseye.adapt import ENDS, Played, replay, surprise
from statseye.presets import preset
from statseye.skill import Contest

from . import blind, data
from .blend import interval

RESULT = Path(__file__).parent / "preset.json"
LEAGUES = ("D1", "E0", "F1", "I1", "SP1", *data.MORE)


def rows(league):
    """Every game of a league there is, with its past closing line and the closing chances."""
    found = {}
    for sealed in (False, True):
        for m, *_ in blind.known("soccer", league, True, sealed, data.KEY):
            found[m.event] = m
    out = [(Played(Contest(m.event, m.cut, str(m.season), {"team:" + m.home[0][0]: 1.0},
                           {"team:" + m.away[0][0]: 1.0}, m.neutral), m.margin, m.ready, m.line), m.close)
           for m in found.values()]
    return sorted(out, key=lambda r: (r[0].contest.at, r[0].contest.event))


def look(job):
    os.environ["VECLIB_MAXIMUM_THREADS"] = "1"
    league, odds = job
    got = rows(league)
    games = [g if odds else g._replace(line=None) for g, _ in got]
    close = {g.contest.event: c for g, c in got}
    s = replace(preset("soccer", odds=odds), ends=())
    told = [replay(games, x)[0][200:] for x in (s, replace(s, ends=ENDS))]
    lost = [[surprise(g, f) for g, f in x] for x in told]
    at = [close[g.contest.event][1 + (g.margin > 0) - (g.margin < 0)] for g, _ in told[0]]
    draws = [float(np.mean([f.chances[1] for _, f in x])) for x in told]
    week = [(league, int(g.contest.at / 86400 / 365.25), int((g.contest.at / 86400 + 3) // 7)) for g, _ in told[0]]
    return league, odds, lost, (-np.log(at)).tolist(), draws, float(np.mean([g.margin == 0 for g, _ in told[0]])), week


if __name__ == "__main__":
    with ProcessPoolExecutor(18) as pool:
        got = list(pool.map(look, [(k, o) for o in (True, False) for k in LEAGUES]))
    body = {}
    for odds in (True, False):
        print("with past lines" if odds else "without")
        some = [r for r in got if r[1] == odds]
        for k, _, lost, close, draws, came, _ in some:
            d = np.array(lost[1]) - np.array(lost[0])
            body[f"{k}, {'lines' if odds else 'no lines'}"] = dict(games=len(d), was=float(np.mean(lost[0])), delta=float(d.mean()))
            print(f"  {k:4}{len(d):6} loss {np.mean(lost[0]):.4f} -> {np.mean(lost[1]):.4f} ({1e4 * d.mean():+.1f}) close "
                  f"{np.mean(close):.4f} draws {draws[0]:.3f} -> {draws[1]:.3f}, came {came:.3f}")
        d = np.concatenate([np.array(r[2][1]) - np.array(r[2][0]) for r in some])
        w = [(None, None, None, x) for r in some for x in r[6]]
        body["all, " + ("lines" if odds else "no lines")] = dict(games=len(d), delta=float(d.mean()), interval=interval(w, d))
        print("  all", len(d), round(1e4 * d.mean(), 2), [round(1e4 * v, 2) for v in interval(w, d)])
    RESULT.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n")
