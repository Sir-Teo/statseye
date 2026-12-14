"""Apply the locked matchup correction to actual W17 pregame probabilities."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.dispersion.forecasts import cumulative
from research.frontier.counts import STATS5
from research.possessions import live as base
from research.possessions import pilot as w17
from statseye.core import instant

from .export import FILE, FREEZE, correct, query
from .replay import features
from .state import HERE, styles


def setup(db, engine):
    pin = json.loads((HERE / "export.json").read_text())
    require(
        checksum(FILE) == pin["artifact"]
        and pin["replay"] == checksum(HERE / "replay.json")
        and pin["pilot"] == checksum(HERE / "pilot.md")
        and pin["latest"] <= pin["freeze"] == FREEZE,
        "pilot inputs",
    )
    a = base.setup(db, engine)
    with np.load(FILE, allow_pickle=False) as file:
        a["correction"] = dict(file)
    require(a["correction"]["ready"].max() <= FREEZE, "late history")
    a["parent"] = w17.identity(a)
    return a


def forecast(db, engine, a, row, early, record):
    ids, d = base.ref.state(db, engine, a, row, early)
    teams = row["teams"]
    players = record["players"]
    require(set(ids) == set(players) and len(teams) == 2, "unpaired roster")
    clubs = np.array([players[p]["team"] for p in ids])
    opp = np.where(clubs == teams[0], teams[1], teams[0])
    z = base.matchup(a["possessions"], ids, clubs, teams, d["play"], d["mu"][:, 0])
    style = styles(d["mu"][:, :5])
    model = a["correction"]
    hist = query(model, clubs, opp, ids, style, instant(row["cutoff"]).timestamp())
    masses = {k: np.array([players[p]["mass"]["full"][k] for p in ids]) for k in STATS5}
    centers = np.column_stack([v @ np.arange(v.shape[1]) for v in masses.values()])
    data = dict(ratings=z[:, np.r_[1, 18:26]], centers=centers, style=style, main=hist)
    result = {str(p): dict(team=players[p]["team"], mass={}) for p in ids}
    for j, stat in enumerate(STATS5):
        probs = correct(cumulative(masses[stat]), features(data, j, "main"), model[stat])
        for i, p in enumerate(ids):
            result[p]["mass"][stat] = probs[i].tolist()
    return result
