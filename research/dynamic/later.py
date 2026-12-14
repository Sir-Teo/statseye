"""Retrospective December 12–13 replication with no changes to the recorded trial."""

import json
from contextlib import closing

import numpy as np

from research.arena.data import checksum, require
from research.edge.live import Decisions, Reader
from research.next.joint import dependence
from research.race.evaluate import facts
from research.race.evaluate import sample as decisions
from research.race.models import ROOT as RACE
from research.race.project import ROLE, SOURCE, Deadline, Engine, eligible, features
from research.tight.analysis import paired
from research.walkforward.checks import extra_panel, later_inputs
from research.walkforward.longrun import sample
from research.walkforward.props import imply, panel
from statseye.core import instant

from .market import execution, price_models, sports
from .players import mean_forecasts
from .state import HERE, ROOT
from .transfer import probability


def extend(d):
    asof = instant("2026-12-14T01:45:00Z")
    trial = json.loads((RACE / "status.json").read_text())["trial"]
    engine = Engine()
    with Reader() as db, closing(Decisions(trial)) as store:
        view = db.view(engine.scope)
        sched, labels = facts(view, asof)
        prior = facts(view, instant("2026-12-13T17:30:00Z"))[1]
        pending = np.flatnonzero(~np.isfinite(d["ready"]))
        require(len(pending) == 8, "wrong extension")
        for i in pending:
            label = prior[d["event"][i]]
            d["ready"][i] = max(label.available_at.timestamp(), d["cut"][i] + 45000)
            for j in np.flatnonzero(d["pg"] == i):
                box = label.data["players"].get(d["pids"][j])
                side = "home" if d["px"][j, ROLE.index("home")] else "away"
                if box and box["min"] > 0 and box["team_id"] == d[side][i]:
                    d["py"][j] = [box[k] for k in ("min", "pts", "reb", "ast", "fg3m", "pra")]
                else:
                    d["py"][j] = 0
        games, _, _ = decisions(store, sched, labels, asof, 30)
        require(len(games) == 4, "wrong decision set")
        for row, *_ in sorted(games, key=lambda r: r[0]["cutoff"]):
            at = instant(row["cutoff"])
            tip = instant(row["starts"])
            v = db.view(engine.scope, watermark=row["watermark"])
            engine.prepare(v, at)
            snap = v.snapshot(row["event"], at, inputs_only=True)
            schedule = eligible(snap, engine.base.archived)
            frame = features.frame(
                Deadline(snap, tip - at, schedule.revision),
                engine.base.state,
                engine.prior,
                SOURCE,
                engine.base.control["first"],
            )
            require(
                frame["feature_id"] == row["feature"] and frame["snapshot_id"] == row["snapshot"],
                "replay drift",
            )
            _, profiles = features.inputs(frame)
            n = len(profiles)
            d["pg"] = np.r_[d["pg"], np.full(n, len(d["event"]))]
            d["px"] = np.vstack((d["px"], [[x[k] for k in ROLE] for x in profiles.values()]))
            d["py"] = np.vstack((d["py"], np.full((n, 6), np.nan)))
            d["pids"] = np.concatenate((d["pids"], list(profiles)))
            for k, value in dict(
                event=row["event"],
                year=2027,
                cut=tip.timestamp() - 1800,
                ready=np.inf,
                home=frame["home"],
                away=frame["away"],
            ).items():
                d[k] = np.append(d[k], value)
    return d


def additional(rows):
    d = extend(sample())
    ix = np.flatnonzero(d["year"][d["pg"]] == 2027)
    lookup = {(d["event"][d["pg"][i]], d["pids"][i]): i for i in ix}
    index = np.array([lookup[(r["event"], r["pid"])] for r in rows])
    require(np.array_equal(d["cut"][d["pg"][index]], [r["cut"] for r in rows]), "timestamp drift")
    means, flags, _ = mean_forecasts(d)
    name = json.loads((ROOT / "players.json").read_text())["inner"]["2027"]["chosen"]
    with np.load(ROOT / "means.npz") as old:
        base = old[name]
        require(
            np.allclose(means[name][: len(base)], base, equal_nan=True, atol=1e-10, rtol=0),
            "changed earlier means",
        )
    p = probability(
        d,
        means[name],
        2027,
        index,
        np.array([r["stat"] for r in rows]),
        np.array([r["threshold"] for r in rows]),
    )
    return p, flags[index]


def run():
    rows, d, idx, pmfs, cut, y = panel()
    signal = imply(rows, idx, pmfs, cut, y)
    old, live, extra_signal, tape = extra_panel(dependence(pmfs, y, cut, 1797062400))
    ext = old + live
    new, flags = additional(ext)
    p, old_flags = sports(d)
    d["received"] = d["cut"]
    data = {k: np.concatenate((v, np.array([r[k] for r in ext]))) for k, v in d.items()}
    sig = np.r_[signal, [extra_signal.get(r["ticker"], np.nan) for r in ext]]
    forecasts, log = price_models(data, sig, np.r_[p, new], np.vstack((old_flags, flags)))
    with np.load(ROOT / "market.npz") as f:
        for k, v in forecasts.items():
            require(
                np.allclose(v[: len(rows)], f[k], equal_nan=True, rtol=0, atol=1e-12),
                "changed earlier market forecasts",
            )
    last = json.loads((ROOT / "market.json").read_text())["choices"][-1]
    forecasts.update(
        nested_cost=forecasts[last["cost"]], nested_accuracy=forecasts[last["accuracy"]]
    )
    report = dict(
        protocol=checksum(HERE / "followup.md"),
        cost=last["cost"],
        hurdle=last["hurdle"],
        trace=[v for v in log if v["cut"] >= min(r["cut"] for r in ext)],
    )
    i = len(rows)
    for key, block, book in [("dec12", old, None), ("dec13", live, tape)]:
        sub, tight, asks, future, paid = later_inputs(block, book)
        values = {k: v[i : i + len(block)] for k, v in forecasts.items()}
        b = tight & np.isfinite(sub["y"])
        ex = execution(
            sub,
            values,
            np.full(len(block), last["hurdle"] - 0.01),
            np.flatnonzero(tight),
            asks,
            future,
            paid[tight],
        )
        scores = paired(
            sub["event"][b], sub["cut"][b], sub["y"][b], {k: v[b] for k, v in values.items()}
        )
        report[key] = dict(scores=scores, execution=ex, contracts=int(tight.sum()))
        print(key, scores["brier"], [round(v["net"], 3) for v in ex["nested_cost"].values()])
        i += len(block)
    (ROOT / "later.json").write_text(
        json.dumps(report, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    run()
