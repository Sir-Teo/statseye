"""Evaluate pregame forecasts and re-run the W6 winner exchange comparison."""

import json

import numpy as np
from scipy.special import ndtr

from research.arena.data import checksum, require
from research.arena.metrics import binary, intervals, losses
from research.tight.analysis import fresh_cent
from research.winners.evaluate import compare, expanding, join, models, simulate

from .data import HERE, P6, ROOT, W6, inputs, save
from .fit import DAY, forecast


def games(g, p, mask, x):
    year, t, margin, line = [g[k][mask] for k in ("year", "cut", "margin", "spread")]
    y = margin > 0
    valid = np.isfinite(line)
    scores = {}
    brier = {}
    logs = {}
    distances = {}
    for k, v in p.items():
        m = v[mask]
        proba = ndtr(m / 13)
        distances[k] = np.abs(m[valid] - line[valid])
        scores[k] = dict(
            binary(proba, y), margin_mae=np.mean(np.abs(m - margin)), spread_mae=distances[k].mean()
        )
        brier[k] = (proba - y) ** 2
        logs[k] = losses(proba, y)
    names = ["simple", "impact", "full", "delayed"]

    def paired(values):
        return intervals(year, t, values["lagged"], {k: values[k] for k in names})

    return dict(
        n=len(y),
        coverage=int(np.isfinite(x[mask, 0]).sum()),
        spreads=int(valid.sum()),
        scores=scores,
        brier=paired(brier),
        log_loss=paired(logs),
        spread=intervals(
            year[valid], t[valid], distances["lagged"], {k: distances[k] for k in names}
        ),
        sports=intervals(year, t, brier["W2"], {"sports": brier["sports"]}),
    )


def audit(data, p, x):
    g, f, projected, boxes, overlaps, n = data
    end = int(np.datetime64("2026-01-12T00:00:00", "s").astype(int))
    prior = g["cut"] <= end
    pending = (g["ready"] > end) & np.isfinite(g["ready"])
    prices = (g["release"] > end) & np.isfinite(g["release"])
    z = dict(
        g,
        margin=np.where(pending, -g["margin"], g["margin"]),
        spread=np.where(prices, 12 - g["spread"], g["spread"]),
    )
    altered = {i: v for i, v in projected.items() if prior[i]}
    b = {i: v for i, v in boxes.items() if not pending[i]}
    o = {i: v for i, v in overlaps.items() if not pending[i]}
    counter, features = forecast(z, f, altered, b, o, n)
    require(np.array_equal(features[prior], x[prior], equal_nan=True), "future player data")
    for k in p:
        require(np.array_equal(counter[k][prior], p[k][prior], equal_nan=True), "future labels")
    changed = int(np.sum((~prior) & np.isfinite(p["full"]) & (p["full"] != counter["full"])))
    require(changed > 0 and (prior & pending).any(), "ineffective intervention")
    return dict(
        utc=end,
        scored=int((prior & (g["year"] >= 2025)).sum()),
        pending=int((prior & pending).sum()),
        removed_boxes=len(boxes) - len(b),
        removed_overlaps=len(overlaps) - len(o),
        altered_spreads=int(prices.sum()),
        later_changes=changed,
    )


def market(g, f, p):
    pin = json.loads((W6 / "archive.json").read_text())["quotes"]
    require(checksum(P6 / "quotes.npz") == pin, "quote drift")
    d, signals = join(dict(np.load(P6 / "quotes.npz")), g, dict(f, **p))
    prev = models(d, signals)
    q = prev["midpoint"]
    aux = [
        "W1",
        "combined",
        "result_filter",
        "prices",
        "combined_prices",
        "spread_filter",
        "spread_ridge",
        "ensemble",
    ]
    x = np.column_stack([signals[k] - q for k in aux] + [signals["full"] - signals["lagged"]])
    pred = dict(
        midpoint=q,
        aux=prev["aux"],
        fixed=q + 0.1 * (signals["full"] - q),
        expanded=expanding(d["cut"], d["ready"], d["y"], q, x),
    )
    use = np.isfinite(prev["aux"])
    with np.load(P6 / "predictions.npz") as saved:
        expected = json.loads((W6 / "evaluation.json").read_text())["forecasts"]
        require(
            checksum(P6 / "predictions.npz") == expected
            and np.array_equal(saved["event"], d["event"][use])
            and np.array_equal(saved["aux"], prev["aux"][use]),
            "W6 mismatch",
        )
    masks = dict(
        all=use,
        tight=use & fresh_cent(*d["lead"][:, 2, 1:].T),
        prior=use & (d["year"] == 2026),
        partial=use & (d["year"] == 2027),
    )
    file = ROOT / "market.npz"
    np.savez(file, event=d["event"][use], cut=d["cut"][use], **{k: v[use] for k, v in pred.items()})
    return dict(
        predictions=checksum(file),
        quotes=pin,
        comparison={k: compare(d, pred, m) for k, m in masks.items()},
        execution={k: simulate(d, pred, m) for k, m in masks.items()},
    )


def run():
    g, f, projected, boxes, overlaps, n, counts, changed = inputs()
    data = g, f, projected, boxes, overlaps, n
    p, x = forecast(*data)
    check = audit(data, p, x)
    later, _ = forecast(*data, delay=2 * DAY)
    p["delayed"] = later["full"]
    ROOT.mkdir(parents=True, exist_ok=True)
    file = ROOT / "forecasts.npz"
    np.savez(file, event=g["event"], cut=g["cut"], x=x, **p)
    ready = np.isfinite(g["ready"])
    main = ready & (g["year"] >= 2025) & (g["year"] <= 2026)
    require(main.sum() == 2460, "missing games")
    masks = dict(primary=main, changed=main & changed, stable=main & ~changed)
    for y in (2025, 2026, 2027):
        masks[str(y)] = ready & (g["year"] == y)
    reports = {k: games(g, p, m, x) for k, m in masks.items()}
    save(
        "results",
        dict(
            plan=checksum(HERE / "plan.md"),
            predictions=checksum(file),
            audit=check,
            players=n,
            coverage=counts,
            reports=reports,
        ),
    )
    for k, v in reports.items():
        print(k, v["n"], {name: round(item["brier"], 6) for name, item in v["scores"].items()})
    result = market(g, f, p)
    save("market", result)
    for k, v in result["comparison"].items():
        print(k, v["n"], {name: round(item["brier"], 6) for name, item in v["scores"].items()})


if __name__ == "__main__":
    run()
