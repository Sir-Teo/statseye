"""Post-hoc falsification tests and later-day retrospective replays."""

import json
import os
from contextlib import closing
from datetime import timedelta

import numpy as np

from research.arena.data import require
from research.edge.capture import epoch
from research.edge.live import Decisions, Reader, after, payouts, player_inputs
from research.edge.selection import build, extra
from research.edge.validate import extra_rows
from research.edge.venues import recorded
from research.next.experiment import execution, indicators, quote_rows
from research.next.joint import dependence, design, features
from research.next.shadow import recent
from research.race.evaluate import facts, sample
from research.race.models import ROOT as RACE
from research.race.project import Engine
from research.tight.analysis import paired
from statseye.core import instant

from .clock import ROOT
from .props import imply, panel, player_lags, replay


def sensitivity(d, sig):
    f = np.load(ROOT / "props.npz")
    require(np.array_equal(f["ticker"], d["ticker"]), "different questions")
    y, q, t = d["y"], d["midpoint"], d["cut"]
    p = f["online_lag"]
    mask = np.isfinite(y) & np.isfinite(p) & (d["age"] <= 120) & (d["width"] <= 0.01 + 1e-10)
    err = (p - y) ** 2 - (q - y) ** 2
    event, i, n = np.unique(d["event"][mask], return_inverse=True, return_counts=True)
    delta = np.bincount(i, weights=err[mask])
    keep = np.argsort(delta)[5:]
    draws = np.random.default_rng(20261213).multinomial(
        len(n), np.full(len(n), 1 / len(n)), size=10000
    )
    scores = dict(
        game_interval=np.quantile((draws @ delta) / (draws @ n), [0.025, 0.975]).tolist(),
        without_five_best=float(delta[keep].sum() / n[keep].sum()),
        by_stat={},
    )
    for k in np.unique(d["stat"]):
        b = mask & (d["stat"] == k)
        scores["by_stat"][str(k)] = dict(n=int(b.sum()), delta=float(err[b].mean()))
    # Use all displayed player questions, including nonparticipants and actual fractional payouts.
    rows, _, _, paid, _ = build()
    idx = {ticker: i for i, ticker in enumerate(d["ticker"])}
    ids = [idx[r[4]] for r in rows]
    scores["settlement_squared_error_delta"] = float(
        ((p[ids] - paid) ** 2 - (q[ids] - paid) ** 2).mean()
    )
    lag = player_lags(d, np.where(np.isfinite(y), t + 45000, np.inf))
    x = np.column_stack((design(q, d["own"], sig, d["news"], d["stat"])["revision"], lag))
    a = np.isfinite(y)
    beta = np.linalg.solve(x[a].T @ x[a] + 10 * np.eye(x.shape[1]), x[a].T @ (y - q)[a])
    scores["final_lag_coefficients"] = beta[-2:].tolist()
    rng = np.random.default_rng(427)
    placebo = []
    for _ in range(100):
        shuffled, _ = replay(d, sig, placebo_rng=rng)
        placebo.append(float(np.mean((shuffled["lag"][mask] - y[mask]) ** 2)))
    actual = float(np.mean((p[mask] - y[mask]) ** 2))
    scores["shuffled_player_histories"] = dict(
        trials=len(placebo),
        as_good_or_better=int(np.sum(np.array(placebo) <= actual)),
        brier_quantiles=np.quantile(placebo, [0.025, 0.5, 0.975]).tolist(),
        actual=actual,
    )
    return scores


def extra_panel(corr):
    quotes, idx, pmfs = extra_rows()
    old = [r for r in quote_rows(quotes) if (r["event"], r["pid"]) in idx]
    sig = features(old, idx, pmfs, corr)
    asof = instant("2026-12-14T01:45:00Z")
    trial = json.loads((RACE / "status.json").read_text())["trial"]
    engine = Engine()
    live = []
    tape = {}
    with Reader() as db, closing(Decisions(trial)) as store:
        view = db.view(engine.scope)
        sched, labels = facts(view, asof)
        prior = facts(view, instant("2026-12-13T17:30:00Z"))[1]
        for r in old:
            e, p, s = r["event"], r["pid"], r["stat"]
            v = prior[e].data["players"].get(p)
            r.update(
                own=float(pmfs[s][idx[e, p], r["threshold"] :].sum()),
                news=[0, 0, 0],
                received=prior[e].available_at.timestamp(),
                y=int(v[s] >= r["threshold"]) if v and v["min"] > 0 else np.nan,
            )
        games, _, _ = sample(store, sched, labels, asof, 30)
        require(len(games) == 4, "changed snapshot")
        for e, ts, f in recorded(db._db, view.watermark):
            if ts > asof.timestamp():
                continue
            r = f["value"]
            tape.setdefault((e, r["stat"]), []).append(
                (ts, epoch(f["published_at"]), epoch(r["expires_at"]), r["quotes"])
            )
        for row, cases, _, label in sorted(games, key=lambda v: v[0]["cutoff"]):
            deadline = instant(row["starts"]) - timedelta(minutes=30)
            target = {v["key"]: v["y"] for v in cases if v["kind"] == "prop"}
            lines, idx, pmfs = player_inputs(row, db, engine, deadline, target)
            items = [
                dict(
                    event=row["event"],
                    pid=r["player"],
                    ticker=r["key"],
                    stat=r["stat"],
                    threshold=int(r["line"] + 0.5),
                    cut=deadline.timestamp(),
                    width=r["width"],
                    age=r["age"],
                    midpoint=r["mid"],
                    own=r["independent"],
                    y=target.get(r["key"], np.nan),
                    received=label.available_at.timestamp(),
                )
                for r in lines
            ]
            sig.update(features(items, idx, pmfs, corr))
            for r, flag in zip(items, indicators(items, recent(db, row)), strict=True):
                r["news"] = flag
            live.extend(items)
    require(max(r["received"] for r in old) <= min(r["cut"] for r in live), "unavailable day")
    return old, live, sig, tape


