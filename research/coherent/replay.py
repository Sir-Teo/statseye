"""W192–193. Exact count likelihoods and sums with consistent pairwise margins."""

import json
from itertools import combinations
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import CACHE, STATS, mass, score
from research.calibration.props import inputs as history
from research.combinations.source import write
from research.conditional.aggregate import collapse
from research.conditional.distribution import condition, players
from research.conditional.forecast import HERE as PREV
from research.conditional.forecast import snapshot, surface
from research.lateprops.grade import paired
from research.lateprops.quotes import inputs
from statseye.conditioning import adjust_mass
from statseye.copula import _portions
from statseye.counts import CountTriple, fit_rank_cube, subset_joint

HERE = Path(__file__).parent
ROOT = Path(".data/coherent")


def cubes(tables):
    ab, ac, bc = tables[0, 1], tables[0, 2], tables[1, 2]
    n = len(ab)
    tree = ab[:, :, None] * ac[:, None, :] / n**3
    fitted = fit_rank_cube(ab, ac, bc)
    for j, target in enumerate((bc, ac, ab)):
        require(np.max(abs(fitted.sum(j) - target / n**2)) < 1e-10, "missed pair")
    return dict(tree=tree, fitted=fitted)


def components(prior, shift):
    return [adjust_mass(prior[k], *shift[j]) for j, k in enumerate(STATS[:4])]


def triples(parts, rank):
    a, b, c = parts[:3]
    return {k: CountTriple(a, b, c, w) for k, w in rank.items()}


def threes(a, f, density):
    n = len(density)
    raw = _portions(a, n) @ density @ _portions(f, n).T
    joint = dict(
        independent=np.outer(a, f),
        legal=subset_joint(a, f, np.ones_like(density), units=3),
        rank=raw,
        constrained=subset_joint(a, f, density, units=3),
    )
    return joint


def outcomes(parts, rank, density, y, n):
    a, b, c, f = parts
    p, r, s, m = y[:4]
    t = triples(parts, rank)
    sums = dict(independent=collapse(np.convolve(a, np.convolve(b, c)), n))
    triple = dict(independent=a[p] * b[r] * c[s])
    for k, model in t.items():
        triple[k] = model.probability(p, r, s)
        sums[k] = collapse(model.sum_mass(), n)
    pair = threes(a, f, density)
    forbidden = np.arange(len(a))[:, None] < 3 * np.arange(len(f))
    illegal = {k: v[forbidden].sum() for k, v in pair.items()}
    require(illegal["legal"] == illegal["constrained"] == 0, "forbidden score")
    pair_prob = {k: v[p, m] for k, v in pair.items()}
    four = dict(
        independent=triple["independent"] * f[m],
        legal=b[r] * c[s] * pair_prob["legal"],
        tree=triple["tree"] * pair_prob["constrained"] / a[p],
        fitted=triple["fitted"] * pair_prob["constrained"] / a[p],
    )
    return dict(
        sums=sums,
        triple=triple,
        points_threes=pair_prob,
        forbidden=illegal,
        fg3m={k: v.sum(0) for k, v in pair.items()},
        four=four,
    )


def evaluate(d, priors, shifts, s):
    times, tables, _ = s
    played = d["y"][:, 0] > 0
    idx = np.flatnonzero(played)
    y = d["y"][idx, 1:6].astype(int)
    np.testing.assert_array_equal(y, d["y"][idx, 1:6])
    np.testing.assert_array_equal(y[:, 4], y[:, :3].sum(1))
    require((y[:, 0] >= 3 * y[:, 3]).all(), "invalid points")
    rank = {}
    output = {}
    for j, i in enumerate(idx):
        t = np.searchsorted(times, d["cut"][i])
        require(times[t] == d["cut"][i], "clock drift")
        if t not in rank:
            rank[t] = cubes(tables[t])
        parts = components({k: v[i] for k, v in priors.items()}, shifts[i])
        data = outcomes(parts, rank[t], tables[t, 0, 3], y[j], priors["pra"].shape[1])
        for metric, models in data.items():
            for k, v in models.items():
                target = output.setdefault(metric, {})
                if k not in target:
                    target[k] = np.empty((len(idx), *np.shape(v)))
                target[k][j] = v
        if j % 5000 == 0:
            print("evaluated", j, len(idx), flush=True)
    output["sums"]["W24"] = priors["pra"][idx]
    metrics = {}
    for name, v in output.items():
        if name in ("sums", "fg3m"):
            for k, p in v.items():
                require((p >= 0).all() and np.max(abs(p.sum(1) - 1)) < 1e-9, "mass drift")
                for metric, value in score(p, y[:, 4 if name == "sums" else 3]).items():
                    metrics.setdefault(name + "_" + metric, {})[k] = value
        elif name == "forbidden":
            metrics[name] = v
        else:
            metrics[name] = {k: -np.log(p) for k, p in v.items()}
    return metrics


