"""W227. Are the joint forecasts better than simpler uses of the same prices?"""

import json
from collections import defaultdict

import numpy as np
from scipy.special import ndtri

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.models import week_start
from research.joint.model import configuration
from research.lateprops.grade import paired
from research.teamplay.data import load
from research.teamplay.games import grade, team
from statseye.joint import JointScore

from .gamebook import BOOK, records, revise
from .roles import HERE, ROOT


def controls(base, quotes):
    grid = base.grid
    axis = grid.home - grid.away, grid.total
    locations = []
    tilt = np.zeros_like(base.mass)
    for is_total, value, sd in zip((False, True), axis, (13.0, 18.0), strict=True):
        rows = [
            (side * (line + sd * ndtri(q)), 1 / v)
            for kind, line, side, q, v in quotes
            if (kind == "total") == is_total
        ]
        require(len(rows) > 0, "missing market axis")
        mu, w = np.array(rows).T
        loc = np.average(mu, weights=w)
        locations.append(loc)
        mean = np.sum(base.mass * value)
        centered = value - mean
        tilt += centered * (loc - mean) / np.sum(base.mass * centered**2)
    shifted = base.mass * np.exp(tilt - tilt.max())
    m = np.exp(-0.5 * ((grid.margins - locations[0]) / 13) ** 2)
    m[grid.margin_bound] = 0
    simple = grid.normal(m / m.sum(), locations[1], 18.0)
    return simple, JointScore(grid, shifted / shifted.sum())


def stability(weeks, delta):
    _, idx = np.unique(weeks, return_inverse=True)
    n = np.bincount(idx)
    sums = np.bincount(idx, weights=delta)
    return dict(
        weeks=len(n),
        wins=int((sums < 0).sum()),
        worst_omission=np.max((sums.sum() - sums) / (len(delta) - n)),
    )


def run():
    pin = json.loads((HERE / "gamebook.json").read_text())
    require(pin["source"] == checksum(BOOK / "gamebook.json"), "market drift")
    g, _, _ = load()
    d = {k: v[g["year"] == 2027] for k, v in g.items()}
    grid = configuration("nba")[0]
    book = records(d)
    losses = defaultdict(lambda: defaultdict(list))
    for i, event in enumerate(d["event"]):
        q = book[event]
        (raw,) = [v[3] for v in q if v[0] == "winner" and v[1] == 0 and v[2] == 1]
        base = team(grid, d, i)
        simple, tilted = controls(base, q)
        full = revise(base, q, "all")[0]
        y = int((d["total"][i] + d["margin"][i]) / 2), int((d["total"][i] - d["margin"][i]) / 2)
        home = y[0] > y[1]
        losses["winner"]["raw"].append(-np.log(raw if home else 1 - raw))
        losses["brier"]["raw"].append((raw - home) ** 2)
        for k, law in dict(all=full, simple=simple, tilt=tilted).items():
            _, stats = grade(law, y)
            stats["brier"] = (law.probability(lambda h, a: h > a) - home) ** 2
            for metric, value in stats.items():
                losses[metric][k].append(value)
    results = {}
    for metric, entries in losses.items():
        v = {k: np.asarray(arr) for k, arr in entries.items()}
        pairs = [("all", k) for k in v if k != "all"]
        means = {k: a.mean() for k, a in v.items()}
        if metric != "brier":
            np.testing.assert_allclose(
                means["all"], pin["results"][metric]["means"]["all"], rtol=0, atol=1e-12
            )
        tests = paired(d, v, pairs)
        results[metric] = dict(
            means=means,
            tests=tests,
            stability={k: stability(week_start(d["cut"]), v["all"] - v[k]) for _, k in pairs},
        )
        print(metric, means, flush=True)
    write(
        ROOT / "control.json",
        dict(
            plan=checksum(HERE / "control.md"),
            gamebook=checksum(HERE / "gamebook.json"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
