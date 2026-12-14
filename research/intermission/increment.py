"""W347–349. Separate the sports signal from generic price corrections."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import intents
from research.lateprops.grade import influence
from research.linked.data import compare
from research.realtime.grade import revise

from .archive import HERE, ROOT
from .execution import DELAYS
from .market import attach, choose, losses, pools

PLAN = "406a7405b67b4c223738b91f81e44cff77bf38d97387ca86515a7884e95acb4d"


def mid(bars, j):
    return (1 + bars[:, j, 0] - bars[:, j, 1]) / 2


def slices(d, bars):
    prev = mid(bars, 2)
    same = abs(prev - d["market"]) < 1e-9
    volume = bars[:, 3, 4]
    return dict(
        trade=volume >= 1,
        quiet=volume < 1,
        unknown=~np.isfinite(volume),
        same=same,
        moved=np.isfinite(prev) & ~same,
        missing=~np.isfinite(prev),
        player=choose(d, np.ones(len(prev), bool), abs(d["market"] - 0.5), player=True),
    )


def movement(d, later, ix):
    delta = 100 * (later - d["market"])[ix] * np.sign(d["role"] - d["market"])[ix]
    return dict(
        n=len(delta),
        games=len(set(d["event"][ix])),
        mean=float(delta.mean()) if len(delta) else None,
        toward=int((delta > 1e-9).sum()),
        away=int((delta < -1e-9).sum()),
        flat=int((abs(delta) <= 1e-9).sum()),
    )


def grade(d, bars):
    p, y = d["market"], d["paid"]
    take, _, edge = intents(d["quarter"], bars[:, 3, :2], np.ones(len(p), bool))
    pick = choose(d, take, -edge, player=True)
    parts = slices(d, bars)
    weights = 1 / np.bincount(d["participant"])[d["participant"]]
    controls = dict(market=p, neutral=revise(0.5, p, 0.25))
    for name in ("half", "prior", "minutes"):
        controls[name] = revise(d[name], p, 0.25)
    output = {}
    for metric, q in losses(y, d["quarter"]).items():
        arms = {k: (losses(y, v)[metric], q) for k, v in controls.items()}
        gap = q - arms["market"][0]
        detail = {
            k: dict(n=int(ix.sum()), delta=gap[ix].mean() if ix.any() else None)
            for k, ix in parts.items()
        }
        detail["balanced"] = dict(
            n=len(set(d["participant"])), delta=np.average(gap, weights=weights)
        )
        delayed = {}
        for h in DELAYS:
            future = mid(bars, 3 + h)
            valid = (
                np.isfinite(future)
                & (bars[:, 3 + h, :2].sum(1) <= 1.010000001)
                & (d["cut"] + 60 * h < d["after"])
            )
            a, b = np.full_like(p, np.nan), np.full_like(p, np.nan)
            a[valid] = losses(y[valid], future[valid])[metric]
            b[valid] = losses(y[valid], revise(d["role"][valid], future[valid], 0.25))[metric]
            key = str(h)
            arms[key] = (a, b)
            delayed[key] = dict(
                initial=gap[valid].mean(),
                all=movement(d, future, valid),
                signals=movement(d, future, valid & pick),
            )
        tests = compare(d, arms)
        for k, (a, b) in arms.items():
            for period, ix in (("early", d["first"]), ("late", ~d["first"])):
                tests[k][period] = np.nanmean((b - a)[ix])
        output[metric] = dict(
            tests=tests, delayed=delayed, groups=detail, influence=influence(d, gap)
        )
    return output


def run():
    require(checksum(HERE / "increment.md") == PLAN, "changed increment design")
    d, bars = attach()
    keep = pools(d)["tight"]
    results = grade({k: v[keep] for k, v in d.items()}, bars[keep])
    write(
        ROOT / "increment.json",
        dict(plan=PLAN, market=checksum(HERE / "market.json"), results=results),
    )
    for metric, val in results.items():
        for k, v in val["tests"].items():
            print(
                metric,
                k,
                v["n"],
                *[round(v[m], 7) for m in ("delta", "early", "late")],
                *[round(v[m]["interval"][1], 7) for m in ("game", "week")],
            )
    print(results["brier"]["groups"], results["brier"]["delayed"])


if __name__ == "__main__":
    run()
