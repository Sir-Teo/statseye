"""Score zero-inclusive player count forecasts with fixed conditional distributions."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import intervals
from research.arena.players import rps
from research.frontier.counts import STATS5, context, threshold
from research.walkforward.longrun import sample

from .data import HERE, NBA, ROOT, save


def mixture(pmf, play):
    require(len(pmf) == len(play) and np.all((play >= 0) & (play <= 1)), "invalid appearance")
    out = pmf * play[:, None]
    out[:, 0] += 1 - play
    return out


def run():
    pin = json.loads((HERE / "fit.json").read_text())
    prior = json.loads((HERE.parent / "rotation/fit.json").read_text())
    file = ROOT.parent / "rotation/means.npz"
    require(
        checksum(file) == prior["means"] and checksum(ROOT / "forecasts.npz") == pin["file"],
        "input drift",
    )
    d = sample()
    x, y = d["px"], d["py"]
    year, ready, cut = (d[k][d["pg"]] for k in ("year", "ready", "cut"))
    with np.load(file) as f:
        means = np.maximum(f["stack"], 0)
    with np.load(NBA / "older.npz") as f:
        offset = len(f["pg"])
    with np.load(ROOT / "forecasts.npz") as f:
        play = {k: f["30_" + k] for k in ("B1", "history", "full", "memory")}
    require(len(play["full"]) + offset == len(year) == len(means), "row alignment")
    rows, blocks = [], []
    for season in (2025, 2026, 2027):
        test = np.flatnonzero((year == season) & np.isfinite(ready))
        train = (year >= 2018) & (year < season) & (y[:, 0] > 0) & (ready <= cut[test].min())
        require(test.min() >= offset and ready[train].max() < cut[test].min(), "overlap")
        out = {k: [] for k in play}
        for j, stat in enumerate(STATS5, 1):
            ctx = context(x[train], stat), context(x[test], stat)
            pmf = threshold(means[train, j], means[test, j], y[train, j], ctx)
            actual = np.where(y[test, 0] > 0, y[test, j], 0)
            for k, values in play.items():
                out[k].append(rps(mixture(pmf, values[test - offset]), actual))
        blocks.append({k: np.column_stack(v) for k, v in out.items()})
        rows.append(test)
    idx = np.concatenate(rows)
    values = {k: np.concatenate([b[k] for b in blocks]) for k in play}
    groups = dict(primary=year[idx] < 2027, **{str(s): year[idx] == s for s in (2025, 2026, 2027)})
    results = {}
    for name, m in groups.items():
        ref = values["B1"][m]
        paired = intervals(
            year[idx[m]],
            cut[idx[m]],
            ref,
            {k: v[m] for k, v in values.items() if k != "B1"},
            relative=True,
        )
        results[name] = dict(
            n=int(m.sum()),
            vs_B1=paired,
            rps={k: v[m].mean(0).tolist() for k, v in values.items()},
            relative={k: (v[m].mean(0) / ref.mean(0) - 1).tolist() for k, v in values.items()},
        )
        print(name, paired["pairs"]["full"], results[name]["relative"]["full"])
    save("counts", dict(plan=checksum(HERE / "counts.md"), stats=STATS5, results=results))


if __name__ == "__main__":
    run()
