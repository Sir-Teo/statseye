"""Adaptive count smoothing on immutable historical predictions."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import weeks
from research.walkforward.clock import blocks

from .props import HERE, ROOT, STATS

ALTS = ("geometric", "count", "local", "adaptive")
METRICS = ("log_loss", "relative_rps", "central_brier")
LIMIT = (0, 0.001, 0.0001)
GRID = np.array(
    [
        [1.0, 0, 0, 0],
        *[
            (1 - a) * np.eye(4)[0] + a * b
            for b in np.eye(4)[1:]
            for a in (0.01, 0.05, 0.25, 0.5, 1)
        ],
    ]
)
DECAY = 0.5 ** (1 / 5000)
FLOOR = 1e-6
PIVOT = int(np.datetime64("2026-01-12", "s").astype(int))


def components(p):
    require(
        p.ndim == 2
        and p.shape[1] > 1
        and (p >= 0).all()
        and np.allclose(p.sum(1), 1, rtol=0, atol=1e-9),
        "invalid distribution",
    )
    k = np.arange(p.shape[1], dtype=float)
    mu = np.maximum((p @ k)[:, None], 1e-6)
    var = (p @ (k * k))[:, None] - mu**2
    geo = (mu / (1 + mu)) ** k
    geo /= geo.sum(1, keepdims=True)
    # Recurrence for NB probabilities, Poisson when excess dispersion is zero.
    extra = np.maximum(var / mu - 1, 0)
    count = np.ones_like(p, dtype=float)
    count[:, 1:] = (mu + extra * k[:-1]) / ((1 + extra) * k[1:])
    np.cumprod(count, axis=1, out=count)
    count /= count.sum(1, keepdims=True)
    blur = np.pad(p, ((0, 0), (1, 1)), mode="edge")
    local = (blur[:, :-2] + blur[:, 2:]) / 2
    return p, geo, count, local


def adapt(cut, ready, loss):
    require(np.isfinite(loss).all() and loss.shape == (len(cut), len(GRID)), "invalid feedback")
    out = np.empty((len(cut), 4))
    history = np.zeros(len(GRID))
    for _, ix, added in blocks(cut, ready):
        if len(added):
            n = len(added)
            history *= DECAY**n
            history += (DECAY ** np.arange(n - 1, -1, -1)) @ loss[added]
        w = np.exp(-0.05 * (history - history.min()))
        out[ix] = (w / w.sum()) @ GRID
    return out


def forecast(d, p, j):
    parts = components(p)
    ix = np.arange(len(p))
    y = d["y"][:, j + 1].astype(int)
    require(np.all((y >= 0) & (y < p.shape[1]) & (y == d["y"][:, j + 1])), "invalid outcome")
    observed = np.column_stack([v[ix, y] for v in parts])
    loss = -np.log((1 - FLOOR) * (observed @ GRID.T) + FLOOR / p.shape[1])
    cut = d["cut"]
    ready = np.where(d["y"][:, 0] > 0, d["ready"], np.inf)
    w = adapt(cut, ready, loss)
    delayed = adapt(cut, ready + 48 * 3600, loss)
    tampered = loss.copy()
    tampered[ready > PIVOT] = tampered[ready > PIVOT, ::-1]
    alt = adapt(cut, ready, tampered)
    prior = cut <= PIVOT
    changed = int((abs(alt - w).max(axis=1) > 1e-10).sum())
    require(np.array_equal(alt[prior], w[prior]) and changed, "invalid stress control")
    audit = dict(
        prior=int(prior.sum()),
        pending=int((prior & (d["ready"] > PIVOT)).sum()),
        changed=changed,
        final_weights=w[cut.argmax()].tolist(),
    )
    result = {}
    split = np.argmin(abs(p.cumsum(1)[:, :-1] - 0.5), axis=1)
    for key, weights in dict(
        raw=GRID[0],
        floor=GRID[0],
        geometric=GRID[1],
        count=GRID[8],
        local=GRID[13],
        adaptive=w,
        delayed=delayed,
    ).items():
        z = np.broadcast_to(weights, (len(p), 4))
        m = sum(z[:, i, None] * part for i, part in enumerate(parts))
        if key != "raw":
            m = (1 - FLOOR) * m + FLOOR / m.shape[1]
            require((m > 0).all() and np.allclose(m.sum(1), 1, atol=1e-10, rtol=0), "mass loss")
        if key == "adaptive":
            adaptive = m
        cdf = m.cumsum(1)
        brier = (cdf[ix, split] - (y <= split)) ** 2
        rps = ((cdf[:, :-1] - (np.arange(p.shape[1] - 1) >= y[:, None])) ** 2).sum(1)
        with np.errstate(divide="ignore"):
            result[key] = np.column_stack([-np.log(m[ix, y]), rps, brier])
    return result, audit, adaptive


def summary(d, scores, year):
    use = (d["year"] == year) & (d["y"][:, 0] > 0)
    group, draw = weeks(d["year"][use], d["cut"][use])
    n = np.bincount(group)
    vals = {k: np.stack([s[k][use] for s in scores], axis=1) for k in scores[0]}

    def sums(a):
        return np.column_stack([np.bincount(group, weights=v) for v in a.T])

    report = {}
    tail = 0.025 / (len(ALTS) * len(METRICS))
    for j, metric in enumerate(METRICS):
        base = vals["floor" if j == 0 else "raw"][:, :, j]
        denom = sums(base) if j == 1 else n[:, None]
        table = {}
        for name in (*ALTS, "delayed"):
            value = vals[name][:, :, j]
            delta = sums(value - base)
            boot = (draw @ delta / (draw @ denom)).mean(1)
            table[name] = dict(
                delta=float((delta.sum(0) / denom.sum(0)).mean()),
                simultaneous=np.quantile(boot, [tail, 1 - tail]).tolist(),
                by_stat=(delta.sum(0) / denom.sum(0)).tolist(),
            )
        report[metric] = dict(reference=base.mean(0).tolist(), pairs=table)
    passed = all(
        report[k]["pairs"]["adaptive"]["simultaneous"][1] < limit
        for k, limit in zip(METRICS, LIMIT, strict=True)
    )
    return dict(
        appearances=int(use.sum()),
        weeks=len(n),
        gate=passed,
        metrics=report,
        raw_zeros=np.isinf(vals["raw"][:, :, 0]).sum(axis=0).tolist(),
    )


def main():
    src, data = HERE.parent / "matchups", ROOT.parent / "matchups"
    pin = json.loads((HERE / "props.json").read_text())
    require(pin["reference"] == checksum(src / "replay.json"), "score drift")
    ref = json.loads((src / "replay.json").read_text())
    require(
        ref["state"] == checksum(src / "state.json")
        and checksum(data / "state.npz") == json.loads((src / "state.json").read_text())["file"],
        "input drift",
    )
    with np.load(data / "state.npz") as s:
        d = {k: s[k][s["year"] >= 2026] for k in ("year", "y", "cut", "ready")}
    ROOT.mkdir(parents=True, exist_ok=True)
    scores, audit, mass = [], {}, {}
    for j, stat in enumerate(STATS):
        path = data / f"{stat}.npz"
        require(checksum(path) == ref["mass"][stat], "W19 drift")
        with np.load(path) as raw:
            result, audit[stat], adaptive = forecast(d, raw["full"], j)
        dest = ROOT / f"{stat}.npy"
        np.save(dest, adaptive)
        mass[stat] = checksum(dest)
        scores.append(result)
    reports = {}
    for sample, year in [("later", 2026), ("partial", 2027)]:
        report = summary(d, scores, year)
        for i, stat in enumerate(STATS):
            prev = pin["results"][sample][stat]
            require(
                report["raw_zeros"][i] == prev["zero_probability"]["W19"]
                and abs(report["metrics"]["relative_rps"]["reference"][i] - prev["rps"]["W19"])
                < 1e-10,
                "score mismatch",
            )
        reports[sample] = report
        print(sample, report["gate"])
        for name, row in report["metrics"].items():
            print(name, row["pairs"]["adaptive"])
    obj = dict(
        plan=checksum(HERE / "tails.md"),
        inputs=checksum(HERE / "props.json"),
        stats=STATS,
        mass=mass,
        audit=audit,
        results=reports,
        gate=all(v["gate"] for v in reports.values()),
    )
    (ROOT / "tails.json").write_text(
        json.dumps(obj, allow_nan=False, sort_keys=True, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
