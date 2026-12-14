"""Rebuild both pregame panels and validate issued probabilities before scoring."""

import json
import os
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.edge.models import week_start
from research.frontier.counts import STATS5
from research.possessions.data import ROOT as P17
from research.possessions.market import lines, old_panel, panel, tail

HERE = Path(__file__).parent
ROOT = Path(".data/trust")


def save(name, data):
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / f"{name}.json").write_text(
        json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )


def build():
    os.environ["STATSEYE_OFFLINE"] = "1"
    ROOT.mkdir(parents=True, exist_ok=True)
    meta = HERE.parent / "possessions"
    archive = json.loads((meta / "market.json").read_text())
    players = json.loads((meta / "players.json").read_text())
    require(
        checksum(P17 / "market.npz") == archive["file"]
        and checksum(meta / "players.json") == archive["players"],
        "W17 drift",
    )
    source = HERE.parent / "matchups" / "state.json"
    pin = json.loads(source.read_text())
    path = ROOT.parent / "matchups" / "state.npz"
    require(
        pin["W17"] == archive["players"] and checksum(path) == pin["file"], "player clock drift"
    )
    with np.load(path) as f:
        a = {k: f[k][f["year"] >= 2026] for k in ("cut", "pid", "event", "y", "ready")}
    lookup = {k: i for i, k in enumerate(zip(a["event"], a["pid"], strict=True))}
    require(len(lookup) == len(a["pid"]), "duplicate player")
    old = old_panel()
    recent = panel()[1]
    j, _, _, delayed, paid = lines(recent)
    i = np.flatnonzero(
        (old["width"] <= 0.01 + 1e-10) & (week_start(old["cut"]) >= old["cut"].min() + 21 * 86400)
    )
    results = dict(
        plan=checksum(HERE / "plan.md"),
        market=checksum(meta / "market.json"),
        state=checksum(source),
    )
    with np.load(P17 / "market.npz") as f:
        base = dict(f)
    for label, d, ix, offset in [("prior", old, i, 0), ("recent", recent, j, len(i))]:
        take = np.arange(len(ix)) + offset
        pos = np.array([lookup[k] for k in zip(d["event"], d["pid"], strict=True)])
        require(
            np.array_equal(a["cut"][pos], d["cut"])
            and all(
                np.array_equal(d[k][ix], base[k][take])
                for k in ("ticker", "cut", "event", "midpoint")
            ),
            "identity mismatch",
        )
        out = {
            k: d[k]
            for k in (
                "ticker",
                "cut",
                "event",
                "pid",
                "stat",
                "midpoint",
                "threshold",
                "width",
                "age",
                "y",
            )
        }
        out.update(
            ready=np.maximum(a["ready"][pos], d.get("received", d["cut"])),
            ix=ix,
            paid=old["paid"][ix] if label == "prior" else paid,
            future=old["future"][ix] if label == "prior" else delayed[ix],
            W17=base["W17"][take],
        )
        for k in ("sports", "mu", "sd", "actual"):
            out[k] = np.full(len(pos), np.nan)
        for col, stat in enumerate(STATS5, 1):
            path = P17 / f"{stat}.npz"
            require(checksum(path) == players["mass"][stat], "W17 mass drift")
            use = d["stat"] == stat
            rows = pos[use]
            with np.load(path) as f:
                v = f["full"][rows]
            out["sports"][use] = tail(v, d["threshold"][use])
            z = np.arange(v.shape[1], dtype=float)
            out["mu"][use] = mu = v @ z
            out["sd"][use] = np.sqrt(np.maximum(v @ (z * z) - mu**2, 0.25))
            out["actual"][use] = a["y"][rows, col]
        y = np.where(a["y"][pos, 0] > 0, out["actual"] >= d["threshold"], np.nan)
        require(
            np.array_equal(y, d["y"], equal_nan=True)
            and np.isfinite(out["sports"]).all()
            and np.array_equal(out["sports"][ix], base["sports_W17"][take]),
            "forecast or threshold drift",
        )
        require(
            len(set(zip(out["event"], out["pid"], out["stat"], strict=True))) == len(pos),
            "duplicate question",
        )
        file = ROOT / f"{label}.npz"
        np.savez(file, **out)
        results[label] = dict(n=len(pos), test=len(ix), file=checksum(file))
    require(len(i) + len(j) == len(base["ticker"]), "panel size")
    save("data", results)
    print(results)


if __name__ == "__main__":
    build()
