"""Chronological transfer between game and player thresholds without event labels."""

import json
from datetime import UTC, datetime

import numpy as np

from research.arena.data import checksum, require
from research.flow.archive import OFFSETS
from research.flow.features import LEADS, mid, quotes, width
from research.walkforward.clock import Ridge, monday
from statseye.ladder import COLUMNS, Ladder, PriceChange, Quote
from statseye.nba_feeds import ET

from .evaluate import signals, simulate
from .ladder import load, neighbors
from .meta import HERE, ROOT, save


def build(player):
    if player:
        meta = json.loads((HERE / "players.json").read_text())
        require(
            checksum(ROOT / "players.npz") == meta["panel"]
            and checksum(HERE / "props.md") == meta["plan"],
            "player drift",
        )
        with np.load(ROOT / "players.npz") as f:
            cut, levels, bars, game, stat = (
                f[k] for k in ("cut", "levels", "bars", "event", "stat")
            )
        offsets = np.arange(-10, 1)
        leads = [35]
    else:
        d = load()
        cut, levels, bars = d["cut"], d["level"], d["spread"]
        game = np.arange(len(cut))
        stat = np.full(len(cut), "margin")
        offsets = OFFSETS
        leads = LEADS
    date = np.array([str(datetime.fromtimestamp(t + 1800, ET).date()) for t in cut])
    return dict(
        cut=cut,
        bars=bars,
        game=game,
        stat=stat,
        date=date,
        levels=levels,
        offsets=offsets,
        leads=leads,
    )


def features(d, delay):
    offers, age = quotes(d["bars"])
    i = np.repeat(np.arange(len(offers)), len(d["leads"]))
    lead = np.tile(d["leads"], len(offers))
    grid = 30 - lead - d["offsets"][0]
    at = grid - delay
    start = offers[i, :, at]
    now = mid(start)
    change = now - mid(offers[i, :, at - 1])
    delta = np.nan_to_num(change)
    n = np.isfinite(change).sum(1)[:, None] - np.isfinite(change)
    other = (delta.sum(1)[:, None] - delta) / np.maximum(1, n)
    aux = np.concatenate(
        (neighbors(d["levels"][i], now), other[:, :, None], (n == 0)[:, :, None]), axis=2
    )
    r, s = np.nonzero(np.isfinite(now))
    own = np.column_stack(
        (now[r, s], width(start[r, s]), age[i[r], s, at[r]], delta[r, s], np.isnan(change[r, s]))
    )
    z = aux[r, s]
    x = np.column_stack((own, z, z * (own[:, 2:3] > 0), z * (own[:, 1:2] > 0.01000001)))
    require(x.shape[1] == len(COLUMNS) and np.isfinite(x).all(), "bad features")
    g = i[r]
    q = dict(
        own=own,
        linked=x,
        base=own[:, 0],
        width=own[:, 1],
        time=d["cut"][g] + (30 - lead[r]) * 60,
        game=d["game"][g],
        date=d["date"][g],
        stat=d["stat"][g],
        release=d["cut"][g] + 45000,
        future=mid(offers[g, s, grid[r] + 5])[:, None],
        exact=age[g, s, grid[r] + 5] == 0,
        offers=start[r, s, None, None, :],
        i=g * offers.shape[1] + s,
        grid=grid[r],
        row=g,
        col=s,
        at=at[r],
        first=int(d["cut"].min() + 1800),
    )
    return q


def train(source, dest):
    week = monday(dest["time"])
    test = week >= dest["first"] + 14 * 86400
    y = source["future"][:, 0] - source["base"]
    p = dict(carry=dest["base"].copy())
    audit = {}
    for name in ("own", "linked"):
        x = source[name]
        p[name] = np.full(len(test), np.nan)
        model = Ridge(x.shape[1], 1, lam=500)
        used = np.zeros(len(x), bool)
        for t in np.unique(week[test]):
            dest_rows = week == t
            fit = (source["release"] <= t) & np.isfinite(y)
            take = fit & ~used
            used = fit
            require(
                fit.any() and source["release"][fit].max() <= dest["time"][dest_rows].min(),
                "overlap",
            )
            model.add(x[take], y[take, None])
            delta = model.predict(dest[name][dest_rows])[:, 0]
            p[name][dest_rows] = np.clip(
                dest["base"][dest_rows] + np.clip(delta, -0.05, 0.05), 0, 1
            )
            if name == "linked":
                coef, intercept = model.coef
                audit[str(t)] = dict(
                    n=model.n,
                    through=int(source["release"][fit].max()),
                    weights=coef[:, 0].tolist(),
                    bias=float(intercept[0]),
                )
        require(np.isfinite(p[name][test]).all(), "missing prediction")
    return p, test, audit


def timestamp(t):
    return datetime.fromtimestamp(float(t), UTC)


