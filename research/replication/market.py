"""W355–357. Independent joins, probability and execution comparisons."""

import hashlib
import json
from datetime import datetime

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.intermission import archive as previous
from research.intermission import execution, market
from research.intermission.model import MODELS, STATS
from research.intermission.model import forecasts as current_forecasts
from research.intermission.sports import current
from research.lateprops.grade import influence, paired
from research.prior.select import catalog, parse
from research.realtime.grade import revise

from .archive import HERE, PLAN, ROOT, candidates, old
from .sports import cohort, eligible, forecasts, split

PAIRS = [("quarter", "market"), ("quarter", "half25"), ("quarter", "minutes25"), ("full", "market")]


def settlements(rows, d):
    by_name = {r["ticker"]: r for r in rows}
    cache = old.Cache(old.ROOT / "metadata")
    clubs = catalog()
    values = {}
    for r in old.markets(cache):
        k = r["ticker"]
        if k not in by_name:
            continue
        row = by_name[k]
        _, team, player, stat, strike = parse(r, clubs)
        require(
            (team, player, stat, strike)
            == (d["team"][row["row"]], row["pid"], row["stat"], row["threshold"]),
            "contract mismatch",
        )
        require(
            k not in values
            and r.get("status") == "finalized"
            and datetime.fromisoformat(r["open_time"]).timestamp() <= row["cut"],
            "metadata mismatch",
        )
        values[k] = float(r["settlement_value_dollars"])
    path = old.ROOT / "metadata.json"
    require(
        checksum(path) == json.loads((old.HERE / "selection.json").read_text())["metadata"]
        and json.loads(path.read_text()) == cache.hashes,
        "settlement inputs",
    )
    paid = np.array([values[r["ticker"]] for r in rows])
    require(((0 <= paid) & (paid <= 1)).all(), "invalid payout")
    return paid


def link(rows):
    d = cohort()
    test = eligible(d)
    index = np.array([r["row"] for r in rows])
    require(test[index].all(), "ineligible row")
    paid = settlements(rows, d)
    sub = {k: v[test] for k, v in d.items()}
    ids = np.cumsum(test)[index] - 1
    marks = json.loads((previous.HERE / "cuts.json").read_text())
    out = {k: np.array([r[k] for r in rows]) for k in ("event", "ticker", "pid", "stat")}
    out.update(
        strike=np.array([r["threshold"] for r in rows]),
        cut=d["at"][index],
        paid=paid,
        after=np.array([marks[e]["after"] for e in out["event"]]),
        participant=ids,
        first=split(d["at"][test])[ids],
    )
    for k in ("event", "pid"):
        np.testing.assert_array_equal(out[k], sub[k][ids])
    for k in (*MODELS, "actual"):
        out[k] = np.full(len(rows), np.nan)
    for j, k in enumerate(STATS, 1):
        ix = out["stat"] == k
        if not ix.any():
            continue
        strike = out["strike"][ix]
        out["actual"][ix] = sub["y"][ids[ix], j] >= strike
        for key, p in forecasts(sub, k).items():
            require(((strike > 0) & (strike < p.shape[1])).all(), "unsupported strike")
            out[key][ix] = p[:, ::-1].cumsum(1)[:, ::-1][ids[ix], strike]
    require(
        all(np.isfinite(v).all() for k, v in out.items() if k in (*MODELS, "actual")),
        "missing prediction",
    )
    return out


def historical():
    rows = candidates()
    ref = json.loads((HERE / "archive.json").read_text())
    path = ROOT / "candles.npz"
    require(
        ref["plan"] == PLAN
        and ref["file"] == checksum(path)
        and ref["sources"] == checksum(HERE / "sources.json")
        and ref["cohort"] == hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest(),
        "archive drift",
    )
    d = link(rows)
    with np.load(path) as f:
        np.testing.assert_array_equal(d["cut"], f["at"])
        np.testing.assert_array_equal(d["ticker"], f["ticker"])
        bars = f["table"]
    a = bars[:, 3, :2]
    d["market"] = (1 + a[:, 0] - a[:, 1]) / 2
    d["width"] = a.sum(1) - 1
    return d, bars


