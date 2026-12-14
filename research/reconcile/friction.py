"""W466–470. Separate price improvement from missed exposure on a fixed policy."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.discovery import panel
from research.edge.execution import fee, intents
from research.intermission import execution, market
from research.linked.data import interval, resample
from research.realtime.grade import revise
from research.reconcile.price_path import price_path

from .source import HERE, ROOT

PLAN = "7b833014129abebd64a31f88ad607477e36424f2be86978095b16f0d6bc3a3c6"


def summarize(d, use, legs):
    tab = dict(event=d["event"][use], cut=d["cut"][use])
    first = d["first"][use]
    _, ids = np.unique(tab["event"], return_inverse=True)
    summary = {}
    for k, values in legs.items():
        v = tab[k] = values[use]
        summary[k] = dict(
            total=v.sum(),
            first=v[first].sum(),
            last=v[~first].sum(),
            without_best=v.sum() - np.bincount(ids, weights=v).max(),
        )
    for g, draws, n in resample(tab, lambda f: (f[k] for k in legs)):
        for j, r in enumerate(summary.values()):
            r[g] = dict(n=n, interval=interval(draws[:, j], len(legs) * 4))
    for r in summary.values():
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
    return summary


def analyze(d, use, p):
    ask = d["bars"][:, 3, :2]
    path = price_path(ask, p)
    np.testing.assert_allclose(path.midpoint, d["market"], rtol=0, atol=1e-12)
    net = path.immediate(d["paid"])
    credit = path.attribution(d["paid"])
    excess = path.surplus
    np.testing.assert_allclose(credit[:, 2], 2 * excess * net - excess**2, atol=1e-12, rtol=0)
    np.testing.assert_allclose(
        credit.sum(1), (d["market"] - d["paid"]) ** 2 - (p - d["paid"]) ** 2, atol=1e-12, rtol=0
    )

    def totals(mask):
        gain = credit[mask]
        return dict(
            n=len(gain),
            beyond=int((excess[mask] > 1e-10).sum()),
            total=gain.sum(0).tolist(),
            mean=gain.mean(0).tolist(),
            gain=gain.sum(),
        )

    result = dict(
        all=totals(use),
        stats={k: totals(use & (d["stat"] == k)) for k in np.unique(d["stat"][use])},
        beyond=summarize(d, use, dict(extra=credit[:, 2]))["extra"],
    )
    take, side, edge = intents(p, ask, use)
    np.testing.assert_array_equal(take, use & (excess >= 0.01 - 1e-10))
    np.testing.assert_array_equal(side[take], path.side[take])
    one = market.choose(d, take, -edge, player=True)
    idx = np.arange(len(use))
    limit = ask[idx, side]
    trace = {"0": np.where(one, net, 0)}
    result.update(signals=int(one.sum()), surplus=excess[one].sum(), delays={})
    for h in (1, 3, 5):
        ref, realized = execution.outcomes(d, d["bars"], one, side, h)
        bar = d["bars"][:, 3 + h]
        now = bar[idx, side]
        entered = one & (d["cut"] + 60 * h < d["after"]) & (now <= limit + 1e-9) & (bar[:, 4] >= 1)
        require(entered.sum() == ref["close"]["matches"], "match drift")
        saving = np.where(entered, limit + fee(limit) - now - fee(now), 0)
        missed = np.where(one & ~entered, net, 0)
        np.testing.assert_allclose(realized, trace["0"] + saving - missed, rtol=0, atol=1e-12)
        trace[str(h)] = realized
        result["delays"][str(h)] = dict(
            matched=int(entered.sum()),
            saving=saving.sum(),
            forgone=missed.sum(),
            positive=missed[missed > 0].sum(),
            negative=missed[missed < 0].sum(),
        )
    tests = result["net"] = summarize(d, use, trace)
    for k, r in tests.items():
        r["weighted_per_signal"] = (trace[k] @ excess) / excess[one].sum() if one.any() else None
    result["passed"] = all(tests[k]["passed"] for k in ("1", "3", "5"))
    return result


def run():
    require(checksum(HERE / "friction.md") == PLAN, "design changed")
    d = panel.load()
    out = {}
    for era, recent in (("earlier", False), ("recent", True)):
        out[era] = {}
        for group, mask in (
            ("book", np.ones(len(d["cut"]), bool)),
            ("tight", d["width"] <= 0.010000001),
        ):
            use = mask & (d["recent"] == recent)
            res = out[era][group] = {}
            for name, w in (("quarter", 0.25), ("full", 1.0)):
                p = revise(d["role"], d["market"], w)
                r = res[name] = analyze(d, use, p)
                print(
                    era,
                    group,
                    name,
                    r["all"]["total"],
                    r["beyond"]["passed"],
                    r["signals"],
                    [round(float(v["total"]), 2) for v in r["net"].values()],
                    r["passed"],
                    flush=True,
                )
    write(
        ROOT / "friction.json",
        dict(plan=PLAN, source=checksum(panel.HERE / "panel.json"), results=out),
    )


if __name__ == "__main__":
    run()