def portable(d, q, p, test, fits):
    # Replay every eligible ladder from the clock prefix sufficient for both age checks.
    grouped = {}
    for j in np.flatnonzero(test):
        grouped.setdefault((q["row"][j], q["at"][j]), []).append(j)
    checked = 0
    worst = 0
    models = {
        int(t): PriceChange(timestamp(v["through"]), v["bias"], tuple(v["weights"]))
        for t, v in fits.items()
    }
    for (i, t), ix in grouped.items():
        state = Ladder()
        for k in range(t - 3, t + 1):
            stamp = timestamp(d["cut"][i] + d["offsets"][k] * 60)
            b = d["bars"][i, :, k]
            for col in np.flatnonzero(b[:, 4] == 1):
                a, no = b[col, :2]
                bid, ask = (float(1 - no), float(a)) if np.isfinite(a) else (None, None)
                state.observe(Quote(float(d["levels"][i, col]), stamp, bid, ask))
        level = d["levels"][i]
        live = state.features(stamp)
        price = models[monday(q["time"][ix[0]])].predict(state, stamp)
        require(len(live) == len(ix), "portable coverage")
        for j in ix:
            z = level[q["col"][j]]
            diff = np.max(abs(q["linked"][j] - live[z]))
            worst = max(worst, float(diff), float(abs(p["linked"][j] - price[z])))
            checked += 1
    require(checked == test.sum() and worst < 1e-12, "portable feature drift")
    return dict(checked=checked, max_error=worst)


def compare(q, p, use):
    valid = use & np.isfinite(q["future"][:, 0])
    target = q["future"][valid, 0]
    dates, idx = np.unique(q["date"][valid], return_inverse=True)
    n = np.bincount(idx)
    draws = np.random.default_rng(20261214).multinomial(
        len(dates), np.full(len(dates), 1 / len(dates)), size=10000
    )
    scores = {k: ((v[valid] - target) * 100) ** 2 for k, v in p.items()}
    result = dict(
        n=len(target),
        games=len(np.unique(q["game"][valid])),
        dates=len(dates),
        missing=int(use.sum() - len(target)),
        mse={k: float(v.mean()) for k, v in scores.items()},
    )
    imputed = np.where(valid, q["future"][:, 0], q["base"])
    result["unchanged_if_missing"] = {
        k: float(np.mean(((v[use] - imputed[use]) * 100) ** 2)) for k, v in p.items()
    }
    for k in ("carry", "own"):
        delta = scores["linked"] - scores[k]
        boot = draws @ np.bincount(idx, weights=delta) / (draws @ n)
        result[k] = dict(
            delta=float(delta.mean()),
            bounds=np.quantile(boot, [0.025 / 12, 1 - 0.025 / 12]).tolist(),
        )
    return result


def economic(d, q, p):
    # Price-only archive. We cannot infer realized payouts here.
    raw = dict(
        bars=d["bars"].reshape(-1, 1, 1, len(d["offsets"]), 5),
        paid=np.full((d["levels"].size, 1, 1), np.nan),
    )
    orders, best = signals(q, 0, p["linked"])
    scenarios = {}
    for lag in (1, 3):
        for v in (False, True):
            row = simulate(raw, q, 0, orders, lag, v)
            del row["held_net"]
            scenarios[f"lag{lag}_volume{int(v)}"] = row
    return dict(best=best, scenarios=scenarios)


def stress(d, pivot, delay):
    after = d["cut"][:, None] + d["offsets"] * 60 > pivot - delay * 60
    bars = d["bars"].copy()
    mask = after[:, None, :] & np.isfinite(bars[..., 0])
    bars[mask, :2] = [0.6, 0.41]
    return features(dict(d, bars=bars), delay)


def main():
    result = dict(
        plan=checksum(HERE / "props.md"),
        player=checksum(HERE / "players.json"),
        spreads=checksum(HERE / "collection.json"),
        columns=COLUMNS,
        results={},
    )
    data = {"props": build(True), "game": build(False)}
    for lag in (0, 1):
        q = {k: features(v, lag) for k, v in data.items()}
        pivot = int(instant_pivot())
        changed = {k: stress(v, pivot, lag) for k, v in data.items()}
        for source, target in (("game", "props"), ("props", "props"), ("props", "game")):
            name = source + "_to_" + target
            dest = q[target]
            p, test, fit = train(q[source], dest)
            alt, _, _ = train(changed[source], changed[target])
            prior = test & (dest["time"] <= pivot)
            later = int((abs(alt["linked"] - p["linked"]) > 1e-10).sum())
            require(
                prior.any()
                and later > 0
                and np.array_equal(alt["linked"][prior], p["linked"][prior]),
                "leakage",
            )
            report = dict(
                all=compare(dest, p, test),
                tight=compare(dest, p, test & (dest["width"] <= 0.01000001)),
                exact=compare(dest, p, test & dest["exact"]),
                fit=fit,
                prior=int(prior.sum()),
                changed=later,
                execution=economic(data[target], dest, p),
                stats={
                    str(k): compare(dest, p, test & (dest["stat"] == k))
                    for k in np.unique(dest["stat"])
                },
            )
            if source != target:
                report["portable"] = portable(data[target], dest, p, test, fit)
            print(lag, name, report["all"], flush=True)
            result["results"].setdefault(name, {})[str(lag)] = report
    result["gate"] = {
        k: all(v["all"][ref]["bounds"][1] < 0 for v in rows.values() for ref in ("carry", "own"))
        for k, rows in result["results"].items()
    }
    save("transfer", result)


def instant_pivot():
    return datetime(2026, 11, 23, 0, 25, tzinfo=UTC).timestamp()


if __name__ == "__main__":
    main()
