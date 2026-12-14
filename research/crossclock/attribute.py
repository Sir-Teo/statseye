"""W243. Trace squared-error improvement from all rows to executed paper decisions."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee
from research.lateprops.execution import issue
from statseye.attribution import execution_terms, score_terms

from .archive import HERE, ROOT
from .market import fixed, panels


def subset(d, terms, mask):
    return dict(
        n=int(mask.sum()),
        games=len(set(d["event"][mask])),
        alignment=terms.alignment[mask].sum(),
        penalty=terms.penalty[mask].sum(),
        gain=terms.gain[mask].sum(),
    )


def account(d, path, p, lag):
    order = issue(d, p)
    side = order["side"]
    i = np.arange(len(side))
    limit = d["ask"][i, side]
    price = path["close"][i, lag - 1, side]
    take = order["take"]
    eligible = price <= limit + 1e-9
    active = path["volume"][:, lag - 1] >= 1
    q = d["midpoint"]
    payout = d["paid"]
    terms = score_terms(q, p, payout)
    np.testing.assert_allclose(
        terms.gain, (payout - q) ** 2 - (payout - p) ** 2, atol=1e-14, rtol=0
    )
    partitions = dict(
        abstain=~take,
        missing=take & ~np.isfinite(price),
        worse=take & np.isfinite(price) & ~eligible,
        inactive=take & eligible & ~active,
        volume=take & eligible & active,
    )
    np.testing.assert_array_equal(sum(partitions.values()), np.ones(len(q)))
    result = {k: subset(d, terms, m) for k, m in partitions.items()}
    result["all"] = subset(d, terms, np.ones(len(q), bool))
    result["take"] = subset(d, terms, take)
    for k, m in (
        ("exact", take & eligible),
        ("volume", partitions["volume"]),
        ("one", order["best"] & eligible & active),
    ):
        out = execution_terms(q[m], payout[m], side[m] == 0, limit[m], price[m], fee(price[m]))
        _, groups = np.unique(d["event"][m], return_inverse=True)
        by_game = np.bincount(groups, weights=out.net)
        total = out.net.sum()
        result[k] = dict(
            subset(d, terms, m),
            outcome=out.outcome.sum(),
            spread=out.spread.sum(),
            improvement=out.improvement.sum(),
            fees=out.fee.sum(),
            net=total,
            without_best=total - by_game.max() if len(by_game) else None,
            estimated_at_limit=order["edge"][m].sum(),
        )
    return result


def run():
    ref = json.loads((HERE / "market.json").read_text())
    require(ref["source"] == checksum(HERE / "forecast.json"), "forecast drift")
    results = {}
    for h, d, raw, path in panels():
        arms = fixed(d["midpoint"], raw)
        outcomes = ref["results"][h]["execution"]["outcomes"]
        results[h] = {}
        for k, p in arms.items():
            for lag in (1, 3, 5):
                key = f"{k}/{lag}"
                data = account(d, path, p, lag)
                for mode in ("volume", "exact", "one"):
                    v = outcomes[key][mode]
                    np.testing.assert_allclose(
                        [data[mode][a] for a in ("n", "games", "net", "fees")],
                        [v[a] for a in ("matched", "games", "net", "fees")],
                        rtol=0,
                        atol=1e-11,
                    )
                results[h][key] = data
        print(h, results[h]["D1_level30/1"]["volume"], flush=True)
    write(ROOT / "attribute.json", dict(market=checksum(HERE / "market.json"), results=results))


if __name__ == "__main__":
    run()
