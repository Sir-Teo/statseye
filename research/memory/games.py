"""W213. Move the T−15 role forecasts into the W160 game model."""

import json

import numpy as np
from scipy.special import ndtr

from research.allocation import games
from research.arena.data import checksum, require
from research.arena.metrics import intervals
from research.combinations.source import write

from .data import HERE, ROOT, load
from .personal import saved


def run():
    d, _, m = load()
    m["interaction"] = saved(d)["interaction"]
    g, _, projected, boxes, overlaps, n, _, changed = games.w15.inputs()
    require(
        ((g["release"] > g["cut"] + 900) | ~np.isfinite(g["release"])).all(), "prior line clock"
    )
    anchor = games.reference(g)
    pg, side, rows = games.align(g, d, projected)
    path = games.ROOT / "games.npz"
    ref = json.loads((games.HERE / "games.json").read_text())
    require(checksum(path) == ref["file"], "W160 drift")
    predictions = {}
    for k in ("update15", "W166", "full", "interaction"):
        conditional = d["base"][:, 0] if k == "update15" else m[k][:, 0]
        weights = games.reweight(projected, rows, side, d["club"], d["15"] * conditional)
        predictions[k], _ = games.estimate(g, anchor["lagged"], weights, boxes, overlaps, n)
        print(k, flush=True)
    with np.load(path) as f:
        for k in ("cut", "event", "update15"):
            np.testing.assert_array_equal(f[k], predictions[k] if k in predictions else g[k])
    valid = np.isfinite(g["ready"])
    main = valid & np.isin(g["year"], [2025, 2026])
    mate = games.subsets(d)["mate15"]
    samples = dict(
        primary=main, news=main & changed, mate=main & np.isin(np.arange(len(valid)), pg[mate])
    )
    samples.update({str(y): valid & (g["year"] == y) for y in (2025, 2026, 2027)})
    results = {}
    for k, mask in samples.items():
        model = dict(
            raw=predictions["update15"], **{a: v for a, v in predictions.items() if a != "update15"}
        )
        r = games.report(g, model, mask, anchor["x"])
        err = {
            a: (ndtr(v[mask] / 13) - (g["margin"][mask] > 0)) ** 2
            for a, v in predictions.items()
            if a != "update15"
        }
        r["against_W166"] = intervals(g["year"][mask], g["cut"][mask], err.pop("W166"), err)
        results[k] = r
    print(results["primary"]["tests"])
    write(
        ROOT / "games.json",
        dict(
            W160=checksum(games.HERE / "games.json"),
            personal=checksum(HERE / "personal.json"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
