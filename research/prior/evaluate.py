"""Transfer W2 onto the complete prior-season sample, with separate diagnostic widths."""

import json
import os
from collections import Counter

import numpy as np

from research.arena.data import checksum, require
from research.dynamic.market import execution, game_tests, nested, price_models
from research.dynamic.state import DAY
from research.dynamic.stress import scenarios
from research.edge.models import week_start
from research.tight.analysis import paired

from .archive import HERE, ROOT, Cache, markets

FORECAST = "5f295c4f737b0e2fab8154a8d10e6129e41cd65034e1b751a897fedec59b79da"


def panel():
    pins = json.loads((HERE / "selection.json").read_text())
    require(
        checksum(HERE / "plan.md") == pins["plan"]
        and checksum(ROOT / "selected.json") == pins["strikes"],
        "selection changed",
    )
    candles = json.loads((ROOT / "prices.json").read_text())
    n = pins["selected"]
    require(
        candles["received"] == n and len(json.loads((ROOT / "hashes.json").read_text())) == n,
        "incomplete collection",
    )
    rows = sorted(candles["prices"], key=lambda r: (r["cut"], r["ticker"]))
    d = {k: np.array([r[k] for r in rows], dtype=float if k == "future" else None) for k in rows[0]}
    require(
        len(set(d["ticker"])) == len(rows) and np.all((d["age"] >= 0) & (d["age"] <= 120)),
        "invalid quotes",
    )
    require(checksum(ROOT / "forecasts.npz") == FORECAST, "forecast drift")
    with np.load(ROOT / "forecasts.npz") as f:
        lookup = {k: i for i, k in enumerate(f["ticker"])}
        selected = json.loads((ROOT / "selected.json").read_text())
        indices = np.array([lookup[k] for k in d["ticker"]])
        require(
            all(
                all(r[k] == v for k, v in selected[i].items())
                for r, i in zip(rows, indices, strict=True)
            ),
            "wrong game or strike",
        )
        for k in ("ind", "own", "y", "flags"):
            d[k] = f[k][indices]
    transfer = json.loads((HERE / "rotation.json").read_text())
    require(
        checksum(HERE / "extension.md") == transfer["plan"]
        and checksum(ROOT / "rotation.npz") == transfer["forecast"],
        "W4 transfer drift",
    )
    with np.load(ROOT / "rotation.npz") as aux:
        require(np.array_equal(aux["ticker"][indices], d["ticker"]), "W4 alignment")
        d["rotation"] = aux["p"][indices]
    cache = Cache(ROOT / "metadata")
    paid = {}
    for m in markets(cache):
        if (
            m["ticker"] in lookup
            and m.get("status") == "finalized"
            and m.get("settlement_value_dollars") is not None
        ):
            require(m["ticker"] not in paid, "duplicate payout")
            paid[m["ticker"]] = float(m["settlement_value_dollars"])
    require(
        json.loads((ROOT / "metadata.json").read_text()) == cache.hashes
        and checksum(ROOT / "metadata.json") == pins["metadata"],
        "metadata changed",
    )
    d["paid"] = np.array([paid.get(k, np.nan) for k in d["ticker"]])
    d["news"] = np.zeros((len(rows), 3))
    return d


def compare(d):
    t, y, q = d["cut"], d["y"], d["midpoint"]
    w = d["width"]
    tight = w <= 0.01 + 1e-10
    outer = week_start(t) >= t.min() + 21 * DAY
    probs, log = price_models(d, np.full(len(t), np.nan), d["ind"], d["flags"])
    asks = np.column_stack((q + w / 2, 1 - q + w / 2))
    select, trade, extra, choices = nested(d, probs, asks, d["future"], tight, outer)
    probs.update(nested_accuracy=select, nested_cost=trade)
    if "rotation" in d:
        additional, _ = price_models(d, np.full(len(t), np.nan), d["rotation"], d["flags"])
        probs["W4_lag"] = additional["dynamic_lag"]
    valid = outer & np.isfinite(y)
    b = valid & tight
    paid = d["paid"]
    ix = np.flatnonzero(outer & tight & np.isfinite(paid))
    require(np.all((paid[ix] >= 0) & (paid[ix] <= 1)) and np.any(b), "invalid coverage")
    result = dict(
        total=len(t),
        timeline=[int(t.min()), int(t.max())],
        by_stat=Counter(d["stat"].tolist()),
        games=len(set(d["event"])),
        tight=int(tight.sum()),
        eligible=len(ix),
        missing_payout=int((outer & tight & ~np.isfinite(paid)).sum()),
        dnp=int((~np.isfinite(y[ix])).sum()),
        settlement_disagreements=int((b & np.isfinite(paid) & (abs(paid - y) > 1e-8)).sum()),
        execution=execution(d, probs, extra, ix, asks, d["future"], paid[ix]),
        stress=scenarios(d["event"][ix], trade[ix], extra[ix], asks[ix], d["future"][ix], paid[ix]),
        choices=choices,
        trace=log,
        scores={},
    )
    probs.update(sports_old=d["own"], sports_new=d["ind"])
    if "rotation" in d:
        probs["W4_sports"] = d["rotation"]
    for name, m in (("tight", b), ("all", valid), ("five_cents", valid & (w <= 0.05 + 1e-10))):
        result["scores"][name] = paired(
            d["event"][m], t[m], y[m], {k: v[m] for k, v in probs.items()}, detail=True
        )
    result["comparisons"] = game_tests(d, b, probs)
    return result, probs, extra


def run():
    os.environ["STATSEYE_OFFLINE"] = "1"
    d = panel()
    report, probs, extra = compare(d)
    np.savez(ROOT / "market.npz", ticker=d["ticker"], extra=extra, **probs)
    report["evidence"] = {
        k: checksum(ROOT / k)
        for k in (
            "selection.json",
            "prices.json",
            "hashes.json",
            "forecasts.npz",
            "rotation.npz",
            "market.npz",
        )
    }
    (ROOT / "results.json").write_text(
        json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    print(report["scores"]["tight"]["brier"])
    print([v["net"] for v in report["execution"]["nested_cost"].values()])


if __name__ == "__main__":
    run()
