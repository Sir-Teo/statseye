"""Price paired forecasts using only the actual parent record and E1 input watermark."""

import json
from datetime import timedelta

import numpy as np
from scipy.special import expit

from research.arena.data import checksum, require
from research.arena.rotation import raw
from research.dispersion import forecasts as dist
from research.dispersion import risk
from research.dispersion.calibration import apply
from research.edge.live import player_inputs
from research.frontier.counts import STATS5, get
from research.next.experiment import indicators
from research.next.joint import design, predict
from research.next.joint import features as joint
from research.next.shadow import recent
from research.participation.data import snapshot
from research.race.project import ROLE, SOURCE, Deadline, features
from research.receipt.project import reports
from research.redistribution.export import distributions, project
from research.rotation.pilot import load
from research.stints import live as w12
from research.stints import pilot as trial
from research.stints.fit import basic, slots, versions
from statseye.core import canonical, digest, instant

from .archive import HERE, ROOT
from .export import FILE, estimate


def setup(db, engine):
    pin = json.loads((HERE / "export.json").read_text())
    w4, version = load()
    require(
        checksum(FILE) == pin["artifact"]
        and checksum(ROOT / "trees.json") == pin["trees"]
        and version == pin["W4"]
        and checksum(HERE / "pilot.md") == pin["pilot"]
        and checksum(risk.HERE / "forecasts.json") == pin["reference"],
        "W14 inputs",
    )
    a = w12.setup(engine, db)
    source, anchor, confirmed = trial.models(engine, a)
    with np.load(FILE, allow_pickle=False) as f:
        data = dict(f)
    return dict(
        w4=w4,
        w12=a,
        data=data,
        trees=json.loads((ROOT / "trees.json").read_text()),
        lags=dict(zip(w4["keys"], w4["lags"], strict=True)),
        versions=dict(source=source, W4=version, W11=anchor, W12=confirmed),
    )


def remembered(a, ids, key):
    players = a["ids"]
    ix = np.searchsorted(players, ids)
    safe = np.minimum(len(players) - 1, ix)
    return np.where((players[safe] == ids)[:, None], a[key][safe], 0.0)


def state(db, engine, a, row, old):
    view, snap, s = w12.snapshot(db, engine, row)
    tip = instant(row["starts"])
    cut = snap.cutoff
    frame = features.frame(
        Deadline(snap, tip - cut, s.revision),
        engine.base.state,
        engine.prior,
        SOURCE,
        engine.base.control["first"],
    )
    _, profiles = features.inputs(frame)
    players = old["players"]
    require(
        profiles.keys() == players.keys() and frame["feature_id"] == row["feature"],
        "profiles drift",
    )
    ids = np.array(list(profiles))
    x = np.array([[v[k] for k in ROLE] for v in profiles.values()], float)
    clubs = np.where(get(x, "home") > 0, frame["home"], frame["away"])
    require(all(players[p]["team"] == t for p, t in zip(ids, clubs, strict=True)), "team drift")
    play = np.array([players[p]["play"] for p in ids])
    base = np.array([players[p]["pairs"] for p in ids])
    role = np.empty((len(ids), 16))
    stint = np.empty((len(ids), 66))
    changed = np.zeros(len(ids), bool)
    now, _ = reports(view, row["event"], cut)
    early, _ = reports(view, row["event"], tip - timedelta(minutes=90))
    for team in row["teams"]:
        sel = clubs == team
        if not sel.any():
            continue
        history = w12.past(a["w12"], row["event"], team, cut)
        role[sel], stint[sel] = w12.aggregate(ids[sel], history, play[sel])
        mins = get(x[sel], "role_min")

        def prior(items, ts, team=team, sel=sel, mins=mins):
            return snapshot(items, team, ids[sel], mins, np.zeros(len(mins)), ts.timestamp())

        last = prior(now, cut)
        first = prior(early, tip - timedelta(minutes=90))
        require(
            np.allclose(last[:, 6], get(x[sel], "other_minutes"), atol=1e-8, rtol=0),
            "availability drift",
        )
        changed[sel] = (last[:, 1:6] == first[:, 1:6]).all(1) & (
            np.abs(last[:, 6] - first[:, 6]) >= 10
        )
    group = np.unique(clubs, return_inverse=True)[1]
    z = basic(base, play, group)
    p = expit([raw(a["w12"]["tree"], v) for v in np.column_stack((z, role, stint))])
    _, chance = slots(group, play, p)
    mu = project(a["w12"]["slots"], base, versions(z, base, play, role, stint, chance)["slots"])
    return ids, dict(x=x, play=play, mu=mu, role=role, stint=stint, chance=chance, changed=changed)


