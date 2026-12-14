"""W326–327. Exact minute pairs, fees, delayed execution and price stress."""

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.edge.execution import intents
from research.realtime.grade import execution, revise
from research.realtime.stress import sensitivity

from . import prices, states
from .data import HERE, ROOT
from .grade import confidence, evaluate
from .model import forecasts


def joins(d, b, w):
    calendar = np.flatnonzero(d["year"] >= 2025)
    np.testing.assert_array_equal(d["event"][calendar], b["event"])
    game, window, x, minute, o1, o3, o5 = d["wall"].T
    rows = (d["year"][game] >= 2025) & (window == w)
    index = np.searchsorted(calendar, game[rows])
    np.testing.assert_array_equal(calendar[index], game[rows])
    paid = 0.5 + 0.5 * np.sign(d["h"][calendar] - d["a"][calendar])
    book = b["book"]
    asks = book[index, minute[rows], :2]
    q = dict(
        index=index,
        minute=minute[rows],
        book=book[:, :, [0, 1, 4]][:, :, None, :],
        paid=paid,
        open1=o1[rows],
        open3=o3[rows],
        open5=o5[rows],
    )
    return game[rows], x[rows], q, asks


def simulate(q, book, ix, p):
    i = q["index"][ix]
    m = q["minute"][ix]
    binary = q["paid"][i] != 0.5
    stats = execution(q, ix[binary], p[binary])
    a = book[i, m, :2]
    take, side, _ = intents(p, a, np.ones(len(p), bool))
    limit = a[np.arange(len(p)), side]
    y = abs(q["paid"][i] - side)
    for h, t in stats.items():
        stamp = m + int(h)
        at = np.minimum(stamp, book.shape[1] - 1)
        price = book[i, at, side]
        worst = book[i, at, side + 2]
        matched = (
            take
            & (stamp < book.shape[1])
            & (q["open" + h][ix] == 1)
            & (price <= limit + 1e-9)
            & (book[i, at, 4] > 0)
        )
        for name, ok in (("stress", matched & binary), ("including_ties", matched)):
            t[name] = sensitivity(y[ok], limit[ok], price[ok], worst[ok])
        t["signals_with_ties"] = int(take.sum())
        require(
            t["stress"]["close"]["matches"] == t["matches"]
            and int((binary & take).sum()) == t["signals"],
            "binary match mismatch",
        )
        np.testing.assert_allclose(t["stress"]["close"]["net"], t["net"], atol=1e-12)
    return stats


def net_gate(stats):
    return all(
        r["matches"] >= 2 and r["net"] > 0 and r["without_best"] > 0
        for delay in stats.values()
        for kind in ("stress", "including_ties")
        for r in (delay[kind][key] for key in ("close", "limit", "worst"))
    )


def score(d, p, b, w):
    game, x, q, a = joins(d, b, w)
    width = a.sum(1) - 1
    mid = (1 + a[:, 0] - a[:, 1]) / 2
    model = p["field"][x]
    pred = dict(
        market=mid,
        score=p["score"][x],
        context=p["context"][x],
        field=model,
        spread=p["spread"][x],
        boost=p["boost"][x],
        public=d["public"][x],
        vegas=d["vegas"][x],
    )
    for name, weight in (("quarter", 0.25), ("full", 1.0)):
        pred[name] = revise(model, mid, weight)
    output = {}
    for label, mask in (
        ("all", np.ones(len(x), bool)),
        ("2025", d["year"][game] == 2025),
        ("2026", d["year"][game] == 2026),
    ):
        pools = {}
        for name, threshold in (("book", 1), ("tight", 0.010000001)):
            ix = np.flatnonzero(mask & (width <= threshold))
            test = w == 300 and label == "all"
            r = evaluate(
                d,
                game[ix],
                {k: v[ix] for k, v in pred.items()},
                [(k, "market") for k in pred if k != "market"] if test else (),
            )
            r["execution"] = {
                k: simulate(q, b["book"], ix, pred[k][ix]) for k in ("quarter", "full")
            }
            pools[name] = r
        output[label] = dict(observed=int(mask.sum()), **pools)
    if w == 300:
        for name in ("book", "tight"):
            all_rows = output["all"][name]
            all_rows["passed"] = {
                k: confidence(all_rows, k + "_vs_market")
                and all(
                    net_gate(output[y][name]["execution"][k])
                    and all(
                        output[y][name][m]["means"][k] < output[y][name][m]["means"]["market"]
                        for m in ("brier", "log")
                    )
                    for y in output
                )
                for k in ("quarter", "full")
            }
    return output


def run():
    d = states.load()
    p = forecasts()
    b = prices.load()
    out = {}
    for w in states.WINDOWS:
        r = score(d, p, b, w)
        out[str(w)] = r
        for name in ("book", "tight"):
            v = r["all"][name]
            print(
                w,
                name,
                v["n"],
                {k: round(a, 6) for k, a in v["brier"]["means"].items()},
                v.get("passed"),
                flush=True,
            )
    write(
        ROOT / "market.json",
        dict(
            design=states.METHOD,
            model=checksum(HERE / "model.json"),
            prices=checksum(HERE / "prices.json"),
            results=out,
        ),
    )


if __name__ == "__main__":
    run()
