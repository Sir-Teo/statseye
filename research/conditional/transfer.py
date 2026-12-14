"""W183. Earlier lead and sparse prior-season checks of the fixed update."""

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import CACHE, STATS, mass
from research.calibration.props import inputs as history
from research.combinations.source import write
from research.edge.models import week_start
from research.lateprops.grade import paired
from research.lateprops.quotes import decision, inputs
from research.possessions.market import tail
from research.prior.archive import ROOT as W3
from research.prior.evaluate import panel

from .forecast import HERE, ROOT, recover, snapshot, surface


def fixed(d, p):
    q = d["midpoint"]
    return {
        k: q + 0.1 * np.nan_to_num(v - q)
        for k, v in dict(
            W24=d["W24"], cross=p["normal_cross"], sibling=p["normal_sibling"], all=p["normal_all"]
        ).items()
    }


def grade(d, p, counts, mask):
    models = dict(midpoint=d["midpoint"], **fixed(d, p))
    pairs = [(k, "midpoint") for k in models if k != "midpoint"] + [
        ("all", k) for k in ("W24", "cross", "sibling")
    ]
    result = dict(
        n=int(mask.sum()), related={k: int(((v > 0) & mask).sum()) for k, v in counts.items()}
    )
    for name, y in [("payout", d["paid"]), ("conditional", d["actual"])]:
        ok = mask & np.isfinite(y)
        loss = {k: (v[ok] - y[ok]) ** 2 for k, v in models.items()}
        result[name] = dict(
            n=int(ok.sum()),
            missing=int(mask.sum() - ok.sum()),
            mse={k: v.mean() for k, v in loss.items()},
            tests=paired({k: d[k][ok] for k in ("cut", "event")}, loss, pairs),
        )
    return result


def prior(s):
    a = panel()
    align, pin = history()
    lookup = {k: i for i, k in enumerate(zip(align["event"], align["pid"], strict=True))}
    ix = np.array([lookup[k] for k in zip(a["event"], a["pid"], strict=True)])
    np.testing.assert_array_equal(a["cut"], align["cut"][ix])
    prior = np.full(len(ix), np.nan)
    for j, k in enumerate(STATS, 1):
        use = a["stat"] == k
        if not use.any():
            continue
        prior[use] = tail(mass(CACHE, pin, k)[ix[use]], a["threshold"][use])
        good = use & (align["y"][ix, 0] > 0)
        np.testing.assert_array_equal(a["y"][good], align["y"][ix[good], j] >= a["threshold"][good])
    require(np.isfinite(prior).all(), "missing prior-season probability")
    a.update(W24=prior, known=np.ones(len(ix), bool), actual=a["y"], t30=a["cut"])
    tight = a["width"] <= 0.01000001
    idx = np.flatnonzero(tight)
    d = {k: v[idx] for k, v in a.items()}
    d["index"] = idx
    price = np.where(a["width"] <= 0.050000001, a["midpoint"], np.nan)
    noise = np.maximum(1, a["width"] * 100) ** 2 * (1 + a["age"] / 60)
    p, counts, _ = recover(d, a, price, noise, s)
    np.testing.assert_array_equal(p["normal_sibling"], d["W24"])
    mask = week_start(d["cut"]) >= a["cut"].min() + 21 * 86400
    require(len(idx) == 1225 and mask.sum() == 1213, "W3 population mismatch")
    return dict(
        prior=grade(d, p, counts, np.ones(len(idx), bool)), warmed=grade(d, p, counts, mask)
    )


def earlier(tab, a):
    # Align the T-40..T-30 grid to the six-bar reader's ten-minute offset.
    b = a["bars"][tab["i"], tab["j"]]
    d, _ = decision(dict(a, cut=a["cut"] - 600), dict(tab, t30=tab["t30"] - 600), b, 20)
    d["t30"] = d["cut"]
    q, var = snapshot(b, 20)
    np.testing.assert_array_equal(d["midpoint"], q[d["index"]])
    return d, q, var


def run():
    tab, a, _ = inputs()
    s = surface()
    results = prior(s)
    d, q, var = earlier(tab, a)
    p, counts, _ = recover(d, tab, q, var, s)
    results["recent"] = grade(d, p, counts, np.ones(len(q[d["index"]]), bool))
    write(
        ROOT / "transfer.json",
        dict(
            plan=checksum(HERE / "validation.md"),
            market=checksum(HERE / "market.json"),
            w3=checksum(W3 / "prices.json"),
            results=results,
        ),
    )
    for k, v in results.items():
        print(k, v["n"], v["related"], v["payout"]["mse"])


if __name__ == "__main__":
    run()
