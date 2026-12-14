"""Recover local box statistics and apply the frozen player redistribution model."""

import gzip
import hashlib
import json
import re
from collections import defaultdict, deque
from contextlib import closing
from datetime import timedelta
from functools import lru_cache

import numpy as np

from research.arena.data import checksum, require
from research.edge.capture import read_db
from research.frontier.counts import get
from research.race.evaluate import facts
from research.race.models import LIVE, WARM
from research.race.project import ROLE, SOURCE, Deadline, eligible, features
from research.receipt.project import catalog
from research.rotation.pilot import estimate, linear
from research.rotation.pilot import load as w4
from statseye.core import canonical, digest, instant
from statseye.nba_feeds import final

from .export import FILE, distributions, project
from .features import HERE, anchor, context, individual, observations, responses, team_features


def recover(raw, schedule, event, value, lookup):
    # Re-parse the same PDF-independent JSON and require exact stored player identities.
    require(final(raw, lookup, event, schedule).value == value, "source box mismatch")
    players = {p: dict(v) for p, v in value["players"].items()}
    for team in raw["boxscore"]["players"]:
        stats = team["statistics"][0]
        for person in stats["athletes"]:
            if person["didNotPlay"]:
                continue
            line = dict(zip(stats["keys"], person["stats"], strict=True))
            if line["minutes"] == "-":
                continue
            pid = lookup.player(person["athlete"]["displayName"])
            v = players[pid]
            require(v["team_id"] == lookup.team(team) and "tov" not in v, "player mismatch")
            v["tov"] = int(line["turnovers"])
            require(v["tov"] >= 0, "invalid turnovers")
    require(all("tov" in v for v in players.values()), "missing turnovers")
    totals = {
        t: dict(fga=sum(v["fga"] for v in players.values() if v["team_id"] == t and v["min"] > 0))
        for t in value["teams"]
    }
    return observations(dict(teams=totals, players=players))


@lru_cache(maxsize=100)
def local(sha, event, schedule, body):
    require(re.fullmatch("[a-f0-9]{64}", sha), "invalid hash")
    payload = gzip.decompress((LIVE.parent / "raw" / (sha + ".gz")).read_bytes())
    require(hashlib.sha256(payload).hexdigest() == sha, "source hash drift")
    return recover(json.loads(payload), json.loads(schedule), event, json.loads(body), catalog())


def box(view, s, label):
    row = view.ledger._db.execute(
        """SELECT batches.provenance FROM facts JOIN batches ON facts.batch=batches.id
           WHERE scope=? AND event=? AND source=? AND kind='result' AND subject='_' AND revision=? AND batch<=?""",
        (view.scope.key, s.event_id, SOURCE, label.revision, view.watermark),
    ).fetchone()
    require(row and label.event_id == s.event_id, "missing box provenance")
    return local(json.loads(row[0])["sha256"], s.event_id, canonical(s.data), canonical(label.data))


def warm(engine):
    old = []
    with closing(read_db(".data/dec13.sqlite")) as db:
        for event, ts, body in db.execute(
            """SELECT event,available,body FROM facts WHERE
            source='nba-archive-v1' AND kind='result' AND event LIKE '00226%' AND available<=?
            ORDER BY available,event""",
            (WARM,),
        ):
            old.append((instant(ts), event, observations(json.loads(body)["value"])))
    require({k for _, k, _ in old} == engine.base.archived, "warm coverage")
    return old


def histories(view, cut, seed):
    games, results = facts(view, cut)
    known = {r[1] for r in seed}
    past = list(seed)
    for event, label in results.items():
        if event in known:
            continue
        ready = max(label.available_at, label.effective_at + timedelta(hours=12))
        if ready <= cut:
            past.append((ready, event, box(view, games[event], label)))
    teams = defaultdict(lambda: deque(maxlen=30))
    for ready, event, rosters in sorted(past):
        require(ready <= cut, "unreleased team game")
        for team, roster in rosters.items():
            teams[team].append((event, roster))
    return teams


def setup(engine):
    pin = json.loads((HERE / "export.json").read_text())
    require(
        checksum(FILE) == pin["artifact"]
        and checksum(HERE / "pilot.md") == pin["pilot"]
        and checksum(HERE / "fit.json") == pin["fit"],
        "W11 drift",
    )
    arrays, version = w4()
    with np.load(FILE, allow_pickle=False) as f:
        return dict(w4=arrays, w11=dict(f), seed=warm(engine), version=version)


def project_game(db, engine, a, row, entry):
    event = row["event"]
    cut = instant(row["cutoff"])
    tip = instant(row["starts"])
    require(
        entry["source"] == digest(canonical(row))
        and row["model"] == engine.model
        and all(
            entry[k] == row[k]
            for k in ("event", "cutoff", "watermark", "snapshot", "teams", "starts", "feature")
        ),
        "different E1 snapshot",
    )
    view = db.view(engine.scope, watermark=row["watermark"])
    engine.prepare(view, cut)
    snap = view.snapshot(event, cut, inputs_only=True)
    s = eligible(snap, engine.base.archived)
    require(
        s and instant(s.data["starts_at"]) == tip and s.data["participants"] == row["teams"],
        "schedule",
    )
    frame = features.frame(
        Deadline(snap, tip - cut, s.revision),
        engine.base.state,
        engine.prior,
        SOURCE,
        engine.base.control["first"],
    )
    require(
        frame["feature_id"] == row["feature"] and frame["snapshot_id"] == row["snapshot"],
        "profile drift",
    )
    _, profiles = features.inputs(frame)
    require(profiles.keys() == entry["players"].keys() and profiles, "candidate drift")
    ids = np.array(list(profiles))
    x = np.array([[v[k] for k in ROLE] for v in profiles.values()], float)
    clubs = np.where(get(x, "home") > 0, frame["home"], frame["away"])
    w = histories(view, cut, a["seed"])
    linear_base, flags = linear(a["w4"], ids, clubs, np.full(len(x), tip.timestamp() - 1800), x)
    mu, p4 = estimate(a["w4"], np.zeros(len(x), int), x, linear_base, flags)
    base = np.empty((len(x), 9))
    new = np.empty_like(base)
    for team in row["teams"]:
        use = clubs == team
        if not use.any():
            continue
        cases = list(w[team])
        require(
            [e for e, _ in cases[-10:]] == frame["teams"][team]["games"], "different released games"
        )
        past, denom = context(ids[use], [v for _, v in cases])
        require(
            np.allclose(past[-10:, :, 0].mean(axis=0), get(x[use], "role_min"), rtol=0, atol=1e-9),
            "history drift",
        )
        p = np.array([entry["players"][k]["p"]["full"] for k in ids[use]])
        z = anchor(mu[use], past, denom)
        design = np.column_stack(
            (individual(x[use], past, z), team_features(past, z, p), responses(past, z, p))
        )
        base[use] = z
        new[use] = project(a["w11"], z, design)
    p11 = distributions(a["w11"], x, new)
    result = {}
    for i, pid in enumerate(ids):
        result[pid] = dict(
            team=str(clubs[i]),
            play=entry["players"][pid]["p"]["full"],
            W4=base[i].tolist(),
            pairs=new[i].tolist(),
            mass={
                k: {s: v[i].tolist() for s, v in pmf.items()}
                for k, pmf in (("W4", p4), ("pairs", p11))
            },
        )
    return result
