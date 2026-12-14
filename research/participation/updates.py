"""Isolate the incremental benefit of online errors at two label cadences."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import binary, losses

from .data import HERE, ROOT, save
from .fit import memory, panel, reference
from .score import paired


def run():
    d = panel()
    ix, r = reference(d)
    pin = json.loads((HERE / "fit.json").read_text())
    require(checksum(ROOT / "forecasts.npz") == pin["file"], "different forecast run")
    with np.load(ROOT / "forecasts.npz") as f:
        p = f["30_full"]
        weekly = memory(d, p)
        require(np.array_equal(weekly, f["30_memory"], equal_nan=True), "weekly drift")
    predictions = dict(frozen=p[ix], weekly=weekly[ix], immediate=memory(d, p, weekly=False)[ix])
    y = (r["minutes"] > 0).astype(float)
    groups = dict(primary=r["year"] < 2027, **{str(s): r["year"] == s for s in (2025, 2026, 2027)})
    results = {}
    for group, m in groups.items():
        results[group] = dict(
            scores={k: binary(v[m], y[m]) for k, v in predictions.items()},
            brier=paired(r, y, predictions, m, "frozen", lambda a, b: (a - b) ** 2),
            log=paired(r, y, predictions, m, "frozen", losses),
        )
        print(group, results[group]["brier"]["pairs"])
    save("updates", dict(plan=checksum(HERE / "updates.md"), results=results))


if __name__ == "__main__":
    run()
