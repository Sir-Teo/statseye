"""A player-free estimate of the strength of the opposing team on the W17 clock."""

import json
from collections import defaultdict, deque

import numpy as np

from research.arena.data import checksum, require
from research.arena.players import rps
from research.dispersion.calibration import apply, moments, weekly
from research.dispersion.forecasts import cumulative, design, original
from research.frontier.counts import STATS5
from research.redistribution.score import comparison
from research.walkforward.clock import blocks, monday

from .data import HERE, ROOT, save
from .fit import BASE, load
from .players import context, original_panel


def history(d):
    n = len(d["cut"])
    totals = np.zeros((n, 2, 5))
    np.add.at(totals, (d["gi"], d["side"]), np.column_stack([d["n"], d["y"]]))
    residual = totals[:, :, 1:] - totals[:, :, :1] * BASE
    residual[:, :, 0] -= d["bonus"][:, None] * np.array([1, -1]) * totals[:, :, 0] / 200
    totals[:, :, 1:] = residual
    x = np.zeros((n, 2, 8))
    clubs = np.column_stack((d["home"], d["away"]))
    hist = defaultdict(lambda: deque(maxlen=30))
    for week, rows, added in blocks(monday(d["cut"]), np.where(d["exact"], d["ready"], np.inf)):
        for i in added:
            require(d["ready"][i] <= week, "late result")
            hist[clubs[i, 0]].append(totals[i])
            hist[clubs[i, 1]].append(totals[i, ::-1])
        for team in np.unique(clubs[rows]):
            if hist[team]:
                obs = np.sum(hist[team], axis=0)
                rates = 100 * obs[:, 1:] / (1000 + obs[:, :1])
                i, s = np.where(clubs[rows] == team)
                x[rows[i], s] = rates.ravel()
    return x


def run():
    d, a, index, base, risk = original_panel()
    p = load()
    full = context(p, d, "full")
    raw = history(p)
    g = p["pg"][-len(full) :]
    s = p["club"][-len(full) :] % 2
    opp = raw[g, 1 - s]
    own = raw[g, s]
    scores = {}
    use = (d["year"] >= 2025) & (d["y"][:, 0] > 0)
    ready = np.where(d["y"][:, 0] > 0, d["ready"], np.inf)
    ref = json.loads((ROOT / "players.json").read_text())
    require(checksum(ROOT / "players.npz") == ref["score_file"], "score drift")
    with np.load(ROOT / "players.npz") as f:
        check = {k: f[k] for k in ("W13", "full")}
    for j, stat in enumerate(STATS5, 1):
        pmf = original(d, a, index, base, j, stat)
        y = d["y"][:, j]
        c = cumulative(pmf)
        gram, rhs = moments(c, y)
        b, _ = design(d, risk, j, stat, pmf)
        n = b.shape[1]
        ix = np.arange(n)
        z = np.column_stack([b, full, opp, own])
        sets = dict(
            W13=ix,
            full=np.arange(n + 26),
            team=np.r_[ix, n + 26 : n + 34],
            opponent=np.r_[ix, n + 18 : n + 26],
            clubs=np.r_[0 : n + 2, n + 26 : n + 42],
            combined=np.arange(n + 34),
        )
        params, _ = weekly(
            d["cut"], ready, z, gram, rhs, {k: (v, (0, 1, 2)) for k, v in sets.items()}
        )
        for k, v in params.items():
            if k not in scores:
                scores[k] = np.full_like(check["W13"], np.nan)
            for start in range(0, len(c), 8192):
                ids = np.arange(start, min(len(c), start + 8192))
                m = ids[use[ids]]
                if len(m):
                    scores[k][m, j - 1] = rps(apply(c[m], v[m]), y[m])
            if k in check:
                require(
                    np.allclose(scores[k][use, j - 1], check[k][use, j - 1], atol=1e-10, rtol=0),
                    "anchor mismatch",
                )
        del c, pmf, z
    reports = {}
    for k, m in dict(
        primary=use & (d["year"] <= 2026),
        prior=use & (d["year"] == 2025),
        later=use & (d["year"] == 2026),
        partial=use & (d["year"] == 2027),
    ).items():
        reports[k] = {ref: comparison(d, scores, m, ref, True) for ref in ("W13", "team", "full")}
        print(k, {s: round(100 * v["delta"], 5) for s, v in reports[k]["W13"]["pairs"].items()})
    save(
        "team",
        dict(
            plan=checksum(HERE / "team.md"),
            players=checksum(ROOT / "players.json"),
            reports=reports,
        ),
    )


if __name__ == "__main__":
    run()
