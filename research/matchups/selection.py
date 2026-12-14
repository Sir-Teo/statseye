"""Separate game, player and strike selection in the fixed one-cent sample."""

import json
import os

import numpy as np

from research.arena.data import checksum, require
from research.arena.players import rps
from research.dispersion.pooled import limits
from research.edge.models import week_start
from research.frontier.counts import STATS5
from research.possessions.data import ROOT as P17
from research.possessions.market import lines, old_panel, panel, tail
from research.prior.pooled import bootstrap

from .state import DAY, HERE, ROOT, save

KEYS = ("all_rps", "quoted_rps", "all_central", "quoted_central", "nearest", "actual")


def score(base, full, y):
    require(len(base) == len(full) == len(y) and base.shape == full.shape, "unaligned forecasts")
    mass = np.stack((base, full), axis=2)
    cumulative = mass.cumsum(axis=1)[:, :-1]
    f = cumulative[:, :, 0]
    median = np.argmin(abs(f - 0.5), axis=1)
    keep = (f >= 0.25) & (f <= 0.75)
    empty = ~keep.any(axis=1)
    keep[np.flatnonzero(empty), median[empty]] = True
    sq = (cumulative - (y[:, None, None] <= np.arange(f.shape[1])[None, :, None])) ** 2
    return dict(
        rps=np.column_stack([rps(p, y) for p in (base, full)]),
        central=(sq * keep[:, :, None]).sum(axis=1) / keep.sum(axis=1)[:, None],
        nearest=sq[np.arange(len(y)), median],
        strike=median + 1,
        fallback=empty,
    )


def population():
    prior = old_panel()
    recent = panel()[1]
    ix = np.flatnonzero(
        (prior["width"] <= 0.01 + 1e-10)
        & (week_start(prior["cut"]) >= prior["cut"].min() + 21 * DAY)
    )
    fields = ("event", "stat", "pid", "cut", "threshold", "ticker", "y")
    lines_recent = lines(recent)[0]
    d = {k: np.concatenate([prior[k][ix], recent[k][lines_recent]]) for k in fields}
    path = P17 / "market.npz"
    pin = json.loads((HERE.parent / "possessions" / "market.json").read_text())
    require(checksum(path) == pin["file"], "market drift")
    with np.load(path) as archived:
        require(
            all(np.array_equal(d[k], archived[k]) for k in ("event", "cut", "ticker")),
            "inconsistent selection",
        )
    d["prior"] = np.arange(len(d["cut"])) < len(ix)
    return {k: v[np.isfinite(d["y"])] for k, v in d.items()}


def collect():
    pin = json.loads((HERE / "state.json").read_text())
    replay = json.loads((HERE / "replay.json").read_text())
    require(
        checksum(ROOT / "state.npz") == pin["file"]
        and checksum(HERE / "state.json") == replay["state"],
        "state drift",
    )
    a = dict(np.load(ROOT / "state.npz"))
    d = population()
    source = a["year"] >= 2026
    a = {k: a[k][source] for k in ("pid", "event", "cut", "y")}
    lookup = {(e, p): i for i, (e, p) in enumerate(zip(a["event"], a["pid"], strict=True))}
    pos = np.array([lookup[e, p] for e, p in zip(d["event"], d["pid"], strict=True)])
    require(
        len(lookup) == len(a["pid"])
        and np.array_equal(a["cut"][pos], d["cut"])
        and (a["y"][pos, 0] > 0).all(),
        "timing or roster drift",
    )
    _, group = np.unique(a["event"], return_inverse=True)
    use = a["y"][:, 0] > 0
    sizes = np.bincount(group[use], minlength=1 + group.max())
    for key in KEYS:
        d[key] = np.full((len(pos), 2), np.nan)
    d["same"] = np.zeros(len(pos), bool)
    d["fallback"] = np.zeros(len(pos), bool)
    for j, stat in enumerate(STATS5, 1):
        path = ROOT / (stat + ".npz")
        raw = ROOT / (stat + "-base.npy")
        require(
            checksum(path) == replay["mass"][stat] and checksum(raw) == pin["bases"][stat],
            "distribution drift",
        )
        base = np.load(raw)[source]
        with np.load(path) as file:
            full = file["full"]
        v = score(base, full, a["y"][:, j])
        m = d["stat"] == stat
        rows = pos[m]
        level = d["threshold"][m]
        require(np.array_equal(a["y"][rows, j] >= level, d["y"][m]), "strike identity")
        for k in ("rps", "central"):
            total = np.zeros((len(sizes), 2))
            np.add.at(total, group[use], v[k][use])
            d["all_" + k][m] = total[group[rows]] / sizes[group[rows], None]
            d["quoted_" + k][m] = v[k][rows]
        d["nearest"][m] = v["nearest"][rows]
        d["fallback"][m] = v["fallback"][rows]
        d["same"][m] = v["strike"][rows] == level
        d["actual"][m] = np.column_stack(
            [(tail(p[rows], level) - d["y"][m]) ** 2 for p in (base, full)]
        )
    require(all(np.isfinite(d[k]).all() for k in KEYS), "missing account")
    return d


def run():
    os.environ["STATSEYE_OFFLINE"] = "1"
    d = collect()
    pin = json.loads((HERE / "market.json").read_text())
    parts = [{k: v[m] for k, v in d.items()} for m in (d["prior"], ~d["prior"])]
    result = dict(plan=checksum(HERE / "selection.md"), market=checksum(HERE / "market.json"))
    for name, x in zip(("prior", "recent", "combined"), [*parts, d], strict=True):
        expected = pin[name]
        metrics = {k: v.mean(axis=0).tolist() for k, v in x.items() if k in KEYS}
        require(
            len(x["event"]) == expected["graded"]
            and np.allclose(
                metrics["actual"],
                [expected["brier"][k] for k in ("sports_W17", "sports_matchup")],
                atol=1e-12,
                rtol=0,
            ),
            "Brier drift",
        )
        result[name] = dict(
            n=len(x["event"]),
            games=len(set(x["event"])),
            same=int(x["same"].sum()),
            fallback=int(x["fallback"].sum()),
            scores=metrics,
        )
        print(name, {k: round(b - a, 7) for k, (a, b) in metrics.items()}, flush=True)

    def delta(x, k):
        return x[k][:, 1] - x[k][:, 0]

    def values(x):
        yield np.ones(len(x["event"]))
        for k in KEYS:
            yield delta(x, k)
        yield delta(x, "quoted_central") - delta(x, "all_central")
        yield delta(x, "actual") - delta(x, "quoted_central")

    names = (*KEYS, "player_difference", "strike_difference")
    for g in ("game", "week"):
        draws, n = bootstrap(*parts, g, values)
        result[g] = dict(
            groups=n,
            intervals={
                key: limits(draws[:, i] / draws[:, 0], len(names)) for i, key in enumerate(names, 1)
            },
        )
    save("selection", result)


if __name__ == "__main__":
    run()
