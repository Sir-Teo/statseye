"""W84–86. Historical player performance on all one-cent strikes."""

import gzip
import json
import os
from collections import Counter, defaultdict
from datetime import datetime

import numpy as np

from research.arena.data import checksum, load, require
from research.bridge.meta import ROOT as W42
from research.bridge.transfer import build
from research.calibration.props import CACHE, STATS, inputs, mass
from research.edge.archive import settlement
from research.edge.execution import fee, intents
from research.flow.features import mid
from research.frontier.archive import ROOT as D1
from research.frontier.archive import Catalog, Fetch, contracts, events
from research.possessions.market import tail
from statseye.threshold import ThresholdHistory

from .corrections import adjust
from .data import HERE, ROOT, compare, interval, resample, save
from .ladder import features
from .movement import diagnostics, interact, issue


def identities(a):
    os.environ["STATSEYE_OFFLINE"] = "1"
    ref = json.loads((HERE.parent / "bridge/players.json").read_text())
    require(
        checksum(D1 / "archive.json") == ref["archive"]
        and checksum(W42 / "players.npz") == ref["panel"],
        "metadata drift",
    )
    pin = json.loads((D1 / "archive.json").read_text())
    for k, h in pin["catalogs"].items():
        require(checksum(D1.parent / "nba" / k) == h, "catalog drift")
    cat = Catalog(D1.parent / "nba", 2027)
    schedule = events(load(D1.parent / "arena", "nba"), cat)
    fetch = Fetch()
    info = contracts(fetch, cat, schedule, Counter())
    require(all(pin["raw"][k] == v for k, v in fetch.hashes.items()), "identity drift")
    with np.load(W42 / "players.npz") as f:
        keys = f["tickers"]
    players = []
    for i, row in enumerate(keys):
        members = set()
        for j, key in enumerate(row):
            if key:
                event, pid, stat, k = info[a["cut"][i]][key]
                require(
                    event == a["game"][i] and stat == a["stat"][i] and k == a["levels"][i, j] + 0.5,
                    "question drift",
                )
                members.add(pid)
        require(len(members) == 1, "multiple players")
        players.append(members.pop())
    times = {}
    for key in fetch.hashes:
        data = json.loads(gzip.decompress((D1 / "raw" / (key + ".gz")).read_bytes()))
        for r in data["markets"]:
            if r.get("settlement_ts"):
                times[r["ticker"]] = tuple(
                    datetime.fromisoformat(r[k]).timestamp()
                    for k in ("settlement_ts", "updated_time")
                )
    return keys, np.array(players), times


def predict(d, archive):
    order = np.argsort(archive["ready"], kind="stable")
    history = defaultdict(ThresholdHistory)
    cursor = 0
    p = np.empty(len(d["cut"]))
    for i in np.argsort(d["cut"], kind="stable"):
        t = d["cut"][i]
        while cursor < len(order) and archive["ready"][order[cursor]] <= t:
            j = order[cursor]
            if archive["y"][j, 0] > 0:
                for col, k in enumerate(STATS, 1):
                    history[archive["pid"][j], k].update(archive["ready"][j], archive["y"][j, col])
            cursor += 1
        key = (d["pid"][i], d["stat"][i])
        p[i] = history[key].probability(t, d["strike"][i], d["midpoint"][i])
    return p


def questions(a, identity, source, at):
    keys, players, times = identity
    archive, pin = source
    d, x, i, j = features(a, at, a["cut"] + (at - 10) * 60)
    d.update(
        ticker=keys[i, j],
        pid=players[i],
        stat=a["stat"][i],
        strike=(a["levels"][i, j] + 0.5).astype(int),
    )
    d["paid"] = settlement(d)
    d["ready"] = a["cut"][i] + 45000
    d["close"] = a["bars"][i, j, at + 1 :, :2]
    d["volume"] = a["bars"][i, j, at + 1 :, 3]
    d["history"] = predict(d, archive)
    pivot = np.median(d["cut"])
    corrupt = archive["y"].copy()
    corrupt[archive["ready"] > pivot, 1:6] = 0
    alt = predict(d, dict(archive, y=corrupt))
    changed = d["history"] != alt
    require(not changed[d["cut"] <= pivot].any() and changed.any(), "future history")
    lookup = {k: n for n, k in enumerate(zip(archive["event"], archive["pid"], strict=True))}
    require(len(lookup) == len(archive["pid"]), "duplicate appearance")
    index = np.array([lookup.get(k, -1) for k in zip(d["event"], d["pid"], strict=True)])
    known = index >= 0
    require(np.array_equal(d["ready"][known], archive["ready"][index[known]]), "label timing")
    played = known & (archive["y"][index, 0] > 0)
    d["actual"] = np.full(len(j), np.nan)
    raw = interact(d["stat"], d["history"] - d["midpoint"])
    models = dict(ladder=x["ladder"], history=raw, both=np.column_stack((x["ladder"], raw)))
    if at == 10:
        d["sports"] = d["midpoint"].copy()
    for col, k in enumerate(STATS, 1):
        mask = played & (d["stat"] == k)
        d["actual"][mask] = archive["y"][index[mask], col] >= d["strike"][mask]
        if at == 10:
            mask = known & (d["stat"] == k)
            d["sports"][mask] = tail(mass(CACHE, pin, k)[index[mask]], d["strike"][mask])
    if at == 10:
        sports = interact(d["stat"], d["sports"] - d["midpoint"])
        models.update(W24=sports, combined=np.column_stack((x["ladder"], sports)))
    settled, updated = np.array([times[key] for key in d["ticker"]]).T
    d["scheduled"] = d["ready"]
    d["ready"] = np.maximum.reduce((settled, updated, d["scheduled"]))
    audit = dict(
        late_settlements=int((settled > d["scheduled"]).sum()),
        late_metadata=int((updated > d["scheduled"]).sum()),
        n=len(j),
        missing=int((~known).sum()),
        played=int(played.sum()),
        disagreements=int((d["actual"][played] != d["paid"][played]).sum()),
        fractional=int(((d["paid"] > 0) & (d["paid"] < 1)).sum()),
        unchanged=int((d["cut"] <= pivot).sum()),
        changed=int(changed.sum()),
    )
    return d, models, audit


