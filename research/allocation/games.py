"""W160. Pass new exposures through the existing W15 release-gated fits."""

import json

import numpy as np
from scipy.special import ndtr

from research.arena.data import checksum, require
from research.arena.metrics import binary, intervals
from research.combinations.source import write
from research.impact import data as w15
from research.impact.fit import correct, features

from .data import HERE, ROOT, load
from .minutes import chance, forecasts, subsets, total


def reference(g):
    file = w15.ROOT / "forecasts.npz"
    pin = json.loads((w15.HERE / "results.json").read_text())
    require(checksum(file) == pin["predictions"], "W15 drift")
    with np.load(file) as f:
        np.testing.assert_array_equal(f["event"], g["event"])
        np.testing.assert_array_equal(f["cut"], g["cut"])
        return dict(f)


def align(g, d, projected):
    index = {e: i for i, e in enumerate(g["event"])}
    pg = np.array([index[e] for e in d["event"]])
    np.testing.assert_array_equal(g["cut"][pg], d["cut"])
    require((np.diff(pg) >= 0).all(), "unordered candidates")
    side = np.where(d["team"] == g["home"][pg], 5.0, -5.0)
    ids = np.searchsorted(np.unique(d["pid"]), d["pid"])
    rows = {}
    for ix in np.split(np.arange(len(pg)), np.flatnonzero(np.diff(pg)) + 1):
        i = pg[ix[0]]
        if i in projected:
            np.testing.assert_array_equal(projected[i][0], ids[ix])
            rows[i] = ix
    require(rows.keys() == projected.keys(), "unmatched roster")
    return pg, side, rows


def reweight(projected, rows, side, c, volume):
    denom = total(c, volume)[c]
    require((denom > 0).all(), "empty team")
    expected = side * volume / denom
    return {
        i: (projected[i][0], np.column_stack((projected[i][1][:, 0], expected[ix])))
        for i, ix in rows.items()
    }


def estimate(g, base, weights, boxes, overlaps, n):
    x = features(g, base, weights, boxes, overlaps, n, 0)
    y = correct(g["cut"], g["release"], x[:, [1, 3, 4]], g["spread"], base)
    return y, x


def report(g, p, mask, x):
    y = g["margin"][mask]
    market = g["spread"][mask]
    valid = np.isfinite(market)
    rows = {}
    err = {}
    for k, a in p.items():
        prob = ndtr(a[mask] / 13)
        rows[k] = dict(
            binary(prob, y > 0),
            margin_mae=abs(a[mask] - y).mean(),
            spread_mae=abs(a[mask][valid] - market[valid]).mean() if valid.any() else None,
        )
        err[k] = (prob - (y > 0)) ** 2
    ref = err.pop("raw")
    return dict(
        n=len(y),
        coverage=int(np.isfinite(x[mask, 1]).sum()),
        spreads=int(valid.sum()),
        scores=rows,
        tests=intervals(g["year"][mask], g["cut"][mask], ref, err),
    )


def run():
    d, _ = load()
    q = forecasts()
    g, _, projected, boxes, overlaps, n, _, changed = w15.inputs()
    ref = reference(g)
    pg, side, rows = align(g, d, projected)
    p = {}
    for k in ("raw", "update15", "preserve15", "update5", "preserve5"):
        volume = chance(d, k) * q.get(k, q["raw"])
        new = reweight(projected, rows, side, d["club"], volume)
        p[k], x = estimate(g, ref["lagged"], new, boxes, overlaps, n)
        if k == "raw":
            np.testing.assert_array_equal(x, ref["x"])
            np.testing.assert_array_equal(p[k], ref["full"])
        print(k, flush=True)
    ready = np.isfinite(g["ready"])
    main = ready & np.isin(g["year"], [2025, 2026])
    masks = dict(primary=main, news=main & changed)
    masks.update({str(y): ready & (g["year"] == y) for y in (2025, 2026, 2027)})
    groups = subsets(d)
    for h in ("15", "5"):
        for label in ("own", "mate"):
            masks[label + h] = main & np.isin(np.arange(len(main)), pg[groups[label + h]])
    results = {k: report(g, p, m, ref["x"]) for k, m in masks.items()}
    file = ROOT / "games.npz"
    np.savez_compressed(file, event=g["event"], cut=g["cut"], **p)
    write(
        ROOT / "games.json",
        dict(
            minutes=checksum(HERE / "minutes.json"),
            file=checksum(file),
            W15=checksum(w15.HERE / "results.json"),
            results=results,
        ),
    )
    print(results["primary"]["tests"])


if __name__ == "__main__":
    run()
