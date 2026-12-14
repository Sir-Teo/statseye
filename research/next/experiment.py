"""H1 replay. All fitted coefficients are locked before evaluating the extra day."""

import json
from collections import defaultdict
from contextlib import closing
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.edge.archive import delayed, settlement
from research.edge.capture import ROOT as G1
from research.edge.capture import read_db
from research.edge.execution import intents, report
from research.edge.models import STATS, week_start
from research.edge.news import announcements
from research.edge.validate import extra_rows
from research.frontier.grade import central
from research.tight.analysis import paired
from research.tight.fetch import D1, previous

from .depth import ROOT
from .joint import dependence, design, features, fit, predict, rolling

CUTOFF = 1797062400


def quote_rows(quotes):
    return [
        dict(event=g, pid=p, stat=s, threshold=k, ticker=t, cut=c, width=w, age=a, midpoint=q)
        for g, p, s, k, t, c, _, w, a, q in quotes
    ]


def indicators(rows, updates):
    by_game = defaultdict(list)
    for e, t, p, *_ in updates:
        by_game[e].append((t, p))
    out = []
    for r in rows:
        changes = [(r["cut"] - ts, p) for ts, p in by_game[r["event"]] if 0 <= r["cut"] - ts < 3600]
        out.append(
            [
                bool(changes),
                any(age < 900 for age, p in changes),
                any(p == r["pid"] for age, p in changes),
            ]
        )
    return np.array(out, dtype=float)


def execution(d, probs, mask, asks, future, payout):
    results = {}
    for name, p in probs.items():
        out = {}
        for unit in (100, 10000):
            valid, side, _ = intents(p, asks, mask, unit=unit)
            out[str(unit)] = {
                str(delay): report(
                    valid,
                    side,
                    d["event"],
                    d["cut"],
                    asks,
                    future[:, j],
                    payout,
                    np.full(len(mask), np.nan),
                    unit=unit,
                    detail=j == 0,
                )
                for j, delay in enumerate([1, 3, 5])
            }
        results[name] = out
    return results


def estimate(rows, idx, pmfs, news, model):
    sig = features(rows, idx, pmfs, np.array(model["corr"]))
    q = np.array([r["midpoint"] for r in rows])
    own = np.array([r["independent"] for r in rows])
    implied = np.array([sig.get(r["ticker"], np.nan) for r in rows])
    stat = np.array([r["stat"] for r in rows])
    x = design(q, own, implied, news, stat)
    return {k: predict(f, q, model["models"][k]) for k, f in x.items()}


def additional(model):
    quotes, idx, pmfs = extra_rows()
    rows = [r for r in quote_rows(quotes) if (r["event"], r["pid"]) in idx]
    for r in rows:
        require(r["cut"] > model["start"], "overlapping game")
        r["independent"] = float(pmfs[r["stat"]][idx[r["event"], r["pid"]], r["threshold"] :].sum())
    # Missing archived updates on December 12. Only evaluate news-free model.
    p = estimate(rows, idx, pmfs, np.zeros((len(rows), 3)), model)["discrete"]
    with closing(read_db()) as db:
        box = {
            e: json.loads(v)["value"]["players"]
            for e, v in db.execute(
                "select event,body from facts where kind='result' and source='nba-observed-v1' and available<='2026-12-13T17:30:00.000000Z' order by available"
            )
        }
    pairs = []
    for r, v in zip(rows, p, strict=True):
        player = box[r["event"]].get(r["pid"])
        if r["width"] <= 0.01 + 1e-10 and r["age"] <= 120 and player and player["min"] > 0:
            pairs.append((r["midpoint"], v, int(player[r["stat"]] >= r["threshold"])))
    q, v, y = np.array(pairs).T
    require(len(y) == 341, "additional games changed")
    return dict(
        n=len(y), midpoint=float(np.mean((q - y) ** 2)), discrete=float(np.mean((v - y) ** 2))
    )


def run():
    d = previous()
    source = json.loads(Path("research/edge/results.json").read_text())["inputs"]
    require(
        checksum(D1 / "pmf.npz") == source["pmf.npz"]
        and checksum(G1 / "forecasts.npz") == source["forecasts.npz"],
        "prior drift",
    )
    require(
        checksum(D1 / "quotes.json") == json.loads((D1 / "archive.json").read_text())["quotes"],
        "quote drift",
    )
    groups = defaultdict(list)
    for r in quote_rows(central(json.loads((D1 / "quotes.json").read_text()))):
        groups[week_start(r["cut"])].append(r)
    with np.load(D1 / "pmf.npz") as a:
        pmfs = {s: a["opportunity_" + s] for s in STATS[:3]}
        idx = {k: i for i, k in enumerate(zip(a["event"], a["player"], strict=True))}
        t = a["cut"]
        y = a["outcomes"]
    signal = {}
    for start, rows in sorted(groups.items()):
        require(
            all(
                t[idx[r["event"], r["pid"]]] == r["cut"]
                for r in rows
                if (r["event"], r["pid"]) in idx
            ),
            "wrong pregame time",
        )
        signal.update(features(rows, idx, pmfs, dependence(pmfs, y, t, start)))
    q = d["midpoint"]
    ind = d["opportunity"]
    implied = np.array([signal.get(k, np.nan) for k in d["ticker"]])
    with closing(read_db(".data/dec13.sqlite")) as db:
        updates = announcements(db)
    rows = [
        dict(event=e, cut=cut, pid=p)
        for e, cut, p in zip(d["event"], d["cut"], d["pid"], strict=True)
    ]
    news = indicators(rows, updates)
    x = design(q, ind, implied, news, d["stat"])
    preds, folds = rolling(x, q, d["y"], d["cut"])
    model = fit(x, q, d["y"], d["cut"], CUTOFF)
    model.update(
        corr=dependence(pmfs, y, t, CUTOFF).tolist(),
        plan=checksum(Path(__file__).with_name("plan.md")),
    )
    (ROOT / "model.json").write_text(json.dumps(model, sort_keys=True, indent=2) + "\n")
    with np.load(G1 / "forecasts.npz") as prior:
        require(np.array_equal(prior["ticker"], d["ticker"]), "forecast alignment")
        preds.update(midpoint=q, independent=ind, joint=prior["joint"], constant=prior["constant"])
    valid = np.isfinite(preds["revision"])
    tight = valid & (d["age"] <= 120) & (d["width"] <= 0.01 + 1e-10)
    require(tight.sum() == 5209, "main coverage")
    scores = {}
    for name, b in dict(
        tight=tight,
        complete=tight & np.isfinite(implied),
        recent=tight & (news[:, 0] > 0),
        personal=tight & (news[:, 2] > 0),
    ).items():
        scores[name] = paired(
            d["event"][b],
            d["cut"][b],
            d["y"][b],
            {k: p[b] for k, p in preds.items()},
            detail=name == "tight",
        )
    asks = np.column_stack((q + d["width"] / 2, 1 - q + d["width"] / 2))
    economics = execution(d, preds, tight, asks, delayed(d), settlement(d))
    return dict(
        folds=folds,
        model=checksum(ROOT / "model.json"),
        scores=scores,
        execution=economics,
        additional=additional(model),
    )


if __name__ == "__main__":
    result = run()
    (ROOT / "experiment.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    print(result["scores"]["tight"]["brier"], result["additional"])
