"""Historical comparison of public combo trades and time-aligned joint forecasts."""

import json
import os
from collections import Counter, defaultdict

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS, inputs
from research.flow.features import mid, quotes, width
from research.joint.quoted import surfaces
from research.linked.data import interval
from research.linked.space import vector

from .extend import collect, eastern, selected, terms
from .source import HERE, ROOT, Cache, write


def history(d, index, rows, meta, extra):
    keys = sorted({(r["cut"], k) for r in rows for k, _ in r["legs"]})
    ticks = []
    blank = np.full((5, 5), np.nan)
    blank[:, -1] = 0
    players = np.load(ROOT / "players.npy")
    for t, k in keys:
        i, j = index[k]
        if meta[k][0] > t:
            ticks.append(blank)
        elif d["cut"][i] == t:
            ticks.append(d["bars"][i, j, -5:])
        else:
            ticks.append(extra[t, k])
    prices, ages = quotes(np.asarray(ticks)[:, None])
    out = {}
    for n, (t, k) in enumerate(keys):
        i, j = index[k]
        spec = dict(
            pid=(str(d["event"][i]), str(players[i])),
            stat=str(d["stat"][i]),
            strike=int(d["levels"][i, j] + 0.5),
        )
        for lag in (0, 1):
            p = prices[n, 0, -1 - lag]
            if meta[k][0] <= t - lag * 60 and np.isfinite(p).all():
                require(0 <= ages[n, 0, -1 - lag] <= 2 and width(p) >= -1e-10, "bad quote")
                out[t, k, lag] = dict(**spec, prob=float(mid(p)), width=float(width(p)))
    return out


def price(legs, tables):
    groups = defaultdict(list)
    for v, side in legs:
        groups[v["pid"]].append((v, side))
    scores = dict(base=1.0, feasible=1.0, tree=1.0)
    for group in groups.values():
        group.sort(key=lambda item: STATS.index(item[0]["stat"]))
        names = [v["stat"] for v, _ in group]
        if len(set(names)) != len(names):
            return None
        strike = [v["strike"] for v, _ in group]
        p = np.array([v["prob"] for v, _ in group])
        state = sum(int(side) << j for j, (_, side) in enumerate(group))
        models, _ = vector(names, strike, p, tables)
        for k, v in models.items():
            scores[k] *= float(v.mass[state])
    return dict(
        scores, repeat=len(groups) < len(legs), tight=all(v["width"] <= 0.01000001 for v, _ in legs)
    )


def settle(row, meta):
    paid = row["paid"]
    terms = [meta[k][1] for k, _ in row["legs"]]
    if paid is None or None in terms:
        return "missing"
    require(all(0 <= v <= 1 for v in [paid, *terms]), "invalid payout")
    if any(v not in (0, 1) for v in terms):
        return "partial"
    expected = all(v == int(side) for v, (_, side) in zip(terms, row["legs"], strict=True))
    return "binary" if paid == int(expected) else "conflict"


def evaluate(rows, book, meta, surface, lag):
    counts = Counter()
    scored = []
    for r in rows:
        t = r["cut"]
        status = settle(r, meta)
        if any((t, k, lag) not in book for k, _ in r["legs"]):
            counts["unobserved"] += 1
            continue
        n = np.searchsorted(surface["cut"], t, side="right") - 1
        require(n >= 0 and surface["cut"][n] <= t, "future surface")
        tables = {k: m[n] for k, m in surface.items() if k != "cut"}
        q = price([(book[t, k, lag], side) for k, side in r["legs"]], tables)
        if q is None:
            counts["duplicate_stat"] += 1
            continue
        if status == "missing":
            counts["unsettled"] += 1
            continue
        counts["scored"] += 1
        scored.append(
            dict(
                q,
                date=eastern(t + 1800),
                id=r["id"],
                ticker=r["ticker"],
                status=status,
                paid=r["paid"],
                trade=r["yes"],
                side=r["taker"],
                legs=len(r["legs"]),
            )
        )
    require(sum(counts.values()) == len(rows), "unaccounted observations")
    return scored, dict(counts)