def report(d, loss, mask, offset=0):
    played = d["y"][:, 0] > 0
    frame = {k: d[k][played][mask] for k in ("event", "cut")}
    frame["cut"] = frame["cut"] + offset
    result = dict(n=int(mask.sum()), games=len(set(frame["event"])))
    for metric, v in loss.items():
        values = {k: p[mask] for k, p in v.items()}
        require(all(np.isfinite(p).all() for p in values.values()), "invalid score")
        if metric.startswith("sums"):
            pairs = [("tree", "independent"), ("fitted", "independent"), ("fitted", "tree")] + [
                (k, "W24") for k in ("independent", "tree", "fitted")
            ]
        else:
            pairs = [(b, a) for a, b in combinations(values, 2)]
        result[metric] = dict(
            means={k: p.mean() for k, p in values.items()}, tests=paired(frame, values, pairs)
        )
    print(result["n"], result["sums_rps"]["means"], result["four"]["means"], flush=True)
    return result


def markets(d, tab, ix, s, bars, lead):
    q, v = snapshot(bars, lead)
    omit = tab["stat"] == "pra"
    counts, shifts, _ = condition(
        d, tab, ix, np.where(omit, np.nan, q), np.where(omit, 1.0, v), s, False
    )
    require((counts[:, 4] == 0).all(), "own quote")
    own = np.zeros(len(d["cut"]), bool)
    own[ix[omit & np.isfinite(q) & (ix >= 0)]] = True
    return counts.sum(1) > 0, own, shifts["all"]


def run():
    ROOT.mkdir(exist_ok=True, parents=True)
    tab, _, bars = inputs()
    d, ix, priors = players(tab)
    s = surface()
    context, own, shift = markets(d, tab, ix, s, bars, 14)
    played = d["y"][:, 0] > 0
    test = evaluate(d, priors, shift, s)
    results = {}
    ref = json.loads((PREV / "aggregate.json").read_text())["results"]
    for k, mask in [("missing", context & ~own), ("hidden", context), ("all", np.ones_like(own))]:
        results[k] = report(d, test, mask[played], 960)
        if k in ref:
            require(results[k]["n"] == ref[k]["n"], "population drift")
            for metric in ("exact", "rps"):
                for old, new in [
                    ("mixture", "tree"),
                    ("independent", "independent"),
                    ("W24", "W24"),
                ]:
                    require(
                        abs(
                            results[k]["sums_" + metric]["means"][new]
                            - ref[k][metric]["means"][old]
                        )
                        < 1e-10,
                        "W189 drift",
                    )
    data, pin = history()
    for year in (2026, 2027):
        use = data["year"] == year
        d = {k: v[use] for k, v in data.items()}
        priors = {k: mass(CACHE, pin, k)[use] for k in STATS}
        test = evaluate(d, priors, np.zeros((len(d["cut"]), 5, 2)), s)
        results[str(year)] = report(d, test, np.ones(int((d["y"][:, 0] > 0).sum()), bool))
    write(
        ROOT / "replay.json",
        dict(
            plan=checksum(HERE / "plan.md"),
            reference=checksum(PREV / "aggregate.json"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
