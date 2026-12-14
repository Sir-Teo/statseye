"""W48. Winner-implied fair spreads and a longer exact-margin diagnostic."""

from dataclasses import replace

import numpy as np

from research.arena.data import checksum, require
from research.bridge.meta import winners
from research.flow.features import mid, quotes, width
from research.walkforward.clock import monday
from research.walkforward.longrun import sample
from research.winners.strength import spread_release

from .market import BASE, DECISION, archive, execution, infer, orders
from .model import HERE, compare, density, fit, save
from .transfer import grade


def smooth(x, y):
    cuts = [1, 3, 6, 9, 14, 24]
    group = np.searchsorted(cuts, np.abs(BASE.support))
    expected = np.bincount(group, weights=density(BASE, x).sum(0), minlength=7)
    count = np.bincount(np.searchsorted(cuts, np.abs(y)), minlength=7)
    factors = np.clip((count + 5) / (expected + 5), 0.1, 10)
    return replace(
        BASE, weights=(0.0, *map(float, factors[np.searchsorted(cuts, np.arange(1, 26))]))
    )


def recover(law, w):
    grid = np.linspace(-50, 50, 2001)
    mass = density(law, grid)
    win = mass[:, law.bound + 1 :].sum(1)
    require(((w >= win[0]) & (w <= win[-1])).all(), "probability outside grid")
    right = np.searchsorted(win, w).clip(1, len(win) - 1)
    a = ((w - win[right - 1]) / (win[right] - win[right - 1]))[:, None]
    p = (1 - a) * mass[right - 1] + a * mass[right]
    np.testing.assert_allclose(p[:, law.bound + 1 :].sum(1), w, atol=1e-12, rtol=0)
    return p


def long_test():
    g = sample()
    d = winners()
    lookup = {v: i for i, v in enumerate(g["event"])}
    row = np.array([lookup[k] for k in d["event"]])
    margin = g["margin"][row]
    require(
        np.array_equal(d["cut"], g["cut"][row])
        and np.array_equal(d["paid"], margin > 0)
        and np.array_equal(d["year"], g["year"][row]),
        "winner join",
    )
    past = (g["year"] < 2026) & (spread_release(g) < min(d["cut"]))
    x, y = g["spread"][past], g["margin"][past]
    w = mid(quotes(d["bars"][:, :, : DECISION + 1])[0][:, :, -1]).mean(1)
    ok = np.isfinite(w)
    year, week = d["year"][ok], monday(d["cut"][ok])
    loss = {
        k: grade(recover(law, w[ok]), margin[ok], False)
        for k, law in dict(flat=BASE, learned=fit(BASE, x, y), smooth=smooth(x, y)).items()
    }
    return dict(
        training=len(y),
        available=len(w),
        used=int(ok.sum()),
        comparisons={
            k: {s: compare(week, loss["flat"][s], loss[k][s], 4, year) for s in ("exact", "rps")}
            for k in ("learned", "smooth")
        },
        seasons={
            str(t): {
                k: {s: float(v[year == t].mean()) for s, v in scores.items()}
                for k, scores in loss.items()
            }
            for t in np.unique(year)
        },
    )


def losses(quote, pred, y, mask, days):
    has = mask.any(1)

    def avg(x):
        return np.where(mask, x, 0).sum(1)[has] / mask.sum(1)[has]

    def log(p):
        return float(avg(-np.log(np.clip(np.where(y, p, 1 - p), 1e-12, 1))).mean())

    return dict(
        brier=compare(days[has], avg((quote - y) ** 2), avg((pred - y) ** 2), 8),
        raw_log=log(quote),
        log=log(pred),
        books=int(mask.sum()),
    )


def trades(pred, price, d, mask):
    order = orders(pred, np.where(mask[..., None], price, np.nan))

    def report(limit, lag, v):
        s, r, a = order
        return execution((s & limit, r, a), price, d["spread"], d["paid"], lag, v, winner_routes=0)

    days = d["date"]
    all_rows = np.ones(len(price), bool)
    return dict(
        replay={f"{lag}m_vol{v}": report(all_rows, lag, v) for lag in (1, 3, 5) for v in (0, 1)},
        dates={day: report(days == day, 1, False) for day in np.unique(days[order[0]])},
    )


def run():
    d, law, _, _ = archive()
    result = {}
    for delay in (0, 1):
        bars = np.concatenate((d["winner"], d["spread"]), axis=1)
        prices, age = quotes(bars[:, :, : DECISION + 1 - delay])
        q = prices[:, :, -1]
        p = infer(law, d["level"], q, age[:, :, -1])["anchor"][:, 2:]
        price = q[:, 2:]
        raw = mid(price)
        reports = {}
        for k, v in (("anchor", p), ("blend", 0.5 * (p + raw))):
            for subset, mask in (("all", np.isfinite(raw)), ("cent", width(price) <= 0.01000001)):
                score = losses(raw, v, d["paid"], mask, d["date"])
                pnl = trades(v, price, d, mask)
                reports[k + "_" + subset] = dict(score=score, **pnl)
                print(
                    delay,
                    k,
                    subset,
                    score["brier"],
                    [(r["observed"], r["net"]) for r in pnl["replay"].values()],
                )
        result[str(delay)] = reports
    wide = long_test()
    print(wide)
    save("anchor", dict(protocol=checksum(HERE / "anchor.md"), wide=wide, reports=result))


if __name__ == "__main__":
    run()
