"""F2. A proxy label can only be used for already completed training games."""

import json
import os

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import intervals
from research.frontier.robustness import predict
from research.race.holdout import candles
from research.race.models import BUNDLE, LIVE, training
from statseye import Ledger
from statseye.core import instant
from statseye.nba import scope
from statseye.nba_feeds import SOURCE

from .analysis import fresh_cent, paired
from .fetch import HERE, ROOT, previous
from .live import run as live_report

PLAN = "e0eac861cd4562e0886b92e9f4debe8519c9803c81181b4c429c0c64cff66e6c"


def designs(q, p, w, age):
    x = np.column_stack((q - 0.5, w, age, (q - 0.5) * w))
    z = np.column_stack((x, p - q, (p - q) * w, (p - q) * age))
    return dict(quote=x, player=z, outcome=z, blend=z)


def estimate(x, residual):
    center = x.mean(0)
    scale = np.maximum(1e-7, x.std(0))
    z = (x - center) / scale
    beta = (
        np.linalg.solve(z.T @ z + 1000 * np.eye(x.shape[1]), z.T @ (residual - residual.mean()))
        / scale
    )
    return [float(residual.mean() - center @ beta), *beta.tolist()]


def predict_price(coef, q, x):
    shift = np.clip(coef[0] + x @ np.array(coef[1:]), -0.02, 0.02)
    return np.clip(q + shift, 0.001, 0.999)


def train(x, q, y, cut, late, valid, start):
    tr = valid & (cut + 45000 <= start)
    require(tr.any() and np.isfinite(late[tr]).all(), "unavailable training targets")
    models = {}
    for k, z in x.items():
        fraction = {"outcome": 1.0, "blend": 0.10}.get(k, 0.0)
        target = (1 - fraction) * late[tr] + fraction * y[tr]
        models[k] = estimate(z[tr], target - q[tr])
    return dict(
        start=int(start), last_release=int(max(cut[tr] + 45000)), n=int(tr.sum()), models=models
    )


def replay():
    d = previous()
    q, p, w, age, y, t = (d[k] for k in ("midpoint", "opportunity", "width", "age", "y", "cut"))
    x = designs(q, p, w, age)
    with np.load(ROOT / "history.npz") as a:
        require(np.array_equal(a["ticker"], d["ticker"]), "alignment")
        x["context"] = np.column_stack((x["player"], a["motion"], a["ladder"]))
    with np.load(ROOT / "later.npz") as a:
        require(np.array_equal(a["ticker"], d["ticker"]), "alignment")
        late = a["late"]
        good = (a["width"] <= 0.05 + 1e-12) & (a["age"] <= 120)
    valid = good & (w <= 0.05 + 1e-12) & (age <= 120)
    week = (t + 259200) // 604800
    out = {k: np.full(len(t), np.nan) for k in x}
    folds = []
    for v in np.unique(week):
        start = v * 604800 - 259200
        if start < t.min() + 21 * 86400:
            continue
        b = week == v
        fitted = train(x, q, y, t, late, valid, start)
        folds.append(fitted)
        for k, z in x.items():
            out[k][b] = predict_price(fitted["models"][k], q[b], z[b])
    out["midpoint"] = q
    test = np.isfinite(out["player"]) & fresh_cent(w, age)
    require(test.sum() == 5209, "changed test")
    results = {}
    for k, b in dict(
        main=test, balanced=test & (abs(q - 0.5) <= 0.05 + 1e-12), exact=test & (age == 0)
    ).items():
        r = paired(d["event"][b], t[b], y[b], {k: v[b] for k, v in out.items()}, detail=True)
        use = b & good
        r["tracking"] = dict(
            n=int(use.sum()),
            mse={k: float(np.mean((v[use] - late[use]) ** 2)) for k, v in out.items()},
        )
        scores = {key: (v[use] - late[use]) ** 2 for key, v in out.items()}
        r["tracking"]["matched_brier"] = {
            key: float(np.mean((v[use] - y[use]) ** 2)) for key, v in out.items()
        }
        r["tracking"]["weekly"] = {
            str(int(m)): {key: float(v[week[use] == m].mean()) for key, v in scores.items()}
            for m in np.unique(week[use])
        }
        r["tracking"]["vs_quote"] = intervals(
            np.full(int(use.sum()), 2027),
            t[use],
            scores["quote"],
            {key: scores[key] for key in ("player", "context", "blend")},
            relative=True,
        )
        r["tracking"]["sensitivity"] = {}
        with np.load(ROOT / "later.npz") as close:
            same = close["width"] <= 0.01 + 1e-12
            current = (close["age"] == 0) & (age == 0)
        for key, g in (("same", same), ("current", current), ("both", current & same)):
            ix = use & g
            r["tracking"]["sensitivity"][key] = dict(
                n=int(ix.sum()),
                mse={name: float(np.mean((v[ix] - late[ix]) ** 2)) for name, v in out.items()},
                brier={name: float(np.mean((v[ix] - y[ix]) ** 2)) for name, v in out.items()},
            )
        results[k] = r
    final = train(x, q, y, t, late, valid, 1797062400)
    np.savez(ROOT / "movement.npz", **out)
    return dict(
        plan=PLAN,
        folds=folds,
        results=results,
        frozen=final,
        evidence=checksum(ROOT / "movement.npz"),
    )


