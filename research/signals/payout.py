"""W98. Chronological combination payout tests with the observed trade as an input."""

import gzip
import hashlib
import json
from datetime import datetime

import numpy as np

from research.arena.data import checksum, require
from research.combinations.extend import eastern, selected
from research.combinations.later import schedule
from research.combinations.source import ROOT as RAW
from research.combinations.source import write
from research.linked.corrections import adjust
from research.linked.data import interval
from research.walkforward.clock import blocks

from .archive import HERE, PREV, ROOT, rows


def market_terms(keys):
    sources = [
        (RAW / "raw", json.loads((PREV / f"{name}.json").read_text())["raw"])
        for name in ("archive", "later")
    ]
    d1 = RAW.parent / "frontier"
    require(
        checksum(d1 / "archive.json")
        == json.loads((PREV.parent / "bridge/players.json").read_text())["archive"],
        "unverified metadata",
    )
    sources.append((d1 / "raw", json.loads((d1 / "archive.json").read_text())["raw"]))
    out = {}
    for folder, hashes in sources:
        for k, h in hashes.items():
            raw = gzip.decompress((folder / (k + ".gz")).read_bytes())
            require(hashlib.sha256(raw).hexdigest() == h, "metadata drift")
            for m in json.loads(raw).get("markets", []):
                key = m.get("ticker")
                if key not in keys:
                    continue
                require(m["status"] == "finalized" and m["settlement_ts"], "unsettled outcome")
                value = float(m["settlement_value_dollars"])
                opened, settled, updated = (
                    datetime.fromisoformat(m[name]).timestamp()
                    for name in ("open_time", "settlement_ts", "updated_time")
                )
                require(0 <= value <= 1 and settled > opened, "malformed market")
                old = out.setdefault(key, (opened, value, settled, updated))
                require(old[:3] == (opened, value, settled), "metadata conflict")
                out[key] = (opened, value, settled, max(updated, old[-1]))
    require(out.keys() == keys, "missing contract")
    return out


def setup():
    main, later, spec, bars = rows()
    d, index, _, _ = selected(True)
    games = schedule()
    tips = {k: int(d["cut"][i]) + 1800 for k, (i, j) in index.items()}
    tips.update({k: games[k.split("-")[1]]["tip"] for k in spec})
    trades = main + later
    keys = {k for r in trades for k, _ in r["legs"]}
    terms = market_terms(keys | {r["ticker"] for r in trades})
    require(max(r["cut"] for r in main) < min(r["cut"] for r in later), "date overlap")
    return trades, tips, terms, min(r["cut"] for r in later), spec, bars


def original():
    specs = {
        "grade": ("broad", lambda r: r["reports"]["W91"]["file"]),
        "transfer": ("transfer-rows", lambda r: r["file"]),
        "receipt": ("receipts", lambda r: r["file"]),
    }
    data = {}
    for k, (name, get) in specs.items():
        path = RAW / (name + ".json")
        require(
            checksum(path) == get(json.loads((PREV / f"{k}.json").read_text())),
            "prior forecast drift",
        )
        data[k] = json.loads(path.read_text())
    info = {v["id"]: v["information"] for v in data["transfer"]["0"]}
    main = [
        dict(v, information=info[v["id"]] if v["repeat"] else v["base"]) for v in data["grade"]["0"]
    ]
    both = main + data["receipt"]["current"]
    out = {v["id"]: v for v in both}
    require(len(out) == len(both) == 430, "historical overlap")
    return out


def panel(trades, tips, terms, split):
    forecasts = original()
    samples = []
    for r in trades:
        if r["id"] not in forecasts:
            continue
        f = forecasts[r["id"]]
        _, paid, settled, updated = terms[r["ticker"]]
        require(paid == r["paid"] == f["paid"] and r["yes"] == f["trade"], "trade mismatch")
        t = r["cut"]
        ready = max(settled, updated, max(tips[k] for k, _ in r["legs"]) + 43200)
        samples.append(
            dict(
                ticker=r["ticker"],
                date=eastern(t),
                cut=t + 120,
                ready=ready,
                later=t >= split,
                trade=f["trade"],
                information=f["information"],
                paid=paid,
                repeat=f["repeat"],
            )
        )
    require(len(samples) == len(forecasts), "missing trade")
    return {k: np.array([r[k] for r in samples]) for k in samples[0]}