def later_inputs(rows, tape=None):
    sub = {k: np.array([r[k] for r in rows]) for k in rows[0]}
    tight = (sub["width"] <= 0.01 + 1e-10) & (sub["age"] <= 120) & (sub["age"] >= 0)
    a = np.column_stack(
        (sub["midpoint"] + sub["width"] * 0.5, 1 - sub["midpoint"] + sub["width"] * 0.5)
    )
    future = np.full((len(rows), 3, 2), np.nan)
    if tape is None:
        eligible = [
            (r["event"], r["pid"], r["stat"], r["threshold"], r["ticker"], int(r["cut"]))
            for i, r in enumerate(rows)
            if tight[i]
        ]
        offers, _ = extra(eligible)
        for i in np.flatnonzero(tight):
            if rows[i]["ticker"] in offers:
                future[i] = offers[rows[i]["ticker"]][:3]
    else:
        for i in np.flatnonzero(tight):
            r = rows[i]
            for j, minute in enumerate((1, 3, 5)):
                obs = after(tape[r["event"], r["stat"]], r["cut"] + minute * 60)
                if obs and r["ticker"] in obs[1]:
                    pid, line, yes, no = obs[1][r["ticker"]]
                    require(pid == r["pid"] and line + 0.5 == r["threshold"], "question drift")
                    future[i, j] = [yes, no]
    finals = payouts([dict(key=r["ticker"]) for i, r in enumerate(rows) if tight[i]])
    paid = np.array([finals.get(r["ticker"], np.nan) for r in rows])
    require(np.isfinite(paid[tight]).all(), "pending settlement")
    return sub, tight, a, future, paid


def later_day(rows, forecasts, tape=None):
    sub, tight, a, future, paid = later_inputs(rows, tape)
    b = tight & np.isfinite(sub["y"])
    scoring = paired(
        sub["event"][b], sub["cut"][b], sub["y"][b], {k: p[b] for k, p in forecasts.items()}
    )
    return dict(
        scores=scoring,
        contracts=int(tight.sum()),
        execution=execution(sub, forecasts, tight, a, future, paid),
    )


def run():
    os.environ["STATSEYE_OFFLINE"] = "1"
    rows, d, idx, pmfs, cut, y = panel()
    signal = imply(rows, idx, pmfs, cut, y)
    result = {"sensitivity": sensitivity(d, signal)}
    old, live, additional, tape = extra_panel(dependence(pmfs, y, cut, 1797062400))
    ext = old + live
    d["received"] = d["cut"]
    extended = {k: np.concatenate((v, np.array([r[k] for r in ext]))) for k, v in d.items()}
    implied = np.r_[signal, [additional.get(r["ticker"], np.nan) for r in ext]]
    forecasts, trace = replay(extended, implied)
    require(
        np.allclose(
            forecasts["lag"][: len(rows)], np.load(ROOT / "props.npz")["online_lag"], equal_nan=True
        ),
        "future leakage",
    )
    forecasts.update(midpoint=extended["midpoint"])
    result["trace"] = [v for v in trace if v["time"] >= old[0]["cut"]]
    first = len(rows)
    for name, items, feed in [("dec12", old, None), ("dec13", live, tape)]:
        result[name] = later_day(
            items, {k: p[first : first + len(items)] for k, p in forecasts.items()}, feed
        )
        first += len(items)
    return result


if __name__ == "__main__":
    result = run()
    (ROOT / "checks.json").write_text(
        json.dumps(result, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    print(result["sensitivity"])