def evaluate(records, frozen):
    if not records:
        return dict(n=0)
    q, p, w, age, y = (
        np.array([v[k] for v in records]) for k in ("mid", "independent", "width", "age", "y")
    )
    x = designs(q, p, w, age)
    mask = fresh_cent(w, age)
    probs = {k: predict_price(frozen["models"][k], q, z) for k, z in x.items()}
    probs["midpoint"] = q
    return dict(
        n=int(mask.sum()),
        brier={k: float(np.mean((v[mask] - y[mask]) ** 2)) for k, v in probs.items()}
        if mask.any()
        else {},
    )


def extra(frozen):
    d = training()
    test = (d["year"] == 2027) & ~np.isfinite(d["margin"])
    require(min(d["cut"][test]) > frozen["last_release"], "overlapping training")
    os.environ["STATSEYE_OFFLINE"] = "1"
    quotes, _ = candles(d, test)
    b = test[d["pg"]]
    index = {key: i for i, key in enumerate(zip(d["event"][d["pg"][b]], d["pids"][b], strict=True))}
    with np.load(BUNDLE / "opportunity-2027.npz") as a:
        models = predict(dict(a), d["px"][b])
    with Ledger(LIVE) as db:
        labels = {
            f.event_id: f.data["players"]
            for f in db.view(scope(2027)).at(instant("2026-12-13T17:30:00Z"), kind="result")
            if f.source == SOURCE
        }
    rows = []
    for event, pid, stat, k, _, _, _, width, age, mid in quotes:
        line = labels[event].get(pid)
        if (event, pid) not in index or not line or line["min"] <= 0:
            continue
        rows.append(
            dict(
                y=int(line[stat] >= k),
                mid=mid,
                width=width,
                age=age,
                independent=models[stat][index[event, pid], k:].sum(),
            )
        )
    require(len(rows) == 508, "different holdout")
    return evaluate(rows, frozen)


if __name__ == "__main__":
    require(checksum(HERE / "movement-plan.md") == PLAN, "protocol drift")
    results = replay()
    frozen = results["frozen"]
    results["dec12"] = extra(frozen)
    text = json.dumps(results, sort_keys=True, allow_nan=False, indent=2) + "\n"
    (ROOT / "movement.json").write_text(text)
    if (HERE / "movement.json").exists():
        require(text == (HERE / "movement.json").read_text(), "F2 drift")
    rows = []
    current = live_report(rows)
    current["retrospective_F2"] = evaluate(rows, frozen)
    (ROOT / "live.json").write_text(json.dumps(current, sort_keys=True, allow_nan=False, indent=2))
    print(results["results"]["main"]["brier"], results["dec12"], current["retrospective_F2"])