def pregame(db, engine, a, row, old):
    ids, d = state(db, engine, a, row, old)
    arrays = a["data"]
    z = risk.inputs(d, remembered(arrays, ids, "minutes"))
    uncertainty = estimate(a["trees"], z)
    masses = distributions(a["w12"]["slots"], d["x"], d["mu"])
    out = {k: {} for k in ("W12", "risk", "full")}
    for j, stat in enumerate(STATS5, 1):
        base = masses[stat]
        f = dist.cumulative(base)
        x, columns = dist.inputs(
            d, dict(risk=uncertainty), j, stat, remembered(arrays, ids, "mem_" + stat)
        )
        out["W12"][stat] = base
        for key in ("risk", "full"):
            out[key][stat] = apply(f, x[:, columns[key][0]] @ arrays[key + "_" + stat])
    return ids, out, uncertainty


def questions(db, engine, a, row, parent, lead):
    require(
        row["model"] == engine.model
        and parent["source"] == digest(canonical(row))
        and all(
            parent[k] == row[k]
            for k in ("event", "starts", "teams", "snapshot", "watermark", "cutoff")
        ),
        "different source",
    )
    lines, idx, pmfs = player_inputs(row, db, engine, instant(row["finished"]), {})
    if not lines:
        return []
    cutoff = instant(row["cutoff"])
    for r in lines:
        r.update(
            pid=r["player"],
            threshold=int(r["line"] + 0.5),
            ticker=r["key"],
            midpoint=r["mid"],
            cut=cutoff.timestamp(),
            age=r["age"] - (instant(row["finished"]) - cutoff).total_seconds(),
        )
    q = np.array([r["mid"] for r in lines])
    sig = joint(lines, idx, pmfs, a["w4"]["corr"])
    implied = np.array([sig.get(r["key"], np.nan) for r in lines])
    news = indicators(lines, recent(db, row))
    lag = np.array([a["lags"].get(r["pid"] + ":" + r["stat"], (0.0, 0.0)) for r in lines])
    stats = np.array([r["stat"] for r in lines])
    allowed = {v["key"]: v for v in parent["lines"]}
    known = parent["players"]
    if lead == 30:
        ids, forecasts, ranges = pregame(db, engine, a, row, parent)
        lookup = {p: i for i, p in enumerate(ids)}
        require(all(idx[row["event"], p] == i for p, i in lookup.items()), "player order")
        sports = {
            name: np.array(
                [values[r["stat"]][lookup[r["pid"]], r["threshold"] :].sum() for r in lines]
            )
            for name, values in forecasts.items()
        }
        sports["W4"] = np.array(
            [sum(known[r["pid"]]["mass"]["W4"][r["stat"]][r["threshold"] :]) for r in lines]
        )
    else:
        require(lead == 15, "bad lead")
        sports = {
            name: np.array(
                [
                    sum(known[r["pid"]]["mass"][k][r["stat"]][r["threshold"] :])
                    if r["pid"] in known
                    else q[i]
                    for i, r in enumerate(lines)
                ]
            )
            for name, k in (("W12", "pregame"), ("confirmed", "confirmed"))
        }
    corrected = {}
    for name, values in sports.items():
        z = design(q, values, implied, news, stats)["revision"]
        beta = (
            a["w4"]["market_coef"]
            if name == "W4"
            else a["data"]["price_" + ("W12" if name == "confirmed" else name)]
        )
        corrected[name] = predict(np.column_stack((z, lag)), q, beta)
    out = []
    for i, r in enumerate(lines):
        if r["key"] not in allowed:
            continue
        v = allowed[r["key"]]
        pid = r["pid"]
        require(
            pid == v["player"]
            and r["stat"] == v["stat"]
            and v["threshold"] == r["threshold"]
            and v["mid"] == r["mid"]
            and v["width"] == r["width"]
            and v["expires"] == r["expires"]
            and abs(instant(v["published"]).timestamp() - (r["cut"] - r["age"])) < 1e-5,
            "quote mismatch",
        )
        team = known[pid]["team"]
        out.append(
            dict(
                key=r["key"],
                pid=pid,
                team=team,
                stat=r["stat"],
                threshold=r["threshold"],
                mid=r["mid"],
                width=r["width"],
                asks=r["asks"],
                published=v["published"],
                expires=r["expires"],
                updated=team in parent.get("lineups", {}),
                risk_projection=ranges[lookup[pid]].tolist() if lead == 30 else None,
                **{name: float(values[i]) for name, values in corrected.items()},
                **{
                    "sports_" + name: float(np.clip(values[i], 0, 1))
                    for name, values in sports.items()
                },
            )
        )
    require(len(out) == len(allowed) == len(parent["lines"]), "contract coverage")
    return out
