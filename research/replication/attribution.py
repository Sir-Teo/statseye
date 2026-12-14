"""W379–382. Which lines benefit, and what happens when the price moves?"""

import sys

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import intents
from research.intermission import execution, market
from research.linked.data import interval, resample
from research.realtime.grade import revise
from research.walkforward.clock import monday
from research.workload.calendar import sample

from .archive import HERE, ROOT
from .market import historical

PLAN = "0b38ff691c45059d00dd1f8e6594ec242254e14c841aa13d0efe36bd31bf46e6"
CHECKS = ("open", "central", "even", "active")


def groups(p, above, volume, signal):
    def center(lo):
        return above & (p >= lo - 1e-9) & (p <= 1 - lo + 1e-9)

    return dict(
        all=np.ones_like(above),
        open=above,
        reached=~above,
        central=center(0.25),
        even=center(0.4),
        tails=above & ~center(0.25),
        active=above & (volume >= 1),
        unknown=above & ~np.isfinite(volume),
        signal=signal,
        skip=~signal,
    )


def influence(d, gap):
    def ranges(key, width):
        unique, index = np.unique(key, return_inverse=True)
        weight = np.ones(width)
        n = len(key) - np.convolve(np.bincount(index), weight, "valid")
        if not (n > 0).all():
            return None
        means = (gap.sum() - np.convolve(np.bincount(index, weights=gap), weight, "valid")) / n
        return dict(
            min=float(means.min()),
            max=float(means.max()),
            worst_removed=str(unique[means.argmax()]),
        )

    return dict(player=ranges(d["pid"], 1), two_weeks=ranges(monday(d["cut"]), 2))


def contrast(d, keep, gap):
    ix = np.flatnonzero(keep)
    sub = {k: d[k][ix] for k in ("event", "cut", "pid", "first")}
    sub["delta"] = gap[ix]
    n = len(ix)
    result = dict(
        n=n, games=len(set(sub["event"])), weeks=len(set(monday(sub["cut"]))), passed=False
    )
    if not n:
        return result
    result.update(delta=gap[ix].mean(), sum=gap[ix].sum())
    for name, m in (("first", sub["first"]), ("last", ~sub["first"])):
        result[name] = gap[ix[m]].mean() if m.any() else None
    if result["games"] >= 20 and result["weeks"] >= 4:
        result.update(influence=influence(sub, gap[ix]))

        def metrics(frame):
            yield np.ones(len(frame["event"]))
            yield frame["delta"]

        for name, draws, _ in resample(sub, metrics):
            result[name] = interval(draws[:, 1] / draws[:, 0], len(CHECKS))
        result["passed"] = bool(
            result["game"][1] < 0
            and result["week"][1] < 0
            and all(result[k] is not None and result[k] < 0 for k in ("first", "last"))
        )
    return result


def grade(d, masks):
    p, y, z = d["market"], d["paid"], d["quarter"]
    correction = z - p
    effect = 2 * (y - p) * correction
    cost = correction**2
    losses = [market.losses(y, v) for v in (p, z)]
    delta = {m: losses[1][m] - losses[0][m] for m in losses[0]}
    np.testing.assert_allclose(delta["brier"], cost - effect, rtol=0, atol=1e-14)
    report = {}
    for k, mask in masks.items():
        n = int(mask.sum())
        r = dict(
            n=n,
            effect=effect[mask].sum(),
            cost=cost[mask].sum(),
            gain=(effect[mask] - cost[mask]).sum(),
        )
        for metric, gap in delta.items():
            if k in CHECKS:
                r[metric] = contrast(d, mask, gap)
            elif n:
                r[metric] = dict(delta=gap[mask].mean())
                if k == "all":
                    r[metric]["influence"] = influence(d, gap)
            if n:
                r[metric].update(
                    base=losses[0][metric][mask].mean(), model=losses[1][metric][mask].mean()
                )
        report[k] = r
    return report


def explain(d, bars, selected, side, edge):
    limit = bars[np.arange(len(side)), 3, side]
    report, immediate = execution.settled(d, selected, side, limit)
    changes = {}
    for h in execution.DELAYS:
        r, net = execution.outcomes(d, bars, selected, side, h)
        close = bars[np.arange(len(side)), 3 + h, side]
        price = np.isfinite(close)
        before = d["cut"] + 60 * h < d["after"]
        ok = price & (close <= limit + 1e-9)
        volume = bars[:, 3 + h, 4] >= 1
        reasons = dict(
            resumed=~before,
            missing=before & ~price,
            worse=before & price & ~ok,
            no_volume=before & ok & ~volume,
            improvement=before & ok & volume,
        )
        np.testing.assert_array_equal(
            sum(a.astype(int) for a in reasons.values()), np.ones(len(side))
        )
        detail = {
            k: dict(n=int((selected & v).sum()), delta=float((net - immediate)[selected & v].sum()))
            for k, v in reasons.items()
        }
        require(detail["improvement"]["n"] == r["close"]["matches"], "match drift")
        np.testing.assert_allclose(
            sum(v["delta"] for v in detail.values()) + report["net"], net.sum(), rtol=0, atol=1e-10
        )
        actual = r["close"]
        changes[str(h)] = dict(
            matches=actual["matches"],
            net=actual["net"],
            fees=actual["fees"],
            gross=actual["gross"],
            break_even_cents=100 * actual["gross"] / actual["matches"]
            if actual["matches"]
            else None,
            reasons=detail,
        )
    return dict(expected=edge[selected].sum(), immediate=report, delays=changes)


def run(key):
    require(
        checksum(HERE / "attribution.md") == PLAN and key in ("recent", "earlier"), "invalid design"
    )
    data, b = market.attach() if key == "recent" else historical()
    players, _ = sample(key)
    keep = market.pools(data)["tight"]
    d = {k: v[keep] for k, v in data.items()}
    ix = d["participant"]
    for k in ("event", "pid"):
        np.testing.assert_array_equal(d[k], players[k][ix])
    seen = np.array([players[k][i] for k, i in zip(d["stat"], ix, strict=True)])
    bars = b[keep]
    d["quarter"] = revise(d["role"], d["market"], 0.25)
    take, side, edge = intents(d["quarter"], bars[:, 3, :2], np.ones(len(ix), bool))
    selected = market.choose(d, take, -edge, player=True)
    masks = groups(d["market"], d["strike"] > seen, bars[:, 3, 4], take)
    report = grade(d, masks)
    pnl = {k: explain(d, bars, selected & masks[k], side, edge) for k in ("all", "central", "even")}
    print({k: (r["n"], r["gain"], r.get("brier", {}).get("passed")) for k, r in report.items()})
    print(pnl["all"]["expected"], pnl["all"]["immediate"])
    ref = market.HERE / "market.json" if key == "recent" else HERE / "historical.json"
    write(
        ROOT / (key + "-attribution.json"),
        dict(plan=PLAN, reference=checksum(ref), scores=report, execution=pnl),
    )


if __name__ == "__main__":
    run(sys.argv[1])
