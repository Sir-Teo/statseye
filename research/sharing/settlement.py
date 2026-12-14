"""W259–260. Equal game outcome evaluation and execution at initial limits."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee, intents, one_per_game
from research.flow.archive import OFFSETS, VOL
from research.flow.features import width
from research.lateprops.grade import paired
from research.linked.data import interval, resample
from research.walkforward.clock import monday

from .evaluate import later
from .outcomes import METHODS, forecast, panel, shifts
from .walk import HERE, ROOT, history


def score(a, p, mask, late):
    ix = mask & np.isfinite(p["midpoint"])
    ids, g, n = np.unique(a["game"][ix], return_inverse=True, return_counts=True)
    frame = dict(event=ids, cut=a["time"][ids])
    loss = {k: np.bincount(g, weights=(v[ix] - a["paid"][ix]) ** 2) / n for k, v in p.items()}
    tests = paired(frame, loss, [(k, "midpoint") for k in METHODS])
    if late:
        for result in tests.values():
            result.pop("week")
    return dict(
        games=len(ids),
        lines=int(ix.sum()),
        brier={k: v.mean() for k, v in loss.items()},
        tests=tests,
    )


def execute(d, a, p, late):
    bars = d["bars"].reshape(-1, len(OFFSETS), 5)
    mask = np.isfinite(p["midpoint"])
    unique = np.unique(a["game"][mask])
    frame = dict(event=unique, cut=a["time"][unique])
    out = {}
    for name in METHODS:
        take, side, edge = intents(p[name], a["ask"], mask)
        use = one_per_game(take, edge, a["game"])
        ix = np.flatnonzero(use)
        chosen = side[ix]
        limit = a["ask"][ix, chosen]
        payout = np.where(chosen, 1 - a["paid"][ix], a["paid"][ix])
        for lag in (1, 3, 5):
            later = bars[a["i"][ix], a["grid"] + lag]
            price = later[np.arange(len(ix)), chosen]
            exact = np.isfinite(later[:, :2]).all(1) & (price <= limit + 1e-9)
            matched = exact & (later[:, VOL] > 0)
            key = f"{name}/{lag}"
            costs = fee(price)
            net = payout - price - costs
            pnl = np.bincount(
                a["game"][ix[matched]], weights=net[matched], minlength=len(a["time"])
            )
            frame[key] = pnl[unique]
            out[key] = dict(
                signals=int(use.sum()),
                exact=int(exact.sum()),
                matched=int(matched.sum()),
                exact_net=net[exact].sum(),
                net=float(pnl.sum()),
                fees=costs[matched].sum(),
                without_best=float(pnl.sum() - max(0, pnl.max())),
            )
    for group, draws, _ in resample(frame, lambda part: (part[k] for k in out)):
        if late and group == "week":
            continue
        for k, v in zip(out, draws.T, strict=True):
            out[k][group] = interval(v, len(out))
    return out


def grade(d, a, shift, use, late):
    p = forecast(a, shift, use)
    all_rows = np.ones(len(a["q"]), bool)
    all_scores = score(a, p, all_rows, late)
    tight = score(a, p, width(a["ask"]) <= 0.01000001, late)
    trades = execute(d, a, p, late)
    passed = {}
    for k in METHODS:
        groups = ("game",) if late else ("game", "week")
        passed[k] = all(
            all_scores["tests"][k + "_vs_midpoint"][group]["interval"][1] < 0
            and trades[f"{k}/{lag}"][group][0] > 0
            and trades[f"{k}/{lag}"]["without_best"] > 0
            for group in groups
            for lag in (1, 3, 5)
        )
    return dict(all=all_scores, tight=tight, execution=trades, passed=passed)


def run():
    raw, future = history(), later()
    first = max(d["cut"].min() + 1800 for d in raw.values())
    results = {}
    for lead in (30, 10):
        table = {s: panel(d, lead) for s, d in raw.items()}
        next_table = {s: panel(d, lead) for s, d in future.items()}
        pivot = int(np.median(np.unique(np.concatenate([a["time"] for a in table.values()]))))
        for hours in (24, 72):
            change = shifts(table, table, hours)
            test = shifts(table, next_table, hours)
            alt = {
                s: dict(a, y=np.where(a["start"] + hours * 3600 > pivot, -a["y"], a["y"]))
                for s, a in table.items()
            }
            check = shifts(alt, alt, hours)
            for s, a in table.items():
                before = a["time"] <= pivot
                for k, v in change[s].items():
                    np.testing.assert_array_equal(v[before], check[s][k][before])
                    require((abs(v - check[s][k]) > 1e-8).any(), "weak hidden label test")
                earlier = grade(
                    raw[s], a, change[s], monday(a["time"]) >= first + 14 * 86400, False
                )
                b = next_table[s]
                late = grade(future[s], b, test[s], np.ones(len(b["time"]), bool), True)
                name = f"{s}_{lead}_{hours}"
                results[name] = dict(
                    earlier=earlier,
                    later=late,
                    pivot=pivot,
                    verified=int(np.sum(before & np.isfinite(change[s]["shared"]))),
                )
                print(name, earlier["all"]["games"], earlier["passed"], flush=True)
    write(
        ROOT / "settlement.json",
        dict(
            source=checksum(HERE / "archive.json"),
            protocol=checksum(HERE / "settlement.md"),
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
