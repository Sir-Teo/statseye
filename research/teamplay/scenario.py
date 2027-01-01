"""W204. Simulate a paired game from its pregame inputs with optional roster changes."""

import argparse
import json
from pathlib import Path

import numpy as np

from research.allocation.transfer import protect
from research.arena.data import checksum, require
from research.calibration.props import CACHE, STATS, inputs, mass
from research.coherent.replay import cubes
from research.combinations.source import write
from research.conditional.forecast import surface
from research.joint.model import configuration
from research.joint.overtime import group
from statseye.copula import _portions
from statseye.counts import balanced_subset
from statseye_lab.allocation import Workload, allocate
from statseye_lab.team import TeamAllocation, playing_time

from .data import HERE, ROOT, load
from .games import pool, rosters, team
from .players import rates, scale


def settings(event):
    g, d, t = load()
    selected = np.flatnonzero(g["event"] == event)
    if len(selected) != 1:
        raise ValueError("unknown or incomplete fixture")
    i = selected[0]
    prior, pin = inputs()
    for k in ("event", "cut", "pid"):
        np.testing.assert_array_equal(d[k], prior[k][d["position"]])
    times, tables, _ = surface()
    j = np.searchsorted(times, g["cut"][i])
    require(times[j] == g["cut"][i], "dependence date")
    grid = configuration("nba")[0]
    clubs = rosters(d)[2 * i : 2 * i + 2]
    sides = {}
    for side, ix in enumerate(clubs):
        raw = {k: mass(CACHE, pin, k)[d["position"][ix]] for k in STATS[:4]}
        np.testing.assert_array_equal(raw["pts"], d["points"][ix])
        sides[("home", "away")[side]] = dict(
            team=d["team"][ix[0]],
            pid=d["pid"][ix],
            minutes=d["m30"][ix],
            chance=d["30"][ix],
            raw=raw,
            reserve=t["prior"][2 * i + side],
        )
    params = g["params"][i]
    extra = grid.normal(g["p"][i], g["mu"][i] + params[1], params[3])
    reference = team(grid, g, i)
    extra_mass = extra.mass * params[5:][group(grid.margins), None]
    risk = np.divide(
        extra_mass, reference.mass, out=np.zeros_like(extra_mass), where=reference.mass > 0
    )
    require((risk >= 0).all() and (risk <= 1 + 1e-10).all(), "overtime probability")
    return dict(
        event=event,
        cut=int(g["cut"][i]),
        reference=reference,
        risk=np.clip(risk, 0, 1),
        sides=sides,
        cube=cubes(tables[j])["fitted"],
    )


def change(side, overrides, limit):
    ids = side["pid"]
    m = side["minutes"]
    chance = np.array([overrides.get(str(k), p) for k, p in zip(ids, side["chance"], strict=True)])
    if np.array_equal(chance, side["chance"]):
        new = m
    else:
        players = {
            str(k): Workload(p, v, 48.0, float(protect(v)) / (1 + np.exp((v - 25) / 4)))
            for k, p, v in zip(ids, chance, m, strict=True)
        }
        assigned = allocate(players, float(side["chance"] @ m))
        new = np.array([assigned[str(k)].conditional for k in ids])
    ratio = rates(m, new)
    laws = {k: scale(v, ratio) if (ratio != 1).any() else v for k, v in side["raw"].items()}
    return dict(
        side,
        minutes=new,
        chance=chance,
        raw=laws,
        allocator=TeamAllocation(chance, laws["pts"], side["reserve"], limit=limit),
    )


def conditional_draw(weights, rows, rng):
    """Draw one value per row from its table of nonnegative weights."""
    cdf = weights.cumsum(1)
    require((cdf[rows, -1] > 0).all(), "impossible conditioning event")
    cdf /= np.where(cdf[:, [-1]] > 0, cdf[:, [-1]], 1.0)
    return (rng.random((len(rows), 1)) >= cdf[rows]).sum(1)


