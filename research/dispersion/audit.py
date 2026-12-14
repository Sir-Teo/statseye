"""Replace unreleased outcomes while freezing upstream W12 projections."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.frontier.counts import STATS5
from statseye.core import instant

from .forecasts import calibrated, original
from .risk import EXTRA, HERE, ROOT, features, panel, save, train


def run():
    d, a, ix, base = panel()
    cut = instant("2026-01-12T00:00:00Z").timestamp()
    future = d["ready"] > cut
    changed = future & (d["y"][:, 0] > 0)
    modified = d["y"].copy()
    modified[changed, 0] += 12
    modified[changed, 1:5] += 3
    modified[changed, 5] += 9
    alt = dict(d, y=modified)
    pin = json.loads((HERE / "risk.json").read_text())
    require(checksum(ROOT / "risk.npz") == pin["file"], "risk drift")
    control = dict(np.load(ROOT / "risk.npz"))
    revised, _ = train(alt, [features(alt), features(alt, EXTRA)])
    before = d["cut"] <= cut
    use = d["year"] >= 2024
    require(
        all(np.array_equal(revised[k][before], v[before]) for k, v in control.items()),
        "risk leakage",
    )

    def filt(cases):
        return {k: v[use] for k, v in cases.items()}

    cur = filt(d)
    obs = filt(alt)
    orig = filt(control)
    perturb = filt(revised)
    pre = before[use]
    log = {}
    for j, stat in enumerate(STATS5, 1):
        pmf = original(cur, a, ix[use], base, j, stat)
        _, p, _ = calibrated(cur, orig, j, stat, pmf)
        _, q, _ = calibrated(obs, perturb, j, stat, pmf)
        require(all(np.array_equal(p[k][pre], q[k][pre]) for k in p), "calibration leakage")
        count = int(np.any(p["full"][~pre] != q["full"][~pre], axis=1).sum())
        require(count > 0, "ineffective intervention")
        log[stat] = count
        print(stat, count, flush=True)
    save(
        "audit",
        dict(
            changed=int(changed.sum()),
            cut=int(cut),
            prefix=int(pre.sum()),
            pending=int((before & future & use).sum()),
            later_changes=log,
            variants=len(p),
        ),
    )


if __name__ == "__main__":
    run()
