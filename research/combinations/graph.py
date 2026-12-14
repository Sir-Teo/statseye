"""W92–93. Replace the hand-designed graph and replay delayed model weights."""

import json
from collections import Counter
from itertools import combinations

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import inputs
from research.joint.quoted import surfaces
from research.linked.data import ROOT as W87
from research.linked.data import compare, load, subset
from research.linked.replication import select
from research.linked.space import groups, vector
from research.walkforward.clock import blocks
from statseye.copula import ranks
from statseye.dependence import information_forest, pairwise_space
from statseye.events import basketball_support

from .source import HERE, ROOT, write

NAMES = ("feasible", "tree", "information", "pairwise")


def forecast(names, k, p, tables):
    baseline, _ = vector(names, k, p, tables)
    legal = basketball_support(dict(zip(names, map(int, k), strict=True)))
    pairs = []
    for i, j in combinations(range(len(names)), 2):
        a, b = p[i], p[j]
        density = tables[names[i] + "_" + names[j]]
        both = a * b * (ranks(1 - a, a) @ density @ ranks(1 - b, b))
        pairs.append((i, j, float(both)))
    info, edges = information_forest(p, pairs)
    pairwise = pairwise_space(p, pairs, support=legal)
    return dict(
        feasible=baseline["feasible"],
        tree=baseline["tree"],
        information=info.restrict(legal),
        pairwise=pairwise,
    ), edges


def weights(cut, ready, observed):
    require(
        np.isfinite(observed).all() and (observed > 0).all() and (observed <= 1).all(),
        "invalid probability",
    )
    logw = np.zeros(observed.shape[1])
    out = np.empty_like(observed, dtype=float)
    for t, ix, past in blocks(cut, ready):
        if len(past):
            require(ready[past].max() <= t, "pending outcome")
            logw += 0.05 * np.log(observed[past]).sum(0)
        w = np.exp(logw - logw.max())
        out[ix] = w / w.sum()
    return out


def vectors():
    ref = HERE.parent / "linked"
    pin = json.loads((ref / "history.json").read_text())
    require(checksum(W87 / "history10.npz") == pin["results"]["30"]["file"], "W86 drift")
    with np.load(W87 / "history10.npz") as f:
        d = dict(f)
    old = load()
    overlap = set(zip(old["event"], old["pid"], strict=True))
    q = subset(d, select(d))
    q.update(archive=np.ones(len(q["cut"]), bool), ready=q["scheduled"])
    surface = surfaces(*inputs())
    rows = []
    edges = Counter()
    for ix in groups(q):
        if len(ix) < 2:
            continue
        j = ix[0]
        t = q["cut"][j]
        n = np.searchsorted(surface["cut"], t, side="right") - 1
        require(n >= 0 and surface["cut"][n] <= t, "future table")
        stat = q["stat"][ix]
        p = q["midpoint"][ix]
        tables = {k: v[n] for k, v in surface.items() if k != "cut"}
        models, chosen = forecast(stat, q["strike"][ix], p, tables)
        actual = q["actual"][ix]
        if not np.isfinite(actual).all():
            continue
        require(t == surface["cut"][n], "missing table")
        state = int(actual @ (2 ** np.arange(len(ix))))
        edges.update(stat[i] + "_" + stat[h] for i, h, _ in chosen)
        event = q["event"][j]
        rows.append(
            dict(
                cut=t,
                ready=q["ready"][j],
                event=event,
                pid=q["pid"][j],
                outside=(event, q["pid"][j]) not in overlap,
                observed=[models[k].mass[state] for k in NAMES],
                drift=[np.mean(abs(models[k].marginal() - p)) for k in NAMES],
            )
        )
    data = {k: np.array([r[k] for r in rows]) for k in rows[0]}
    return data, dict(edges)


def run():
    d, edges = vectors()
    obs = d["observed"]
    cut, ready = d["cut"], d["ready"]
    w = weights(cut, ready, obs)
    delayed = weights(cut, ready + 48 * 3600, obs)
    pivot = np.median(cut)
    stress = weights(cut, ready, np.where((ready > pivot)[:, None], obs[:, ::-1], obs))
    require(
        np.array_equal(w[cut <= pivot], stress[cut <= pivot]) and (stress != w).any(),
        "future influence",
    )
    loss = dict(zip(NAMES, -np.log(obs.T), strict=True))
    loss.update(
        uniform=-np.log(obs.mean(1)),
        adaptive=-np.log((w * obs).sum(1)),
        delayed=-np.log((delayed * obs).sum(1)),
    )
    pin = HERE.parent / "linked/replication.json"
    ref = json.loads(pin.read_text())["exact"]
    summaries = {}
    for name, mask in (("all", np.ones(len(cut), bool)), ("outside", d["outside"])):
        summaries[name] = {k: float(v[mask].mean()) for k, v in loss.items()}
        require(
            mask.sum() == ref[name]["n"]
            and abs(summaries[name]["tree"] - ref[name]["mean"]["market"]) < 1e-12,
            "W87 mismatch",
        )
    pairs = [(k, "tree") for k in ("information", "pairwise", "adaptive")] + [
        ("adaptive", "uniform")
    ]
    scores = compare(d, {k + "_vs_" + r: (loss[r], loss[k]) for k, r in pairs})
    ROOT.mkdir(exist_ok=True, parents=True)
    path = ROOT / "graph.npz"
    np.savez(path, **d, weights=w)

    def values(v):
        return dict(zip(NAMES, v.tolist(), strict=True))

    out = dict(
        file=checksum(path),
        protocol=checksum(HERE / "graph.md"),
        w87=checksum(pin),
        summary=summaries,
        scores=scores,
        drift=values(d["drift"].mean(0)),
        edges=edges,
        weights=values(w.mean(0)),
        last=values(w[cut.argmax()]),
        audit=dict(
            unchanged=int((cut <= pivot).sum()),
            pending=int(((cut <= pivot) & (ready > pivot)).sum()),
            changed=int((w != stress).any(1).sum()),
        ),
    )
    write(ROOT / "graph.json", out)
    print(summaries, scores, flush=True)


if __name__ == "__main__":
    run()
