"""Grade paired marks, independent settlements and same-route execution tests."""

import json

import numpy as np

from research.arena.data import checksum
from research.arena.metrics import binary, intervals, losses
from research.dynamic.market import DELAYS, UNITS
from research.edge.execution import fee, report

from .archive import HERE, ROOT
from .features import sample
from .fit import train


def subsets(d, eligible):
    return dict(
        all=eligible,
        previous=eligible & (d["season"] == 2026),
        recent=eligible & (d["season"] == 2027),
        fresh=eligible & (d["age"] == 0).all(1),
        tight=eligible & (d["spread"] <= 0.01 + 1e-9).all(1),
        disagree=eligible & (np.abs(d["gap"]) > 1e-9),
    )


def marks(d, p, mask):
    n = int(mask.sum())
    use = mask & np.isfinite(d["future"]).all(1)
    # intervals() groups by scheduled tip. Keep all decisions for a game together.
    year, ts = d["season"][use], d["release"][use] - 45000
    if not use.any():
        return dict(eligible=n, n=0)
    result = dict(eligible=n, n=len(ts), games=len(np.unique(d["game"][use])))
    for j, label in enumerate(("home", "away", "average")):
        y = d["future"][use, j]
        mse = {k: (v[use, j] - y) ** 2 for k, v in p.items()}
        start = d["m"][use, j] if j != 2 else d["mean"][use]
        changed = np.abs(y - start) > 1e-9
        scores = {}
        for k, v in p.items():
            signed = v[use, j] - start
            active = (np.abs(signed) > 1e-9) & changed
            scores[k] = dict(
                mse=mse[k].mean(),
                mae=np.mean(np.abs(v[use, j] - y)),
                directions=int(active.sum()),
                direction=np.mean(np.sign(signed[active]) == np.sign(y[active] - start[active]))
                if active.any()
                else None,
            )
        paired = intervals(year, ts, mse[label], {k: v for k, v in mse.items() if k != label})
        pressure = intervals(year, ts, mse["movement"], {"pressure": mse["pressure"]})
        result[label] = dict(
            scores=scores, changed=int(changed.sum()), vs_unchanged=paired, vs_movement=pressure
        )
    return result


def route(offers, delayed):
    # Both columns of the away market are already in home-win orientation.
    chosen = np.argmin(np.round(offers, 10), axis=1)
    asks = np.take_along_axis(offers, chosen[:, None, :], axis=1)[:, 0]
    future = np.take_along_axis(delayed, chosen[:, None, None, :], axis=2)[:, :, 0]
    return chosen, asks, future


def settlement(d, probs, mask):
    ix = np.flatnonzero(mask)
    if not len(ix):
        return dict(n=0)
    year, ts, y = d["season"][ix], d["time"][ix], d["paid"][ix]
    p = {k: v[ix, 0] for k, v in probs.items()}
    scores = {k: binary(v, y) for k, v in p.items()}
    result = dict(n=len(ix), scores=scores)
    for label, metric in (("brier", lambda a, b: (a - b) ** 2), ("log_loss", losses)):
        val = {k: metric(v, y) for k, v in p.items()}
        result[label] = intervals(year, ts, val.pop("home"), val)
    chosen, asks, future = route(d["offers"][ix], d["delayed"][ix])
    result["routes"] = dict(away_yes=int(chosen[:, 0].sum()), away_no=int(chosen[:, 1].sum()))
    # If a synthetic combined book crosses, evaluate each side at its real ask.
    result["paired_discount"] = {
        str(u): int(np.sum((asks + fee(asks, unit=u)).sum(axis=1) < 1 - 1e-10)) for u in UNITS
    }
    tables = {}
    for name, forecast in p.items():
        rows = {}
        for unit in UNITS:
            surplus = np.column_stack((forecast, 1 - forecast)) - asks - fee(asks, unit=unit)
            side = surplus.argmax(axis=1)
            active = surplus.max(axis=1) >= 0.01 - 1e-10
            for j, delay in enumerate(DELAYS):
                r = report(
                    active,
                    side,
                    d["event"][ix],
                    ts,
                    asks,
                    future[:, j],
                    y,
                    np.full(len(y), np.nan),
                    unit=unit,
                    detail=True,
                )
                for key in ("weeks", "later_n", "later_net_per_contract", "family_interval"):
                    r.pop(key, None)
                rows[f"{unit}/{delay}"] = r
        tables[name] = rows
    result["execution"] = tables
    return result


def run():
    result = dict(models=checksum(HERE / "models.md"), data=checksum(ROOT / "pair.npz"))
    for delay in (0, 1):
        d = sample(delay)
        p, sizes = train(d, trees=not delay)
        use = sizes > 0
        name = "delayed" if delay else "current"
        file = ROOT / (name + ".npz")
        np.savez(
            file,
            event=d["event"][use],
            time=d["time"][use],
            training=sizes[use],
            **{k: v[use] for k, v in p.items()},
        )
        report = {k: marks(d, p, m) for k, m in subsets(d, use).items()}
        result[name] = dict(
            file=checksum(file), observed=len(use), forecasts=int(use.sum()), results=report
        )
        print(
            name,
            report["all"]["n"],
            {k: round(v["mse"] * 10000, 6) for k, v in report["all"]["home"]["scores"].items()},
            flush=True,
        )
        if not delay:
            probs, n = train(d, settlement=True)
            test = n > 0
            target = ROOT / "settlement.npz"
            np.savez(
                target,
                event=d["event"][test],
                time=d["time"][test],
                training=n[test],
                **{k: v[test] for k, v in probs.items()},
            )
            result["settlement"] = dict(
                file=checksum(target),
                results={k: settlement(d, probs, m) for k, m in subsets(d, test).items()},
            )
            print("settlement", result["settlement"]["results"]["all"]["scores"], flush=True)
    (ROOT / "results.json").write_text(
        json.dumps(result, sort_keys=True, allow_nan=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    run()
