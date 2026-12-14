"""Freeze ten dependence matrices after the last released W24 appearance."""

import json
from itertools import combinations

import numpy as np

from research.arena.data import checksum, require
from research.calibration.props import CACHE, PREV, STATS, inputs, mass
from research.redistribution.features import ROOT as W11
from statseye.copula import RankCopula, ranks
from statseye.core import instant

from .data import HERE, ROOT

FREEZE = instant("2026-12-13T05:00:00Z")
ARTIFACT = ROOT / "live.npz"
PIN = HERE / "export.json"


def run():
    d, pin = inputs()
    played = d["y"][:, 0] > 0
    require(np.all(d["ready"][played] <= FREEZE.timestamp()), "future outcomes")
    obs = {}
    for j, k in enumerate(STATS, 1):
        p = mass(CACHE, pin, k)[played]
        y = d["y"][played, j].astype(int)
        i = np.arange(len(y))
        actual = p[i, y]
        obs[k] = ranks(p.cumsum(1)[i, y] - actual, actual)
    density = {}
    for x, y in combinations(STATS, 2):
        model = RankCopula()
        model.learn(obs[x], obs[y])
        density[x + "_" + y] = model.density
    ROOT.mkdir(exist_ok=True, parents=True)
    path = ROOT / "export.npz"
    np.savez(path, **density)
    result = dict(
        artifact=checksum(path),
        upstream=json.loads((W11 / "status.json").read_text())["model"],
        pilot=checksum(HERE / "pilot.md"),
        inputs=checksum(PREV / "tails.json"),
        latest=int(max(d["ready"][played])),
        n=int(played.sum()),
        stats=list(STATS),
    )
    (ROOT / "export.json").write_text(json.dumps(result, sort_keys=True, indent=2) + "\n")
    if PIN.exists():
        require(result == json.loads(PIN.read_text()), "frozen model drift")
    if not ARTIFACT.exists():
        ARTIFACT.write_bytes(path.read_bytes())
    require(checksum(ARTIFACT) == result["artifact"], "different live file")
    print(result)


if __name__ == "__main__":
    run()
