"""W199. Align frozen T−30 forecasts and estimate uncovered scoring."""

import json
from pathlib import Path

import numpy as np

from research.allocation import data as exposure
from research.allocation import minutes, regulars
from research.arena.data import checksum, require
from research.calibration.props import CACHE, inputs, mass
from research.combinations.source import write
from research.joint import data as joint
from research.walkforward.clock import blocks
from research.walkforward.longrun import sample

HERE = Path(__file__).parent
ROOT = Path(".data/teamplay")


def reserve(cut, ready, points):
    hist = np.ones(128) / 128
    hist[0] += 10
    p = np.empty((len(cut), 128))
    for _, ix, past in blocks(cut, ready):
        hist += np.bincount(points[past], minlength=128)
        p[ix] = hist / hist.sum()
    return p


def versions():
    return {
        k: checksum(HERE.parent / k)
        for k in [
            "teamplay/plan.md",
            "allocation/regulars.json",
            "allocation/minutes.json",
            "joint/overtime.json",
            "joint/report.json",
            "universal/tails.json",
        ]
    }


def run():
    ROOT.mkdir(exist_ok=True, parents=True)
    d, _ = exposure.load()
    g = sample()
    position = {e: i for i, e in enumerate(g["event"])}
    pg = np.array([position[e] for e in d["event"]])
    require(len(position) == len(g["event"]), "duplicate game")
    for k in ("cut", "ready", "year"):
        np.testing.assert_array_equal(d[k], g[k][pg])
    away = d["team"] == g["away"][pg]
    require((away ^ (d["team"] == g["home"][pg])).all(), "team mismatch")
    code = 2 * pg + away
    teams, first, c = np.unique(code, return_index=True, return_inverse=True)
    require(
        len(set(d["club"])) == len(teams) and (d["club"][first][c] == d["club"]).all(), "club drift"
    )
    scores = (g["total"][teams // 2] + (1 - 2 * (teams % 2)) * g["margin"][teams // 2]) / 2
    gap = scores - np.bincount(c, d["y"][:, 1])
    require(((gap >= 0) & (gap < 128) & (gap == gap.astype(int))).all(), "unmatched team points")
    gap = gap.astype(int)
    cut, ready = d["cut"][first], d["ready"][first]
    p = reserve(cut, ready, gap)
    pivot = np.median(cut[d["year"][first] >= 2026])
    altered = reserve(cut, ready, np.where(ready > pivot, 1 + gap % 127, gap))
    early = cut <= pivot
    np.testing.assert_array_equal(altered[early], p[early])
    changes = int((p != altered).any(1).sum())
    require(changes > 0, "inactive reserve audit")
    delay = reserve(cut, ready + 48 * 3600, gap)
    test = d["year"] >= 2026
    prior, pin = inputs()
    for k in ("event", "pid", "cut", "y", "ready", "year"):
        np.testing.assert_array_equal(prior[k], d[k][test])
    has = np.zeros(2 * len(g["event"]), bool)
    has[teams] = True
    paired = np.flatnonzero(has.reshape(-1, 2).all(1) & (g["year"] >= 2026))
    keep = np.isin(pg, paired)
    require((~keep | test).all(), "year leak")
    team_ids = (paired[:, None] * 2 + np.arange(2)).ravel()
    sides = np.searchsorted(teams, team_ids)
    np.testing.assert_array_equal(teams[sides], team_ids)
    game = joint.nba()
    idx = {e: i for i, e in enumerate(game["event"])}
    use = np.array([idx[e] for e in g["event"][paired]])
    for k in ("event", "cut", "year", "ready", "margin", "total"):
        np.testing.assert_array_equal(g[k][paired], game[k][use])
    path = joint.ROOT / "overtime.npz"
    ref = json.loads((joint.HERE / "overtime.json").read_text())
    require(checksum(path) == ref["forecast"], "team score input drift")
    with np.load(path) as f:
        for k in ("event", "cut"):
            np.testing.assert_array_equal(f[k], game[k])
        params = f["params"][use]
    games = {
        k: game[k][use] for k in ("event", "cut", "ready", "year", "total", "margin", "mu", "p")
    }
    games.update(home=g["home"][paired], away=g["away"][paired], params=params)
    q = minutes.forecasts()
    m15 = regulars.predict(d, q)[0]["soft"]
    m30 = regulars.predict(dict(d, **{"15": d["30"]}), dict(q, learned15=q["learned"]))[0]["soft"]
    players = {
        k: d[k][keep]
        for k in (
            "event",
            "pid",
            "team",
            "year",
            "cut",
            "ready",
            "30",
            "15",
            "status30",
            "status15",
        )
    }
    players.update(
        points=mass(CACHE, pin, "pts")[keep[test]],
        position=np.flatnonzero(keep[test]),
        y=d["y"][keep, :6],
        club=np.searchsorted(team_ids, code[keep]),
        m30=m30[keep],
        m15=m15[keep],
    )
    require(
        len(set(zip(players["event"], players["pid"], strict=True))) == len(players["pid"]),
        "duplicate player",
    )
    np.testing.assert_array_equal(players["event"], games["event"][players["club"] // 2])
    full = d["year"][first] >= 2026
    report = dict(
        games=len(paired),
        teams=len(sides),
        candidates=int(keep.sum()),
        all_candidates=int(test.sum()),
        unpaired_games=int(len(set(pg[test])) - len(paired)),
        all_teams=int(full.sum()),
        short=int((gap[full] > 0).sum()),
        gap_mean=gap[full].mean(),
        gap_max=int(gap[full].max()),
        earlier=int(early.sum()),
        changed=changes,
        delayed_tv=0.5 * abs(p[sides] - delay[sides]).sum(1).mean(),
        years={
            str(y): dict(
                games=int((games["year"] == y).sum()), players=int((players["year"] == y).sum())
            )
            for y in (2026, 2027)
        },
    )
    files = {}
    for name, tab in [
        ("games", games),
        ("players", players),
        ("teams", dict(prior=p[sides], delay=delay[sides], gap=gap[sides], scores=scores[sides])),
    ]:
        path = ROOT / (name + ".npz")
        np.savez_compressed(path, **tab)
        files[name] = checksum(path)
    write(ROOT / "data.json", dict(versions=versions(), files=files, report=report))
    print(report, flush=True)


def load():
    pin = json.loads((HERE / "data.json").read_text())
    require(versions() == pin["versions"], "input drift")
    tables = []
    for name in ("games", "players", "teams"):
        path = ROOT / (name + ".npz")
        require(checksum(path) == pin["files"][name], "changed panel")
        with np.load(path) as f:
            tables.append(dict(f))
    return tuple(tables)


if __name__ == "__main__":
    run()
