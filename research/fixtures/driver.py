"""Disentangle lagged information, then try the same feature in other sports."""

import json
from datetime import UTC, datetime

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import weeks
from research.trust.games import panels, prepare
from research.trust.transfer import load, normalize, price, ridge
from statseye_lab.movement import Movement

from .archive import HERE, TRUST, save
from .replay import archive, design, evaluate
from .teams import DAY


def when(t):
    return datetime.fromtimestamp(float(t), UTC)


def movements(d, days):
    """At a 30-minute horizon the two kickoffs must be at least days apart."""
    require(days > 0, "feedback embargo")
    release = np.maximum(d["cut"] + days * DAY, d["ready"])
    valid = np.isfinite(d["close"]).all(1) & np.isfinite(d["target"]).all(1)
    queue = np.argsort(release, kind="stable")
    queue = queue[valid[queue]]
    out = np.empty(len(release))
    states = {}
    cursor = 0
    for i in np.argsort(d["cut"], kind="stable"):
        t = d["cut"][i]
        while cursor < len(queue) and release[j := queue[cursor]] <= t:
            k = d["league"][j]
            if k not in states:
                states[k] = Movement()
            states[k].observe(
                *d["keys"][j],
                d["market"][j].tolist(),
                d["close"][j].tolist(),
                started_at=when(d["cut"][j] + 1800),
                available_at=when(release[j]),
            )
            cursor += 1
        m = states.get(d["league"][i])
        out[i] = (
            m.difference(*d["keys"][i], cutoff=when(t), project_to=when(t + 1800))
            if m is not None
            else 0
        )
    return out


def features(d, x):
    frame = dict(
        league=d["league"],
        keys=list(zip(d["home"], d["away"], strict=True)),
        cut=d["tip"] - 1800,
        ready=d["tip"] + 43200,
        target=np.eye(3)[d["y"]],
        market=price(d["Avg"]),
        close=price(d["AvgC"]),
    )
    move = movements(frame, 7)
    error = float(np.max(np.abs(move - x[:, 2, 8] * 2)))
    require(error < 1e-12, f"signed history mismatch {error}")
    flip = np.random.default_rng(20261214).choice([-1, 1], len(x))
    more = np.stack([move * flip, movements(frame, 28)], axis=1)
    extra = more[:, None, :] * np.array([-0.5, 0, 0.5])[None, :, None]
    return np.concatenate((x, extra), axis=2), error


def soccer():
    d = load()
    x, error = features(d, design(d, archive())[0])
    variants = dict(
        books=[],
        strength=[6],
        surprise=[7],
        movement=[8],
        no_move=[6, 7],
        placebo=[9],
        delayed=[10],
    )
    q = price(d["Avg"])
    close = price(d["AvgC"])
    pred = {k: np.full_like(q, np.nan) for k in variants}
    weights = {}
    for year in range(2024, 2028):
        fit = (d["year"] < year) & d["source"] & np.isfinite(close[:, 0])
        use = (d["year"] == year) & ~d["source"]
        require(d["tip"][fit].max() + 28 * DAY < d["tip"][use].min() - 1800, "overlap")
        for name, cols in variants.items():
            z = x[:, :, [0, 1, 2, 3, *cols]]
            beta = ridge(z[fit], close[fit] - q[fit], 1)
            if name == "movement":
                weights[str(year)] = beta.tolist()
            shift = np.clip(z[use] @ beta, -0.05, 0.05)
            pred[name][use] = normalize(np.maximum(1e-6, q[use] + shift))
    prev = json.loads((HERE / "replay.json").read_text())
    test = (d["year"] >= 2024) & ~d["source"]
    results = {}
    for name, mask in [("main", d["year"] <= 2026), ("partial", d["year"] == 2027)]:
        results[name] = {}
        for kind in ("close", "outcome"):
            row = evaluate(d, mask & test, pred, kind)
            ref = prev["results"][name][kind]
            require(row["n"] == ref["n"] and abs(row["books"] - ref["books"]) < 1e-12, "W31 drift")
            results[name][kind] = row
            print(
                name, kind, {k: round(v["delta"], 9) for k, v in row["models"].items()}, flush=True
            )
    gate = {}
    for kind in ("close", "outcome"):
        m = results["main"][kind]["models"]["movement"]
        gate[kind] = (
            max(m["by_season"].values()) < 0
            and m["simultaneous"][1] < 0
            and results["partial"][kind]["models"]["movement"]["delta"] < 0
            and all(v[kind]["models"]["delayed"]["delta"] < 0 for v in results.values())
        )
    return dict(results=results, gate=gate, parity=error, weights=weights)


