"""W115. Fit on other competitions with longer rating embargoes."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.fixtures.tennis import blocks, describe
from research.linked.data import subset
from research.trust.transfer import load, price

from .archive import HERE, ROOT
from .challenge import football
from .cross import apply, lean
from .increment import predict
from .reference import provider


def exclude(d, days):
    p = lean(d["provider"])
    x = (lean(d["rating"]) - lean(d["market"]))[:, None]
    t = d["tip"] - 1800
    y = lean(d["close"])
    delta = np.empty(len(y))
    for league in sorted(set(d["league"])):
        test = d["league"] == league
        ready = np.where(test, np.inf, t + days * 86400)
        f = predict(x, t, ready, p, y)
        alt = predict(x, t, ready, p, np.where(test, -y, y))
        np.testing.assert_array_equal(f[test], alt[test])
        delta[test] = f[test] - p[test]
    return apply(d["provider"], delta)


def run():
    raw = load()
    raw["provider"] = provider(raw)
    d = subset(raw, ~raw["source"])
    d.update(market=price(d["Avg"]), close=price(d["AvgC"]), target=np.eye(3)[d["y"]])
    models = {}
    for days in (7, 28):
        d["rating"] = np.full_like(d["market"], np.nan)
        for k in sorted(set(d["league"])):
            mask = d["league"] == k
            d["rating"][mask] = football(subset(d, mask), str(k), days * 24 - 12.5)
        q = subset(d, d["year"] >= 2024)
        models[days] = exclude(q, days)
    out = {}
    for year in range(2024, 2028):
        mask = q["year"] == year
        groups = q["league"][mask]
        require(len(set(groups)) == 17, "division coverage")
        g, w = blocks(q["tip"][mask] - 1800)
        reports = {}
        for key in ("close", "target"):
            y = q[key][mask]
            base = 0.5 * ((q["provider"][mask] - y) ** 2).sum(1)
            change = {k: 0.5 * ((p[mask] - y) ** 2).sum(1) - base for k, p in models.items()}
            gain = [change[7][groups == s].mean() for s in sorted(set(groups))]
            reports[key] = dict(
                **describe(change[7], g, w, 8),
                better=int((np.array(gain) < 0).sum()),
                base=float(base.mean()),
                stress=float(change[28].mean()),
            )
        out[str(year)] = reports
        print(year, reports, flush=True)
    write(
        ROOT / "embargo.json",
        dict(
            reference=checksum(HERE / "increment.json"),
            plan=checksum(HERE / "embargo.md"),
            results=out,
        ),
    )


if __name__ == "__main__":
    run()
