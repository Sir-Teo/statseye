"""Assemble frozen upstream point forecasts. No current prices in the inputs."""

import csv
import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.calibration.teams import distributions, prepare
from research.margins.transfer import law_for, team
from research.uncertainty.replay import HERE as W55
from research.uncertainty.replay import ROOT as CACHE
from research.universal.data import NBA, NFL, football
from research.walkforward.clock import blocks
from research.walkforward.longrun import sample

HERE = Path(__file__).parent
ROOT = Path(".data/joint")


def nba():
    d = sample()
    first = HERE.parent / "walkforward/longrun.json"
    path = Path(".data/walkforward/strong.npz")
    ref = json.loads((W55 / "nba.json").read_text())
    require(
        checksum(path) == json.loads(first.read_text())["strong"]["forecast_hash"]
        and checksum(CACHE / "nba.npz") == ref["panel"],
        "NBA forecast drift",
    )
    with np.load(path) as f, np.load(CACHE / "nba.npz") as a:
        keep = np.isfinite(d["ready"]) & np.isfinite(f["autoregressive"][:, 1])
        require(
            np.array_equal(f["events"], np.arange(len(keep)))
            and np.array_equal(f["cut"], d["cut"])
            and np.all(f["last_autoregressive"][keep] < d["cut"][keep]),
            "W1 chronology",
        )
        out = {
            k: d[k][keep]
            for k in ("cut", "year", "ready", "margin", "total", "close_total", "event")
        }
        require(
            all(np.array_equal(out[k], a[k]) for k in ("event", "year", "cut"))
            and np.array_equal(out["margin"], a["y"]),
            "W55 calendar",
        )
        out.update(league=NBA, x=a["x"], mu=f["autoregressive"][keep, 1])
        out["p"] = distributions(out, law_for(NBA), a["expanding"])
    return out


def nfl_total(d, lines):
    # Same league/side dynamics as Wfrontier. Only previous released lines enter.
    state = {}
    avg = 45.0
    pred = np.zeros(len(lines))
    for _, ix, released in blocks(d["cut"], d["ready"]):
        for i in released:
            h, a = d["sides"][i]
            target = lines[i] if np.isfinite(lines[i]) else d["total"][i]
            delta = 0.21 * (target - avg - state.get(h, 0) - state.get(a, 0))
            state[h] = state.get(h, 0) + delta
            state[a] = state.get(a, 0) + delta
            avg += (d["total"][i] - avg) / 60
        for i in ix:
            h, a = d["sides"][i]
            pred[i] = avg + state.get(h, 0) + state.get(a, 0)
    return pred


def nfl():
    games = sorted(football(), key=lambda g: (g.tip, g.key))
    d = team(games)
    with Path(".data/nfl.csv").open() as f:
        table = {r["game_id"]: r for r in csv.DictReader(f)}
    ids = [g.key.event for g in games]
    raw = [table[k] for k in ids]
    require(
        np.array_equal([int(r["home_score"]) - int(r["away_score"]) for r in raw], d["margin"]),
        "NFL score join",
    )
    d.update(
        event=np.array(ids),
        ids=ids,
        sides=[(g.home, g.away) for g in games],
        total=np.array([int(r["home_score"]) + int(r["away_score"]) for r in raw]),
        close_total=np.array([float(r["total_line"] or "nan") for r in raw]),
    )
    d.update(p=prepare(d), mu=nfl_total(d, d["close_total"]))
    require(d["league"] == NFL, "wrong sport")
    return d
