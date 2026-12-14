"""Apply the frozen adjustments to a prior W11 prediction and a later E1 snapshot."""

import json
from datetime import timedelta

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.frontier.counts import get
from research.race.evaluate import facts
from research.race.project import ROLE, SOURCE, Deadline, eligible, features
from research.redistribution.export import distributions, project
from research.redistribution.live import warm
from statseye.core import instant, stamp

from .export import FILE
from .export import features as designs
from .history import aggregate, read
from .source import HERE, ROOT, fetch

ASOF = instant("2026-12-14T04:00:00Z")


def setup(engine, db):
    fetch()
    pin = json.loads((HERE / "export.json").read_text())
    hist = json.loads((HERE / "history.json").read_text())
    require(
        checksum(FILE) == pin["artifact"]
        and checksum(HERE / "pilot.md") == pin["pilot"]
        and checksum(ROOT / "starter.json") == pin["starter"]
        and checksum(ROOT.parent / "nba/player_game_logs-2027.parquet") == hist["boxes"]["2027"]
        and checksum(HERE / "sources.json") == hist["sources"],
        "frozen artifact drift",
    )
    ready = {event: ts for ts, event, _ in warm(engine)}
    _, labels = facts(db.view(engine.scope), ASOF)
    for event, label in labels.items():
        if event not in ready:
            ready[event] = max(label.available_at, label.effective_at + timedelta(hours=12))
    with duckdb.connect(config={"threads": 1}) as conn:
        data = read(conn, 2027)
    require({e for e, t in data} == set(ready), "unexpected historical games")
    with np.load(FILE, allow_pickle=False) as f:
        arrays = {
            name: {k.removeprefix(name + "_"): f[k] for k in f.files if k.startswith(name + "_")}
            for name in ("slots", "hindsight")
        }
    return dict(
        data=data, ready=ready, tree=json.loads((ROOT / "starter.json").read_text()), **arrays
    )


def past(a, event, team, cut):
    ids = sorted(
        (t, g) for g, t in a["ready"].items() if t <= cut and g != event and (g, team) in a["data"]
    )
    return [a["data"][g, team] for _, g in ids[-30:]]


def confirmations(snap, teams, heartbeat):
    cut = snap.cutoff
    if not 0 <= (cut - heartbeat).total_seconds() <= 150:
        return {}
    out = {}
    for f in snap.facts:
        if f.source != SOURCE or f.kind != "lineup" or f.subject not in teams or f.withdrawn:
            continue
        if (
            f.basis != "recorded"
            or f.received_at is None
            or not f.received_at <= f.available_at <= cut
        ):
            continue
        if not 0 <= (cut - f.received_at).total_seconds() <= 2700:
            continue
        if f.published_at and not 0 <= (cut - f.published_at).total_seconds() <= 2700:
            continue
        v = f.data
        positioned = {p: x for p, x in v["players"].items() if x["position"]}
        if (
            v["game_status"] != 1
            or len(positioned) != 5
            or any(
                x["lineupStatus"] != "Confirmed" or x["rosterStatus"] != "Active"
                for x in positioned.values()
            )
        ):
            continue
        require(f.subject not in out, "duplicate lineup")
        out[f.subject] = dict(
            five=sorted(positioned),
            revision=f.revision,
            received=stamp(f.received_at),
            available=stamp(f.available_at),
            published=stamp(f.published_at) if f.published_at else None,
        )
    return out


def snapshot(db, engine, row):
    view = db.view(engine.scope, watermark=row["watermark"])
    snap = view.snapshot(row["event"], instant(row["cutoff"]), inputs_only=True)
    s = eligible(snap, engine.base.archived)
    require(
        s
        and s.data["participants"] == row["teams"]
        and instant(s.data["starts_at"]) == instant(row["starts"])
        and snap.to_dict()["snapshot_id"] == row["snapshot"],
        "schedule or snapshot mismatch",
    )
    return view, snap, s


def apply(a, old, ids, x, clubs, lineups):
    players = old["players"]
    play = np.array([players[p]["play"] for p in ids])
    base = np.array([players[p]["pairs"] for p in ids])
    features_by_team = []
    start = np.zeros(len(ids), bool)
    for team in old["teams"]:
        sel = clubs == team
        if sel.any():
            records = past(a, old["event"], team, instant(old["cutoff"]))
            features_by_team.append((sel, aggregate(ids[sel], records, play[sel])))
            if team in lineups:
                start[sel] = np.isin(ids[sel], lineups[team]["five"])
    blocks = []
    for j in range(2):
        block = np.empty((len(ids), features_by_team[0][1][j].shape[1]))
        for sel, pair in features_by_team:
            block[sel] = pair[j]
        blocks.append(block)
    z, marginal = designs(
        a["tree"], base, play, np.unique(clubs, return_inverse=True)[1], *blocks, start
    )
    out = {}
    for key in ("slots", "hindsight"):
        y = project(a[key], base, z[key])
        out[key] = (y, distributions(a[key], x, y))
    result = {}
    for i, p in enumerate(ids):
        v = players[p]
        team = v["team"]
        item = dict(
            team=team,
            play=v["play"],
            starter=float(marginal[i]),
            W11=v["pairs"],
            mass={"W11": v["mass"]["pairs"]},
        )
        for name, key in (
            ("pregame", "slots"),
            ("confirmed", "hindsight" if team in lineups else "slots"),
        ):
            y, pmf = out[key]
            item[name] = y[i].tolist()
            item["mass"][name] = {stat: values[i].tolist() for stat, values in pmf.items()}
        result[str(p)] = item
    return result


def project_game(db, engine, a, old, row):
    require(
        row["model"] == engine.model
        and all(old[k] == row[k] for k in ("event", "starts", "teams"))
        and instant(old["finished"]) <= instant(row["cutoff"])
        and old["watermark"] <= row["watermark"],
        "upstream drift",
    )
    view, snap, s = snapshot(db, engine, old)
    engine.prepare(view, snap.cutoff)
    frame = features.frame(
        Deadline(snap, instant(old["starts"]) - snap.cutoff, s.revision),
        engine.base.state,
        engine.prior,
        SOURCE,
        engine.base.control["first"],
    )
    _, profiles = features.inputs(frame)
    require(
        profiles
        and profiles.keys() == old["players"].keys()
        and frame["snapshot_id"] == old["snapshot"],
        "candidate drift",
    )
    ids = np.array(list(profiles))
    x = np.array([[v[k] for k in ROLE] for v in profiles.values()], float)
    clubs = np.where(get(x, "home") > 0, frame["home"], frame["away"])
    require(
        all(old["players"][p]["team"] == t for p, t in zip(ids, clubs, strict=True)), "team drift"
    )
    _, new, _ = snapshot(db, engine, row)
    lineups = confirmations(new, row["teams"], instant(row["heartbeat"]))
    return apply(a, old, ids, x, clubs, lineups), lineups
