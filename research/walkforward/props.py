"""Replay pregame decisions, including nonparticipants in execution and never in conditional fits."""

import json
import os
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.edge.capture import read_db
from research.edge.live import payouts
from research.edge.news import announcements
from research.edge.selection import build, extra
from research.edge.validate import extra_rows
from research.frontier.grade import central
from research.next.experiment import execution, indicators, quote_rows
from research.next.joint import STATS, dependence, design, features, predict
from research.tight.analysis import paired
from research.tight.fetch import D1, previous

from .clock import HERE, ROOT, blocks, monday


def panel():
    base = previous()
    which = {k: i for i, k in enumerate(base["ticker"])}
    pins = json.loads(Path("research/edge/results.json").read_text())["inputs"]
    require(
        checksum(D1 / "pmf.npz") == pins["pmf.npz"]
        and checksum(D1 / "archive.json") == pins["archive.json"],
        "source changed",
    )
    require(
        checksum(D1 / "quotes.json") == json.loads((D1 / "archive.json").read_text())["quotes"],
        "changed ladder",
    )
    with np.load(D1 / "pmf.npz") as raw:
        pmfs = {k: raw["opportunity_" + k] for k in (*STATS, "fg3m")}
        keys = list(zip(raw["event"], raw["player"], strict=True))
        idx = {k: j for j, k in enumerate(keys)}
        cut = raw["cut"]
        outcomes = raw["outcomes"]
    rows = quote_rows(central(json.loads((D1 / "quotes.json").read_text())))
    rows = [r for r in rows if (r["event"], r["pid"]) in idx]
    for r in rows:
        i = idx[r["event"], r["pid"]]
        require(cut[i] == r["cut"], "wrong timestamp")
        pmf = pmfs[r["stat"]][i].astype(float)
        r["own"] = pmf[r["threshold"] :].sum() / pmf.sum()
        j = which.get(r["ticker"])
        require((j is not None) == (outcomes[i, 0] > 0), "eligibility drift")
        r["y"] = base["y"][j] if j is not None else np.nan
        if j is not None:
            require(abs(r["own"] - base["opportunity"][j]) < 1e-9, "prior drift")
    d = {k: np.array([r[k] for r in rows]) for k in rows[0]}
    with closing(read_db(".data/dec13.sqlite")) as db:
        d["news"] = indicators(rows, announcements(db))
    return rows, d, idx, pmfs, cut, outcomes


def imply(rows, idx, pmfs, cut, outcomes, weekly=False, delay=0):
    groups = defaultdict(list)
    for r in rows:
        boundary = monday(r["cut"]) if weekly else r["cut"]
        groups[boundary - delay].append(r)
    # The same expanding residual correlation as H1. Recompute only after a new release.
    ready = np.sort(cut + 45000)
    last = -1
    signal = {}
    for ts, batch in sorted(groups.items()):
        n = np.searchsorted(ready, ts, side="right")
        if n != last:
            corr = dependence(pmfs, outcomes, cut, ts)
            last = n
        signal.update(features(batch, idx, pmfs, corr))
    return np.array([signal.get(r["ticker"], np.nan) for r in rows])


def player_lags(d, release):
    last = {}
    lags = np.zeros((len(release), 2))
    for _ts, rows, mature in blocks(d["cut"], release):
        for j in mature:
            key = d["pid"][j], d["stat"][j]
            err = d["y"][j] - d["midpoint"][j]
            last[key] = err, 0.75 * last.get(key, (0.0, 0.0))[1] + 0.25 * err
        for j in rows:
            lags[j] = last.get((d["pid"][j], d["stat"][j]), (0.0, 0.0))
    return lags


def shuffle_histories(lag, t, stat, rng):
    """Negative control. Keep lag pairs together and never cross cutoffs or statistics."""
    _, group = np.unique(stat, return_inverse=True)
    order = np.lexsort((rng.random(len(t)), group, t))
    index = np.lexsort((group, t))
    result = np.empty_like(lag)
    result[index] = lag[order]
    return result


def replay(d, implied, weekly=False, delay=0, placebo_rng=None):
    t, q, p, y = [d[k] for k in ("cut", "midpoint", "own", "y")]
    release = np.where(np.isfinite(y), np.maximum(t + 45000, d.get("received", t)) + delay, np.inf)
    z = design(q, p, implied, d["news"], d["stat"])["revision"]
    specs = dict(blend=(p - q)[:, None], revision=z)
    if not weekly:
        history = player_lags(d, release)
        if placebo_rng is not None:
            history = shuffle_histories(history, t, d["stat"], placebo_rng)
        specs["lag"] = np.column_stack((z, history))
    grams = {k: np.eye(x.shape[1]) * (1 if k == "blend" else 10) for k, x in specs.items()}
    rhs = {k: np.zeros(x.shape[1]) for k, x in specs.items()}
    predictions = {k: np.full(len(q), np.nan) for k in specs}
    trace = []
    latest = -1
    count = 0
    for ts, rows, mature in blocks(t, release, weekly):
        if len(mature):
            count += len(mature)
            latest = release[mature[-1]]
            for k, x in specs.items():
                grams[k] += x[mature].T @ x[mature]
                rhs[k] += x[mature].T @ (y[mature] - q[mature])
        if monday(ts) < t.min() + 21 * 86400:
            continue
        require(0 < latest <= ts and count > 0, "invalid prior")
        weight = float(np.clip(rhs["blend"][0] / grams["blend"][0, 0], 0, 1))
        for k, x in specs.items():
            if k == "blend":
                predictions[k][rows] = q[rows] + weight * (p[rows] - q[rows])
            else:
                predictions[k][rows] = predict(x[rows], q[rows], np.linalg.solve(grams[k], rhs[k]))
        trace.append(
            dict(time=int(ts), last=int(latest), train=count, rows=len(rows), weight=weight)
        )
    return predictions, trace


