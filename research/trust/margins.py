"""Sensitivity to the assumed allocation of the quoted margin among outcomes."""

import json

import numpy as np
from scipy.special import expit, logit

from research.arena.data import checksum, require
from research.arena.metrics import weeks

from .data import HERE, save
from .pool import validate
from .transfer import design, forecast, load, normalize, price, ridge

ANCHORS = ("proportional", "equal", "power", "logit")
CANDIDATES = ("outcome_fit", "shift")
PAIRS = tuple((k, "average") for k in (*ANCHORS, *CANDIDATES)) + tuple(
    (k, "closing") for k in CANDIDATES
)


def anchors(odds):
    require(np.isfinite(odds).all() and (odds > 1).all() and odds.ndim == 2, "invalid odds")
    p = 1 / odds
    out = dict(
        proportional=normalize(p),
        equal=normalize(np.maximum(1e-6, p - (p.sum(1, keepdims=True) - 1) / p.shape[1])),
    )
    logodds = logit(p)
    for name, fn, left, right in [
        ("power", lambda x: p**x, 0.0, 32.0),
        ("logit", lambda x: expit(logodds - x), -64.0, 64.0),
    ]:
        for _ in range(50):
            center = (left + right) / 2
            move = fn(center).sum(1, keepdims=True) > 1
            left, right = np.where(move, center, left), np.where(move, right, center)
        out[name] = fn((left + right) / 2)
        validate(out[name])
    out["average"] = np.mean(list(out.values()), axis=0)
    return out


def interval(samples, tests):
    alpha = 0.025 / tests
    return np.quantile(samples, [alpha, 1 - alpha]).tolist()


def differences(loss, group, w):
    n = np.bincount(group)
    result = {}
    for a, b in PAIRS:
        v = loss[a] - loss[b]
        boot = w @ np.bincount(group, weights=v) / (w @ n)
        result[a + "_vs_" + b] = dict(
            delta=float(v.mean()), simultaneous=interval(boot, 2 * len(PAIRS))
        )
    return result


def simulate(odds, p, y, group, w):
    ok = np.isfinite(odds).all(1) & (odds > 1).all(1)
    ev = np.where(ok[:, None], odds * p, 0)
    choice = ev.argmax(1)
    active = ev.max(1) > 1.03
    selected = odds[np.arange(len(y)), choice]
    gain = np.where(choice == y, selected - 1, 0.0)
    n = w @ np.bincount(group, weights=active.astype(float))
    report = dict(coverage=int(ok.sum()), signals=int(active.sum()), scenarios={})
    for label, factor in (("quoted", 1.0), ("reduced", 0.98)):
        result = np.where(active, np.where(choice == y, factor * gain, -1.0), 0.0)
        total = w @ np.bincount(group, weights=result)
        report["scenarios"][label] = dict(
            net=float(result.sum()),
            per_unit=float(result[active].mean()) if active.any() else None,
            simultaneous=interval(total / n, 6) if (n > 0).all() else None,
        )
    return report


def omit(d, q):
    x = design(d, q)["books"]
    close = price(d["AvgC"])
    output = {}
    for j, label in enumerate(("B365", "BW", "PS", "Max")):
        z = np.delete(x, j, axis=2)
        out = np.full_like(q, np.nan)
        for year in range(2024, 2028):
            use = (d["year"] == year) & ~d["source"]
            train = (d["year"] < year) & d["source"] & np.isfinite(close[:, 0])
            beta = ridge(z[train], close[train] - q[train], 1)
            out[use] = normalize(np.maximum(1e-6, q[use] + np.clip(z[use] @ beta, -0.05, 0.05)))
        output[label] = out
    return output


def diagnostic(d, mask, pred, others, q, ref):
    league = d["league"][mask]
    year = d["year"][mask]
    week = ((d["tip"][mask] + 259200) // 604800).astype(int)
    first = np.array([week[year == v].min() for v in np.unique(year)])
    block = (week - first[np.unique(year, return_inverse=True)[1]]) // 4
    group, w = weeks(year, block * 604800.0)
    y = np.eye(3)[d["y"][mask]]
    result = {}
    for label, target in [("outcome", y), ("close", price(d["AvgC"][mask]))]:

        def loss(p, target=target):
            return 0.5 * ((p[mask] - target) ** 2).sum(1)

        market = loss(q)
        table = {}
        for k in ("books", "outcome_fit", "close_fit"):
            diff = loss(pred[k]) - market
            require(abs(diff.mean() - ref[label]["models"][k]["delta"]) < 1e-12, "W29 disagreement")
            values = [diff[league != v].mean() for v in np.unique(league)]
            boot = w @ np.bincount(group, weights=diff) / (w @ np.bincount(group))
            table[k] = dict(
                leave_one_range=[float(min(values)), float(max(values))],
                four_week_simultaneous=interval(boot, 6),
            )
        table["omit_provider_from_books"] = {
            k: float((loss(v) - market).mean()) for k, v in others.items()
        }
        result[label] = table
    return result


def report(d, mask, pred, others, ref):
    q = price(d["Avg"])
    p = anchors(d["Avg"][mask])
    p["outcome_fit"] = pred["outcome_fit"][mask]
    p["shift"] = normalize(np.maximum(1e-6, p["average"] + pred["books"][mask] - q[mask]))
    p["closing"] = price(d["AvgC"][mask])
    y = d["y"][mask]
    half = {}
    log = {}
    for k, v in p.items():
        validate(v)
        half[k] = 0.5 * ((v - np.eye(3)[y]) ** 2).sum(1)
        log[k] = -np.log(v[np.arange(len(y)), y])
    group, w = weeks(d["year"][mask], d["tip"][mask] - 1800)
    result = dict(
        n=len(y),
        scores={k: [float(half[k].mean()), float(log[k].mean())] for k in p},
        half_brier=differences(half, group, w),
        log_loss=differences(log, group, w),
        diagnostics=diagnostic(d, mask, pred, others, q, ref),
        simulated={
            k: simulate(d["B365"][mask], p[k], y, group, w) for k in ("average", *CANDIDATES)
        },
    )
    return result


def main():
    d = load()
    ref = json.loads((HERE / "transfer.json").read_text())
    require(checksum(HERE / "fixtures.json") == ref["inputs"], "W29 inputs")
    pred, _ = forecast(d)
    others = omit(d, price(d["Avg"]))
    results = {}
    for name, m in [
        ("main", (d["year"] >= 2024) & (d["year"] <= 2026)),
        ("partial", d["year"] == 2027),
    ]:
        results[name] = report(d, m & ~d["source"], pred, others, ref["results"][name])
        print(name, results[name]["scores"])
    gates = {
        k: all(
            results["main"][metric][k + "_vs_average"]["simultaneous"][1] < 0
            and results["partial"][metric][k + "_vs_average"]["delta"] < 0
            for metric in ("half_brier", "log_loss")
        )
        for k in CANDIDATES
    }
    print(gates)
    save(
        "margins",
        dict(
            plan=checksum(HERE / "margins.md"),
            reference=checksum(HERE / "transfer.json"),
            metrics=["half_brier", "log_loss"],
            gates=gates,
            results=results,
        ),
    )


if __name__ == "__main__":
    main()
