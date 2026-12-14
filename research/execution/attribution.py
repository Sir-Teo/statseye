"""Attribute changes to price, missing observations and price-limit selection."""

import json
import os

import numpy as np

from research.arena.data import checksum, require
from research.dynamic.market import UNITS
from research.edge.execution import fee, intents
from research.frontier.grade import central
from research.prior.archive import ROOT as OLD
from research.prior.pooled import MODELS, archives, bootstrap, net
from research.tight.fetch import D1

from .bars import HERE, ROOT, paths

ABSENT, WORSE, MATCH = 0, 1, 2


def order(d, k, unit):
    q, w = d["midpoint"], d["width"]
    ask = np.column_stack((q + w / 2, 1 - q + w / 2))
    active, side, _ = intents(
        d[k],
        ask,
        np.ones(len(q), bool),
        unit=unit,
        extra=d["extra"][:, None] if k == "nested_cost" else 0.0,
    )
    ix = np.arange(len(q))
    return dict(
        active=active,
        limit=ask[ix, side],
        payout=np.where(side, 1 - d["paid"], d["paid"]),
        close=d["close"][ix, :, side],
        worst=d["worst"][ix, :, side],
        volume=d["volume"],
        seen=d["seen"],
        age=d["age"],
        unit=unit,
    )


def classify(o, p):
    observed = np.isfinite(p) & (p > 0) & (p < 1)
    return np.where(observed, np.where(p <= o["limit"] + 1e-9, MATCH, WORSE), ABSENT)


def profits(o, price):
    mask = o["active"] & (classify(o, price) == MATCH)
    return np.where(mask, o["payout"] - price - fee(price, unit=o["unit"]), 0.0), mask


def decompose(o, j):
    early = o["close"][:, 0]
    late = o["close"][:, j]
    first = classify(o, early)
    last = classify(o, late)
    before, b = profits(o, early)
    after, a = profits(o, late)
    changes = after - before
    groups = dict(
        common=b & a,
        lost_missing=b & (last == ABSENT),
        lost_price=b & (last == WORSE),
        added_missing=a & (first == ABSENT),
        added_price=a & (first == WORSE),
    )
    require(np.array_equal(np.sum(list(groups.values()), axis=0), b | a), "overlapping components")
    parts = {k: dict(n=int(v.sum()), change=float(changes[v].sum())) for k, v in groups.items()}
    require(
        abs(sum(row["change"] for row in parts.values()) - changes.sum()) < 1e-9,
        "unexplained delta",
    )
    common = a & b
    return dict(
        components=parts,
        start=float(before.sum()),
        end=float(after.sum()),
        delta=float(changes.sum()),
        common_price=float((early[common] - late[common]).sum()),
        common_fee=float(
            (fee(early[common], unit=o["unit"]) - fee(late[common], unit=o["unit"])).sum()
        ),
        unmatched_both=int((o["active"] & ~b & ~a).sum()),
    )


def carried(o, j):
    price = o["limit"].copy()
    age = o["age"].copy()
    for i in range(j + 1):
        available = o["seen"][:, i]
        price = np.where(available, o["close"][:, i], price)
        age = np.where(available, 0, age + 60)
    return np.where(age <= 120, price, np.nan)


def summary(o, price):
    money, ok = profits(o, price)
    return dict(matched=int(ok.sum()), net=float(money.sum()))


def scenario(o, j):
    price = o["close"][:, j]
    cash, ok = profits(o, price)
    gap = (classify(o, price) == ABSENT) & o["active"]
    limit = o["limit"][gap]
    absent = o["payout"][gap] - limit - fee(limit, unit=o["unit"])
    result = dict(
        exact=summary(o, price),
        missing=int(gap.sum()),
        worse=int((o["active"] & (classify(o, price) == WORSE)).sum()),
        worst_quote=summary(o, o["worst"][:, j]),
        volume=summary(o, np.where(o["volume"][:, j] >= 1, price, np.nan)),
        carry=summary(o, carried(o, j)),
        extreme_net=[
            float(cash.sum() + np.minimum(absent, 0).sum()),
            float(cash.sum() + np.maximum(absent, 0).sum()),
        ],
    )
    if j < 4:
        result["one_minute_grace"] = summary(
            o, np.where(o["seen"][:, j], price, o["close"][:, j + 1])
        )
    if j == 0:
        result["two_minute"] = summary(o, o["close"][:, 1])
        result["confirmation"] = summary(o, np.where(ok, o["close"][:, 1], np.nan))
    return result


def analyze(d, k, unit):
    o = order(d, k, unit)
    result = dict(signals=int(o["active"].sum()))
    for delay, j in enumerate((0, 2, 4)):
        s = scenario(o, j)
        money, ok = net(d, k, unit, delay)
        require(
            s["exact"]["matched"] == ok.sum() and abs(s["exact"]["net"] - money.sum()) < 1e-9,
            "execution mismatch",
        )
        result[str(j + 1)] = s
    result["to_three"] = decompose(o, 2)
    result["to_five"] = decompose(o, 4)
    return result


def attach(a, b):
    old = json.loads((OLD / "prices.json").read_text())["prices"]
    keys = {r["ticker"]: r["age"] for r in old}
    a["age"] = np.array([keys[k] for k in a["ticker"]])
    keys = {r[4]: r[8] for r in central(json.loads((D1 / "quotes.json").read_text()))}
    b["age"] = np.array([keys[k] for k in b["ticker"]])
    require(all(((d["age"] >= 0) & (d["age"] <= 120)).all() for d in (a, b)), "age mismatch")
    return paths(a, b)


def run():
    os.environ["STATSEYE_OFFLINE"] = "1"
    ROOT.mkdir(parents=True, exist_ok=True)
    a, b = archives()
    both = attach(a, b)
    result = dict(plan=checksum(HERE / "plan.md"), sensitivity=checksum(HERE / "sensitivity.md"))
    for label, d in (("prior", a), ("recent", b), ("pooled", both)):
        result[label] = {k: {str(unit): analyze(d, k, unit) for unit in UNITS} for k in MODELS}

    def metrics(d):
        for k in MODELS:
            for u in UNITS:
                yield net(d, k, u, 2)[0] - net(d, k, u, 0)[0]

    boot, n = bootstrap(a, b, "game", metrics)
    tail = 0.025 / boot.shape[1]
    for i, (k, u) in enumerate((k, u) for k in MODELS for u in UNITS):
        result["pooled"][k][str(u)]["to_five"].update(
            games=n,
            interval=np.quantile(boot[:, i], [0.025, 0.975]).tolist(),
            simultaneous=np.quantile(boot[:, i], [tail, 1 - tail]).tolist(),
        )
    (ROOT / "attribution.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    print(result["pooled"]["W4_lag"]["10000"])


if __name__ == "__main__":
    run()
