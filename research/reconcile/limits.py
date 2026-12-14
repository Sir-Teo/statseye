"""W471–475. Paper price concessions against the first observed print."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.discovery.panel import load
from research.edge.execution import fee
from research.halftape import archive, grade
from research.linked.data import interval, resample
from research.passive.tape import CONTRACT, DOLLAR, SECOND
from research.realtime.grade import revise

from .source import HERE, ROOT

PLAN = "34e37717894f008b6d5e84c7429164d2f047ccae74b73b104f21a6b3b4209a3d"


def first_print(a, side, delay, remain):
    t, yes, qty, aggressor = a.T
    start = delay * SECOND
    stop = min(remain, delay + 60) * SECOND
    hits = (aggressor == side) & (t > start) & (t < stop)
    if not hits.any():
        return -1
    same = hits & (t == t[hits].min())
    if qty[same].sum() < CONTRACT:
        return -2
    return int((DOLLAR - yes if side else yes)[same].max())


def cap(estimate):
    grid = np.arange(1, DOLLAR) / DOLLAR
    debit = grid + fee(grid)
    require((np.diff(debit) >= -1e-12).all(), "fee grid")
    return np.searchsorted(np.round(debit, 2), estimate - 0.01 + 1e-10, side="right")


def run(key):
    d, bars, tape = archive.load(key)
    published = json.loads((archive.HERE / key / "grade.json").read_text())["cases"]
    original = load()
    keys = {k: i for i, k in enumerate(original["ticker"])}
    ids = np.array([keys[k] for k in d["ticker"]])
    for k in ("event", "cut", "after", "paid"):
        np.testing.assert_array_equal(original[k][ids], d[k])
    np.testing.assert_array_equal(bars, original["bars"][ids])
    p = revise(original["role"][ids], original["market"][ids], 0.25)
    one, side = d["one"], d["side"]
    ask = bars[np.arange(len(p)), 3, side]
    limit = np.rint(ask * DOLLAR).astype(int)
    np.testing.assert_allclose(limit / DOLLAR, ask, atol=1e-12, rtol=0)
    maxprice = cap(np.where(side, 1 - p, p))
    require((maxprice >= limit).all(), "lost signal")
    paid = np.where(side, 1 - d["paid"], d["paid"])
    net = paid - ask - fee(ask)
    reference = json.loads((HERE / "friction.json").read_text())["results"][key]["tight"]["quarter"]
    np.testing.assert_allclose(net[one].sum(), reference["net"]["0"]["total"], rtol=0, atol=1e-10)
    out = {}
    tests = {}
    frame = {k: d[k][one] for k in ("cut", "event")}
    for delay in grade.DELAYS:
        prints = np.array(
            [
                first_print(a, side[i], delay, d["after"][i] - d["cut"][i])
                for i, a in enumerate(tape)
            ]
        )
        use = one & (prints >= 0)
        chosen = use & (prints <= maxprice)
        old = use & (prints <= limit)
        ref = published[str(delay)]["first"]["player"]
        require(old.sum() == ref["matches"], "W384 coverage")
        np.testing.assert_allclose(net[old].sum(), ref["net"], atol=1e-10, rtol=0)
        price = np.maximum(prints, limit) / DOLLAR
        pnl = np.where(chosen, paid - price - fee(price), 0.0)
        worst = np.where(chosen, paid - maxprice / DOLLAR - fee(maxprice / DOLLAR), 0.0)
        extra = pnl - np.where(old, net, 0.0)
        np.testing.assert_allclose(extra[old], 0, rtol=0, atol=1e-12)
        groups = dict(
            absent=one & (prints == -1),
            small=one & (prints == -2),
            expensive=use & ~chosen,
            matched=chosen,
        )
        np.testing.assert_array_equal(sum(m.astype(int) for m in groups.values()), one)
        r = out[str(delay)] = dict(
            original=ref["net"],
            prior_count=int(old.sum()),
            additional=int((chosen & ~old).sum()),
            groups={k: dict(n=int(m.sum()), immediate=net[m].sum()) for k, m in groups.items()},
            spent=net[chosen].sum() - pnl.sum(),
        )
        _, ix = np.unique(d["event"][one], return_inverse=True)
        for k, v in (("flexible", pnl), ("increment", extra), ("maximum", worst)):
            name = k + str(delay)
            frame[name] = v[one]
            tests[name] = r[k] = dict(
                net=v.sum(),
                first=v[d["first"]].sum(),
                last=v[~d["first"]].sum(),
                without_best=v.sum() - np.bincount(ix, weights=v[one]).max(),
            )
        print(
            key,
            delay,
            int(old.sum()),
            int(chosen.sum()),
            round(ref["net"], 2),
            round(pnl.sum(), 2),
            round(worst.sum(), 2),
            flush=True,
        )
    for g, draws, n in resample(frame, lambda tab: (tab[k] for k in tests)):
        for j, r in enumerate(tests.values()):
            r[g] = dict(n=n, interval=interval(draws[:, j], len(tests)))
    for r in tests.values():
        r["passed"] = bool(
            min(
                r["game"]["interval"][0],
                r["week"]["interval"][0],
                r["first"],
                r["last"],
                r["without_best"],
            )
            > 0
        )
    return dict(
        source=checksum(archive.HERE / key / "grade.json"), signals=int(one.sum()), delays=out
    )


if __name__ == "__main__":
    require(checksum(HERE / "limits.md") == PLAN, "design drift")
    write(
        ROOT / "limits.json",
        dict(
            plan=PLAN,
            source=checksum(HERE / "friction.json"),
            results={k: run(k) for k in ("earlier", "recent")},
        ),
    )