def fit(d):
    cut, ready, p, y = [d[k] for k in ("cut", "ready", "trade", "paid")]
    gap = d["information"] - p
    weight = np.zeros(len(p))
    xx, xy = 1.0, 0.0
    for t, ix, past in blocks(cut, ready):
        if len(past):
            require(ready[past].max() <= t, "unreleased")
            xx += gap[past] @ gap[past]
            xy += gap[past] @ (y[past] - p[past])
        weight[ix] = np.clip(xy / xx, 0.0, 1.0)
    x = np.column_stack((0.5 - p, np.ones(len(p))))
    return dict(
        fixed=p + 0.25 * gap,
        convex=p + weight * gap,
        calibrated=adjust(x, cut, ready, p, y, floor=0),
        augmented=adjust(np.column_stack((x, gap)), cut, ready, p, y, floor=0),
    ), weight


def paired(date, loss, arms, family):
    day, ix = np.unique(date, return_inverse=True)
    m = len(day)
    rng = np.random.default_rng(20261214)
    counts = rng.multinomial(m, np.full(m, 1 / m), size=20000)
    out = {}
    for name, ref in arms:
        a, b = loss[name], loss[ref]
        keep = np.isfinite(a)
        require(keep.any() and np.array_equal(keep, np.isfinite(b)), "unpaired observations")
        n = np.bincount(ix, weights=keep)
        total = counts @ n
        require((total > 0).all(), "empty sample")
        diff = np.where(keep, a - b, 0.0)
        sums = np.bincount(ix, weights=diff)
        out[name + "_vs_" + ref] = dict(
            n=int(keep.sum()),
            dates=int((n > 0).sum()),
            delta=float(diff[keep].mean()),
            interval=interval((counts @ sums) / total, family),
        )
    return out


def run():
    d = panel(*setup()[:4])
    pred, w = fit(d)
    pivot = np.median(d["cut"])
    early = d["cut"] <= pivot
    alt, _ = fit(dict(d, paid=np.where(d["ready"] > pivot, 1 - d["paid"], d["paid"])))
    for k in pred:
        require(np.array_equal(pred[k][early], alt[k][early]), "future feedback")
    late, _ = fit(dict(d, ready=d["ready"] + 48 * 3600))
    loss = {
        k: (p - d["paid"]) ** 2
        for k, p in dict(trade=d["trade"], information=d["information"], **pred).items()
    }
    main = ~d["later"]
    paired_scores = paired(
        d["date"][main],
        {k: v[main] for k, v in loss.items()},
        [(k, "trade") for k in pred] + [("augmented", "calibrated")],
        5,
    )
    by_group = {}
    for name, mask in (("main", main), ("repeat", main & d["repeat"]), ("later", ~main)):
        by_group[name] = dict(
            n=int(mask.sum()),
            dates=len(set(d["date"][mask])),
            mse={k: float(v[mask].mean()) for k, v in loss.items()},
            mean_weight=float(w[mask].mean()),
            delayed={k: float(np.mean((p[mask] - d["paid"][mask]) ** 2)) for k, p in late.items()},
        )
    ROOT.mkdir(exist_ok=True, parents=True)
    path = ROOT / "payout.npz"
    np.savez(path, **d, **pred, weight=w)
    write(
        ROOT / "payout.json",
        dict(
            file=checksum(path),
            plan=checksum(HERE / "plan.md"),
            results=by_group,
            paired=paired_scores,
            audit=dict(
                early=int(early.sum()),
                changed={k: int((v != alt[k]).sum()) for k, v in pred.items()},
            ),
        ),
    )
    print(by_group, paired_scores)


if __name__ == "__main__":
    run()
