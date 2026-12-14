"""Serve the W290 sampler through StatsEye Engine. Inputs, kernel and draws are unchanged.

    engine.register("nba", BASKETBALL, [load()])
    engine.event("nba", "0022600112").simulate(draws=16384, seed=290)

Needs the pinned local archives and a C++17 compiler, as scenario.py does.
"""

import json
from datetime import UTC, datetime

import numpy as np

from research.arena.data import checksum, require
from research.teamplay.data import load as panels
from statseye.engine import EventKey, NBAPaths, PathsGame

from .data import HERE, read
from .engine import ARMS, compile_engine, simulate

ARM, _, STRENGTH = ARMS["linked"]
ASSUMPTIONS = (
    "inputs are the W289 pregame archive: game forecasts 30 minutes before tip, "
    "availability 15 minutes before, under historical release assumptions",
    "a scenario keeps the scoring environment and the other players' inputs fixed. "
    "The rotation, reserve usage and scoring adjustment respond",
    "hand-set rates, equal possession counts and a one-minute clock. No foul trouble, "
    "missed free throws, endgame tactics or score-driven coaching",
)
WARNINGS = (
    "In W289-292 simulated games scored slightly worse than the existing game and player "
    "forecasts. Use them for scenarios and for questions that span several quantities",
)


def load(*, compile: bool = True, draws: int = 4096, seed: int = 290) -> NBAPaths:
    """The linked W290 variant over every archived game with paired pregame rosters."""
    pin = json.loads((HERE / "engine.json").read_text())
    require(
        checksum(HERE / "path.cpp") == pin["kernel"]
        and checksum(HERE / "data.json") == pin["data"],
        "path drift",
    )
    if compile:
        compile_engine()
    a = read("pregame")
    g, d, _ = panels()
    np.testing.assert_array_equal(a["event"], g["event"])
    games = []
    for i, event in enumerate(g["event"]):
        rows = [np.flatnonzero(d["club"] == 2 * i + j) for j in (0, 1)]
        require([len(r) for r in rows] == list(a["counts"][2 * i : 2 * i + 2]), "roster drift")
        games.append(
            PathsGame(
                event=EventKey("basketball", "nba", str(g["year"][i]), str(event)),
                index=i,
                decided=datetime.fromtimestamp(int(g["cut"][i]) + 900, UTC),
                home=str(g["home"][i]),
                away=str(g["away"][i]),
                rosters=tuple(tuple(map(str, d["pid"][r])) for r in rows),
                play=tuple(
                    tuple(a["x"][ARM, 2 * i + j, : len(r), 0].tolist()) for j, r in enumerate(rows)
                ),
                environment=tuple(a["game"][i].tolist()),
            )
        )

    def sampler(index, *, draws, seed, overrides):
        # The kernel audits minutes, shots, rebounds, scores and overtime before returning.
        meta, boxes, _ = simulate(
            a, [index], draws=draws, arm=ARM, seed=seed, strength=STRENGTH, overrides=overrides
        )
        return meta[0], boxes[0]

    return NBAPaths(
        games,
        sampler,
        generator=pin["kernel"],
        inputs=pin["data"],
        version="W290",
        draws=draws,
        seed=seed,
        assumptions=ASSUMPTIONS,
        warnings=WARNINGS,
    )
