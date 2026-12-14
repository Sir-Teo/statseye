"""Build per-game sufficient statistics. No current box enters its own forecast."""

import json
from collections import defaultdict
from pathlib import Path

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.redistribution.score import combine
from research.stints.score import load
from research.stints.source import HERE as W12
from research.stints.source import YEARS, file
from research.winners.archive import HERE as W6
from research.winners.archive import ROOT as P6
from research.winners.strength import exposure, spread_release

HERE = Path(__file__).parent
ROOT = Path(".data/impact")
BOX22 = "6cea151853bbd901b84ddff93100eb571c6f8ca73d7124bcf0d127d6a06deb0e"


def save(name, data):
    ROOT.mkdir(parents=True, exist_ok=True)
    (ROOT / f"{name}.json").write_text(
        json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n"
    )


def gram(rows, roster, sign, minutes):
    """Signed overlap in 48-minute games. Reject gaps, double bookings and invalid clocks."""
    if not rows:
        return None
    change = []
    for pid, team, start, stop, matches in rows:
        if not matches or (pid, team) not in roster or start < 0 or stop < start:
            return None
        j = roster[pid, team]
        change.extend([(start, j, 1), (stop, j, -1)])
    times, columns, increments = np.array(change).T
    t, row = np.unique(times, return_inverse=True)
    if not np.isfinite(t).all() or t[0] != 0 or t[-1] < 2880 or (t[-1] - 2880) % 300:
        return None
    edges = np.zeros((len(t), len(roster)))
    np.add.at(edges, (row, columns.astype(int)), increments)
    on = edges.cumsum(0)[:-1]
    if not (((on == 1) | (on == 0)).all() and (on.sum(1) == 10).all() and (on @ sign == 0).all()):
        return None
    dt = np.diff(t) / 2880
    if np.max(np.abs(on.T @ dt * 48 - minutes)) > 0.5:
        return None
    x = on * sign
    return x.T @ (dt[:, None] * x), x.T @ dt


def history(g, people):
    source = json.loads((W12 / "sources.json").read_text())
    pins = json.loads((W12 / "history.json").read_text())["boxes"]
    pins["2022"] = BOX22
    boxes, overlaps, counts = {}, {}, {}
    with duckdb.connect(config={"threads": 1}) as c:
        for year in YEARS:
            logs = Path(f".data/nba/player_game_logs-{year}.parquet")
            stints = file("game_rotations", year)
            require(
                checksum(logs) == pins[str(year)]
                and checksum(stints) == source[stints.name]["sha"],
                "player history drift",
            )
            box, rotations = defaultdict(list), defaultdict(list)
            for path, fields, collection in [
                (logs, 'player_id, team_id, "min", plus_minus', box),
                (stints, "player_id, team_id, in_time, out_time, matches_box_score", rotations),
            ]:
                for game, *row in c.execute(
                    f"select game_id,{fields} from '{path}' where game_id like '002%' order by game_id,team_id,player_id"
                ).fetchall():
                    collection[game].append(row)
            games = np.flatnonzero((g["year"] == year) & np.isfinite(g["ready"]))
            stats = counts[str(year)] = dict(games=len(games), boxes=0, overlap=0)
            for i in games:
                game = g["event"][i]
                rows = box[game]
                if not rows:
                    continue
                roster = {(p, t): j for j, (p, t, *_) in enumerate(rows)}
                teams = (g["home"][i], g["away"][i])
                require(
                    len(set(p for p, *_ in rows)) == len(rows)
                    and set(t for _, t, *_ in rows) == set(teams),
                    "invalid box",
                )
                ids = np.array([people.setdefault(p, len(people)) for p, *_ in rows])
                sign = np.array([1.0 if t == teams[0] else -1.0 for _, t, *_ in rows])
                minutes, pm = np.array([r[2:] for r in rows], float).T
                if not np.isfinite(minutes).all() or (minutes < 0).any():
                    continue
                totals = np.array([minutes[sign == s].sum() for s in (1, -1)])
                if totals.min() < 239 or np.ptp(totals) > 1:
                    continue
                boxes[i] = [
                    (team, ids[sign == s], 5 * minutes[sign == s] / total)
                    for team, s, total in zip(teams, (1, -1), totals, strict=True)
                ]
                stats["boxes"] += 1
                matrix = gram(rotations[game], roster, sign, minutes)
                if matrix is None or not all(
                    pm[sign == s].sum() == 5 * s * g["margin"][i] for s in (1, -1)
                ):
                    continue
                xx, elapsed = matrix
                # The recorded plus-minus already has each player's own team sign.
                overlaps[i] = (ids, xx, pm - g["bonus"][i] * elapsed)
                stats["overlap"] += 1
    return boxes, overlaps, counts


def inputs():
    d, means, w4, _ = load()
    g, ix, _ = combine(d, dict(W4=w4))
    g["release"] = spread_release(g)
    pin = json.loads((W6 / "strength.json").read_text())["file"]
    require(checksum(P6 / "strength.npz") == pin, "anchor drift")
    forecasts = dict(np.load(P6 / "strength.npz"))
    require(np.array_equal(forecasts["event"], g["event"]), "unaligned anchor")
    pg = g["pg"][ix]
    home = d["team"] == g["home"][pg]
    require((home | (d["team"] == g["away"][pg])).all(), "wrong team")
    simple = exposure(g["px"][ix], pg, w4[:, 0])
    require((np.where(home, 1, -1) * simple >= 0).all(), "wrong side")
    weight = d["play"] * np.clip(means["slots"][:, 0], 0, 48)
    sums = np.bincount(2 * pg + ~home, weights=weight)[2 * pg + ~home]
    expected = np.divide(
        np.where(home, 5.0, -5.0) * weight, sums, out=np.zeros_like(sums), where=sums > 0
    )
    people = {p: j for j, p in enumerate(np.unique(d["pid"]))}
    require(np.all(np.diff(pg) >= 0) and np.isfinite(weight).all(), "invalid projection")
    projected = {}
    changed = np.zeros(len(g["cut"]), bool)
    for rows in np.split(np.arange(len(pg)), np.flatnonzero(np.diff(pg)) + 1):
        i = pg[rows[0]]
        changed[i] = d["changed"][rows].any()
        ids = np.array([people[p] for p in d["pid"][rows]])
        require(len(set(ids)) == len(ids), "duplicate candidate")
        w = np.column_stack((simple[rows], expected[rows]))
        if np.allclose(np.abs(w).sum(0), 10) and np.allclose(w.sum(0), 0):
            projected[i] = (ids, w)
    boxes, overlaps, counts = history(g, people)
    return g, forecasts, projected, boxes, overlaps, len(people), counts, changed
