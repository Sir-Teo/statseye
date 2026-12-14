"""W197–198. Transfer an updated points or threes marginal to the other count."""

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS, score
from research.combinations.source import write
from research.conditional.adaptive import adaptive
from research.conditional.distribution import players
from research.conditional.forecast import player_groups, snapshot, surface
from research.lateprops.execution import simulate
from research.lateprops.grade import paired
from research.lateprops.quotes import LEADS, decision, execution_data, inputs
from research.possessions.market import tail
from statseye.conditioning import adjust_mass, location_scale
from statseye.copula import _portions
from statseye.counts import balanced_subset

from .replay import HERE, ROOT


def replace_source(joint, source):
    require(
        joint.ndim == 2
        and source.shape == (len(joint),)
        and (joint >= 0).all()
        and np.isfinite(joint).all(),
        "invalid joint",
    )
    row = joint.sum(1)
    require(
        (row > 0).all() and (source >= 0).all() and abs(source.sum() - 1) < 1e-10, "invalid support"
    )
    return (joint / row[:, None]).T @ source


def infer(d, tab, ix, priors, books, s, target, source, tight=None):
    q, v = books
    ids = np.array([STATS.index(k) for k in tab["stat"]])
    x, y = STATS.index(source), STATS.index(target)
    times, tables, corr = s
    idx = []
    missing = []
    values = {k: [] for k in ("W24", "direct", "rank", "weighted", "cross")}
    for g in player_groups(tab):
        i = ix[g[0]]
        if tight is not None and i not in tight:
            continue
        seen = np.isfinite(q[g])
        use = g[seen & (ids[g] == x)]
        if not len(use):
            continue
        t = np.searchsorted(times, d["cut"][i])
        require(i >= 0 and (ix[g] == i).all() and times[t] == d["cut"][i], "clock drift")

        def offsets(rows, t=t):
            require((ids[rows] != y).all(), "target leaked")
            return location_scale(tab["W24"][rows], ids[rows], q[rows], 0.01 * v[rows], corr[t])

        move = offsets(use)
        others = offsets(g[seen & (ids[g] != y)])
        a = priors[source][i]
        b = priors[target][i]
        updated = adjust_mass(a, *move[x])
        rank = _portions(a, 6) @ tables[t, x, y] @ _portions(b, 6).T
        joint = balanced_subset(priors["pts"][i], priors["fg3m"][i], units=3, weighted=True)
        if source == "fg3m":
            joint = joint.T
        values["W24"].append(b)
        values["direct"].append(adjust_mass(b, *move[y]))
        values["rank"].append(replace_source(rank, updated))
        values["weighted"].append(replace_source(joint, updated))
        values["cross"].append(adjust_mass(b, *others[y]))
        idx.append(i)
        missing.append(not (seen & (ids[g] == y)).any())
    out = {k: np.stack(v) for k, v in values.items()}
    for p in out.values():
        require((p > 0).all() and np.max(abs(p.sum(1) - 1)) < 1e-9, "invalid marginal")
    return np.array(idx), np.array(missing), out


def grade(d, target, idx, missing, pred):
    y = d["y"][idx, 1 + STATS.index(target)].astype(int)
    played = d["y"][idx, 0] > 0
    pairs = [(k, "W24") for k in pred if k != "W24"] + [
        ("weighted", k) for k in ("rank", "cross", "direct")
    ]
    out = {}
    for name, mask in [
        ("missing", played & missing),
        ("quoted", played & ~missing),
        ("all", played),
    ]:
        frame = dict(event=d["event"][idx[mask]], cut=d["cut"][idx[mask]] + 960)
        values = {k: score(p[mask], y[mask]) for k, p in pred.items()}
        row = out[name] = dict(n=int(mask.sum()))
        for metric in ("rps", "exact"):
            loss = {k: v[metric] for k, v in values.items()}
            row[metric] = dict(
                means={k: v.mean() for k, v in loss.items()}, tests=paired(frame, loss, pairs)
            )
        print(target, name, row["n"], row["rps"]["means"], flush=True)
    return out


def evaluate(d, ix, idx, pred, target, bars, h):
    pos = ix[d["index"]]
    lookup = {v: i for i, v in enumerate(idx)}
    rows = np.array([lookup.get(i, -1) for i in pos])
    use = (rows >= 0) & (d["stat"] == target)
    frame = {k: v[use] for k, v in d.items()}
    prob = {k: tail(v[rows[use]], frame["strike"]) for k, v in pred.items()}
    np.testing.assert_array_equal(prob["W24"], frame["W24"])
    q = frame["midpoint"]
    y = frame["paid"]
    driver = dict(normal_all=prob["weighted"])
    prob["adaptive"], w = adaptive(frame, driver)
    lagged, _ = adaptive(frame, driver, lag=48 * 3600)
    pivot = np.median(np.unique(frame["cut"]))
    early = frame["cut"] <= pivot
    other = dict(frame, paid=np.where(frame["ready"] > pivot, 1 - y, y))
    changed, _ = adaptive(other, driver)
    np.testing.assert_array_equal(prob["adaptive"][early], changed[early])
    count = int((prob["adaptive"] != changed).sum())
    require(count > 0, "inactive feedback")
    pairs = [(k, "midpoint") for k in prob] + [
        ("weighted", k) for k in ("W24", "rank", "direct", "cross")
    ]
    loss = {k: (v - y) ** 2 for k, v in dict(midpoint=q, **prob).items()}
    tests = paired(frame, loss, pairs)
    trial = simulate(frame, execution_data(frame, bars, h), prob, tests, audit=True)
    print(h, target, len(y), trial["passed"], flush=True)
    return dict(
        n=len(y),
        mse={k: v.mean() for k, v in loss.items()},
        weight=w.mean(),
        delayed=((lagged - y) ** 2).mean(),
        changed=count,
        unchanged=int(early.sum()),
        tests=tests,
        execution=trial,
    )


def run():
    tab, a, bars = inputs()
    data, ix, priors = players(tab)
    s = surface()
    results = {}
    for h in LEADS:
        d, _ = decision(a, tab, bars, h)
        books = snapshot(bars, h)
        for target, source in [("pts", "fg3m"), ("fg3m", "pts")]:
            tight = None if h == 14 else set(ix[d["index"][d["stat"] == target]])
            idx, missing, pred = infer(data, tab, ix, priors, books, s, target, source, tight)
            out = results.setdefault(target, {})
            if h == 14:
                out["distribution"] = grade(data, target, idx, missing, pred)
                alt = infer(
                    data,
                    tab,
                    ix,
                    priors,
                    (
                        np.where(tab["stat"] == target, 0.02, books[0]),
                        np.where(tab["stat"] == target, 9.0, books[1]),
                    ),
                    s,
                    target,
                    source,
                )
                np.testing.assert_array_equal(alt[0], idx)
                for k, p in pred.items():
                    np.testing.assert_array_equal(p, alt[2][k])
                out["audit"] = len(idx)
            out[str(h)] = evaluate(d, ix, idx, pred, target, bars, h)
    write(
        ROOT / "transport.json",
        dict(
            plan=checksum(HERE / "transport.md"),
            balance=checksum(HERE / "balance.json"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
