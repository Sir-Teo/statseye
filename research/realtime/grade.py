"""W313–315. Matched forecast losses, quote coverage and delayed paper debits."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee, intents
from research.lateprops.grade import paired

from .acquire import HERE, ROOT
from .archive import DELAYS, METHOD, WINDOWS, panel, prefix_arg


def forecasts(prefix=""):
    path = ROOT / (prefix + "prob.npz")
    ref = json.loads((HERE / (prefix + "model.json")).read_text())
    require(
        checksum(path) == ref["file"]
        and checksum(HERE / (prefix + "archive.json")) == ref["archive"],
        "forecast drift",
    )
    with np.load(path) as f:
        return dict(f)


def revise(p, midpoint, w):
    return np.clip(midpoint + np.clip(w * (p - midpoint), -0.08, 0.08), 0, 1)


def losses(p, y):
    require(np.isfinite(p).all() and ((0 <= p) & (p <= 1)).all(), "invalid forecast")
    return (p - y) ** 2, -np.log(np.maximum(np.where(y, p, 1 - p), 1e-6))


def accuracy(frame, pred, y, base, infer):
    result = {}
    scores = {k: losses(p, y) for k, p in pred.items()}
    for idx, name in enumerate(("brier", "log")):
        loss = {k: v[idx] for k, v in scores.items()}
        contrasts = [(k, base) for k in loss if k != base]
        if "context" in loss and base != "score":
            contrasts.append(("context", "score"))
        result[name] = dict(
            means={k: v.mean() for k, v in loss.items()},
            tests=paired(frame, loss, contrasts) if infer else {},
        )
    return result


def execution(q, ids, prob):
    index = q["index"][ids]
    minute = q["minute"][ids]
    require(len(set(index)) == len(ids), "repeat game in delay")
    ask = q["book"][index, minute, 0, :2]
    take, side, edge = intents(prob, ask, np.ones(len(ids), bool))
    limit = ask[np.arange(len(ids)), side]
    y = q["paid"][index]
    paid = np.where(side, 1 - y, y)
    stats = {}
    for h in (1, 3, 5):
        valid = minute + h < q["book"].shape[1]
        path = q["book"][index, np.minimum(minute + h, q["book"].shape[1] - 1), 0]
        price = path[np.arange(len(ids)), side]
        live = valid & (q["open" + str(h)][ids] == 1)
        present = live & np.isfinite(price)
        possible = present & (price <= limit + 1e-9)
        ok = take & possible & (path[:, 2] > 0)
        net = paid[ok] - price[ok] - fee(price[ok])
        debit = np.ceil((price[ok] + 0.07 * price[ok] * (1 - price[ok])) * 100 - 1e-9) / 100
        np.testing.assert_allclose(net, paid[ok] - debit, atol=1e-12)
        stats[str(h)] = dict(
            signals=int(take.sum()),
            inactive_or_late=int((take & ~live).sum()),
            missing=int((take & live & ~present).sum()),
            worse=int((take & present & ~possible).sum()),
            no_volume=int((take & possible & ~ok).sum()),
            matches=len(net),
            yes=int((ok & (side == 0)).sum()),
            gross=float((paid[ok] - price[ok]).sum()),
            fees=float(fee(price[ok]).sum()),
            net=float(net.sum()),
            without_best=float(net.sum() - net.max()) if len(net) else None,
        )
    return stats


def evaluate(q, p, lag, window, prefix=""):
    rows = np.flatnonzero((q["lag"] == lag) & (q["window"] == window))
    i = q["index"]
    a = q["book"][i, q["minute"]]
    width = a[:, 0, :2].sum(1) - 1
    mid = (1 + a[:, 0, 0] - a[:, 0, 1]) / 2
    other = (1 - a[:, 1, 0] + a[:, 1, 1]) / 2
    home = np.isfinite(mid)
    both = home & np.isfinite(other)
    clean = ~np.isin(
        q["event"][i],
        list(
            json.loads((HERE / (prefix + "archive.json")).read_text())["summary"]["discrepancies"]
        ),
    )
    result = dict(
        scheduled=len(q["event"]),
        observed=len(rows),
        expired=int(q["expired"][rows].sum()),
        median_age=float(np.median(q["age"][rows])),
        median_clock=float(np.median(q["seconds"][rows])),
        missing_side=int((q["side"][rows] == 0).sum()),
    )
    primary = lag == 5 and window == 120
    samples = dict(
        observed=np.ones(len(i), bool),
        book=home,
        tight=home & (width <= 0.010000001),
        paired=both,
        clean=home & clean & (q["expired"] == 0),
    )
    if prefix:
        del samples["paired"]
        if primary:
            # January 1, 2026 at midnight Eastern.
            before = q["tip"][i] < 1767243600
            for k in ("book", "tight"):
                samples[k + "_before"] = samples[k] & before
                samples[k + "_after"] = samples[k] & ~before
    # Never drop a game from the core comparison because the optional
    # retrospective vendor estimate was absent.
    if not np.isfinite(q["espn"][rows]).all():
        for name in ("observed", "book", "tight"):
            mask = samples[name] & np.isfinite(q["espn"])
            if mask[rows].any():
                samples[name + "_vendor"] = mask
    panels = {}
    for name, mask in samples.items():
        ix = rows[mask[rows]]
        games = i[ix]
        require(len(ix) > 0 and len(set(games)) == len(ix), "empty or repeated cohort")
        frame = dict(event=q["event"][games], cut=q["tip"][games] + 60 * q["minute"][ix])
        pred = {k: v[ix] for k, v in p.items()}
        if np.isfinite(q["espn"][ix]).all():
            pred["espn"] = q["espn"][ix]
        strategies = {}
        if not name.startswith("observed"):
            pred["market"] = mid[ix]
            for k, w in (("quarter", 0.25), ("full", 1.0)):
                pred[k] = strategies[k] = revise(pred["context"], mid[ix], w)
        if name == "paired":
            pred["away"] = other[ix]
            for k, w in (("away_quarter", 0.25), ("away_full", 1.0)):
                pred[k] = strategies[k] = revise(pred["away"], mid[ix], w)
        base = "score" if name.startswith("observed") else "market"
        r = dict(
            n=len(ix),
            expired=int(q["expired"][ix].sum()),
            **accuracy(frame, pred, q["paid"][games], base, primary and "_" not in name),
        )
        if name == "paired":
            r.update(
                average_gap=abs(mid[ix] - other[ix]).mean(),
                different=int((abs(mid[ix] - other[ix]) > 1e-9).sum()),
                mean_width=width[ix].mean(),
            )
        if name not in ("observed", "clean") and not name.endswith("_vendor"):
            r["execution"] = {k: execution(q, ix, v) for k, v in strategies.items()}
            if primary and "_" not in name:
                r["passed"] = {
                    k: all(
                        r[m]["tests"][k + "_vs_market"][u]["interval"][1] < 0
                        for m in ("brier", "log")
                        for u in ("game", "week")
                    )
                    and all(t["net"] > 0 and t["without_best"] > 0 for t in v.values())
                    for k, v in r["execution"].items()
                }
        panels[name] = r
    if prefix and primary:
        for k in ("book", "tight"):
            for strategy in panels[k]["passed"]:
                panels[k]["passed"][strategy] &= all(
                    scores[strategy] < scores["market"]
                    for part in ("_before", "_after")
                    for metric in ("brier", "log")
                    for scores in (panels[k + part][metric]["means"],)
                )
    return dict(**result, panels=panels)


def run(prefix=""):
    q = panel(prefix)
    p = forecasts(prefix)
    out = {}
    for lag in DELAYS:
        for w in WINDOWS:
            r = evaluate(q, p, lag, w, prefix)
            out[f"{lag}_{w}"] = r
            f = r["panels"]["book"]
            print(
                lag,
                w,
                f["n"],
                {k: round(float(v), 6) for k, v in f["brier"]["means"].items()},
                f.get("passed", ""),
                flush=True,
            )
    write(
        ROOT / (prefix + "grade.json"),
        dict(method=METHOD, model=checksum(HERE / (prefix + "model.json")), results=out),
    )


if __name__ == "__main__":
    run(prefix_arg())
