"""W81–82. Test the incremental value of sports history and execution costs."""

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import STATS
from research.edge.execution import fee
from research.flow.features import mid

from .corrections import adjust
from .data import HERE, ROOT, compare, load, save


def interact(stat, *signals):
    require(np.isin(stat, STATS).all(), "unexpected statistic")
    group = np.column_stack((np.ones(len(stat)), *[stat == k for k in STATS]))
    return np.column_stack([s[:, None] * group for s in signals])


def price(stat, p, age):
    gap = 0.5 - p
    return interact(stat, gap, gap**3, gap * age)


def inputs(d):
    tree = load("space")
    np.testing.assert_array_equal(tree["ticker"], d["ticker"])
    stat, q = d["stat"], d["midpoint"]
    x = price(stat, q, d["age"] / 60)
    out = dict(price=x)
    for name, v in (
        ("sports", d["sports"] - q),
        ("linked", tree["tree"] - d["sports"]),
        ("W17", d["W17"] - q),
    ):
        x = np.column_stack((x, interact(stat, v)))
        out[name] = x
    return out


def issue(d, x, y, minutes):
    t, base = d["cut"], d["midpoint"]
    release = np.where(np.isfinite(y), t + (minutes + 1) * 60, np.inf)
    pivot = np.sort(t)[len(t) // 2]
    earlier = t <= pivot
    stress = np.where(release > pivot, 1 - y, y)
    report = {}
    forecasts = {}
    for k, v in x.items():
        f = adjust(v, t, release, base, y, floor=0)
        alt = adjust(v, t, release, base, stress, floor=0)
        require(np.array_equal(f[earlier], alt[earlier]) and np.any(f != alt), "future feedback")
        forecasts[k] = f
        report[k] = dict(unchanged=int(earlier.sum()), changed=int((alt != f).sum()))
        if "archive" in d:
            a = d["archive"]
            require(t[~a].max() + 3600 < t[a].min(), "overlapping seasons")
            frozen = adjust(v, t, np.where(a, np.inf, release), base, y, floor=0)
            report[k]["frozen_recent_mse"] = float(np.nanmean((frozen[a] - y[a]) ** 2))
    return forecasts, report


def contrasts(d, y, p):
    out = {}
    loss = {"carry": (d["midpoint"] - y) ** 2}
    prev = "carry"
    for k, x in p.items():
        loss[k] = (x - y) ** 2
        for ref in dict.fromkeys(["carry", prev]):
            out[k + "_vs_" + ref] = (loss[ref], loss[k])
        prev = k
    return out


def diagnostics(d, y, p):
    observed = np.isfinite(y)
    base = d["midpoint"]
    out = {}
    for name, mask in dict(
        all=observed,
        current=observed & (d["age"] == 0),
        stale=observed & (d["age"] > 0),
        flat_missing=np.ones(len(y), bool),
    ).items():
        target = np.where(observed, y, base)[mask]
        scores = (
            {k: float(np.mean((v[mask] - target) ** 2)) for k, v in dict(carry=base, **p).items()}
            if mask.any()
            else {}
        )
        out[name] = dict(n=int(mask.sum()), mse=scores)
    return out


def simulate(d, p, delay, volume):
    q, half = d["midpoint"], d["width"][:, None] / 2
    ask = np.column_stack((q, 1 - q)) + half
    close_ask = np.clip(np.column_stack((1 - p, p)) + half, 0, 1)
    edge = 1 - ask - fee(ask) - close_ask - fee(close_ask)
    side = edge.argmax(axis=1)
    active = edge.max(axis=1) >= 0.01 - 1e-10
    ix = np.arange(len(p))
    enter = d["close"][ix, delay - 1, side]
    exit_price = d["close"][ix, 4, 1 - side]
    matched = active & (enter <= ask[ix, side] + 1e-9)
    if volume:
        matched &= d["volume"][:, delay - 1] >= 1
    closed = matched & np.isfinite(exit_price)
    if volume:
        closed &= d["volume"][:, 4] >= 1
    payout = np.where(side, 1 - d["paid"], d["paid"])
    cost = enter + fee(enter)
    hold = payout - cost
    money = np.where(closed, 1 - exit_price - fee(exit_price) - cost, hold)
    return dict(
        signals=int(active.sum()),
        matched=int(matched.sum()),
        exited=int(closed.sum()),
        held=int((matched & ~closed).sum()),
        net=float(money[matched].sum()),
        hold_all=float(hold[matched].sum()),
        best_projected=float(edge.max()),
    )


def run():
    d = load()
    x = inputs(d)
    detail = {}
    for minutes in [1, 3, 5]:
        y = mid(d["close"][:, minutes - 1])
        p, audit = issue(d, x, y, minutes)
        detail[str(minutes)] = dict(coverage=diagnostics(d, y, p), audit=audit)
    scores = compare(d, contrasts(d, y, p))
    trades = {
        k: {
            f"{delay}m/{rule}": simulate(d, v, delay, rule == "volume")
            for delay in (1, 3)
            for rule in ("exact", "volume")
        }
        for k, v in p.items()
    }
    path = ROOT / "movement.npz"
    np.savez(path, ticker=d["ticker"], **p)
    save(
        "movement",
        protocol=checksum(HERE / "movement.md"),
        file=checksum(path),
        detail=detail,
        scores=scores,
        trades=trades,
    )
    for k, v in scores.items():
        print(k, v["delta"], v["game"]["interval"], v["week"]["interval"])
    print({k: v["1m/exact"] for k, v in trades.items()})


if __name__ == "__main__":
    run()