def test_sport(d, pin):
    move = movements(d, 7)
    delayed = movements(d, 28)
    swapped = dict(
        d,
        market=d["market"][:, ::-1],
        close=d["close"][:, ::-1],
        keys=[pair[::-1] for pair in d["keys"]],
    )
    require(np.array_equal(-move, movements(swapped, 7)), "competitor asymmetry")
    pivot = np.median(d["cut"][d["test"]])
    alt = d["close"].copy()
    alt[d["cut"] + 7 * DAY > pivot] = alt[d["cut"] + 7 * DAY > pivot, ::-1]
    changed = move != movements(dict(d, close=alt), 7)
    require(not changed[d["cut"] <= pivot].any() and changed.any(), "failed perturbation")
    valid = d["test"] & np.isfinite(d["target"]).all(1)
    out = dict(
        changed=int(changed.sum()),
        prior=int((d["cut"] <= pivot).sum()),
        nonzero=int((valid & (move != 0)).sum()),
    )
    for kind, key, ref in [("close", "close", "movement"), ("outcome", "target", "all")]:
        mask = valid & np.isfinite(d[key]).all(1)
        y, q = d[key][mask], d["market"][mask]
        group, w = weeks(d["year"][mask], d["cut"][mask])
        base = 0.5 * ((q - y) ** 2).sum(1)
        require(
            len(y) == pin[ref]["n"] and abs(base.mean() - pin[ref]["scores"]["market"][0]) < 1e-12,
            "W26 drift",
        )
        row = dict(n=len(y), weeks=w.shape[1], market=float(base.mean()))
        for k, signal in (("movement", move), ("delayed", delayed)):
            shift = np.clip(signal[mask, None] * np.array([-0.05, 0.05]), -0.05, 0.05)
            p = normalize(np.maximum(1e-6, q + shift))
            change = 0.5 * ((p - y) ** 2).sum(1) - base
            boot = w @ np.bincount(group, weights=change) / (w @ np.bincount(group))
            row[k] = dict(
                delta=float(change.mean()),
                simultaneous=np.quantile(boot, [0.025 / 6, 1 - 0.025 / 6]).tolist(),
            )
        row["gate"] = row["movement"]["simultaneous"][1] < 0 and row["delayed"]["delta"] < 0
        out[kind] = row
    return out


def main():
    result = dict(
        plan=checksum(HERE / "driver.md"),
        upstream=checksum(HERE / "replay.json"),
        benchmark=checksum(TRUST / "games.json"),
        soccer=soccer(),
        transfer={},
    )
    reference = json.loads((TRUST / "games.json").read_text())
    for k, rows, run in panels():
        if k not in ("nba", "atp", "wta"):
            continue
        d, missing = prepare(k, rows, run)
        require(missing == reference["audit"][k]["missing"], "coverage")
        d["league"] = [k] * len(d["cut"])
        row = test_sport(d, reference["results"][k])
        result["transfer"][k] = row
        print(k, row, flush=True)
    require(set(result["transfer"]) == {"nba", "atp", "wta"}, "competitions")
    save("driver", result)


if __name__ == "__main__":
    main()
