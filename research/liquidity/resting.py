"""W118–120. One-unit replay with fixed-side bids, queue uncertainty and missed exits."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee
from research.flow.features import mid
from research.linked.data import interval
from research.passive.evaluate import DOLLAR, QUEUES, matched, offers, volume

from .hurdle import forecasts
from .source import HERE, ROOT
from .tape import load


def match(d, delay, latency, *, end=5):
    entry = delay in (1, 3) and end == 5
    exit_leg = delay == 5 and end in (10, 15, 25)
    require((entry or exit_leg) and latency in (0, 5), "invalid delay")
    valid, price = offers(d["future"][:, delay - 1])
    quantities = np.zeros((len(valid), 2, 2), dtype=np.int64)
    for i in np.flatnonzero(valid & d["selected"]):
        lo, hi = d["offsets"][i : i + 2]
        tape = d["tape"][lo:hi]
        for side in (0, 1):
            quantities[i, side] = volume(tape, side, price[i, side], delay * 60 + latency, end * 60)
    hits = {k: matched(quantities[:, :, 0], quantities[:, :, 1], n) for k, n in QUEUES.items()}
    require(
        all(
            (hits[a] <= hits[b]).all()
            for a, b in (("through", "deep"), ("deep", "main"), ("main", "first"))
        ),
        "queue monotonicity",
    )
    return valid, price / DOLLAR, hits


def maker(bids):
    return fee(bids, rate=0.0175, unit=DOLLAR)


def strategies(d, p, bids):
    q = d["midpoint"]
    diff = p - q
    side = (diff < 0).astype(int)
    yield "all", side, abs(diff) > 1e-12
    yield "large", side, abs(diff) >= 0.001 - 1e-12
    orig = 1 - d["ask"][:, ::-1]
    v = d["payout_W24"]
    fair = np.column_stack((v, 1 - v))
    edges = fair - orig - maker(orig)
    ix = np.arange(len(q))
    side = edges.argmax(1)
    initial = edges[ix, side] >= 0.01 - 1e-10
    final = (fair - bids - maker(bids))[ix, side] >= 0.01 - 1e-10
    yield "payout", side, final
    yield "both_hurdles", side, initial & final


def position(d, delay, active, side, bids, hits):
    ix = np.arange(len(active))
    price = bids[ix, side]
    fill = active & hits[ix, side]
    y = np.where(side, 1 - d["paid"], d["paid"])
    gross = y - price
    commission = maker(price)
    profit = gross - commission
    target = d["future"][:, 4]
    observed = active & np.isfinite(target).all(1)
    mark = mid(target)
    m = np.where(side, 1 - mark, mark)
    start = mid(d["future"][:, delay - 1])
    move = m - np.where(side, 1 - start, start)
    exit_price = target[ix, 1 - side]
    exit_net = 1 - price - commission - exit_price - fee(exit_price, unit=DOLLAR)
    require(not (fill & ~np.isfinite(profit)).any(), "missing settlement")
    return dict(
        fill=fill,
        observed=observed,
        move=move,
        gross=np.where(fill, gross, 0),
        net=np.where(fill, profit, 0),
        coarse=np.where(fill, gross - fee(price, 0.0175, 100), 0),
        exit=np.where(fill, np.where(observed, exit_net, profit), 0),
        mark=np.where(fill & observed, m - price - commission, 0),
        flat=np.where(
            fill, np.where(observed, m, np.where(side, 1 - start, start)) - price - commission, 0
        ),
    )


def report(d, active, a, b):
    seen = a["observed"]
    hit = a["fill"]
    won = seen & hit
    missed = seen & ~hit

    def avg(mask):
        return float(a["move"][mask].mean()) if mask.any() else None

    return dict(
        eligible=int(active.sum()),
        games=len(set(d["event"][active])),
        matched=int(hit.sum()),
        opposite_matched=int(b["fill"].sum()),
        exited=int(won.sum()),
        observed=int(seen.sum()),
        filled_move=avg(won),
        unfilled_move=avg(missed),
        opposite_net=float(b["net"].sum()),
        opposite_mark=float(b["mark"].sum()),
        opposite_flat=float(b["flat"].sum()),
        **{k: float(a[k].sum()) for k in ("gross", "net", "coarse", "exit", "mark", "flat")},
    )


def run():
    d = load()
    f = forecasts(d)["sports"]
    dates, index = np.unique(d["date"], return_inverse=True)
    m = len(dates)
    draws = np.random.default_rng(20261214).multinomial(m, np.full(m, 1 / m), size=20000)

    def contrast(value, family):
        return dict(
            total=float(value.sum()),
            interval=interval(draws @ np.bincount(index, weights=value), family),
        )

    results = {}
    primary = {}
    passed = dict.fromkeys(("all", "large", "payout"), True)
    for lag in (1, 3):
        for latency in (0, 5):
            valid, bids, queues = match(d, lag, latency)
            for name, side, use in strategies(d, f, bids):
                for q, hits in queues.items():
                    active = use & valid
                    key = f"{name}/{lag}/{latency}/{q}"
                    a, b = (position(d, lag, active, s, bids, hits) for s in (side, 1 - side))
                    results[key] = report(d, active, a, b)
                    if name in passed:
                        passed[name] &= all(results[key][k] > 0 for k in ("net", "coarse"))
                    if latency == 0 and q == "main":
                        verified = d["selected"] & (d["residual"][:, lag:] == 0).all(1)
                        restricted = active & verified
                        ca, cb = (
                            position(d, lag, restricted, s, bids, hits) for s in (side, 1 - side)
                        )
                        results[key]["checked_only"] = report(d, restricted, ca, cb)
                        if name in passed:
                            family = 4 if name == "payout" else 8
                            test = dict(
                                net=contrast(a["net"], family),
                                increment=contrast(a["net"] - b["net"], family),
                            )
                            passed[name] &= all(row["interval"][0] > 0 for row in test.values())
                            if name != "payout":
                                test["mark"] = contrast(a["mark"] - b["mark"], 4)
                            primary[f"{name}/{lag}"] = test
    require(len(results) == 64 and len(primary) == 6, "family size")
    write(
        ROOT / "resting.json",
        dict(
            plan=checksum(HERE / "plan.md"),
            tape=checksum(HERE / "tape.json"),
            predictions=checksum(HERE / "hurdle.json"),
            dates=m,
            passed=passed,
            primary=primary,
            results=results,
        ),
    )
    print(passed, primary)


if __name__ == "__main__":
    run()
