"""W339. Reconstruct individual exposure from a prefix of the archived play stream."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import duckdb
import numpy as np

from research.allocation import data
from research.arena.data import checksum, require
from research.calibration.props import STATS, inputs
from research.combinations.source import write
from research.prior.select import catalog
from research.realtime.archive import seconds
from statseye.nba_feeds import norm

from .archive import HERE, ROOT, marker, summaries

IDENTITY = "bff0a35f93350183dface0503f33f6ee1f86570a3d8218fcda7e4053b0566bbf"
NEW = "6e0a7af97097c72cd4c40285b594f7dcb3406ff048f6a6aa72dc2e14fca9210e"
EXTRAS = (
    "minutes",
    "q1",
    "q2",
    "first",
    "second",
    "finish",
    "fga",
    "fta",
    "three",
    "foul",
    "broken",
    "recent",
)


def names(prefix):
    mapping = catalog()
    if not prefix:
        path = Path(".data/nba/player_seasons-2027.parquet")
        require(checksum(path) == NEW, "player directory drift")
        mapping.players = {}
        with duckdb.connect(config={"threads": 1}) as db:
            for name, pid in db.execute(
                "select name,player_id from read_parquet(?) where name is not null", [str(path)]
            ).fetchall():
                mapping.players.setdefault(norm(name), set()).add(pid)
    return mapping


def athletes(body, mapping):
    ids = {}
    for group in body["boxscore"]["players"]:
        for row in group["statistics"][0]["athletes"]:
            athlete = row["athlete"]
            name = athlete["displayName"]
            name = {"Bobby Portis": "Bobby Portis Jr."}.get(name, name)
            pid = mapping.player(name)
            if pid is not None:
                key = athlete["id"]
                require(key not in ids or ids[key] == str(pid), "duplicate ESPN ID")
                ids[key] = str(pid)
    require(len(set(ids.values())) == len(ids), "ambiguous NBA identity")
    return ids


def exposure(events):
    """Per-quarter seconds, initial and final presence, and inconsistency flag."""
    if not events:
        return 0, 0, 0, 0
    moves = [(t, mode) for t, mode in events if mode]
    first = int(not moves or moves[0][1] == -1)
    active = first
    bad = False
    last = 0.0
    elapsed = 0.0
    for t, mode in events:
        require(0 <= t <= 720 and mode in (-1, 0, 1), "bad rotation event")
        if t < last:
            bad = True
        t = max(t, last)
        elapsed += (t - last) * active
        last = t
        if mode:
            if active == int(mode == 1):
                bad = True
            active = int(mode == 1)
        elif not active:
            bad = True
    return elapsed + (720 - last) * active, first, active, int(bad)


def add_stat(v, kind, ids, stats):
    a = stats[ids[0]]
    ft = "free throw" in kind
    if kind in ("defensive rebound", "offensive rebound"):
        a["reb"] += 1
    if (
        "foul" in kind
        and "technical" not in kind
        and "turnover" not in kind
        and "double" not in kind
    ):
        a["foul"] += 1
    if v.get("shootingPlay"):
        a["fta" if ft else "fga"] += 1
        a["three"] += int(not ft and v.get("pointsAttempted") == 3)
    if v.get("scoringPlay"):
        points = v.get("scoreValue")
        if points not in (1, 2, 3):
            return
        a["pts"] += points
        a["fg3m"] += int(points == 3)
        if points >= 2 and len(ids) >= 2 and "assists" in v["text"].lower():
            stats[ids[1]]["ast"] += 1


def prefix(plays, end):
    stats = defaultdict(Counter)
    turns = defaultdict(list)
    teams = {}
    quality = Counter()
    for v in plays[: end + 1]:
        period = v["period"]["number"]
        require(period in (1, 2), "future play")
        kind = v["type"]["text"].lower()
        ids = [
            r["athlete"]["id"] for r in v.get("participants", []) if r.get("athlete", {}).get("id")
        ]
        if not ids:
            continue
        t = 720 - seconds(v["clock"]["displayValue"])
        if kind == "substitution":
            if len(ids) != 2 or "enters the game for" not in v["text"].lower():
                quality["bad_substitution"] += 1
                continue
            moves = [(ids[0], 1), (ids[1], -1)]
        else:
            if "technical foul" in kind:
                continue
            add_stat(v, kind, ids, stats)
            moves = [(ids[0], 0)]
            if len(ids) >= 2 and "assists" in v["text"].lower():
                moves.append((ids[1], 0))
        for pid, mode in moves:
            team = v.get("team", {}).get("id")
            if team:
                if pid in teams and team != teams[pid]:
                    quality["team_conflict"] += 1
                teams.setdefault(pid, team)
            turns[pid, period].append((t, mode))
            stats[pid]["recent"] += int(period == 2 and t >= 540)
    for pid, a in stats.items():
        v, start, _, bad = exposure(turns[pid, 1])
        z, other, finish, issue = exposure(turns[pid, 2])
        a.update(
            {
                "pra": a["pts"] + a["reb"] + a["ast"],
                "q1": v / 60,
                "q2": z / 60,
                "minutes": (v + z) / 60,
                "first": start,
                "second": other,
                "finish": finish,
                "broken": int(bad or issue),
            }
        )
    return dict(stats), teams, quality


def candidates():
    d, _ = inputs()
    r, _ = data.load()
    use = r["year"] >= 2026
    for k in ("year", "event", "pid", "cut", "ready", "y"):
        np.testing.assert_array_equal(d[k], r[k][use])
    d["prior_minutes"] = r["base"][use, 0]
    d["team"] = r["team"][use]
    return d


def run():
    require(checksum(HERE / "identity.md") == IDENTITY, "rules changed")
    cuts = json.loads((ROOT / "cuts.json").read_text())
    d = candidates()
    candidates_by_game = defaultdict(dict)
    for idx, (e, p) in enumerate(zip(d["event"], d["pid"], strict=True)):
        require(p not in candidates_by_game[e], "duplicate candidate")
        candidates_by_game[e][p] = idx
    rows = []
    audit = {}
    for name in ("previous_", ""):
        mapping = names(name)
        counts = Counter()
        for event, g, j in summaries(name):
            counts["games"] += 1
            r = cuts[event]
            if not r.get("credible") or not r["live"]:
                counts["bad_clock"] += 1
                continue
            if event not in candidates_by_game:
                counts["missing_pregame"] += 1
                continue
            values = candidates_by_game[event]
            end, t = marker(j["plays"])
            require(t == r["at"] and end == r["end"], "decision drift")
            stat, club, issues = prefix(j["plays"], end)
            require(
                (stat, club, issues) == prefix(j["plays"][: end + 1] + [{}], end), "suffix access"
            )
            counts.update(issues)
            ids = athletes(j, mapping)
            header = j["header"]["competitions"][0]["competitors"]
            teams = {x["id"]: mapping.teams[g[x["homeAway"]]] for x in header}
            last = j["plays"][end]
            home, away = last["homeScore"], last["awayScore"]
            counts["eligible"] += 1
            counts["score_conflict"] += sum(a["pts"] for a in stat.values()) != home + away
            counts["minutes_conflict"] += abs(sum(a["minutes"] for a in stat.values()) - 240) > 1
            for player, a in stat.items():
                counts["participants"] += 1
                if player not in ids:
                    counts["unmapped"] += 1
                    continue
                pid = ids[player]
                if pid not in values:
                    counts["outside"] += 1
                    continue
                i = values[pid]
                if club.get(player) not in teams or str(teams[club[player]]) != d["team"][i]:
                    counts["club_mismatch"] += 1
                    continue
                require(d["cut"][i] + 1800 == g["tip"] and d["ready"][i] > t, "pregame clock")
                sign = 1 if d["team"][i] == str(mapping.teams[g["home"]]) else -1
                rows.append(
                    (i, t, sign * (home - away), home + away, *[a[k] for k in (*STATS, *EXTRAS)])
                )
                counts["selected"] += 1
                counts["broken"] += a["broken"]
                counts["no_final_minutes"] += int(d["y"][i, 0] <= 0)
                counts["minutes_less"] += int(d["y"][i, 0] + 0.5 < a["minutes"])
                for z, key in enumerate(STATS):
                    counts["negative_" + key] += int(d["y"][i, 1 + z] < a[key])
        print(name, dict(counts), flush=True)
        audit[name or "current"] = dict(counts)
    labels = ("index", "at", "lead", "total", *STATS, *EXTRAS)
    out = {
        k: np.array(v, float if k in ("minutes", "q1", "q2") else int)
        for k, v in zip(labels, zip(*sorted(rows), strict=True), strict=True)
    }
    i = out["index"]
    require(len(set(i)) == len(i), "duplicate athlete")
    for k in d:
        out[k] = d[k][i]
    path = ROOT / "plays.npz"
    np.savez_compressed(path, **out)
    write(
        ROOT / "plays.json",
        dict(design=IDENTITY, cuts=checksum(ROOT / "cuts.json"), file=checksum(path), audit=audit),
    )


def load():
    path = ROOT / "plays.npz"
    pin = json.loads((HERE / "plays.json").read_text())
    require(checksum(path) == pin["file"] and pin["design"] == IDENTITY, "prefix changed")
    with np.load(path) as f:
        d = dict(f)
    ready = d["ready"].astype(np.int64)
    np.testing.assert_array_equal(ready, d["ready"])
    return dict(d, ready=ready)


if __name__ == "__main__":
    run()
