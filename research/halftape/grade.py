"""W384–387. Trade evidence at frozen prices. No assumption of real fills."""

import json
import sys

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee
from research.intermission import execution, market
from research.linked.data import interval, resample
from research.passive.tape import CONTRACT, DOLLAR, SECOND
from research.replication import market as prior

from .archive import HERE, PLAN, ROOT, load

DELAYS = (1, 5, 15, 30, 60, 180)
QUEUES = (0, 10, 100, "through")
PRIMARY = ("first", "maker100")


def match(a, side, ask, bid, delay, remaining):
    """Sorted trades. Use integer units including for sub-contract prints."""
    t, yes, qty, aggressor = a.T
    price = DOLLAR - yes if side else yes
    live = (t > delay * SECOND) & (t < remaining * SECOND)
    buys = live & (aggressor == side) & (t < (delay + 60) * SECOND)
    first = False
    if buys.any():
        tied = buys & (t == t[buys][0])
        first = (price[tied] <= ask).all() and qty[tied].sum() >= CONTRACT
    sells = live & (aggressor != side) & (t < (delay + 120) * SECOND)
    through = qty[sells & (price < bid)].sum()
    at = qty[sells & (price == bid)].sum()
    return [
        first,
        *(through + max(0, at - q * CONTRACT) >= CONTRACT for q in QUEUES[:-1]),
        through >= CONTRACT,
    ]


def masks(d, bars, tape, delay, flip):
    i = np.arange(len(tape))
    side = d["side"] ^ flip
    ask = bars[i, 3, side]
    bid = 1 - bars[i, 3, 1 - side]
    raw = np.column_stack([ask, bid]) * DOLLAR
    np.testing.assert_allclose(raw, np.rint(raw), atol=1e-8, rtol=0)
    prices = np.rint(raw).astype(int)
    require(
        ((prices > 0) & (prices < DOLLAR)).all() and (prices[:, 0] >= prices[:, 1]).all(),
        "price range",
    )
    remain = d["after"] - d["cut"]
    flags = np.array(
        [match(a, side[j], *prices[j], delay, remain[j]) for j, a in enumerate(tape)], bool
    ).reshape(-1, 5)
    yield "first", side, flags[:, 0], ask, 0.07
    for j, k in enumerate(QUEUES, 1):
        for mode, rate in (("maker", 0.0175), ("adverse", 0.07)):
            yield mode + str(k), side, flags[:, j], bid, rate


def settle(d, side, matched, price, rate):
    paid = np.where(side, 1 - d["paid"], d["paid"])
    gross = np.where(matched, paid - price, 0)
    net = gross - np.where(matched, fee(price, rate), 0)
    return matched, gross, net


def summary(d, keep, result):
    matched, gross, net = result
    use = matched & keep
    games, ix = np.unique(d["event"][use], return_inverse=True)
    first = use & d["first"]
    per = np.bincount(ix, weights=net[use])
    return dict(
        signals=int(keep.sum()),
        matches=int(use.sum()),
        games=len(games),
        conflicts=int((d["paid"][use] != d["actual"][use]).sum()),
        first=float(net[first].sum()),
        last=float(net[use & ~first].sum()),
        gross=float(gross[use].sum()),
        net=float(net[use].sum()),
        fees=float((gross - net)[use].sum()),
        without_best=float(per.sum() - per.max()) if len(games) else None,
    )


