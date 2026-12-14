"""W71. Score the dependence between two events at exactly matched marginals."""

import json

import numpy as np

from research.arena.data import checksum, require
from research.margins.model import compare
from research.walkforward.clock import monday
from research.walkforward.longrun import sample
from statseye.joint import ScoreGrid

from .data import HERE, ROOT
from .overtime import group

EVENTS = ("home", "cover", "close", "blowout")


def cross(f, line):
    """Retain total-under and over probability per margin. Drop any total push."""
    t = f.grid.total
    return np.stack(
        [np.sum(f.mass, axis=1, where=t < line), np.sum(f.mass, axis=1, where=t > line)], axis=1
    )


def pair(cells, event, eligible):
    tab = np.stack((cells[eligible & ~event].sum(0), cells[eligible & event].sum(0)))
    require(np.isfinite(tab).all() and np.all(tab > 0), "impossible event")
    joint = tab / tab.sum()
    return joint, np.outer(joint.sum(1), joint.sum(0))


def score(cells, event, eligible, observed, over):
    actual = int(observed), int(over)
    joint, single = pair(cells, event, eligible)
    result = []
    for tab in (single, joint):
        result.extend([-np.log(tab[actual]), (tab[1, 1] - int(observed and over)) ** 2])
    result.extend([joint[1, 1], single[1, 1], int(observed and over)])
    return result


def summarize(values, y, w, mask):
    result = {}
    for k, rows in values.items():
        use = mask & np.isfinite(rows[:, 0])
        a = rows[use]
        result[k] = dict(
            exact=compare(w[use], a[:, 0], a[:, 2], 8, y[use]),
            brier=compare(w[use], a[:, 1], a[:, 3], 8, y[use]),
            means=dict(
                zip(("joint", "product", "observed"), a[:, 4:].mean(0).tolist(), strict=True)
            ),
            by_season={
                str(t): float((a[:, 2] - a[:, 0])[y[use] == t].mean()) for t in np.unique(y[use])
            },
        )
    return result


def run():
    for k, name in [("nba", "report"), ("overtime", "overtime")]:
        pin = json.loads((HERE / (name + ".json")).read_text())
        require(
            checksum(ROOT / (k + ".npz")) == (pin["nba"] if k == "nba" else pin)["forecast"],
            "forecast drift",
        )
    data = sample()
    with np.load(ROOT / "nba.npz") as raw:
        d = dict(raw)
    with np.load(ROOT / "overtime.npz") as f:
        params = f["params"]
        for k in ("event", "cut"):
            np.testing.assert_array_equal(f[k], d[k])
    lookup = {k: i for i, k in enumerate(data["event"])}
    ix = np.array([lookup[k] for k in d["event"]])
    np.testing.assert_array_equal(d["cut"], data["cut"][ix])
    g = ScoreGrid(100, 400)
    m = g.margins
    use = d["year"] >= 2020
    values = {k: np.full((int(use.sum()), 7), np.nan) for k in EVENTS}
    for n, j in enumerate(np.flatnonzero(use)):
        i = ix[j]
        p = d["p"][j]
        par = params[j]
        q = [g.normal(p, d["mu"][j] + par[h], par[h + 2]) for h in (0, 1)]
        forecast = q[0].mix(q[1], par[5:][group(m)])
        line = data["close_total"][i]
        t = data["total"][i]
        if not np.isfinite(line) or t == line:
            continue
        cells = cross(forecast, line)
        spread = data["spread"][i]
        y = int(data["margin"][i])
        conditions = dict(home=m > 0, close=abs(m) <= 5, blowout=abs(m) >= 20)
        if np.isfinite(spread) and spread != y:
            conditions["cover"] = m > spread
        for k, event in conditions.items():
            eligible = (m != spread) if k == "cover" else np.ones_like(event)
            values[k][n] = score(cells, event, eligible, event[g.margin_bound + y], t > line)
    y, w = d["year"][use], monday(d["cut"][use])
    output = dict(
        plan=checksum(HERE / "pairs.md"),
        source=checksum(HERE / "overtime.json"),
        full=summarize(values, y, w, y < 2027),
        partial=summarize(values, y, w, y == 2027),
    )
    (ROOT / "pairs.json").write_text(
        json.dumps(output, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )
    for k, v in output["full"].items():
        print(k, v["exact"], v["brier"], v["means"])


if __name__ == "__main__":
    run()