def evaluate_extra(d):
    quotes, idx, pmfs = extra_rows()
    eligible = [r for r in quotes if (r[0], r[1]) in idx and r[7] <= 0.01 + 1e-10 and r[8] <= 120]
    own = np.array([pmfs[s][idx[e, p], k:].sum() for e, p, s, k, *_ in eligible])
    t = np.array([r[5] for r in eligible])
    q = np.array([r[9] for r in eligible])
    prior = np.isfinite(d["y"]) & (d["cut"] + 45000 <= t.min())
    require(prior.sum() == 19891 and t.max() < t.min() + 45000, "extra split")
    gap = (d["own"] - d["midpoint"])[prior]
    w = float(np.clip(gap @ (d["y"] - d["midpoint"])[prior] / (gap @ gap + 1), 0, 1))
    fit = q + w * (own - q)
    # All eight games finish after the final decision. There is no intraday label to add.
    offers, _ = extra(eligible)
    values = payouts([dict(key=r[4]) for r in eligible])
    actual = np.array([values[r[4]] for r in eligible])
    asks = np.array([[r[9] + r[7] / 2, 1 - r[9] + r[7] / 2] for r in eligible])
    delayed = np.array([offers.get(r[4], np.full((5, 2), np.nan)) for r in eligible])
    out = execution(
        dict(event=np.array([r[0] for r in eligible]), cut=t),
        dict(blend=fit),
        np.ones(len(t), bool),
        asks,
        delayed,
        actual,
    )
    ref = json.loads(Path("research/edge/followup.json").read_text())["dec12"]["fine"]
    require(abs(out["blend"]["10000"]["1"]["net"] - ref["net"]) < 1e-9, "extra score drift")
    return dict(weight=w, n=len(t), execution=out)


def run():
    os.environ["STATSEYE_OFFLINE"] = "1"
    ROOT.mkdir(parents=True, exist_ok=True)
    rows, d, idx, pmfs, cut, actual = panel()
    preds = {"midpoint": d["midpoint"], "independent": d["own"]}
    traces = {}
    for name, weekly, delay in [
        ("weekly", True, 0),
        ("online", False, 0),
        ("delayed", False, 86400),
    ]:
        sig = imply(rows, idx, pmfs, cut, actual, weekly, delay)
        p, log = replay(d, sig, weekly, delay)
        preds.update({name + "_" + k: v for k, v in p.items()})
        traces[name] = log
    valid = np.isfinite(preds["weekly_blend"])
    mask = valid & (d["width"] <= 0.01 + 1e-10) & (d["age"] <= 120)
    np.savez(ROOT / "props.npz", ticker=d["ticker"], **preds)
    (ROOT / "trace.json").write_text(json.dumps(traces, sort_keys=True))
    scores = {}
    for name, sample in [("all", valid), ("tight", mask)]:
        b = sample & np.isfinite(d["y"])
        scores[name] = paired(
            d["event"][b], d["cut"][b], d["y"][b], {k: v[b] for k, v in preds.items()}, detail=True
        )
    ref = json.loads(Path("research/next/experiment.json").read_text())["scores"]["tight"]["brier"]
    require(scores["tight"]["n"] == 5209 and scores["all"]["n"] == 9933, "coverage")
    for check, k in [("constant", "weekly_blend"), ("revision", "weekly_revision")]:
        require(abs(scores["tight"]["brier"][k] - ref[check]) < 1e-12, "weekly score drift")
    offers, future, _, payout, _ = build()
    lookup = {k: i for i, k in enumerate(d["ticker"])}
    indices = np.array([lookup[r[4]] for r in offers])
    require(
        set(indices) == set(np.flatnonzero(mask)) and len(indices) == 5253, "execution alignment"
    )
    ask = np.array([[r[9] + r[7] / 2, 1 - r[9] + r[7] / 2] for r in offers])
    sub = {k: d[k][indices] for k in ("event", "cut")}
    economics = execution(
        sub,
        {k: v[indices] for k, v in preds.items()},
        np.ones(len(offers), bool),
        ask,
        future,
        payout,
    )
    return dict(
        plan=checksum(HERE / "plan.md"),
        forecast_hash=checksum(ROOT / "props.npz"),
        trace=checksum(ROOT / "trace.json"),
        scores=scores,
        clocks={
            k: dict(groups=len(v), states=len({r["train"] for r in v}), first=v[0], last=v[-1])
            for k, v in traces.items()
        },
        execution=economics,
        extra=evaluate_extra(d),
    )


if __name__ == "__main__":
    result = run()
    (ROOT / "props.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    print(result["scores"]["tight"]["brier"])