def stats(rows):
    n = len(rows)
    out = dict(n=n, dates=len({r["date"] for r in rows}))
    if not rows:
        return out
    paid = np.array([r["paid"] for r in rows])
    trade = np.array([r["trade"] for r in rows])
    out.update(
        payout=float(paid.mean()),
        yes_taker=sum(r["side"] == "yes" for r in rows),
        settlement=dict(Counter(r["status"] for r in rows)),
        changed=sum(abs(r["base"] - r["tree"]) > 1e-10 for r in rows),
    )
    for k in ("trade", "base", "feasible", "tree"):
        p = np.array([r[k] for r in rows])
        out[k] = dict(
            mean=float(p.mean()),
            mae_trade=float(abs(p - trade).mean()),
            mse=float(np.mean((p - paid) ** 2)),
        )
    if n >= 100 and out["dates"] >= 20:
        base = np.array([r["base"] for r in rows])
        tree = np.array([r["tree"] for r in rows])
        _, idx = np.unique([r["date"] for r in rows], return_inverse=True)
        out["bounds"] = bounds(
            idx,
            dict(
                tree_minus_product=(tree - paid) ** 2 - (base - paid) ** 2,
                tree_minus_trade=(tree - paid) ** 2 - (trade - paid) ** 2,
                mae_delta=abs(tree - trade) - abs(base - trade),
                trade_minus_payout=trade - paid,
            ),
        )
    return out


def bounds(idx, metrics, family=8):
    m = int(idx.max() + 1)
    data = np.column_stack(
        [np.bincount(idx), *[np.bincount(idx, weights=v) for v in metrics.values()]]
    )
    counts = np.random.default_rng(20261214).multinomial(m, np.full(m, 1 / m), size=20000)
    draws = counts @ data
    return {k: interval(draws[:, j] / draws[:, 0], family) for j, k in enumerate(metrics, 1)}


def summarize(rows):
    out = {}
    for k in ("all", "repeat", "tight", "both"):
        part = [
            r
            for r in rows
            if (k not in ("repeat", "both") or r["repeat"])
            and (k not in ("tight", "both") or r["tight"])
        ]
        out[k] = dict(
            primary=stats(part), binary=stats([r for r in part if r["status"] == "binary"])
        )
    return out


def study(broad, surface):
    d, index, rows, off = selected(broad)
    meta = terms({k for r in rows for k, _ in r["legs"]})
    extra = {}
    if broad:
        ref = json.loads((HERE / "extended.json").read_text())
        fetch = Cache()
        extra = collect(fetch, d, index, rows, meta)
        require(
            ref["selection"] == checksum(HERE / "selection.json")
            and ref["raw"] == fetch.hashes
            and ref["protocol"] == checksum(HERE / "broad.md"),
            "extension drift",
        )
    book = history(d, index, rows, meta, extra)
    result = dict(
        n=len(rows), off_date=off, settlement=dict(Counter(settle(r, meta) for r in rows))
    )
    records = {}
    for lag in (0, 1):
        scores, counts = evaluate(rows, book, meta, surface, lag)
        records[str(lag)] = scores
        result[str(lag)] = dict(coverage=counts, groups=summarize(scores))
    path = ROOT / ("broad.json" if broad else "same.json")
    write(path, records)
    result["file"] = checksum(path)
    return result


def run():
    os.environ["STATSEYE_OFFLINE"] = "1"
    surface = surfaces(*inputs())
    reports = {}
    for name, broad in (("W90", False), ("W91", True)):
        r = study(broad, surface)
        print(name, r["n"], r["0"]["coverage"], r["0"]["groups"]["repeat"]["primary"], flush=True)
        reports[name] = r
    write(
        ROOT / "grade.json",
        dict(
            reports=reports,
            plan=checksum(HERE / "plan.md"),
            protocol=checksum(HERE / "broad.md"),
            extended=checksum(HERE / "extended.json"),
            selection=checksum(HERE / "selection.json"),
        ),
    )


if __name__ == "__main__":
    run()
