"""W376. Test the frozen minutes update against midpoint and the original revision."""

import json
import sys

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.intermission import execution, market
from research.intermission.model import STATS
from research.lateprops.grade import paired
from research.realtime.grade import revise
from research.replication.market import historical

from .calendar import HERE, ROOT, sample


def attach(key):
    d, bars = (historical if key == "earlier" else market.attach)()
    ref = json.loads((HERE / "counts.json").read_text())
    path = ROOT / (key + "-counts.npz")
    require(
        ref[key]["file"] == checksum(path) and ref["source"] == checksum(HERE / "predict.json"),
        "changed forecast",
    )
    q, reader = sample(key)
    rows = d["participant"]
    np.testing.assert_array_equal(d["pid"], q["pid"][rows])
    np.testing.assert_array_equal(d["event"], q["event"][rows])
    d["updated"] = np.full(len(rows), np.nan)
    with np.load(path) as f:
        np.testing.assert_array_equal(f["index"], q["index"])
        for stat in STATS:
            ix = d["stat"] == stat
            p = f[stat]
            strike = d["strike"][ix]
            d["updated"][ix] = p[:, ::-1].cumsum(1)[:, ::-1][rows[ix], strike]
            base = reader(q, stat)["role"]
            np.testing.assert_allclose(
                base[:, ::-1].cumsum(1)[:, ::-1][rows[ix], strike],
                d["role"][ix],
                rtol=0,
                atol=1e-12,
            )
    require(np.isfinite(d["updated"]).all(), "missing strike")
    d.update(
        original=revise(d["role"], d["market"], 0.25),
        quarter=revise(d["updated"], d["market"], 0.25),
        full=revise(d["updated"], d["market"], 1.0),
    )
    return d, bars


def score(d, ix):
    scores = {
        k: market.losses(d["paid"][ix], d[k][ix]) for k in ("market", "quarter", "original", "full")
    }
    frame = dict(event=d["event"][ix], cut=d["cut"][ix])
    pairs = [("quarter", "market"), ("quarter", "original"), ("full", "market")]
    out = {}
    for loss in ("brier", "log"):
        v = {k: s[loss] for k, s in scores.items()}
        checks = paired(frame, v, pairs)
        for a, b in pairs:
            r = checks[a + "_vs_" + b]
            early = d["first"][ix]
            r.update(
                early=float((v[a] - v[b])[early].mean()), late=float((v[a] - v[b])[~early].mean())
            )
            r["passed"] = bool(
                max(r["early"], r["late"], r["game"]["interval"][1], r["week"]["interval"][1]) < 0
            )
        out[loss] = checks
    passed = {k: all(v[k + "_vs_market"]["passed"] for v in out.values()) for k in execution.ARMS}
    return dict(
        checks=out,
        forecast_pass=passed,
        incremental=all(v["quarter_vs_original"]["passed"] for v in out.values()),
    )


def run(key):
    d, bars = attach(key)
    ix = market.pools(d)["tight"]
    report = score(d, ix)
    economics = execution.test(d, bars, ix, True)
    economics["passed"] = {k: execution.gate(report, economics, k) for k in execution.ARMS}
    print(key, ix.sum(), report["forecast_pass"], report["incremental"], economics["passed"])
    write(
        ROOT / (key + "-market.json"),
        dict(
            source=checksum(HERE / "counts.json"),
            n=int(ix.sum()),
            results=report,
            execution=economics,
        ),
    )


if __name__ == "__main__":
    run(sys.argv[1])
