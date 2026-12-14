"""Apply the frozen possession model to an existing W11 pregame candidate set."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.dispersion import forecasts as dist
from research.dispersion.calibration import apply
from research.frontier.counts import STATS5
from research.redistribution.export import distributions
from research.visibility import project as ref

from .data import HERE
from .export import FILE, FREEZE, METHODS
from .isolation import columns


def setup(db, engine):
    pin = json.loads((HERE / "export.json").read_text())
    require(
        checksum(FILE) == pin["artifact"]
        and checksum(HERE / "pilot.md") == pin["pilot"]
        and checksum(ref.FILE) == pin["reference"]
        and pin["freeze"] == FREEZE
        and pin["latest"] <= FREEZE
        and checksum(HERE / "players.json") == pin["players"]
        and checksum(HERE / "ratings.json") == pin["ratings"],
        "model inputs changed",
    )
    a = ref.setup(db, engine)
    with np.load(FILE, allow_pickle=False) as f:
        a["possessions"] = dict(f)
    return a


def matchup(model, ids, clubs, teams, play, minutes):
    index = {k: i for i, k in enumerate(model["players"])}
    pace = dict(zip(model["teams"], model["pace"], strict=True))
    require(
        len(teams) == 2 and set(teams) == set(clubs) and len(set(ids)) == len(ids), "bad roster"
    )
    own = np.stack([model["effects"][index[k]] if k in index else np.zeros(8) for k in ids])
    out = np.empty((len(ids), 26))
    sums = {}
    weights = play * np.clip(minutes, 0, 48)
    require(np.isfinite(weights).all() and (weights >= 0).all(), "weights")
    for team in teams:
        m = clubs == team
        total = weights[m].sum()
        require(total > 0, "empty projection")
        weights[m] = 5 * weights[m] / total
        sums[team] = weights[m] @ own[m]
    for team, other in zip(teams, teams[::-1], strict=True):
        m = clubs == team
        out[m, 0:2] = pace[team], pace[other]
        out[m, 2:10] = own[m]
        out[m, 10:18] = sums[team] - weights[m, None] * own[m]
        out[m, 18:] = sums[other]
    return out


def forecast(db, engine, a, row, parent):
    ids, d = ref.state(db, engine, a, row, parent)
    model = a["possessions"]
    clubs = np.array([parent["players"][p]["team"] for p in ids])
    z = matchup(model, ids, clubs, row["teams"], d["play"], d["mu"][:, 0])
    prior = a["data"]
    risk = ref.estimate(a["trees"], ref.risk.inputs(d, ref.remembered(prior, ids, "minutes")))
    mass = distributions(a["w12"]["slots"], d["x"], d["mu"])
    records = {
        str(p): dict(team=str(t), mass={k: {} for k in METHODS})
        for p, t in zip(ids, clubs, strict=True)
    }
    for j, stat in enumerate(STATS5, 1):
        x, _ = dist.inputs(d, dict(risk=risk), j, stat, ref.remembered(prior, ids, "mem_" + stat))
        design = np.column_stack((x, z))
        f = dist.cumulative(mass[stat])
        specs = columns(x.shape[1])
        for key in METHODS:
            p = apply(f, design[:, specs[key][0]] @ model[key + "_" + stat])
            for i, k in enumerate(ids):
                records[k]["mass"][key][stat] = p[i].tolist()
    return records
