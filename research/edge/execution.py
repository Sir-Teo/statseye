"""One-contract research simulator. No broker or trading interface."""

import numpy as np

from research.arena.data import require


def fee(price, rate=0.07, unit=100):
    """Round total debit up to the specified precision for a single taker."""
    base = price + rate * price * (1 - price)
    return np.ceil(base * unit - 1e-9) / unit - price


def intents(p, asks, eligible, rate=0.07, unit=100, extra=0):
    require(
        asks.shape == (len(p), 2)
        and np.all((asks[eligible] > 0) & (asks[eligible] < 1))
        and np.all(asks[eligible].sum(1) >= 1 - 1e-9),
        "invalid offer",
    )
    require(
        np.isfinite(p[eligible]).all() and ((p[eligible] >= 0) & (p[eligible] <= 1)).all(),
        "invalid forecast",
    )
    value = np.column_stack((p, 1 - p)) - asks - fee(asks, rate, unit) - extra
    side = value.argmax(axis=1)
    edge = value.max(axis=1)
    return eligible & (edge >= 0.01 - 1e-10), side, edge


def one_per_game(mask, edge, event):
    best = {}
    for i in np.flatnonzero(mask):
        if event[i] not in best or edge[i] > edge[best[event[i]]]:
            best[event[i]] = i
    subset = np.zeros(len(mask), bool)
    subset[list(best.values())] = True
    return subset


def report(
    history,
    side,
    events,
    times,
    limits,
    next_asks,
    payout,
    later,
    rate=0.07,
    unit=100,
    extra=0,
    detail=False,
):
    # No time travel or side switching. A different ticker cannot replace the order.
    i = np.flatnonzero(history)
    price = next_asks[i, side[i]]
    limit = limits[i, side[i]]
    valid = np.isfinite(price) & (price > 0) & (price < 1)
    accepted = valid & (price <= limit + 1e-9)
    out = dict(
        signals=int(len(i)),
        observed=int(valid.sum()),
        worse=int(sum(valid & ~accepted)),
        matched=int(accepted.sum()),
        net=0.0,
    )
    if not accepted.any():
        return out
    j = i[accepted]
    cost = price[accepted]
    require(
        np.isfinite(payout[j]).all() and ((payout[j] >= 0) & (payout[j] <= 1)).all(),
        "unknown payout",
    )
    result = np.where(side[j], 1 - payout[j], payout[j])
    fees = fee(cost, rate, unit)
    gross = result - cost
    net = gross - fees - extra
    close = np.where(side[j], 1 - later[j], later[j]) - cost - fees - extra
    games, group = np.unique(events[j], return_inverse=True)
    profits = np.bincount(group, weights=net)
    out.update(
        games=len(games),
        gross=float(gross.sum()),
        fees=float(fees.sum()),
        net=float(net.sum()),
        per_contract=float(net.mean()),
        debit=float(sum(cost + fees + extra)),
        without_best=float(net.sum() - profits.max()),
        later_n=int(np.isfinite(close).sum()),
        later_net_per_contract=float(np.nanmean(close)) if np.isfinite(close).any() else None,
    )
    if detail:
        week = (times[j] + 259200) // 604800
        out.update(
            weeks={
                str(int(w)): dict(n=int(sum(week == w)), net=float(net[week == w].sum()))
                for w in np.unique(week)
            },
            yes=int(np.sum(side[j] == 0)),
            at_limit=float(
                (result - limit[accepted] - fee(limit[accepted], rate, unit) - extra).sum()
            ),
        )
        if len(games) >= 5:
            # Resample games with all selected lines together. Conditional on matched games.
            rng = np.random.default_rng(20261213)
            mult = rng.multinomial(len(games), np.full(len(games), 1 / len(games)), size=5000)
            means = (mult @ profits) / (mult @ np.bincount(group))
            out["game_interval"] = np.quantile(means, [0.025, 0.975]).tolist()
            out["family_interval"] = np.quantile(means, [0.025 / 9, 1 - 0.025 / 9]).tolist()
    return out


def compare(p, events, times, asks, elig, future, payout, later):
    history, side, edge = intents(p, asks, elig)

    def run(delay, *, use=history, s=side, detail=False, **kw):
        return report(use, s, events, times, asks, delay, payout, later, detail=detail, **kw)

    out = {
        str(m): run(prices, detail=m == 1)
        for m, prices in [
            (0, asks),
            *zip((1, 3, 5, 15, 25), future.transpose(1, 0, 2), strict=True),
        ]
    }
    next_asks = future[:, 0]
    out["one_per_game"] = run(next_asks, use=one_per_game(history, edge, events))
    for k, settings in [
        ("no_fee", dict(rate=0)),
        ("double_fee", dict(rate=0.14)),
        ("fine", dict(unit=10000)),
        ("extra_cent", dict(extra=0.01)),
    ]:
        use, s, _ = intents(p, asks, elig, **settings)
        out[k] = run(next_asks, use=use, s=s, **settings)
    return out
