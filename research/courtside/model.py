"""Game and player probabilities from the same frozen inputs in replay and live use."""

from pathlib import Path

import numpy as np

from research.arena.data import require
from research.joint.model import configuration
from research.joint.overtime import issue
from research.teammates.control import controls
from research.teammates.gamebook import revise
from research.teamplay.games import bridge, sides
from research.teamplay.players import update
from statseye.evidence import match_partitions
from statseye.joint import JointScore

HERE = Path(__file__).parent
ROOT = Path(".data/courtside")
GRID = configuration("nba")[0]
ARMS = ("base", "all", "balanced", "simple", "locked")


def models(params, margin, total, quotes):
    p = np.exp(-0.5 * ((GRID.margins - margin) / 13.0) ** 2)
    p[GRID.margin_bound] = 0
    base = issue(GRID, p / p.sum(), total, np.asarray(params))[1][0]
    result = dict(base=base)
    for k in ("all", "balanced"):
        result[k] = revise(base, quotes, k)[0]
    kinds = {r[0] for r in quotes}
    if "total" in kinds and kinds & {"winner", "margin"}:
        simple, tilt = controls(base, quotes)
        result.update(simple=simple, tilt=tilt, market_fit=revise(simple, quotes, "all")[0])
    if "winner" in kinds:
        (raw,) = [r[3] for r in quotes if r[0] == "winner"]
        locked = match_partitions(
            result["all"].mass, [((GRID.home > GRID.away).astype(int), [1 - raw, raw])]
        )
        result["locked"] = JointScore(GRID, locked)
    return result


def padded(p):
    p = np.asarray(p, dtype=float)
    require(
        p.ndim == 2
        and 0 < p.shape[1] <= 128
        and (p >= 0).all()
        and np.allclose(p.sum(1), 1, atol=1e-9, rtol=0),
        "invalid point prior",
    )
    return (1 - 1e-6) * np.pad(p, ((0, 0), (0, 128 - p.shape[1]))) + 1e-6 / 128


def allocate(prior, play, reserve, teams, forecasts):
    """One game. Integer team codes are zero for home and one for away."""
    require(
        set(teams) == {0, 1}
        and len(prior) == len(play) == len(teams)
        and ((play > 0) & (play <= 1)).all(),
        "invalid roster",
    )
    grid = np.arange(prior.shape[1])
    result = dict(raw=(prior, play))
    targets = {k: sides(forecasts[k]) for k in ARMS if k in forecasts}
    for k in targets:
        result[k] = (np.empty_like(prior), np.empty_like(play))
    for side in (0, 1):
        ix = np.flatnonzero(teams == side)
        law = bridge(prior[ix], play[ix], reserve, GRID.side_bound)
        for k, v in targets.items():
            *parts, other = law.marginals(v[side])
            m, q = update(prior[ix], play[ix], parts)
            result[k][0][ix] = m
            result[k][1][ix] = q
            gap = q @ (m @ grid) + other @ np.arange(len(other)) - v[side] @ np.arange(v.shape[1])
            require(abs(gap) < 1e-8, "lost team points")
    return result
