"""W77–78. Use only the other quoted thresholds when estimating each probability."""

from collections import defaultdict
from itertools import combinations

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS, inputs
from research.joint.quoted import surfaces
from statseye.copula import ranks
from statseye.events import BinarySpace, basketball_support

from .data import ROOT, compare, load, save

TREE = {("pts", "fg3m"), ("pts", "pra"), ("reb", "pra"), ("ast", "pra")}


def vector(stat, strikes, prior, tables):
    base = BinarySpace.forest(prior)
    support = basketball_support(dict(zip(stat, map(int, strikes), strict=True)))
    edges = []
    for i, j in combinations(range(len(stat)), 2):
        x, y = stat[i], stat[j]
        if (x, y) not in TREE:
            continue
        a, b = prior[i], prior[j]
        both = float(a * b * (ranks(1 - a, a) @ tables[x + "_" + y] @ ranks(1 - b, b)))
        edges.append((i, j, both))
    tree = BinarySpace.forest(prior, edges)
    require(np.max(abs(tree.marginal() - prior)) < 1e-9, "tree drift")
    return dict(base=base, feasible=base.restrict(support), tree=tree.restrict(support)), (
        float(base.mass[~support].sum()),
        float(tree.mass[~support].sum()),
    )


def groups(d):
    people = defaultdict(list)
    for i, key in enumerate(zip(d["event"], d["pid"], strict=True)):
        people[key].append(i)
    for rows in people.values():
        i = np.array(sorted(rows, key=lambda j: STATS.index(d["stat"][j])))
        require(
            len(set(d["stat"][i])) == len(i)
            and all(len(set(d[k][i])) == 1 for k in ("cut", "ready", "archive")),
            "mixed player",
        )
        yield i


def forecast(d, surface):
    forecasts = {k: np.empty(len(d["cut"])) for k in ("feasible", "tree")}
    counts = np.zeros(len(d["cut"]), int)
    rows = []
    audits = 0
    for i in groups(d):
        t = d["cut"][i[0]]
        j = np.searchsorted(surface["cut"], t)
        require(surface["cut"][j] == t, "W72 time")
        models, removed = vector(
            d["stat"][i],
            d["threshold"][i],
            d["sports"][i],
            {k: v[j] for k, v in surface.items() if k != "cut"},
        )
        counts[i] = len(i)
        price = d["midpoint"][i]
        for k, target in forecasts.items():
            space = models[k]
            target[i] = space.leave_one_out(price)
            for local, index in enumerate(i):
                alternative = price.copy()
                alternative[local] = 0.1234567
                direct = space.leave_one_out(alternative)[local]
                require(direct == target[index], "target price leaked")
                audits += 1
        rows.append((i, models, removed))
    return forecasts, counts, rows, audits


def vectors(d, rows):
    samples = []
    for i, models, removed in rows:
        observed = d["y"][i]
        require(np.isfinite(observed).all() or np.isnan(observed).all(), "partial participant")
        if len(i) < 2 or not np.isfinite(observed).all():
            continue
        actual = int(observed @ (2 ** np.arange(len(i))))
        rec = {k: d[k][i[0]] for k in ("event", "cut", "archive")}
        for k, v in models.items():
            require(v.mass[actual] > 0, "realized vector outside support")
            rec[k] = -np.log(v.mass[actual])
            rec[k + "_drift"] = np.mean(abs(v.marginal() - d["sports"][i]))
        rec.update(size=len(i), removed=removed[0], removed_tree=removed[1])
        samples.append(rec)
    data = {k: np.array([row[k] for row in samples]) for k in samples[0]}
    arms = {
        k + "_vs_" + b: (data[b], data[k])
        for k, b in (("feasible", "base"), ("tree", "base"), ("tree", "feasible"))
    }
    results = compare(data, arms)
    diag = {}
    for n in np.unique(data["size"]):
        use = data["size"] == n
        diag[str(n)] = {
            "n": int(use.sum()),
            **{
                k: float(v[use].mean())
                for k, v in data.items()
                if k not in ("event", "cut", "archive", "size")
            },
        }
    return dict(
        results=results,
        by_size=diag,
        removed=int((data["removed"] > 0).sum()),
        removed_mean=float(data["removed"].mean()),
        removed_tree_mean=float(data["removed_tree"].mean()),
    )


def pricing(d, forecasts, counts):
    base = (d["sports"] - d["y"]) ** 2
    trials = {}
    for k, v in forecasts.items():
        alt = (v - d["y"]) ** 2
        trials[k] = (base, alt)
        trials[k + "_multi"] = (
            np.where(counts > 1, base, np.nan),
            np.where(counts > 1, alt, np.nan),
        )
    stats = {}
    for k in STATS:
        stats[k] = {}
        for name, mask in (("pooled", True), ("prior", ~d["archive"]), ("recent", d["archive"])):
            ix = mask & (d["stat"] == k) & np.isfinite(d["y"])
            if not ix.any():
                stats[k][name] = dict(n=0)
                continue
            stats[k][name] = dict(
                n=int(ix.sum()),
                actual=float(d["y"][ix].mean()),
                **{
                    method: dict(
                        mean=float(v[ix].mean()), brier=float(np.mean((v[ix] - d["y"][ix]) ** 2))
                    )
                    for method, v in dict(
                        forecasts, sports=d["sports"], midpoint=d["midpoint"]
                    ).items()
                },
            )
    return dict(results=compare(d, trials), stats=stats)


def run():
    d = load()
    surface = surfaces(*inputs())
    forecasts, counts, rows, audit = forecast(d, surface)
    exact = vectors(d, rows)
    implied = pricing(d, forecasts, counts)
    path = ROOT / "space.npz"
    np.savez(path, ticker=d["ticker"], counts=counts, **forecasts)
    save(
        "space",
        file=checksum(path),
        exact=exact,
        pricing=implied,
        audit=audit,
        vectors=len(rows),
        multi=sum(len(i) > 1 for i, _, _ in rows),
    )
    print("W77", exact["results"], flush=True)
    print("W78", implied["results"], flush=True)


if __name__ == "__main__":
    run()
