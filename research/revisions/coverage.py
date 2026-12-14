"""Check the effects of market availability and correlated teammate listings."""

import numpy as np

from research.arena.data import checksum
from research.arena.metrics import binary, intervals

from .archive import selections
from .evaluate import groups
from .models import PRIMARY, eligible, first, fixed, load, pos
from .select import HERE, save


def comparison(d, m, reference, updated):
    valid = m & np.isfinite(d["y"])
    y = d["y"][valid]
    n = len(y)
    events = np.unique(d["event"][valid])
    result = dict(lines=int(m.sum()), graded=n, games=len(events))
    if len(events) >= 3:
        a = reference[valid]
        b = updated[valid]
        result.update(
            reference=binary(a, y),
            updated=binary(b, y),
            change=intervals(
                d["year"][valid],
                d["ready"][valid] - 45000,
                (a - y) ** 2,
                dict(updated=(b - y) ** 2),
            )["pairs"]["updated"],
        )
    return result


def response(d, ids, m):
    mask = m & eligible(d, -5) & eligible(d, 0) & eligible(d, 5)
    valid = first(d["ticker"], d["ts"], m & eligible(d, 0))
    fresh = (d["age"][:, [pos(-5), pos(0), pos(5)]] == 0).all(axis=1)
    out = {}
    for key, use in (("three", mask), ("first", mask & valid), ("exact", mask & valid & fresh)):
        if not use.any():
            continue
        _, ix, g = np.unique(ids[use], return_index=True, return_inverse=True)
        sign = np.sign(d["delta"][use])

        def avg(v, g=g, sign=sign):
            return np.bincount(g, weights=v * sign) / np.bincount(g)

        q = d["mid"][use]
        pre = avg(q[:, pos(0)] - q[:, pos(-5)])
        post = avg(q[:, pos(5)] - q[:, pos(0)])
        t = d["ready"][use][ix] - 45000
        year = d["year"][use][ix]
        out[key] = dict(
            n=int(use.sum()),
            reports=len(ix),
            games=len(np.unique(d["event"][use])),
            paths=intervals(
                year, t, np.zeros(len(ix)), dict(before=pre, after=post, difference=post - pre)
            ),
        )
    return out


def run():
    d = load()
    _, rows = selections()
    ids = np.array([r["b"] for r in rows])
    masks = groups(d)
    for s in np.unique(d["stat"]):
        masks["expanded_" + s] = masks["expanded"] & (d["stat"] == s)
    result = dict(plan=checksum(HERE / "coverage.md"), checks={})
    q = d["mid"][:, pos(0)]
    p = fixed(d, q)[PRIMARY]
    for key, m in masks.items():
        use = first(d["ticker"], d["ts"], m)
        strict = use & eligible(d, 0, 0.01) & (d["age"][:, pos(0)] == 0)
        result["checks"][key] = dict(
            all=comparison(d, use, d["old"], d["new"]),
            unpriced=comparison(d, use & ~eligible(d), d["old"], d["new"]),
            priced=comparison(d, use & eligible(d), d["old"], d["new"]),
            correction=comparison(d, use & eligible(d), q, p),
            strict=comparison(d, strict, q, p),
            timing=response(d, ids, m),
        )
    save("sensitivity", result)


if __name__ == "__main__":
    run()