def linked(parts, cube, points, rng):
    p, r, a, f = parts
    bins = len(cube)
    # Contract the observed points rank with the cube, preserving both other ranks.
    ra = _portions(p, bins) @ cube.reshape(bins, -1)
    cells = conditional_draw(ra, points, rng)
    reb = conditional_draw(_portions(r, bins).T, cells // bins, rng)
    ast = conditional_draw(_portions(a, bins).T, cells % bins, rng)
    threes = conditional_draw(balanced_subset(p, f, units=3, weighted=True), points, rng)
    return reb, ast, threes


def simulate_side(side, totals, minutes, pmf, cube, rng):
    allocator = side["allocator"]
    sample = allocator.sample(totals, rng=rng)
    points = sample.counts
    active = sample.active
    unlisted = sample.unlisted
    n, m = points.shape
    weights = np.maximum(0.5, side["minutes"])
    time, reserve = playing_time(active, weights, minutes, 5, unlisted=unlisted > 0)
    reb, ast, fg3m = [np.zeros((n, m), int) for _ in range(3)]
    for j in range(m):
        idx = active[:, j]
        parts = [side["raw"][k][j] for k in STATS[:4]]
        reb[idx, j], ast[idx, j], fg3m[idx, j] = linked(parts, cube, points[idx, j], rng)
    # An assist needs another scorer. Enforce the maximum possible number of
    # baskets given points and threes, allowing each odd residual one free throw.
    baskets = fg3m + (points - 3 * fg3m) // 2
    capacity = baskets.sum(1) + unlisted // 2
    before = ast.sum(1)
    ast = np.minimum(ast, capacity[:, None] - baskets)
    excess = np.flatnonzero(ast.sum(1) > capacity)
    for j in excess:
        ast[j] = rng.multivariate_hypergeometric(ast[j], int(capacity[j]))
    require(
        ((points + reb + ast + fg3m)[~active] == 0).all()
        and (points >= 3 * fg3m).all()
        and (time[~active] == 0).all()
        and (time[active] > 0).all()
        and (time <= minutes[:, None] + 1e-10).all()
        and (unlisted[reserve == 0] == 0).all()
        and (ast.sum(1) <= capacity).all()
        and (ast + baskets <= capacity[:, None]).all(),
        "box constraint",
    )
    np.testing.assert_array_equal(points.sum(1) + unlisted, totals)
    np.testing.assert_allclose(time.sum(1) + reserve, 5 * minutes, atol=1e-8, rtol=0)
    play, dist, other = allocator.revise(pmf)
    mean = play * (np.stack(dist) @ np.arange(len(dist[0])))
    require(
        abs(mean.sum() + other @ np.arange(len(other)) - pmf @ np.arange(len(pmf))) < 1e-8,
        "expected score drift",
    )
    stats = dict(
        active=active, minutes=time, pts=points, reb=reb, ast=ast, fg3m=fg3m, pra=points + reb + ast
    )
    average = {k: v.mean(0) for k, v in stats.items()}
    report = dict(
        team=str(side["team"]),
        unlisted_points=float(other @ np.arange(len(other))),
        unlisted_minutes=reserve.mean(),
        assist_corrections=int((ast.sum(1) < before).sum()),
        max_mc_points=float(abs(mean - average["pts"]).max()),
        max_mc_play=float(abs(play - average["active"]).max()),
        players={
            str(k): dict(
                chance=play[j],
                points=mean[j],
                weight_minutes=side["minutes"][j],
                sampled={key: v[j] for key, v in average.items()},
            )
            for j, k in enumerate(side["pid"])
        },
    )
    return report, dict(stats, pid=side["pid"], unlisted_points=unlisted, unlisted_minutes=reserve)


def simulate(config, overrides, draws, seed):
    require(type(draws) is int and draws > 0, "positive simulation size")
    require(
        set(overrides) <= set(str(k) for v in config["sides"].values() for k in v["pid"]),
        "unknown override",
    )
    rng = np.random.default_rng(seed)
    sides = {
        k: change(v, overrides, config["reference"].grid.side_bound)
        for k, v in config["sides"].items()
    }
    law = pool(config["reference"], sides["home"]["allocator"], sides["away"]["allocator"])[1]
    grid = law.grid
    cells = rng.choice(law.mass.size, size=draws, p=law.mass.ravel())
    overtime = rng.random(draws) < config["risk"].ravel()[cells]
    minutes = 48 + 5 * overtime
    home = grid.home.ravel()[cells]
    away = grid.away.ravel()[cells]
    require((home != away).all(), "draw")
    report = dict(
        event=config["event"],
        cut=config["cut"],
        draws=draws,
        seed=seed,
        overrides=overrides,
        home_win=law.pmf("margin")[grid.margin_bound + 1 :].sum(),
        home_margin=law.pmf("margin") @ grid.margins,
        expected_total=law.pmf("total") @ np.arange(grid.total_bound + 1),
        overtime=(law.mass * config["risk"]).sum(),
        sample_home_win=(home > away).mean(),
    )
    arrays = dict(home_score=home, away_score=away, duration=minutes)
    for name, totals in [("home", home), ("away", away)]:
        report[name], values = simulate_side(
            sides[name], totals, minutes, law.pmf(name), config["cube"], rng
        )
        arrays.update({name + "_" + k: v for k, v in values.items()})
    return report, arrays


def compare(event, overrides, draws, seed, output=None):
    config = settings(event)
    results = {}
    if output:
        output.mkdir(parents=True, exist_ok=False)
    for name, changes in [("baseline", {}), ("scenario", overrides)]:
        report, arrays = simulate(config, changes, draws, seed)
        if output:
            np.savez_compressed(output / (name + ".npz"), **arrays)
        results[name] = report
    return results


def run():
    result = compare("0022500260", {"203999": 0.0}, 20000, 20261214)
    for name, v in result.items():
        require(abs(v["home_win"] - v["sample_home_win"]) < 0.02, "winner Monte Carlo drift")
        for side in ("home", "away"):
            require(
                v[side]["max_mc_points"] < 0.35 and v[side]["max_mc_play"] < 0.02,
                "player Monte Carlo drift",
            )
        print(name, v["home_margin"], v["home_win"], v["away"]["players"]["203999"], flush=True)
    require(result["scenario"]["away"]["players"]["203999"]["chance"] == 0, "unavailable player")
    write(ROOT / "scenario.json", dict(data=checksum(HERE / "data.json"), results=result))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event")
    parser.add_argument("--chance", action="append", default=[], metavar="PLAYER=PROBABILITY")
    parser.add_argument("--draws", type=int, default=20000)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.event:
        changes = {}
        for v in args.chance:
            pid, value = v.split("=")
            require(pid not in changes, "duplicate player override")
            changes[pid] = float(value)
        print(
            json.dumps(
                compare(args.event, changes, args.draws, args.seed, args.output),
                indent=2,
                allow_nan=False,
            )
        )
    else:
        if args.chance or args.output:
            parser.error("custom scenarios require --event")
        run()
