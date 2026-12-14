"""Paired date-block comparisons and single-route historical execution scenarios."""

import sys

import numpy as np

from research.arena.data import checksum, require
from research.edge.execution import fee
from research.flow.archive import OFFSETS, VOL
from research.walkforward.clock import monday

from .forecast import panel, predict, questions
from .meta import HERE, save


def compare(q, target, pred, mask):
    y = q["future"][:, target]
    take = mask & np.isfinite(y)
    n = int(take.sum())
    result = dict(
        issued=int(mask.sum()),
        n=n,
        missing=int(mask.sum()) - n,
        games=len(np.unique(q["game"][take])),
    )
    if not n:
        return result
    weeks = monday(q["time"][take])
    date, g = np.unique(q["date"][take], return_inverse=True)
    count = np.bincount(g)
    rng = np.random.default_rng(20261214)
    w = rng.multinomial(len(date), np.full(len(date), 1 / len(date)), size=10000)
    scores = {k: ((p[take] - y[take]) * 100) ** 2 for k, p in pred.items()}
    result.update(
        days=len(date),
        weeks=len(np.unique(weeks)),
        mse={k: float(v.mean()) for k, v in scores.items()},
    )
    for reference in ("carry", "own"):
        delta = scores["linked"] - scores[reference]
        boot = w @ np.bincount(g, weights=delta) / (w @ count)
        result[reference] = dict(
            delta=float(delta.mean()),
            bounds=np.quantile(boot, [0.025 / 8, 1 - 0.025 / 8]).tolist(),
            weekly={str(t): float(delta[weeks == t].mean()) for t in np.unique(weeks)},
        )
    return result


def signals(q, target, forecast):
    asks = q["offers"][:, target]
    value = np.column_stack((forecast, 1 - forecast))[:, None, :] - asks - fee(asks)
    r, s = asks.shape[1:]
    order = np.lexsort((q["i"], q["time"], q["game"]))
    chosen = {}
    best = -np.inf
    for j in order:
        if not np.isfinite(forecast[j]):
            continue
        game = q["game"][j]
        if game in chosen and chosen[game][0] < q["time"][j]:
            continue
        a, b = np.unravel_index(value[j].argmax(), (r, s))
        gain = value[j, a, b]
        best = max(best, gain)
        if gain >= 0.01 - 1e-10 and (game not in chosen or gain > chosen[game][1]):
            chosen[game] = (q["time"][j], gain, j, a, b, asks[j, a, b])
    return list(chosen.values()), float(best) if np.isfinite(best) else None


def simulate(d, q, target, orders, lag, volume):
    counts = dict(
        signals=len(orders),
        absent=0,
        worse=0,
        no_volume=0,
        matched=0,
        marked=0,
        mark_net=0.0,
        exited=0,
        exit_net=0.0,
        held_net=0.0,
    )

    def valid(bar):
        return np.isfinite(bar[:2]).all()

    for _, _, j, route, side, limit in orders:
        i = q["i"][j]
        t = q["grid"][j]
        path = d["bars"][i, target, route]
        bar = path[t + lag]
        px = bar[side]
        if not valid(bar):
            counts["absent"] += 1
        elif px > limit + 1e-9:
            counts["worse"] += 1
        elif volume and not bar[VOL] > 0:
            counts["no_volume"] += 1
        else:
            counts["matched"] += 1
            cost = px + fee(px)
            paid = d["paid"][i, target, route]
            counts["held_net"] += float((1 - paid if side else paid) - cost)
            later = path[t + 5]
            mark = q["future"][j, target]
            if not valid(later):
                continue
            if np.isfinite(mark):
                counts["marked"] += 1
                counts["mark_net"] += float((1 - mark if side else mark) - cost)
            if volume and not later[VOL] > 0:
                continue
            counts["exited"] += 1
            opposite = later[1 - side]
            counts["exit_net"] += float(1 - opposite - fee(opposite) - cost)
    counts["missing_exit"] = counts["matched"] - counts["exited"]
    return counts


