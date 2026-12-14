"""W176–177. Concentration and online fits with equal athlete weights."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import one_per_game
from research.linked.data import interval, resample
from research.walkforward.clock import blocks

from .archive import HERE, ROOT
from .execution import DELAYS, evaluate, issue, simulate
from .payout import designs, saved
from .quotes import LEADS, decision, execution_data, inputs


def groups(*args):
    codes = np.column_stack([np.unique(k, return_inverse=True)[1] for k in args])
    return np.unique(codes, axis=0, return_inverse=True)[1]


def weights(d):
    _, first, game = np.unique(d["event"], return_index=True, return_inverse=True)
    player = groups(game, d["pid"])
    stat = groups(player, d["stat"])

    def normalize(w, k):
        return w / np.bincount(k, weights=w)[k]

    w = np.ones(len(game))
    for k in (stat, player, game):
        w = normalize(w, k)
    size = np.bincount(game)[game]
    require(
        np.array_equal(d["cut"][first][game], d["cut"]),
        "multiple event times",
    )
    return w * size, w, player


def fit(x, d, w):
    q = d["midpoint"]
    gram = 10 * np.eye(x.shape[1])
    rhs = np.zeros(x.shape[1])
    out = q.copy()
    for _, ix, past in blocks(d["cut"], d["ready"]):
        if len(past):
            z = x[past]
            gram += z.T @ (z * w[past, None])
            rhs += z.T @ ((d["paid"][past] - q[past]) * w[past])
        shift = x[ix] @ np.linalg.solve(gram, rhs)
        out[ix] = np.clip(q[ix] + np.clip(shift, -0.08, 0.08), 0, 1)
    return out


def concentration(d, path, p, player):
    s = issue(d, p)
    limited = one_per_game(s["take"], s["edge"], player)
    require((~limited | s["take"]).all(), "reselected")
    i = np.arange(len(player))
    side = s["side"]
    limit = d["ask"][i, side]

    def stats(m, values):
        def contribution(k, mask):
            ids = np.unique(k[mask], return_inverse=True)[1]
            if values is None:
                return dict(n=len(np.unique(ids)))
            pnl = np.bincount(ids, weights=values[mask])
            return dict(n=len(pnl), largest=float(abs(pnl).max()) if len(pnl) else 0.0)

        def cut(flag):
            if values is None:
                return dict(n=int((m & flag).sum()))
            return dict(n=int((m & flag).sum()), net=values[m & flag].sum())

        return dict(
            n=int(m.sum()),
            games=contribution(d["event"], m),
            players=contribution(player, m),
            dnp=cut(d["known"] & ~d["played"]),
            unknown=cut(~d["known"]),
            fractional=cut((d["paid"] > 0) & (d["paid"] < 1)),
            own=cut(d["own"]),
            mate=cut(d["mate"]),
            net=values[m].sum() if values is not None else None,
        )

    results = dict(opportunities=stats(s["take"], None), delays={})
    for h in DELAYS:
        _, values = evaluate(d, path, s, h)
        price = path["close"][i, h - 1, side]
        matched = s["take"] & (price <= limit + 1e-9) & (path["volume"][:, h - 1] >= 1)
        results["delays"][str(h)] = {
            "all": stats(matched, values),
            "one": stats(matched & limited, values),
        }
    return results


def score(d, p, ref, w):
    outcomes = dict(p, extended=ref, midpoint=d["midpoint"])
    frame = dict(event=d["event"], cut=d["cut"])
    tests = {}
    for k in p:
        for base in ("midpoint", "extended"):
            diff = (p[k] - d["paid"]) ** 2 - (outcomes[base] - d["paid"]) ** 2
            for label, wt in (("", np.ones(len(w))), ("_equal", w)):
                name = k + "_vs_" + base + label
                frame[name] = diff * wt
                frame[name + "_den"] = wt
                tests[name] = dict(delta=np.average(diff, weights=wt))
    for g, samples, n in resample(
        frame, lambda part: (part[name + suffix] for name in tests for suffix in ("", "_den"))
    ):
        for j, r in enumerate(tests.values()):
            r[g] = dict(
                clusters=n, interval=interval(samples[:, j * 2] / samples[:, j * 2 + 1], len(tests))
            )
    return tests


def run():
    tab, a, bars = inputs()
    results = {}
    control = json.loads((HERE / "execution.json").read_text())
    for h in LEADS:
        d, _ = decision(a, tab, bars, h)
        path = execution_data(d, bars, h)
        ref = saved(d, h)[0]["extended"]
        w, equal, player = weights(d)
        x = designs(d)["extended"]
        np.testing.assert_array_equal(fit(x, d, np.ones_like(w)), ref)
        p = dict(balanced=fit(x, d, w), strike=fit(x[:, : -x.shape[1] // 3], d, w))
        tests = score(d, p, ref, equal)
        trial = simulate(d, path, p, tests, audit=h == 14)
        for k in p:
            trial["passed"][k] &= all(
                tests[k + "_vs_midpoint_equal"][g]["interval"][1] < 0 for g in ("game", "week")
            )
        desc = concentration(d, path, ref, player)
        for lag in DELAYS:
            old = control["results"][str(h)]["outcomes"][f"extended/{lag}"]["volume"]
            new = desc["delays"][str(lag)]["all"]
            require(
                old["matched"] == new["n"] and abs(old["net"] - new["net"]) < 1e-10,
                "simulator drift",
            )
        results[str(h)] = dict(tests=tests, attribution=desc, trial=trial)
        print(h, desc["opportunities"], trial["passed"])
    write(
        ROOT / "balance.json",
        dict(
            execution=checksum(HERE / "execution.json"),
            plan=checksum(HERE / "balance.md"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