def compare(d, bars, tape, keep, matched, reference):
    i = np.arange(len(tape))
    side = d["side"]
    close = bars[i, 4, side]
    hit = (
        keep
        & (d["cut"] + 60 < d["after"])
        & (close <= bars[i, 3, side] + 1e-9)
        & (bars[:, 4, 4] >= 1)
    )
    prior_bar, _ = execution.outcomes(d, bars, keep, side, 1)
    # Published player totals also contain bootstrap intervals over the wider market panel.
    reference = dict(
        reference, close={k: v for k, v in reference["close"].items() if k not in ("game", "week")}
    )
    require(prior_bar == reference and hit.sum() == prior_bar["close"]["matches"], "candle drift")

    def counts(j):
        t, yes, qty, aggressor = tape[j].T
        first = (t < 60 * SECOND) & (t < (d["after"][j] - d["cut"][j]) * SECOND)
        taking = first & (aggressor == side[j])
        price = DOLLAR - yes if side[j] else yes
        within = taking & (price <= round(bars[j, 3, side[j]] * DOLLAR))
        return first.any(), taking.any(), qty[within].sum() >= CONTRACT

    any_trade, chosen, within = np.array([counts(j) for j in i], bool).reshape(-1, 3).T
    return dict(
        signals=int(keep.sum()),
        minute=int(hit.sum()),
        first_minute={
            name: dict(all=int((keep & m).sum()), minute=int((hit & m).sum()))
            for name, m in [("any", any_trade), ("chosen", chosen), ("within", within)]
        },
        first_after_one=int((keep & matched).sum()),
        both=int((hit & matched).sum()),
    )


def intervals(d, vectors, results):
    one = d["one"]
    if not one.any():
        return False
    frame = {k: d[k][one] for k in ("event", "cut")}
    keys = list(vectors)
    for k in keys:
        frame[k] = vectors[k][one]
    passed = True
    for group, draws, n in resample(frame, lambda f: (f[k] for k in keys)):
        for j, (delay, case, name) in enumerate(keys):
            r = results[delay][case]["player"]
            bounds = interval(draws[:, j], len(DELAYS) * len(PRIMARY))
            r.setdefault(name, {})[group] = dict(n=n, interval=bounds)
            passed &= n >= 2 and bounds[0] > 0
    return passed


def run(key):
    d, bars, tape = load(key)
    source = market.HERE / "execution.json" if key == "recent" else prior.HERE / "historical.json"
    ref = json.loads(source.read_text())["results"]
    ref = (ref if key == "recent" else ref["paper"])["tight"]["quarter"]
    groups = dict(
        player=d["one"],
        all=np.ones(len(tape), bool),
        clean=d["one"] & d["clean"],
        clean_all=d["clean"],
    )
    vectors = {}
    results = {}
    checks = {}
    stable = True
    for delay in DELAYS:
        tag = str(delay)
        results[tag] = {}
        for main, control in zip(
            masks(d, bars, tape, delay, 0), masks(d, bars, tape, delay, 1), strict=True
        ):
            case = main[0]
            r = results[tag][case] = {}
            benefit = settle(d, *main[1:])
            opposite = settle(d, *control[1:])
            delta = (benefit[2] - opposite[2]) / 2
            for name, keep in groups.items():
                out = r[name] = summary(d, keep, benefit)
                out.update(opposite=summary(d, keep, opposite), vs_random=float(delta[keep].sum()))
                stable &= out["games"] >= 2 and all(
                    out[k] > 0 for k in ("net", "first", "last", "without_best", "vs_random")
                )
                if delay == 1 and case == "first" and name in ref:
                    checks[name] = compare(d, bars, tape, keep, benefit[0], ref[name]["1"])
            if case in PRIMARY:
                vectors[tag, case, "net_bounds"] = benefit[2]
                vectors[tag, case, "direction_bounds"] = delta
        print(
            key,
            delay,
            [
                (
                    k,
                    results[tag][k]["player"]["matches"],
                    round(results[tag][k]["player"]["net"], 2),
                )
                for k in PRIMARY
            ],
        )
    bounds = intervals(d, vectors, results)
    write(
        ROOT / key / "grade.json",
        dict(
            plan=PLAN,
            source=checksum(HERE / key / "archive.json"),
            cases=results,
            candles=checks,
            stable=stable,
            intervals_pass=bounds,
            passed=stable and bounds,
        ),
    )


if __name__ == "__main__":
    run(sys.argv[1])
