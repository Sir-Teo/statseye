"""Deterministic projections and one-cent questions. No fetching or ledger writes."""

import hashlib

import numpy as np

from research.arena.data import require
from research.edge.execution import intents
from research.edge.live import player_inputs
from research.matchups import live as matchup
from research.possessions import live as possession
from research.price_trial.export import smooth
from research.price_trial.project import load
from research.redistribution import live as roles
from statseye.core import canonical, digest, instant

from .model import GRID, allocate, models, padded


def hashes(obj):
    return digest(canonical(obj))


def game(settings, values, quotes):
    return models(settings["params"], values["margin"], values["total"], quotes)


def summarize(laws):
    return {
        k: dict(
            mass=hashlib.sha256(m.mass.astype("<f8").tobytes()).hexdigest(),
            home=float(np.sum(GRID.home * m.mass)),
            away=float(np.sum(GRID.away * m.mass)),
            winner=m.probability(lambda h, a: h > a),
        )
        for k, m in laws.items()
    }


def artifacts(db, engine):
    return dict(
        early=roles.setup(engine), late=matchup.setup(db, engine), weights=load()["weights"]["pts"]
    )


def opportunity(db, engine, row):
    _, idx, p = player_inputs(row, db, engine, instant(row["finished"]), {})
    ids = [pid for _, pid in idx]
    require(len(ids) > 0 and set(ids) == set(row["players"]), "missing D1 candidates")
    prior = padded(p["pts"])
    return {
        pid: dict(team=row["players"][pid]["team"], D1=prior[i].tolist())
        for i, pid in enumerate(ids)
    }


def advanced(db, engine, a, row, appearance):
    players = roles.project_game(db, engine, a["early"], row, appearance)
    parent = dict(row, players=players, lines=[])
    base = possession.forecast(db, engine, a["late"], row, parent)
    result = matchup.forecast(db, engine, a["late"], row, parent, dict(players=base))
    ids = sorted(result)
    raw = np.array([result[pid]["mass"]["pts"] for pid in ids])
    prob = smooth(np.pad(raw, ((0, 0), (0, 128 - raw.shape[1]))), a["weights"])
    require(prob.shape == (len(ids), 128) and (prob > 0).all(), "W24 support")
    return {pid: prob[i].tolist() for i, pid in enumerate(ids)}, hashes(result)


def players(settings, parent, late):
    prior = parent["roster"]
    ids = sorted(prior)
    require(
        ids == sorted(late) and all(prior[k]["team"] == late[k]["team"] for k in ids),
        "roster changed",
    )
    laws = game(settings, parent["estimates"], parent["quotes"])
    require(summarize(laws) == parent["laws"], "team forecast drift")
    play = np.array([late[k]["p"]["full"] for k in ids], float)
    side = np.array([parent["teams"].index(prior[k]["team"]) for k in ids])
    output = {}
    for model in ("D1", "W24"):
        if model not in prior[ids[0]]:
            continue
        mass = np.array([prior[k][model] for k in ids], float)
        pred = allocate(mass, play, settings["reserve"], side, laws)
        output[model] = {k: [m.tolist(), p.tolist()] for k, (m, p) in pred.items()}
    return dict(ids=ids, teams=[prior[k]["team"] for k in ids], forecasts=output)


def questions(players, lines):
    pos = {k: i for i, k in enumerate(players["ids"])}
    selected = sorted(
        (r for r in lines if r["stat"] == "pts" and r["player"] in pos), key=lambda r: r["key"]
    )
    require(len({r["key"] for r in selected}) == len(selected), "duplicate offer")
    if not selected:
        return dict(lines=[], signals={})
    asks = np.asarray([r["ask"] for r in selected])
    mid = (asks[:, 0] + 1 - asks[:, 1]) / 2
    require(np.allclose(asks.sum(1), 1.01, rtol=0, atol=1e-9), "expected one cent")
    rows = [dict(r, mid=float(q), probs={}) for r, q in zip(selected, mid, strict=True)]
    signals = {}
    for name, forecasts in players["forecasts"].items():
        for r in rows:
            j = pos[r["player"]]
            x = r["strike"]
            require(0 < x < len(forecasts["raw"][0][j]), "outside point support")
            prob = {k: float(np.sum(m[j][x:])) for k, (m, _) in forecasts.items()}
            prob["revision"] = float(
                np.clip(r["mid"] + np.clip(prob["all"] - prob["base"], -0.08, 0.08), 0, 1)
            )
            r["probs"][name] = prob
        p = np.array([r["probs"][name]["revision"] for r in rows])
        mask, side, edge = intents(p, asks, np.ones(len(p), bool))
        if mask.any():
            i = int(np.argmax(np.where(mask, edge, -np.inf)))
            signals[name] = dict(
                key=rows[i]["key"],
                side=int(side[i]),
                limit=float(asks[i, side[i]]),
                edge=float(edge[i]),
            )
    return dict(lines=rows, signals=signals)
