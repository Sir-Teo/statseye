"""W189–190. Withhold aggregate prices and add the components explicitly."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS, score
from research.combinations.source import write
from research.lateprops.grade import paired
from research.lateprops.quotes import decision, inputs
from research.possessions.market import tail
from statseye.conditioning import adjust_mass, rank_sum

from .distribution import compare, condition, losses, players
from .forecast import HERE, ROOT, snapshot, surface

PAIRS = [(k, b) for k in ("independent", "mixture") for b in ("W24", "cross")] + [
    ("mixture", "independent"),
    ("cross", "W24"),
]


def collapse(p, n):
    if len(p) < n:
        raise ValueError("short distribution")
    q = p[:n].copy()
    q[-1] = p[n - 1 :].sum()
    return q


def forecast(d, prior, ix, shifts, surfaces):
    times, tables, _ = surfaces
    result = {k: np.empty_like(prior["pra"][ix]) for k in ("mixture", "independent", "cross")}
    result["W24"] = prior["pra"][ix]
    n = result["W24"].shape[1]
    for r, i in enumerate(ix):
        t = np.searchsorted(times, d["cut"][i])
        require(times[t] == d["cut"][i], "missing dependency table")
        a, b, c = [
            adjust_mass(prior[k][i], *shifts[i, STATS.index(k)]) for k in ("pts", "reb", "ast")
        ]
        independent = np.convolve(a, np.convolve(b, c))
        mixture = rank_sum(a, [(b, tables[t, 0, 1]), (c, tables[t, 0, 2])])
        grid = np.arange(len(mixture))
        require(abs(grid @ (mixture - independent)) < 1e-8, "inconsistent sum mean")
        result["mixture"][r] = collapse(mixture, n)
        result["independent"][r] = collapse(independent, n)
        result["cross"][r] = adjust_mass(prior["pra"][i], *shifts[i, STATS.index("pra")])
    for v in result.values():
        require((v >= 0).all() and np.allclose(v.sum(1), 1, atol=1e-10, rtol=0), "invalid PRA mass")
    return result


def contracts(tab, a, bars, ix, idx, models):
    d, _ = decision(a, tab, bars, 14)
    mapping = np.full(idx.max() + 1, -1, int)
    mapping[idx] = np.arange(len(idx))
    positions = ix[d["index"]]
    mapped = np.full(len(positions), -1, int)
    ok = (positions >= 0) & (positions < len(mapping))
    mapped[ok] = mapping[positions[ok]]
    use = (d["stat"] == "pra") & d["played"] & (mapped >= 0)
    indices = mapped[use]
    frame = {k: d[k][use] for k in ("event", "cut")}
    p = {k: tail(v[indices], d["strike"][use]) for k, v in models.items()}
    np.testing.assert_array_equal(p["W24"], d["W24"][use])
    pairs = PAIRS + [(k, "midpoint") for k in p]
    p["midpoint"] = d["midpoint"][use]
    loss = {k: (v - d["actual"][use]) ** 2 for k, v in p.items()}
    ids, code, count = np.unique(indices, return_inverse=True, return_counts=True)
    return dict(
        n=len(indices),
        players=len(ids),
        brier={k: v.mean() for k, v in loss.items()},
        equal={k: np.average(v, weights=1 / count[code]) for k, v in loss.items()},
        tests=paired(frame, loss, pairs),
    )


def run():
    require(tuple(STATS) == ("pts", "reb", "ast", "fg3m", "pra"), "stat order changed")
    tab, a, bars = inputs()
    d, ix, prior = players(tab)
    s = surface()
    q, var = snapshot(bars, 14)
    omit = tab["stat"] == "pra"
    counts, shifts, _ = condition(
        d, tab, ix, np.where(omit, np.nan, q), np.where(omit, 1.0, var), s, False
    )
    path = ROOT / "distribution_T14.npz"
    pin = json.loads((HERE / "distribution.json").read_text())["results"]["T14"]
    require(checksum(path) == pin["file"], "W185 drift")
    with np.load(path) as f:
        for k in ("pid", "event"):
            np.testing.assert_array_equal(f[k], d[k])
        full = f["counts"]
        np.testing.assert_array_equal(counts[:, :4], full[:, :4])
        np.testing.assert_allclose(shifts["all"][:, 4], f["cross"][:, 4], atol=1e-12, rtol=0)
        original = {k: f[k] for k in shifts}
    require((counts[:, 4] == 0).all(), "aggregate context retained")
    played = d["y"][:, 0] > 0
    idx = np.flatnonzero(played & (counts.sum(1) > 0))
    y = d["y"][idx, 5].astype(int)
    np.testing.assert_array_equal(y, d["y"][idx, 1:4].sum(1))
    models = forecast(d, prior, idx, shifts["all"], s)
    values = {k: score(p, y) for k, p in models.items()}
    missing = full[idx, 4] == 0
    require(missing.sum() == 1640, "different target set")
    result = {}
    for name, mask in [("missing", missing), ("hidden", np.ones(len(idx), bool))]:
        frame = dict(event=d["event"][idx[mask]], cut=d["cut"][idx[mask]] + 960)
        out = result[name] = dict(n=int(mask.sum()))
        for metric in ("rps", "exact"):
            loss = {k: v[metric][mask] for k, v in values.items()}
            require(all(np.isfinite(v).all() for v in loss.values()), "invalid count loss")
            out[metric] = dict(
                means={k: v.mean() for k, v in loss.items()}, tests=paired(frame, loss, PAIRS)
            )
            print(name, metric, out[metric]["means"], flush=True)
    result["contracts"] = contracts(tab, a, bars, ix, idx, models)
    print("contracts", result["contracts"]["n"], result["contracts"]["brier"], flush=True)
    frame = dict(event=d["event"][played], cut=d["cut"][played] + 960)
    eligible = (full[played] == 0) & (full[played].sum(1, keepdims=True) > 0)
    other = {}
    for metric, loss in losses(d, prior, original).items():
        report = compare(
            frame, {k: v[:, :4] for k, v in loss.items()}, eligible[:, :4], metric, stats=STATS[:4]
        )
        other[metric] = report
        print("components", metric, report["tests"]["cross_vs_W24"])
    result["components"] = other
    write(
        ROOT / "aggregate.json",
        dict(
            plan=checksum(HERE / "aggregate.md"),
            distribution=checksum(HERE / "distribution.json"),
            results=result,
        ),
    )


if __name__ == "__main__":
    run()
