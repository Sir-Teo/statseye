"""W413. Online corrections with distinct information sets and shared release gates."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.walkforward.clock import Ridge, blocks

from .panel import DELAYS, HERE, MODELS, OUTCOMES, ROOT, STATS, load, target


def peers(values, keys, valid):
    # Strictly leave out the target instrument, including in the denominator.
    num = np.where(valid, values, 0)
    n = np.bincount(keys, weights=valid.astype(float))[keys] - valid
    total = np.bincount(keys, weights=num)[keys] - num
    return np.where(n > 0, total / np.maximum(n, 1), 0), n


def neighbors(d, move, valid, volume):
    p = d["market"]
    s = d["strike"]
    ix = d["participant"]
    stat = np.array([STATS.index(k) for k in d["stat"]])
    levels = ix * len(STATS) + stat
    order = np.lexsort((s, levels))
    left, right = np.empty_like(order), np.empty_like(order)
    left[order] = np.roll(order, 1)
    right[order] = np.roll(order, -1)
    low = (levels[left] == levels) & (left != np.arange(len(p)))
    high = (levels[right] == levels) & (right != np.arange(len(p)))
    dl = (s - s[left]) * low
    dr = (s[right] - s) * high
    require((dl[low] > 0).all() and (dr[high] > 0).all(), "duplicate threshold")
    both = low & high
    gap = np.where(both, (dr * p[left] + dl * p[right]) / np.maximum(dl + dr, 1) - p, 0)
    features = [
        low,
        high,
        dl,
        dr,
        gap,
        np.maximum(p - p[left], 0) * low,
        np.maximum(p[right] - p, 0) * high,
    ]
    for group in (levels, ix):
        other, n = peers(move, group, valid)
        vol, _ = peers(volume, group, np.ones(len(p), bool))
        features.extend((other, n > 0, np.log1p(n), volume - vol))
    return np.column_stack(features)


def features(d):
    p = d["market"]
    stat = np.column_stack([d["stat"] == k for k in STATS])
    width = d["width"]
    live = d["bars"][:, 3, 4]
    volume = np.log1p(np.nan_to_num(live, nan=0))
    active = live >= 1
    gap = 0.5 - p
    own = [
        gap,
        gap**3,
        width,
        width * gap,
        width * gap**3,
        volume,
        active,
        ~np.isfinite(live),
        stat,
    ]
    for j in range(3):
        bars = d["bars"][:, j]
        prev = (1 + bars[:, 0] - bars[:, 1]) / 2
        valid = np.isfinite(prev)
        delta = np.where(valid, p - prev, 0)
        prev_width = np.where(valid, bars[:, 0] + bars[:, 1] - 1, 0)
        own.extend(
            (
                valid,
                delta,
                abs(delta),
                np.sign(delta),
                prev_width,
                prev_width * delta,
                np.log1p(np.nan_to_num(bars[:, 4], nan=0)),
                ~np.isfinite(bars[:, 4]),
            )
        )
    # The last lag above ends exactly one minute before this issue.
    peer = neighbors(d, delta, valid, volume)

    def sports(k):
        x = (d[k] - p).clip(-0.25, 0.25)
        return np.column_stack(
            (
                x,
                np.sign(x),
                abs(x),
                x[:, None] * stat,
                x * active,
                x * volume,
                x * gap,
                x * gap**2,
                x * width,
            )
        )

    def interact(columns):
        v = np.column_stack(columns).astype(float)
        tight = (width <= 0.010000001)[:, None]
        return np.column_stack([v, tight, v * tight])

    return dict(
        own=interact(own),
        ladder=interact([*own, peer]),
        half=interact([*own, peer, sports("half")]),
        role=interact([*own, peer, sports("role")]),
    )


def predict(x, cut, ready, y):
    require(
        (ready > cut).all() and np.isfinite(x).all() and np.isfinite(y).all(),
        "input timing or data",
    )
    model = Ridge(x.shape[1], y.shape[1], lam=1000)
    pred = np.zeros_like(y)
    for t, rows, arrived in blocks(cut, ready):
        if len(arrived):
            require(ready[arrived].max() <= t, "premature release")
            model.add(x[arrived], y[arrived])
        if model.n:
            pred[rows] = model.predict(x[rows]).clip(-0.08, 0.08)
    return pred


def fit(d, x, h):
    target_data = target(d, h)
    y = np.column_stack([target_data[k] for k in OUTCOMES])
    cut = d["cut"]
    ready = cut + 60 * (h + 1)
    current = d["recent"]
    pivot = int(np.median(cut[current]))
    early = cut <= pivot
    late = ready > pivot
    altered = np.where(late[:, None], y + 0.02, y)
    audit = dict(early=int(early.sum()), pending=int((early & late).sum()), pivot=pivot, models={})
    result = {}
    for name, a in x.items():
        z = predict(a, cut, ready, y)
        alt = predict(a, cut, ready, altered)
        np.testing.assert_array_equal(z[early], alt[early])
        require((z[~early] != alt[~early]).any(), "inert perturbation")
        audit["models"][name] = dict(width=a.shape[1], changed=int((z != alt).any(1).sum()))
        cold = z.copy()
        cold[current] = predict(a[current], cut[current], ready[current], y[current])
        for mode, raw in (
            ("normal", z),
            ("cold", cold),
            ("delay", predict(a, cut, ready + 172800, y)),
        ):
            # No change forecast may move the current midpoint outside the support.
            lo = -d["market"][:, None]
            result[mode + "_" + name] = np.clip(raw, lo, 1 + lo)
    return result, audit


def read(d, h):
    ref = json.loads((HERE / "model.json").read_text())
    path = ROOT / f"forecast-{h}.npz"
    require(
        ref["source"] == checksum(HERE / "panel.json")
        and ref["reports"][str(h)]["file"] == checksum(path),
        "forecast hash",
    )
    with np.load(path) as f:
        np.testing.assert_array_equal(d["ticker"], f["ticker"])
        np.testing.assert_array_equal(d["cut"], f["cut"])
        return {
            k: {name: f[k + "_" + name] for name in MODELS} for k in ("normal", "delay", "cold")
        }


def run():
    d = load()
    x = features(d)
    # Nothing to the right of the current bar is allowed in a live feature.
    bars = d["bars"].copy()
    bars[:, 4:, :] = 1
    audited = features(
        dict(d, bars=bars, paid=1 - d["paid"], actual=1 - d["actual"], after=np.zeros(len(bars)))
    )
    for k, v in x.items():
        np.testing.assert_array_equal(audited[k], v)
    out = {}
    for h in DELAYS:
        labels, audit = fit(d, x, h)
        path = ROOT / f"forecast-{h}.npz"
        np.savez_compressed(path, ticker=d["ticker"], cut=d["cut"], **labels)
        out[str(h)] = dict(file=checksum(path), audit=audit)
        print(h, audit, flush=True)
    write(ROOT / "model.json", dict(source=checksum(HERE / "panel.json"), reports=out))


if __name__ == "__main__":
    run()