def controls(d, q, delay):
    # Move all later midpoints to 75%, including the target of already-issued decisions.
    # Preserve missing and invalid bars to retain the decision indices.
    bars = d["bars"].copy()
    pivot = int(np.median(q["time"][monday(q["time"]) >= q["first"] + 14 * 86400]))
    later = d["cut"][:, None] + OFFSETS * 60 > pivot - delay * 60
    mask = later[:, None, None, :] & np.isfinite(bars[..., 0])
    bars[mask, :2] = [0.755, 0.255]
    alt = questions(dict(d, bars=bars), delay)
    require(np.array_equal(q["time"], alt["time"]), "changed availability")
    if d["paired"]:
        mirror = d["bars"][:, :, ::-1].copy()
        mirror[..., :2] = mirror[..., :2][..., ::-1]
        reverse = questions(dict(d, bars=mirror), delay)
    else:
        # Swap whole team rows within each game. Align them again by the original question.
        index = np.arange(len(d["game"]))[::-1]
        reverse = questions(
            {k: v[index] if isinstance(v, np.ndarray) else v for k, v in d.items()}, delay
        )
        order = np.lexsort((-reverse["lead"], index[reverse["i"]]))
    report = {}
    for target in (0, 1):
        test, p, _ = predict(q, target, d["paired"])
        _, a, _ = predict(alt, target, d["paired"])
        _, b, _ = predict(reverse, target, d["paired"])
        before = test & (q["time"] <= pivot)
        pending = before & (q["time"] + 300 > pivot - delay * 60)
        for k in p:
            expected = 1 - b[k] if d["paired"] else b[k][order]
            require(np.array_equal(p[k][before], a[k][before]), "future leakage")
            require(np.allclose(p[k][test], expected[test], rtol=0, atol=1e-12), "side asymmetry")
        changed = int((test & (abs(p["linked"] - a["linked"]) > 1e-9)).sum())
        require(changed and before.any(), "inactive control")
        report[str(target)] = dict(
            before=int(before.sum()), changed=changed, pending=int(pending.sum())
        )
    return report


def run(year, paired):
    d = panel(year, paired)
    result = dict(games=len(np.unique(d["game"])), routes=len(d["game"]), latencies={})
    for delay in (0, 1):
        q = questions(d, delay)
        row = dict(scheduled=q["scheduled"], available=len(q["i"]), controls=controls(d, q, delay))
        tight = (q["width"] <= 0.01 + 1e-9).all(axis=(1, 2))
        for target, name in enumerate(("winner", "spread")):
            test, p, folds = predict(q, target, paired)
            metrics = compare(q, target, p, test)
            execution = {}
            if target == 0 or not paired:
                orders, best = signals(q, target, p["linked"])
                execution = dict(
                    best=best,
                    scenarios={
                        f"lag{lag}_volume{int(v)}": simulate(d, q, target, orders, lag, v)
                        for lag in (1, 3)
                        for v in (False, True)
                    },
                )
            row[name] = dict(
                all=metrics,
                tight=compare(q, target, p, test & tight),
                training=folds,
                execution=execution,
            )
            print(
                year,
                paired,
                delay,
                name,
                metrics["n"],
                metrics["mse"],
                metrics["own"]["bounds"],
                len(orders) if execution else "-",
                flush=True,
            )
        result["latencies"][str(delay)] = row
    result["gate"] = {
        name: all(
            v[name]["all"][ref]["bounds"][1] < 0
            for v in result["latencies"].values()
            for ref in ("own", "carry")
        )
        for name in ("winner", "spread")
    }
    return result


def main(year):
    save(
        f"results{year}",
        dict(
            archive=checksum(HERE / f"archive{year}.json"),
            paired=run(year, True),
            single=run(year, False),
        ),
    )


if __name__ == "__main__":
    main(int(sys.argv[1]))
