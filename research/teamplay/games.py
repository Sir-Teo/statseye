"""W200. Compare team score models with uncertain sums of player outcomes."""

import json
from itertools import combinations

import numpy as np
from scipy.special import expit

from research.arena.data import checksum, require
from research.combinations.source import write
from research.joint.model import configuration
from research.joint.overtime import issue
from research.joint.replay import rps
from research.lateprops.grade import paired
from research.walkforward.clock import blocks
from statseye.joint import JointScore
from statseye.sums import SumBridge, include_absence

from .data import HERE, ROOT, load

NAMES = ("team", "players", "half", "adaptive")


def rosters(d):
    order = np.argsort(d["club"], kind="stable")
    groups = np.split(order, np.flatnonzero(np.diff(d["club"][order])) + 1)
    require(all(d["club"][ix[0]] == j for j, ix in enumerate(groups)), "missing roster")
    return groups


def bridge(mass, appearance, reserve, limit=250):
    parts = [include_absence(p, m) for p, m in zip(appearance, mass, strict=True)]
    return SumBridge([*parts, reserve], limit=limit)


def team(grid, g, i):
    return issue(grid, g["p"][i], g["mu"][i], g["params"][i])[1][0]


def pool(team, home, away):
    grid = team.grid
    raw = grid.product(home.prior, away.prior)
    legal = raw.mass.copy()
    legal[grid.margin_bound] = 0
    require(legal.sum() > 0, "no legal result")
    player = JointScore(grid, legal / legal.sum())
    mid = np.sqrt(player.mass) * np.sqrt(team.mass)
    require(mid.sum() > 0, "disjoint score laws")
    return player, JointScore(grid, mid / mid.sum())


def sides(joint):
    return np.array([joint.pmf(k) for k in ("home", "away")])


def grade(model, actual):
    home, away = actual
    winner = model.pmf("margin")[model.grid.margin_bound + 1 :].sum()
    team_mass = sides(model)
    stats = dict(
        exact=-np.log(model.exact(home, away)),
        winner=-np.log(winner if home > away else 1 - winner),
        total=rps(model.pmf("total"), home + away),
        team=np.mean([rps(p, y) for p, y in zip(team_mass, actual, strict=True)]),
    )
    return team_mass, stats


def weights(cut, ready, signal):
    # log likelihood ratio, positive favors player sums
    state = 0.0
    pred = np.empty(len(cut))
    decay = 0.5 ** (1 / 250)
    for _, ix, past in blocks(cut, ready):
        if len(past):
            n = len(past)
            state = state * decay**n + np.dot(decay ** np.arange(n - 1, -1, -1), signal[past])
        pred[ix] = expit(state)
    return pred


def evaluate(g, d, t):
    grid = configuration("nba")[0]
    groups = rosters(d)
    n = len(g["cut"])
    forecasts = {k: np.empty((2 * n, grid.side_bound + 1)) for k in NAMES}
    scores = {
        k: {name: np.empty(n) for name in NAMES} for k in ("exact", "winner", "team", "total")
    }
    kept = np.empty(2 * n)
    history = np.zeros(n)
    decay = 0.5 ** (1 / 250)
    cumulative = 0.0
    w = np.empty(n)
    for _, ix, past in blocks(g["cut"], g["ready"]):
        for a in past:
            cumulative = decay * cumulative + history[a]
        w[ix] = expit(cumulative)
        for i in ix:
            clubs = slice(2 * i, 2 * i + 2)
            rosters_i = groups[clubs]
            parts = [
                bridge(d["points"][rows], d["30"][rows], t["prior"][2 * i + j])
                for j, rows in enumerate(rosters_i)
            ]
            kept[clubs] = [v.retained for v in parts]
            first = team(grid, g, i)
            player, mid = pool(first, *parts)
            adaptive = JointScore(grid, first.mass * (1 - w[i]) + player.mass * w[i])
            for k, model in zip(NAMES, (first, player, mid, adaptive), strict=True):
                values, loss = grade(model, t["scores"][clubs].astype(int))
                forecasts[k][clubs] = values
                for metric, x in loss.items():
                    scores[metric][k][i] = x
            history[i] = scores["exact"]["team"][i] - scores["exact"]["players"][i]
    require(
        all(np.isfinite(v).all() for m in scores.values() for v in m.values()), "infinite score"
    )
    np.testing.assert_allclose(w, weights(g["cut"], g["ready"], history), atol=1e-12, rtol=0)
    pivot = np.median(g["cut"])
    early = g["cut"] <= pivot
    other = weights(g["cut"], g["ready"], np.where(g["ready"] > pivot, 1.0, history))
    control = weights(g["cut"], g["ready"], history)
    np.testing.assert_array_equal(other[early], control[early])
    require((other != control).any(), "inactive audit")
    delayed = weights(g["cut"], g["ready"] + 48 * 3600, history)
    lag = -np.logaddexp(
        np.log(np.maximum(delayed, 1e-300)) - scores["exact"]["players"],
        np.log(np.maximum(1 - delayed, 1e-300)) - scores["exact"]["team"],
    )
    return (
        forecasts,
        scores,
        dict(
            earlier=int(early.sum()),
            changed=int((other != control).sum()),
            mean_weight=w.mean(),
            first=w[0],
            last=w[-1],
            lag_loss=lag.mean(),
            max_discarded=float(1 - kept.min()),
        ),
    )


def run():
    g, d, t = load()
    forecasts, scores, audit = evaluate(g, d, t)
    out = {}
    for year in (2026, 2027):
        mask = g["year"] == year
        frame = {k: g[k][mask] for k in ("cut", "event")}
        result = out[str(year)] = dict(n=int(mask.sum()))
        for metric, p in scores.items():
            loss = {k: v[mask] for k, v in p.items()}
            r = result[metric] = dict(
                means={k: v.mean() for k, v in loss.items()},
                tests=paired(frame, loss, [(b, a) for a, b in combinations(NAMES, 2)]),
            )
            print(year, metric, r["means"], flush=True)
    path = ROOT / "games_forecast.npz"
    np.savez_compressed(path, event=g["event"], **forecasts)
    write(
        ROOT / "games.json",
        dict(file=checksum(path), data=checksum(HERE / "data.json"), audit=audit, results=out),
    )
    print(audit)


def saved(g):
    pin = json.loads((HERE / "games.json").read_text())
    path = ROOT / "games_forecast.npz"
    require(
        checksum(path) == pin["file"] and checksum(HERE / "data.json") == pin["data"],
        "changed game forecasts",
    )
    with np.load(path) as f:
        np.testing.assert_array_equal(f["event"], g["event"])
        return {k: f[k] for k in NAMES}


if __name__ == "__main__":
    run()
