"""W246–247. Cross-sport transfer with one shared schema for point totals."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.bridge.evaluate import signals, simulate
from research.bridge.ladder import neighbors
from research.combinations.source import write
from research.flow.archive import OFFSETS
from research.flow.features import LEADS, mid, quotes, width
from research.lateprops.grade import paired
from research.race.models import training
from research.walkforward.clock import monday
from statseye.transfer import transfer_replay

from .archive import HERE, ROOT

MODELS = ("local", "external", "pooled")
PAIRS = [(k, ref) for k in MODELS for ref in ("carry", "own")] + [("pooled", "local")]


def data():
    sports = {}
    for sport, manifest, name in (("nba", "archive", "totals"), ("nfl", "football", "football")):
        pin = json.loads((HERE / (manifest + ".json")).read_text())
        path = ROOT / (name + ".npz")
        require(checksum(path) == pin["panel"], "bar drift")
        with np.load(path) as f:
            d = dict(f)
        if sport == "nba":
            g = training()
            totals = dict(zip(g["event"], g["totals"], strict=True))
            d["paid"] = (np.array([totals[e] for e in d["event"]])[:, None] > d["level"]).astype(
                float
            )
        sports[sport] = d
    return sports


def features(d, delay):
    """Flatten valid decisions only. Other lines can contribute if visible at issue."""
    prices, age = quotes(d["bars"])
    game = np.repeat(np.arange(len(prices)), len(LEADS))
    lead = np.tile(LEADS, len(prices))
    grid = 30 - lead - int(OFFSETS[0])
    at = grid - delay
    require(delay in (0, 1) and at.min() >= 10 and grid.max() + 5 < len(OFFSETS), "invalid clock")
    asks = prices[game, :, at]
    now = mid(asks)
    movement = np.stack([now - mid(prices[game, :, at - j]) for j in (1, 5, 10)], axis=2)
    levels = d["level"][game]
    require(not (np.isfinite(now) & ~np.isfinite(levels)).any(), "unidentified price")
    # Right padding has no quote. Scale distances only by visible levels, never future listings.
    padded = np.where(
        np.isfinite(levels),
        levels,
        np.nanmax(levels, axis=1)[:, None] + 1 + np.arange(levels.shape[1]),
    )
    z = neighbors(padded, now)
    gap = np.diff(np.sort(np.where(np.isfinite(now), levels, np.nan), axis=1), axis=1)
    scale = np.ones(len(now))
    enough = np.isfinite(gap[:, 0])
    scale[enough] = np.nanmedian(gap[enough], axis=1)
    z[:, :, 2:4] /= scale[:, None, None]
    row, j = np.nonzero(np.isfinite(now))
    i = game[row]
    current = asks[row, j]
    q = now[row, j]
    ages = age[i, j, at[row]]
    w = width(current)
    change = movement[row, j]
    count = np.isfinite(movement).sum(1)[row] - np.isfinite(change)
    others = (np.nansum(movement, axis=1)[row] - np.nan_to_num(change)) / np.maximum(count, 1)
    own = np.column_stack([lead[row], q, w, ages, np.nan_to_num(change), np.isnan(change)])
    aux = np.column_stack([z[row, j], others, count == 0])
    linked = np.column_stack([own, aux, aux * (ages > 0)[:, None], aux * (w > 0.01000001)[:, None]])
    future = grid[row] + 5
    return dict(
        i=i * levels.shape[1] + j,
        game=i,
        grid=grid[row],
        time=d["cut"][i] + (30 - lead[row]) * 60,
        release=d["cut"][i] + 45000,
        offers=current[:, None, None, :],
        base=q,
        own=own,
        linked=linked,
        interp=aux[:, 0],
        tight=w <= 0.01000001,
        paid=d["paid"][i, j],
        future=mid(prices[i, j, future])[:, None],
        exact=age[i, j, future] == 0,
    )


def forecasts(panels, first):
    def combine(k):
        return np.concatenate([p[k] for p in panels.values()])

    at, ready, q = map(combine, ("time", "release", "base"))
    target = combine("future")[:, 0] - q
    domains = np.concatenate([np.full(len(p["time"]), s) for s, p in panels.items()])
    week = monday(at)
    test = week >= first + 14 * 86400
    predictions = dict(carry=q.copy(), fixed=np.clip(q + 0.1 * combine("interp"), 0, 1))
    audit = {}
    for key, methods in (("own", ("local",)), ("linked", MODELS)):
        for k in methods:
            predictions["own" if key == "own" else k] = np.full_like(q, np.nan)
        for batch in transfer_replay(combine(key), domains, at, ready, target, fit_at=week):
            ix = batch.indices
            if not test[ix[0]]:
                continue
            audit[str(batch.boundary)] = batch.released
            for k in methods:
                delta = np.clip(getattr(batch, k), -0.05, 0.05)
                predictions["own" if key == "own" else k][ix] = np.clip(q[ix] + delta, 0, 1)
    for v in predictions.values():
        require(np.isfinite(v[test]).all(), "missing training")
        v[~test] = np.nan
    return {s: {k: v[domains == s] for k, v in predictions.items()} for s in panels}, audit


def audit_future(raw, panels, p, delay, first):
    pivot = int(
        np.median(
            np.concatenate([a["time"][np.isfinite(p[k]["local"])] for k, a in panels.items()])
        )
    )
    alt = {}
    for k, d in raw.items():
        later = d["cut"][:, None] + OFFSETS * 60 > pivot - delay * 60
        bars = d["bars"].copy()
        bars[later[:, None, :] & np.isfinite(bars[..., 0]), :2] = [0.64, 0.37]
        alt[k] = features(dict(d, bars=bars), delay)
    other, _ = forecasts(alt, first)
    out = {}
    for s, a in panels.items():
        before = (a["time"] <= pivot) & np.isfinite(p[s]["local"])
        for key in ("time", "i", "grid"):
            np.testing.assert_array_equal(a[key], alt[s][key])
        np.testing.assert_array_equal(a["linked"][before], alt[s]["linked"][before])
        for k, v in p[s].items():
            np.testing.assert_array_equal(v[before], other[s][k][before])
        changed = int((abs(p[s]["local"] - other[s]["local"]) > 1e-9).sum())
        require(before.any() and changed > 0, "weak future mutation")
        out[s] = dict(pivot=pivot, unchanged=int(before.sum()), changed_later=changed)
    return out


def score(a, p, y, mask):
    valid = mask & np.isfinite(y)
    frame = dict(event=a["game"][valid], cut=a["time"][valid])
    loss = {k: ((v[valid] - y[valid]) * 100) ** 2 for k, v in p.items()}
    return dict(
        issued=int(mask.sum()),
        n=int(valid.sum()),
        games=len(set(frame["event"])),
        mse={k: v.mean() for k, v in loss.items()},
        tests=paired(frame, loss, PAIRS),
    )


def analyze(d, a, p):
    eligible = np.isfinite(p["local"])
    result = {}
    for name, use in (
        ("all", eligible),
        ("tight", eligible & a["tight"]),
        ("exact", eligible & a["exact"]),
        ("tight_exact", eligible & a["tight"] & a["exact"]),
    ):
        result[name] = score(a, p, a["future"][:, 0], use)
    result["settlement"] = score(a, p, a["paid"], eligible)
    raw = dict(bars=d["bars"].reshape(-1, 1, 1, len(OFFSETS), 5), paid=d["paid"].reshape(-1, 1, 1))
    execution = {}
    for k in MODELS:
        orders, best = signals(a, 0, p[k])
        execution[k] = dict(
            best=best,
            scenarios={
                f"lag{lag}_volume{int(volume)}": simulate(raw, a, 0, orders, lag, volume)
                for lag in (1, 3)
                for volume in (False, True)
            },
        )
    return dict(result, execution=execution)


def run():
    raw = data()
    first = max(d["cut"].min() + 1800 for d in raw.values())
    results = {}
    for delay in (0, 1):
        panels = {s: features(d, delay) for s, d in raw.items()}
        p, training = forecasts(panels, first)
        control = audit_future(raw, panels, p, delay, first)
        rows = {}
        for s, d in raw.items():
            rows[s] = analyze(d, panels[s], p[s])
            print(delay, s, rows[s]["all"]["n"], rows[s]["all"]["mse"], flush=True)
        results[str(delay)] = dict(training=training, control=control, sports=rows)
    passed = {
        k: all(
            x["all"]["tests"][k + "_vs_" + ref][group]["interval"][1] < 0
            for result in results.values()
            for x in result["sports"].values()
            for ref in ("own", "carry")
            for group in ("week", "game")
        )
        for k in MODELS
    }
    print(passed, flush=True)
    write(
        ROOT / "totals.json",
        dict(
            plan=checksum(HERE / "totals.md"),
            nba=checksum(HERE / "archive.json"),
            nfl=checksum(HERE / "football.json"),
            passed=passed,
            results=results,
        ),
    )


if __name__ == "__main__":
    run()
