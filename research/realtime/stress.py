"""W322. Price improvement and intraminute range sensitivities."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import fee, intents

from .acquire import HERE, ROOT
from .archive import panel, quotes
from .grade import forecasts, revise

PLAN = "56b21c1bca2e3225be761326cdbbc5c1b4c953047ca01af52b0d75f5887f0b45"


def summarize(paid, price):
    net = paid - price - fee(price)
    return dict(
        matches=len(price),
        net=float(net.sum()),
        without_best=float(net.sum() - net.max()) if len(net) else None,
    )


def sensitivity(paid, limit, price, worst):
    known = np.isfinite(worst)
    require(
        (price <= limit + 1e-9).all() and (price[known] <= worst[known] + 1e-9).all(),
        "inconsistent prices",
    )
    keep = known & (worst <= limit + 1e-9)
    return dict(
        close=summarize(paid, price),
        limit=summarize(paid, limit),
        improvement=float((limit - price).sum()),
        missing=int((~known).sum()),
        worst=summarize(paid[keep], worst[keep]),
    )


def season(prefix):
    q = panel(prefix)
    context = forecasts(prefix)["context"]
    fixtures = json.loads((HERE / (prefix + "games.json")).read_text())["rows"]
    worst, _ = quotes([fixtures[e] for e in q["event"]], prefix, worst=True)
    path = HERE / (prefix + "grade.json")
    report = json.loads(path.read_text())["results"]["5_120"]["panels"]
    result = {}
    i, m = q["index"], q["minute"]
    asks = q["book"][i, m, 0, :2]
    eligible = (q["lag"] == 5) & (q["window"] == 120) & np.isfinite(asks).all(1)
    for name, width in (("book", 1), ("tight", 0.010000001)):
        ix = np.flatnonzero(eligible & (asks.sum(1) - 1 <= width))
        a = asks[ix]
        mid = (1 + a[:, 0] - a[:, 1]) / 2
        result[name] = {}
        for strategy, weight in (("quarter", 0.25), ("full", 1.0)):
            take, side, _ = intents(revise(context[ix], mid, weight), a, np.ones(len(ix), bool))
            chosen = ix[take]
            j = i[chosen]
            order = side[take]
            limit = a[take, order]
            paid = np.abs(q["paid"][j] - order)
            tests = {}
            for h in ("1", "3", "5"):
                target = m[chosen] + int(h)
                ok = (target < q["book"].shape[1]) & (q["open" + h][chosen] == 1)
                at = np.minimum(target, q["book"].shape[1] - 1)
                price = q["book"][j, at, 0, order]
                match = ok & (price <= limit + 1e-9) & (q["book"][j, at, 0, 2] > 0)
                r = sensitivity(
                    paid[match], limit[match], price[match], worst[j, at, 0, order][match]
                )
                base = report[name]["execution"][strategy][h]
                require(
                    len(chosen) == base["signals"] and r["close"]["matches"] == base["matches"],
                    "match drift",
                )
                np.testing.assert_allclose(r["close"]["net"], base["net"], rtol=0, atol=1e-10)
                tests[h] = r
            result[name][strategy] = tests
            print(
                prefix,
                name,
                strategy,
                [
                    (
                        round(t["limit"]["net"], 2),
                        t["worst"]["matches"],
                        round(t["worst"]["net"], 2),
                        t["missing"],
                    )
                    for t in tests.values()
                ],
                flush=True,
            )
    return dict(grade=checksum(path), results=result)


def run():
    require(checksum(HERE / "stress.md") == PLAN, "changed design")
    write(ROOT / "stress.json", dict(plan=PLAN, previous=season("previous_"), current=season("")))


if __name__ == "__main__":
    run()
