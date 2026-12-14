"""Intervene on future targets and verify the actual weekly replay prefix is invariant."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.redistribution.fit import rolling
from statseye.core import instant

from .fit import basic, panel, predictions, versions
from .source import HERE, ROOT, save


def run():
    d, base, _ = panel()
    pin = json.loads((HERE / "fit.json").read_text())
    require(
        checksum(ROOT / "means.npz") == pin["means"]
        and checksum(ROOT / "start.npz") == pin["start"],
        "input drift",
    )
    cut = instant("2026-01-12T00:00:00Z").timestamp()
    late = d["ready"] > cut
    changed = late & (d["y"][:, 0] > 0)
    # Turn every unreleased positive-minute starter into a reserve and vice versa.
    d["starter"][changed] = ~d["starter"][changed]
    d["y"][changed, 0] += 10
    d["y"][changed, 1:6] += 5
    # Also replace histories that could have incorporated those results.
    future = d["cut"] > cut
    d["role"][future] = 0
    d["stint"][future] = 0
    core = basic(base, d["play"], d["club"])
    p, _ = predictions(d, base, core, "")
    use = d["year"] >= 2024
    before = use & ~future
    # Known histories, W11 means and W9 appearance forecasts are inputs under test isolation.
    z = versions(
        core[use], base[use], d["play"][use], d["role"][use], d["stint"][use], p["conditional"][use]
    )["slots"]
    means, _ = rolling(d["cut"][use], d["ready"][use], z, base[use], d["y"][use])
    with np.load(ROOT / "start.npz") as src, np.load(ROOT / "means.npz") as ref:
        require(np.array_equal(p["slots"][before], src["slots"][before]), "starter leakage")
        require(np.array_equal(means[before[use]], ref["slots"][before]), "weekly target leakage")
        after = np.any(means[future[use]] != ref["slots"][future & use], axis=1)
        require(after.any(), "ineffective intervention")
    info = dict(
        cut=int(cut),
        changed=int(changed.sum()),
        prefix=int(before.sum()),
        unreleased_at_cut=int((before & late).sum()),
        later_changed=int(after.sum()),
    )
    save("audit", info)
    print(info)


if __name__ == "__main__":
    run()
