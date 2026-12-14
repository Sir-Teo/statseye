"""W83. Transfer a movement model to the full W42 player ladder panel."""

import numpy as np

from research.arena.data import checksum, require
from research.bridge.ladder import neighbors
from research.bridge.transfer import build
from research.flow.features import mid, quotes, width

from .data import HERE, compare, save
from .movement import contrasts, diagnostics, interact, issue, price


def history(levels, bars):
    """Only pass bars available at issue. Last axis of outputs indexes signals."""
    require(bars.shape[2] >= 4, "short history")
    book, age = quotes(bars)
    now = mid(book[:, :, -1])
    movement = []
    for lag in (1, 3):
        changes = now - mid(book[:, :, -1 - lag])
        valid = np.isfinite(changes)
        count = valid.sum(1, keepdims=True) - valid
        own = np.nan_to_num(changes)
        other = (own.sum(1, keepdims=True) - own) / np.maximum(1, count)
        movement.extend([own, other])
    gap = neighbors(levels, now)[..., 0]
    z = np.log(now / (1 - now))
    correction = neighbors(levels, z)[..., 0]
    alt = 1 / (1 + np.exp(-z - correction))
    shape = np.stack((gap, np.where(correction == 0, 0, alt - now)), axis=-1)
    return now, age[:, :, -1], width(book[:, :, -1]), np.stack(movement, axis=-1), shape


def features(a, at, cut):
    now, age, w, change, shape = history(a["levels"], a["bars"][:, :, : at + 1])
    i, j = np.nonzero(np.isclose(w, 0.01, rtol=0, atol=1e-8))
    d = dict(event=a["game"][i], cut=cut[i], midpoint=now[i, j], age=age[i, j])
    stat = a["stat"][i]
    base = price(stat, now[i, j], age[i, j])
    past = np.column_stack((base, interact(stat, *change[i, j].T)))
    full = np.column_stack((past, interact(stat, *shape[i, j].T)))
    return d, dict(price=base, history=past, ladder=full), i, j


def panel(a, delay):
    d, x, i, j = features(a, 5 - delay, a["cut"] - 300)
    return d, x, mid(a["bars"][i, j, 10])


def run():
    a = build(True)
    arms = {}
    reports = {}
    parts = []
    for delay in (0, 1):
        d, x, y = panel(a, delay)
        parts.append(d)
        p, audit = issue(d, x, y, 5)
        reports[str(delay)] = dict(audit=audit, coverage=diagnostics(d, y, p))
        for k, v in contrasts(d, y, p).items():
            arms[f"{delay}m/{k}"] = (delay, v)
    both = {k: np.concatenate([d[k] for d in parts]) for k in ("event", "cut")}
    family = {}
    for k, (delay, v) in arms.items():
        pad = np.full(len(parts[1 - delay]["cut"]), np.nan)
        family[k] = tuple(np.r_[pad, s] if delay else np.r_[s, pad] for s in v)
    stats = compare(both, family)
    save(
        "ladder",
        protocol=checksum(HERE / "movement.md"),
        w42=checksum(HERE.parent / "bridge/players.json"),
        detail=reports,
        scores=stats,
    )
    for k, r in stats.items():
        print(
            k,
            r["n"],
            round(100 * r["delta"] / r["base"], 2),
            r["game"]["interval"],
            r["week"]["interval"],
        )


if __name__ == "__main__":
    run()
