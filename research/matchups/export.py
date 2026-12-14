"""Freeze the W19 weekly correction and error history with point-in-time parity checks."""

import json

import numpy as np
from scipy.spatial.distance import cdist

from research.arena.data import checksum, require
from research.dispersion.calibration import Update, apply, moments
from research.dispersion.forecasts import cumulative
from research.frontier.counts import STATS5
from research.possessions.fit import load
from research.possessions.players import original_panel
from research.visibility.export import FREEZE
from research.walkforward.clock import monday

from .replay import features
from .state import DAY, HERE, ROOT, pool, save, surprises

FILE = ROOT / "pilot.npz"


def query(model, team, opponent, pid, style, cut):
    require(
        len(pid) == len(team) == len(opponent) == len(style) and (team != opponent).all(),
        "invalid query",
    )
    out = np.zeros((len(pid), 4, 5, 2))
    for key, clubs in (("team", team), ("opponent", opponent)):
        for club in np.unique(clubs):
            rows = np.flatnonzero(clubs == club)
            old = np.flatnonzero((model[key] == club) & (model["ready"] <= cut))
            if not len(old):
                continue
            y = model["errors"][old].reshape(len(old), 10)
            w = np.exp2((model["ready"][old] - cut) / (60 * DAY))[None, :]
            if key == "team":
                out[rows, 0] = pool(y, w, 100.0).reshape(1, 5, 2)
                continue
            out[rows, 1] = pool(y, w, 100.0).reshape(1, 5, 2)
            ker = np.exp(-0.5 * cdist(style[rows], model["style"][old], "sqeuclidean"))
            out[rows, 2] = pool(y, w * ker, 25.0).reshape(len(rows), 5, 2)
            same = pid[rows, None] == model["pid"][old]
            out[rows, 3] = pool(y, w * same, 2.0).reshape(len(rows), 5, 2)
    return out


def correct(cdf, x, coef):
    v = np.zeros((len(x), 3))
    v[:, 0] = x @ coef
    return apply(cdf, v)


def run():
    pin = json.loads((HERE / "state.json").read_text())
    result = json.loads((HERE / "replay.json").read_text())
    require(
        result["gate"]
        and result["state"] == checksum(HERE / "state.json")
        and pin["file"] == checksum(ROOT / "state.npz")
        and pin["plan"] == checksum(HERE / "plan.md"),
        "gate or input drift",
    )
    d = dict(np.load(ROOT / "state.npz"))
    raw, *_ = original_panel()
    require(
        all(np.array_equal(d[k], raw[k]) for k in ("pid", "event", "cut", "ready", "y")),
        "panel drift",
    )
    p = load()
    g = p["pg"][-len(d["pid"]) :]
    side = p["club"][-len(g) :] % 2
    require(
        np.array_equal(p["event"][g], d["event"])
        and np.array_equal(np.where(side, p["away"][g], p["home"][g]), raw["team"]),
        "teams",
    )
    opp = np.where(side, p["home"][g], p["away"][g])
    played = d["y"][:, 0] > 0
    week = monday(d["cut"])
    require(d["ready"].max() <= FREEZE and week.max() < FREEZE, "late results")
    errors = surprises(d["y"], raw["mu"][:, 0], d["centers"], d["sd"])
    model = dict(
        team=raw["team"][played],
        opponent=opp[played],
        pid=d["pid"][played],
        style=d["style"][played],
        ready=d["ready"][played],
        errors=errors[played],
    )
    n = 0
    for t in np.unique(d["cut"][d["year"] == 2027]):
        b = d["cut"] == t
        obs = query(model, raw["team"][b], opp[b], d["pid"][b], d["style"][b], t)
        require(np.allclose(obs, d["main"][b], rtol=0, atol=1e-12), "history export mismatch")
        n += len(obs)
    checks = 0
    for j, stat in enumerate(STATS5):
        source = ROOT / (stat + "-base.npy")
        path = ROOT / (stat + ".npz")
        require(
            checksum(source) == pin["bases"][stat] and checksum(path) == result["mass"][stat],
            "mass drift",
        )
        with np.load(path) as f:
            expected = f["full"][-n:]
        x = features(d, j, "main")
        cdf = cumulative(np.load(source))
        h, y = moments(cdf, d["y"][:, j + 1])
        fit = Update(x.shape[1])
        added = np.zeros(len(x), bool)
        for t in [*np.unique(week[d["year"] == 2027]), FREEZE]:
            new = played & ~added & (d["ready"] <= t)
            added |= new
            fit.add(x[new], h[new], y[new])
            coef = fit.fit(np.arange(x.shape[1]), (0,))[:, 0]
            if t == FREEZE:
                model[stat] = coef
            else:
                m = week == t
                prob = correct(cdf[m], x[m], coef)
                require(
                    np.allclose(prob, expected[week[-n:] == t], atol=1e-10, rtol=0),
                    "coefficient export mismatch",
                )
                checks += len(prob)
        require(np.array_equal(added, played), "untrained games")
        print(stat, checks, flush=True)
    np.savez(FILE, **model)
    save(
        "export",
        dict(
            artifact=checksum(FILE),
            replay=checksum(HERE / "replay.json"),
            pilot=checksum(HERE / "pilot.md"),
            freeze=int(FREEZE),
            latest=int(d["ready"].max()),
            checks=checks,
            histories=n,
            observations=int(played.sum()),
        ),
    )


if __name__ == "__main__":
    run()