def scores(d, y, p):
    prev = [("both", "ladder")]
    if "W24" in p:
        prev.extend([("combined", "ladder"), ("combined", "both")])
    loss = {k: (v - y) ** 2 for k, v in dict(carry=d["midpoint"], **p).items()}
    pairs = [(k, "carry") for k in p] + prev
    return compare(d, {k + "_vs_" + ref: (loss[ref], loss[k]) for k, ref in pairs})


def fit(d, x, lag=0):
    return {
        k: adjust(v, d["cut"], d["ready"] + lag, d["midpoint"], d["paid"], floor=0)
        for k, v in x.items()
    }


def trades(d, p):
    q = d["midpoint"]
    ask = np.column_stack((q, 1 - q)) + 0.005
    ix = np.arange(len(q))
    for k, f in p.items():
        active, side, _ = intents(f, ask, np.ones(len(q), bool))
        paid = np.where(side, 1 - d["paid"], d["paid"])
        for lag in (1, 3, 5):
            cost = d["close"][ix, lag - 1, side]
            for rule in ("exact", "volume"):
                ok = active & (cost <= ask[ix, side] + 1e-9)
                if rule == "volume":
                    ok &= d["volume"][:, lag - 1] >= 1
                profit = np.where(ok, paid - cost - fee(cost), 0)
                yield (
                    f"{k}/{lag}/{rule}",
                    profit,
                    dict(signals=int(active.sum()), matched=int(ok.sum()), net=float(profit.sum())),
                )


def execution(d, p, comparison):
    tab = {k: d[k] for k in ("event", "cut")}
    results = {}
    for k, value, report in trades(d, p):
        tab[k] = value
        results[k] = report
    require(len(results) == 18, "execution family")
    passed = dict.fromkeys(p, True)
    for group, draws, _ in resample(tab, lambda part: (part[k] for k in results)):
        for k, v in zip(results, draws.T, strict=True):
            model = k.split("/")[0]
            results[k][group] = interval(v, len(results))
            passed[model] &= (
                results[k][group][0] > 0
                and comparison[model + "_vs_carry"][group]["interval"][1] < 0
            )
    return dict(results=results, passed=passed)


def run():
    a = build(True)
    identity = identities(a)
    archive = inputs()
    summary = {}
    ROOT.mkdir(exist_ok=True, parents=True)
    for at in (5, 10):
        d, x, audit = questions(a, identity, archive, at)
        report = dict(audit=audit)
        to_save = dict(d)
        if at == 5:
            y = mid(d["close"][:, 4])
            p, check = issue(d, x, y, 5)
            report["movement"] = dict(
                scores=scores(d, y, p), detail=diagnostics(d, y, p), audit=check
            )
            to_save.update({"move_" + k: v for k, v in p.items()})
        p = fit(d, x)
        assumed = fit(dict(d, ready=d["scheduled"]), x)
        pivot = np.median(d["cut"])
        perturbed = fit(dict(d, paid=np.where(d["ready"] > pivot, 1 - d["paid"], d["paid"])), x)
        for k, v in p.items():
            require(
                np.array_equal(v[d["cut"] <= pivot], perturbed[k][d["cut"] <= pivot])
                and (v != perturbed[k]).any(),
                "future payout",
            )
        report["clock"] = {
            k: dict(
                changed=int((pred != p[k]).sum()),
                above_tolerance=int((abs(pred - p[k]) > 1e-10).sum()),
                scheduled_mse=float(((pred - d["paid"]) ** 2).mean()),
                max_difference=float(abs(pred - p[k]).max()),
            )
            for k, pred in assumed.items()
        }
        result = scores(d, d["paid"], p)
        late = fit(d, x, 48 * 3600)
        report.update(
            payout=result,
            delayed={k: float(((v - d["paid"]) ** 2).mean()) for k, v in late.items()},
            brier={
                k: float(np.nanmean((v - d["actual"]) ** 2))
                for k, v in dict(carry=d["midpoint"], **p).items()
            },
        )
        if at == 5:
            report["execution"] = execution(d, p, result)
        to_save.update({"payout_" + k: v for k, v in p.items()})
        path = ROOT / f"history{at}.npz"
        np.savez(path, **to_save)
        report["file"] = checksum(path)
        summary[str(40 - at)] = report
        print(at, audit, report["brier"], flush=True)
    save(
        "history",
        protocol=checksum(HERE / "history.md"),
        w42=checksum(HERE.parent / "bridge/players.json"),
        w24=checksum(HERE.parent / "universal/tails.json"),
        results=summary,
    )


if __name__ == "__main__":
    run()