def development():
    d, bars = market.attach()
    players = current()
    distance = np.full(len(bars), np.nan)
    for k in STATS[:-1]:
        ix = d["stat"] == k
        p = current_forecasts(players, k)["prior"]
        expected = p @ np.arange(p.shape[1])
        distance[ix] = abs(expected[d["participant"][ix]] - (d["strike"][ix] - 0.5))
    keep = market.choose(d, d["stat"] != "pra", distance)
    return {k: v[keep] for k, v in d.items()}, bars[keep]


def score(d, ix, tests=False, athletic=False):
    label = d["actual" if athletic else "paid"][ix]
    frame = {k: d[k][ix] for k in ("event", "cut")}
    predictions = {
        k: market.losses(label, d[k][ix])
        for k in ("market", "quarter", "full", "half25", "minutes25", "role", "half")
    }
    result = dict(
        n=len(label),
        games=len(set(frame["event"])),
        players=len(set(d["participant"][ix])),
        conflicts=int((d["paid"][ix] != d["actual"][ix]).sum()),
        fractional=int(((label > 0) & (label < 1)).sum()),
    )
    for m in ("brier", "log"):
        losses = {k: v[m] for k, v in predictions.items()}
        result[m] = dict(means={k: v.mean() for k, v in losses.items()} if len(label) else {})
        if tests:
            result[m].update(
                tests=paired(frame, losses, PAIRS),
                influence=influence(frame, losses["quarter"] - losses["market"]),
            )
    return result


def evaluate(d, bars):
    for key, source, w in (
        ("quarter", "role", 0.25),
        ("full", "role", 1.0),
        ("minutes25", "minutes", 0.25),
        ("half25", "half", 0.25),
    ):
        d[key] = revise(d[source], d["market"], w)
    price = {}
    paper = {}
    for name in ("tight", "book"):
        mask = market.pools(d)[name]
        require(mask.any(), "no eligible prices")
        player = market.choose(d, mask, abs(d["market"] - 0.5), player=True)
        r = dict(
            all=score(d, mask, tests=True),
            first=score(d, mask & d["first"]),
            last=score(d, mask & ~d["first"]),
            player=score(d, player),
            athletic=score(d, mask, athletic=True),
            active=score(d, mask & (bars[:, 3, 4] >= 1)),
            stats={k: score(d, mask & (d["stat"] == k)) for k in STATS[:-1]},
        )
        r["forecast_pass"] = {k: market.favorable(r, k) for k in execution.ARMS}
        price[name] = r
        trades = execution.test(d, bars, mask, True)
        trades["passed"] = {k: execution.gate(r, trades, k) for k in execution.ARMS}
        paper[name] = trades
        print(name, r["all"]["n"], r["forecast_pass"], trades["passed"], flush=True)
    return dict(
        contracts=len(bars),
        games=len(set(d["event"])),
        players=len(set(d["participant"])),
        conflicts=int((d["actual"] != d["paid"]).sum()),
        probability=price,
        paper=paper,
    )


def run(phase):
    require(checksum(HERE / "design.md") == PLAN, "strategy drift")
    if phase == "development":
        d, bars = development()
        ref = previous.HERE / "market.json"
    elif phase == "historical":
        d, bars = historical()
        ref = HERE / "archive.json"
    else:
        raise ValueError("expected development or historical")
    write(
        ROOT / (phase + ".json"),
        dict(
            plan=PLAN,
            source=checksum(ref),
            sports=checksum(HERE / "sports.json"),
            results=evaluate(d, bars),
        ),
    )


if __name__ == "__main__":
    import sys

    run(sys.argv[1])
