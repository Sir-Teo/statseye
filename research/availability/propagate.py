"""W264 and W266. Score the news gap and carry participation through to counts."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import CACHE, inputs, mass
from research.combinations.source import write
from research.frontier.counts import get
from research.participation.fit import panel

from .data import HERE, ROOT, load
from .models import compare


def forecasts(name):
    file = ROOT / (name + ".npz")
    require(
        checksum(file) == json.loads((HERE / (name + ".json")).read_text())["file"],
        "forecast drift",
    )
    with np.load(file) as f:
        return dict(f)


def gap(a, activity):
    p = dict(
        W9=a["prior32"],
        later=a["prior30"],
        sports=activity["32_0_sports"],
        change=activity["32_0_change"],
        lagged=activity["32_2_change"],
    )
    y = a["minutes"] > 0
    use = np.isfinite(p["change"])
    require(np.array_equal(use, np.isfinite(p["lagged"])), "coverage drift")
    uncertain = a["status32"][:, 1:4].any(1)
    pairs = [(k, base) for k in ("change", "lagged") for base in ("W9", "sports", "later")]
    pairs.append(("later", "W9"))
    rows = {}
    for k, m in dict(all=use, uncertain=use & uncertain, absent=use & ~y, present=use & y).items():
        loss = {key: (v - y) ** 2 for key, v in p.items()}
        rows[k] = compare(a, 32, loss, pairs, m)
        rows[k]["revised"] = int((m & (a["status32"] != a["status30"]).any(1)).sum())
    return rows


def performance(a):
    d = panel()
    ix = (d["year"][d["pg"]] >= 2026) & np.isfinite(d["ready"][d["pg"]])
    path = ROOT.parent / "rotation/means.npz"
    require(
        checksum(path) == json.loads((HERE.parent / "rotation/fit.json").read_text())["means"],
        "W4 drift",
    )
    with np.load(path) as f:
        minutes = f["stack"][-len(ix) :, 0][ix]
    order, pin = inputs()
    for k in ("event", "pid", "cut", "year"):
        np.testing.assert_array_equal(a[k], order[k])
    np.testing.assert_array_equal(a["points"], order["y"][:, 1])
    np.testing.assert_array_equal(a["minutes"], order["y"][:, 0])
    pmf = mass(CACHE, pin, "pts")
    points = pmf @ np.arange(pmf.shape[1])
    require(np.isfinite(points + minutes).all(), "unavailable conditionals")
    return dict(minutes=minutes, points=points), dict(
        minutes=a["recent"], points=get(d["px"][ix], "pts_10")
    )


def totals(a, p, means, lead):
    pairs = [(k, ref) for k in p for ref in ("sports", "W9") if k not in ("sports", "W9")]
    result = {}
    valid = np.isfinite(p["W9"])
    require(all(np.array_equal(valid, np.isfinite(v)) for v in p.values()), "unpaired means")
    for year in np.unique(a["year"]):
        use = (a["year"] == year) & valid
        rows = {}
        for target, mu in means.items():
            err = {k: v * mu - a[target] for k, v in p.items()}
            for metric, vals in (
                ("mae", {k: abs(v) for k, v in err.items()}),
                ("mse", {k: v**2 for k, v in err.items()}),
            ):
                rows[f"{target}_{metric}"] = compare(a, lead, vals, pairs, use)
        result[str(year)] = rows
    return result


def run():
    a = load()
    listing = forecasts("listing")
    activity = forecasts("activity")
    ix = a["year"] == 2027
    current = {k: v[ix] for k, v in a.items()}
    regular, blind = performance(a)
    outputs = {}
    for label, means in (("30", regular), ("blind", blind)):
        p = {k: listing[label + "_" + k] for k in ("W9", "sports", "listed", "combined")}
        outputs[label] = totals(a, p, means, 30)
    for h in (30, 15):
        p = {k: activity[f"{h}_0_{k}"] for k in ("W9", "sports", "seen", "activity", "change")}
        outputs[str(h) + "_activity"] = totals(
            current, p, {k: v[ix] for k, v in regular.items()}, h
        )
    delta = gap(current, activity)
    print("gap", delta["all"]["means"], flush=True)
    write(
        ROOT / "propagate.json",
        dict(
            listing=checksum(HERE / "listing.json"),
            activity=checksum(HERE / "activity.json"),
            gap=delta,
            totals=outputs,
        ),
    )


if __name__ == "__main__":
    run()
