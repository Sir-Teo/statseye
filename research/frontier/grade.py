"""Join by identity, score conditional tails and retain paired evidence."""

import json
from collections import Counter

import numpy as np

from examples.grade_props import STATS, matched, select_quote
from research.arena.data import checksum, require
from research.arena.metrics import intervals

from .archive import PLAN, ROOT
from .counts import BASE, MODELS, STATS5
from .gamebook import EXT, normalize, order, verify


def central(rows):
    best = {}
    for row in rows:
        event, pid, stat, k, ticker, cut, bid, ask, age = row
        require(0 < bid <= ask < 1 and 0 <= age < 600 and k >= 1, "invalid quote")
        key = (event, pid, stat)
        q = normalize(bid, ask)
        rank = order(q, ask - bid, k, ticker)
        if key not in best or rank < best[key][0]:
            best[key] = (
                rank,
                (event, pid, stat, k, ticker, cut, q, ask - bid, age, (bid + ask) * 0.5),
            )
    return [v for _, v in best.values()]


def pinnacle(index, cut):
    rows = []
    for row in matched(BASE.parent / "nba"):
        ticker, event, pid, stat = row[:4]
        if (event, pid) not in index:
            continue
        ts = cut[index[event, pid]]
        pair = select_quote(ts * 1e6, row[4:8], row[8:12])
        if pair is None:
            continue
        at, line, over, under = pair
        require(line % 1 == 0.5 and min(over, under) > 1, "invalid pinnacle")
        actual, pts, reb, ast, fg3m = row[12:]
        name = STATS[stat]
        checked = dict(pts=pts, reb=reb, ast=ast, fg3m=fg3m, pra=pts + reb + ast)[name]
        if (actual > line) != (checked > line):
            continue
        q = under / (over + under)
        rows.append(
            (
                event,
                pid,
                name,
                int(line + 0.5),
                str(ticker),
                ts,
                q,
                1 / over + 1 / under - 1,
                ts - at / 1e6,
                q,
            )
        )
    return rows


def evidence(quotes, idx, pmfs, name):
    columns = [
        "event",
        "pid",
        "stat",
        "ticker",
        "threshold",
        "cut",
        "width",
        "age",
        "y",
        "market",
        "midpoint",
        *MODELS,
    ]
    data = {k: [] for k in columns}
    counts = Counter()
    for g, p, stat, k, ticker, cut, q, width, age, midpoint in quotes:
        if (g, p) not in idx:
            counts["unprojected"] += 1
            continue
        j = idx[g, p]
        require(cut == pmfs["cut"][j], "timestamp disagreement")
        if pmfs["outcomes"][j, 0] <= 0:
            counts["dnp"] += 1
            continue
        actual = pmfs["outcomes"][j, STATS5.index(stat) + 1]
        probs = []
        for model in MODELS:
            v = pmfs[model + "_" + stat][j].astype(float)
            require(np.all(v >= 0) and abs(v.sum() - 1) < 1e-6, "invalid pmf")
            probs.append(float(v[k:].sum() / v.sum()))
        for key, value in zip(
            columns,
            [g, p, stat, ticker, k, cut, width, age, int(actual >= k), q, midpoint, *probs],
            strict=True,
        ):
            data[key].append(value)
    e = {k: np.asarray(v) for k, v in data.items()}
    require(len(set(e["ticker"])) == len(e["ticker"]), "duplicate graded ticker")
    for k in ("ridge", "opportunity"):
        e["blend_" + k] = 0.5 * (e["market"] + e[k])
    np.savez(ROOT / (name + ".npz"), **e)
    counts["graded"] = len(e["y"])
    require(sum(counts.values()) == len(quotes), "missing grade")
    return e, counts


def summarize(e, b, details=False):
    if not np.any(b):
        return {"n": 0}
    y = e["y"][b]
    names = ["market", "midpoint", *MODELS, "blend_ridge", "blend_opportunity"]
    loss = {k: (e[k][b] - y) ** 2 for k in names}
    events, groups = np.unique(e["event"][b], return_inverse=True)
    n = np.bincount(groups)
    out = dict(
        n=len(y),
        games=len(events),
        players=len(set(e["pid"][b])),
        mean_width=float(e["width"][b].mean()),
        median_age=float(np.median(e["age"][b])),
        hit_rate=float(y.mean()),
        brier={k: float(v.mean()) for k, v in loss.items()},
        game_brier={k: float(np.mean(np.bincount(groups, weights=v) / n)) for k, v in loss.items()},
        mean_probability={k: float(e[k][b].mean()) for k in names},
    )
    if details:
        cut = e["cut"][b]
        year = np.full(len(cut), 2027)
        out["paired"] = intervals(
            year,
            cut,
            loss["market"],
            {k: v for k, v in loss.items() if k not in ("market", "midpoint")},
        )
        out["vs_control"] = intervals(
            year, cut, loss["ridge"], {"opportunity": loss["opportunity"]}
        )
        out["weekly"] = {}
        for bucket in np.unique((cut + 1800 + 3 * 86400) // 604800):
            mask = (cut + 1800 + 3 * 86400) // 604800 == bucket
            out["weekly"][str(int(bucket))] = dict(
                n=int(mask.sum()), brier={k: float(v[mask].mean()) for k, v in loss.items()}
            )
    return out


def run():
    verify()
    source = json.loads((ROOT / "counts.json").read_text())
    require(
        checksum(ROOT / "pmf.npz") == source["pmf"] and source["plan"] == PLAN, "changed forecasts"
    )
    with np.load(ROOT / "pmf.npz") as d:
        pmfs = {k: d[k] for k in d.files}
    idx = {key: i for i, key in enumerate(zip(pmfs["event"], pmfs["player"], strict=True))}
    require(len(idx) == len(pmfs["cut"]), "duplicate forecast")
    pin, counts = evidence(pinnacle(idx, pmfs["cut"]), idx, pmfs, "pinnacle")
    ref = summarize(pin, np.ones(len(pin["y"]), bool), True)
    require(
        ref["n"] == 2270 and ref["games"] == 57 and abs(ref["brier"]["ridge"] - 0.255961639) < 1e-8,
        "Pinnacle control",
    )
    print("Pinnacle", counts, ref["brier"], flush=True)
    archive = json.loads((ROOT / "archive.json").read_text())
    require(
        checksum(ROOT / "quotes.json") == archive["quotes"] and archive["plan"] == PLAN,
        "archive changed",
    )
    rows = json.loads((ROOT / "quotes.json").read_text())
    quotes = central(rows)
    e, counts = evidence(quotes, idx, pmfs, "kalshi")
    tight = e["width"] <= 0.05 + 1e-12
    fresh = e["age"] <= 120
    masks = dict(all=np.ones(len(tight), bool), tight=tight, fresh=fresh, both=tight & fresh)
    masks.update({k: e["stat"] == k for k in STATS5})
    results = {k: summarize(e, b, k in ("all", "both")) for k, b in masks.items()}
    print("Kalshi", counts, results["all"]["brier"])
    return dict(
        plan=PLAN,
        extension=EXT,
        inputs=archive["counts"],
        available_games=len({r[0] for r in rows}),
        central=len(quotes),
        coverage=counts,
        kalshi=results,
        pinnacle=ref,
    )


if __name__ == "__main__":
    (ROOT / "props.json").write_text(json.dumps(run(), allow_nan=False, indent=2))
