"""Paired out-of-season evaluation against the stronger W2 reference."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import intervals
from research.arena.players import rps
from research.dynamic.players import YEARS, d1
from research.dynamic.state import ROOT as W2
from research.frontier.counts import STATS5, context, threshold
from research.tight.analysis import paired
from research.tight.fetch import previous
from research.walkforward.longrun import sample

from .forecast import HERE, OPTIONS, ROOT


def score_distro(d, means, quotes):
    year = d["year"][d["pg"]]
    t = d["cut"][d["pg"]]
    ready = d["ready"][d["pg"]]
    x, y = d["px"], d["py"]
    p = {k: np.full(len(quotes["cut"]), np.nan) for k in means}
    results = []
    for season in YEARS:
        test = (year == season) & np.isfinite(ready)
        train = (year >= 2018) & (year < season) & (y[:, 0] > 0) & (ready <= t[test].min())
        require(t[train].max() < t[test].min(), "overlap")
        out = {"D1": d1(d, test, season)}
        if season == 2027:
            mapping = dict(
                zip(
                    zip(d["event"][d["pg"][test]], d["pids"][test], strict=True),
                    range(int(test.sum())),
                    strict=True,
                )
            )
            ids = np.array(
                [mapping[key] for key in zip(quotes["event"], quotes["pid"], strict=True)]
            )
            require(np.array_equal(t[test][ids], quotes["cut"]), "quote timestamp")
        for j, s in enumerate(STATS5, 1):
            ctx = context(x[train], s), context(x[test], s)
            for k, v in means.items():
                pmf = threshold(
                    np.maximum(v[train, j], 0), np.maximum(v[test, j], 0), y[train, j], ctx
                )
                out.setdefault(k, []).append(rps(pmf, y[test, j]))
                if season == 2027:
                    b = quotes["stat"] == s
                    tail = pmf[:, ::-1].cumsum(1)[:, ::-1]
                    p[k][b] = np.column_stack((tail, np.zeros(len(tail))))[
                        ids[b], np.minimum(quotes["threshold"][b], tail.shape[1])
                    ]
        for k in means:
            out[k] = np.column_stack(out[k])
        results.append((np.flatnonzero(test), out))
        print(season, flush=True)
    idx = np.concatenate([a for a, _ in results])
    full = {k: np.concatenate([b[k] for _, b in results]) for k in results[0][1]}
    return idx, full, p


def run():
    d = sample()
    fit = json.loads((ROOT / "fit.json").read_text())
    require(
        checksum(ROOT / "means.npz") == fit["means"] and checksum(HERE / "plan.md") == fit["plan"],
        "training drift",
    )
    with np.load(W2 / "means.npz") as f:
        base, flags = f["combined"], f["flags"]
    with np.load(ROOT / "means.npz") as f:
        means = dict(W2=base, **dict(f))
    q = previous()
    ix, scores, p = score_distro(d, means, q)
    year = d["year"][d["pg"][ix]]
    t = d["cut"][d["pg"][ix]]
    good = d["py"][ix, 0] > 0
    table = {}
    for label, use in [
        ("all", good),
        ("changes", good & flags[ix].any(axis=1)),
        ("stable", good & ~flags[ix].any(axis=1)),
        *((str(s), good & (year == s)) for s in YEARS),
    ]:
        ref = scores["W2"][use]
        challengers = {k: scores[k][use] for k in OPTIONS}
        d1ref = scores["D1"][use].mean(0)
        table[label] = dict(
            n=int(use.sum()),
            W2=ref.mean(0).tolist(),
            by_stat={k: (v.mean(0) / ref.mean(0) - 1).tolist() for k, v in challengers.items()},
            vs_D1={
                k: float((v[use].mean(0) / d1ref - 1).mean())
                for k, v in scores.items()
                if k != "D1"
            },
            mae={
                k: np.abs(v[ix[use]] - d["py"][ix[use]]).mean(0).tolist() for k, v in means.items()
            },
            tests=intervals(year[use], t[use], ref, challengers, relative=True),
        )
    control = json.loads((W2 / "players.json").read_text())["rps"]["all"]["tests"]["pairs"][
        "combined"
    ]["delta"]
    require(abs(control - table["all"]["vs_D1"]["W2"]) < 1e-10, "different W2 forecasts")
    b = (
        (q["age"] <= 120)
        & (q["width"] <= 0.01 + 1e-10)
        & (
            q["cut"]
            >= min(c["start"] for c in json.loads((W2 / "market.json").read_text())["choices"])
        )
    )
    require(b.sum() == 5209 and all(np.isfinite(v).all() for v in p.values()), "different quotes")
    p.update(midpoint=q["midpoint"], D1=q["opportunity"])
    price = paired(
        q["event"][b],
        q["cut"][b],
        q["y"][b],
        {k: v[b] for k, v in p.items()},
        ref="W2",
        detail=True,
    )
    require(abs(price["brier"]["W2"] - 0.24291553009509412) < 1e-8, "wrong matched reference")
    np.savez(ROOT / "props.npz", ticker=q["ticker"], **p)
    result = dict(
        plan=fit["plan"], results=table, quotes=price, prop_hash=checksum(ROOT / "props.npz")
    )
    (ROOT / "scores.json").write_text(
        json.dumps(result, allow_nan=False, sort_keys=True, indent=2) + "\n"
    )
    print(table["all"]["tests"], price["brier"])


if __name__ == "__main__":
    run()
