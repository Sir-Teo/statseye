"""Forecast and grade winner markets in as-of order, with no same-event close."""

import json

import numpy as np
from scipy.special import ndtr

from research.arena.data import checksum, require
from research.arena.metrics import binary, intervals, losses
from research.dynamic.market import execution
from research.execution.attribution import carried
from research.tight.analysis import fresh_cent
from research.walkforward.clock import blocks
from research.walkforward.longrun import sample

from .archive import ROOT


def expanding(cut, ready, y, q, x, warmup=100):
    require(np.isfinite(x).all() and np.isfinite(q).all(), "invalid predictor")
    gram = 10 * np.eye(x.shape[1])
    rhs = np.zeros(x.shape[1])
    out = np.full(len(q), np.nan)
    n = 0
    for _, rows, added in blocks(cut, ready):
        if len(added):
            z = x[added]
            gram += z.T @ z
            rhs += z.T @ (y[added] - q[added])
            n += len(added)
        if n >= warmup:
            shift = x[rows] @ np.linalg.solve(gram, rhs)
            out[rows] = np.clip(q[rows] + np.clip(shift, -0.08, 0.08), 0.01, 0.99)
    return out


def models(d, p):
    q = d["lead"][:, 2, 0]
    changes = np.nan_to_num(q[:, None] - d["lead"][:, :2, 0])
    sports = np.column_stack([p[k] - q for k in ("W1", "combined", "result_filter")])
    aux = np.column_stack(
        [sports]
        + [
            p[k] - q
            for k in ("prices", "combined_prices", "spread_filter", "spread_ridge", "ensemble")
        ]
    )
    extended = np.column_stack([aux, q - 0.5, changes])
    out = dict(
        midpoint=q,
        fixed_sports=q + 0.1 * (p["combined"] - q),
        fixed_ensemble=q + 0.1 * (p["ensemble"] - q),
    )
    for k, x in (("sports", sports), ("aux", aux), ("extended", extended)):
        out[k] = expanding(d["cut"], d["ready"], d["y"], q, x)
    return out


def compare(d, p, mask):
    y = d["y"][mask]
    year = d["year"][mask]
    cut = d["cut"][mask]
    scores = {k: binary(v[mask], y) for k, v in p.items()}

    def pairs(metric):
        values = {k: metric(v[mask], y) for k, v in p.items()}
        return intervals(year, cut, values.pop("midpoint"), values)

    return dict(
        n=len(y), scores=scores, brier=pairs(lambda a, b: (a - b) ** 2), log_loss=pairs(losses)
    )


def markouts(d, p, mask):
    later = d["lead"][:, 3, 0]
    use = mask & np.isfinite(later)
    q = p["midpoint"][use]
    move = later[use] - q
    table = {}
    for k, v in p.items():
        correction = v[use] - q
        active = (np.abs(move) > 1e-9) & (np.abs(correction) > 1e-9)
        direction = (
            np.mean(np.sign(move[active]) == np.sign(correction[active])) if active.any() else None
        )
        table[k] = dict(
            mse=np.mean((correction - move) ** 2),
            direction=direction,
            decisions=int(active.sum()),
            signed_move=np.mean(np.sign(correction) * move),
        )
    return dict(n=int(use.sum()), models=table)


def simulate(d, p, mask):
    q, w, age = d["lead"][:, 2].T
    asks = np.column_stack((q + w / 2, 1 - q + w / 2))
    ix = np.flatnonzero(mask & np.isfinite(d["paid"]))
    paths = []
    for s in range(2):
        o = dict(seen=d["seen"], limit=asks[:, s], age=age, close=d["prices"][:, :, s])
        paths.append(np.column_stack([carried(o, j) for j in (0, 2, 4)]))
    result = {}
    for name, future in (("exact", d["prices"][:, [0, 2, 4]]), ("carry", np.stack(paths, axis=2))):
        tables = execution(d, p, np.zeros(len(q)), ix, asks, future, d["paid"][ix])
        for values in tables.values():
            for v in values.values():
                for key in ("weeks", "later_n", "later_net_per_contract"):
                    v.pop(key, None)
        result[name] = tables
    return result


def join(raw, g, forecasts):
    mapping = {k: i for i, k in enumerate(g["event"])}
    require(
        len(np.unique(raw["event"])) == len(raw["event"])
        and np.array_equal(g["event"], forecasts["event"]),
        "event mismatch",
    )
    ix = np.array([mapping[k] for k in raw["event"]])
    require(all(np.array_equal(g[k][ix], raw[k]) for k in ("cut", "year")), "time mismatch")
    y = (g["margin"][ix] > 0).astype(float)
    paid = raw["paid"]
    require(
        np.isfinite(g["margin"][ix]).all() and np.all((paid == y) | np.isnan(paid)),
        "wrong settlement",
    )
    eligible = np.isfinite(raw["lead"][:, 2, 0])
    require(np.all(raw["opened"] <= raw["cut"]), "late quote")
    d = {k: v[eligible] for k, v in raw.items()}
    d.update(y=y[eligible], ready=g["ready"][ix[eligible]])
    p = {k: ndtr(v[ix[eligible]] / 13) for k, v in forecasts.items() if k != "event"}
    return d, p


def run():
    archive = json.loads((ROOT / "archive.json").read_text())
    strength = json.loads((ROOT / "strength.json").read_text())
    require(
        archive["quotes"] == checksum(ROOT / "quotes.npz")
        and strength["file"] == checksum(ROOT / "strength.npz"),
        "input drift",
    )
    raw = dict(np.load(ROOT / "quotes.npz"))
    g = sample()
    d, p = join(raw, g, dict(np.load(ROOT / "strength.npz")))
    pred = models(d, p)
    use = np.isfinite(pred["aux"])
    require(all(np.isfinite(a[use]).all() for a in pred.values()), "unequal panel")
    # Freeze the scored probabilities, independent of T-5 marks and delayed orders.
    file = ROOT / "predictions.npz"
    np.savez(file, event=d["event"][use], cut=d["cut"][use], **{k: v[use] for k, v in pred.items()})
    masks = dict(all=use, tight=use & fresh_cent(*d["lead"][:, 2, 1:].T))
    coverage = {}
    for year in (2025, 2026, 2027):
        yr = d["year"] == year
        coverage[str(year)] = dict(
            schedule=int(np.sum((g["year"] == year) & np.isfinite(g["ready"]))),
            contracts=int(np.sum(raw["year"] == year)),
            priced=int(yr.sum()),
            graded=int((use & yr).sum()),
            tight=int((masks["tight"] & yr).sum()),
            unsettled=int((yr & ~np.isfinite(d["paid"])).sum()),
        )
        if (use & yr).any():
            masks[str(year)] = use & yr
    result = dict(
        coverage=coverage,
        forecasts=checksum(file),
        prices=archive["quotes"],
        strength=strength["file"],
        standalone=compare(d, dict(p, midpoint=pred["midpoint"]), use),
        comparison={k: compare(d, pred, m) for k, m in masks.items()},
        markouts={k: markouts(d, pred, m) for k, m in masks.items()},
        execution={k: simulate(d, pred, m) for k, m in masks.items()},
    )
    (ROOT / "evaluation.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    print(coverage)
    for k, r in result["comparison"].items():
        print(k, r["n"], {s: round(v["brier"], 6) for s, v in r["scores"].items()})


if __name__ == "__main__":
    run()
