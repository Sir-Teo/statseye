"""Team rotation histories on an explicit delayed release clock."""

from collections import Counter, defaultdict, deque

import duckdb
import numpy as np

from research.arena.data import checksum, require
from research.frontier.counts import get
from research.participation.data import games
from research.redistribution.score import load

from .source import HERE, ROOT, YEARS, fetch, file, save

# Per-player rotation summary plus a two-minute occupancy grid.
WIDTH = 12
GRID = np.arange(60, 2880, 120)


def team_stints(rows):
    edges = Counter()
    parts = defaultdict(list)
    for pid, start, end in rows:
        if start < 0 or end < start or not np.isfinite([start, end]).all():
            return None
        if start == end:
            continue
        edges[start] += 1
        edges[end] -= 1
        parts[pid].append((start, end))
    if not edges or min(edges) != 0 or max(edges) < 2880:
        return None
    count = 0
    for t in sorted(edges):
        count += edges[t]
        if count != (5 if t < max(edges) else 0):
            return None
    for v in parts.values():
        v.sort()
        if any(b > c for (_, b), (c, _) in zip(v, v[1:], strict=False)):
            return None
    entries = sorted(v[0][0] for v in parts.values() if v[0][0] > 0)
    result = {}
    for pid, all_rows in parts.items():
        intervals = [(a, min(2880, b)) for a, b in all_rows if a < 2880]
        if not intervals:
            continue
        first = intervals[0]
        quarters = [
            sum(max(0, min(b, t + 720) - max(a, t)) for a, b in intervals) / 60
            for t in range(0, 2880, 720)
        ]
        grid = np.zeros(len(GRID), float)
        for a, b in intervals:
            grid[(GRID >= a) & (GRID < b)] = 1.0
        rank = 1 + entries.index(first[0]) if first[0] > 0 else 0
        result[pid] = np.r_[
            first[0] / 60,
            first[1] / 60,
            (first[1] - first[0]) / 60,
            len(intervals),
            rank,
            *quarters,
            float(any(a <= 2700 < b for a, b in intervals)),
            intervals[-1][1] / 60,
            max(b - a for a, b in intervals) / 60,
            grid,
        ]
    return result


def read(db, year, audit=None):
    minutes = defaultdict(dict)
    for event, team, pid, mins in db.execute(
        """SELECT game_id,team_id,player_id,min
        FROM read_parquet(?) WHERE game_id LIKE '002%'""",
        [f".data/nba/player_game_logs-{year}.parquet"],
    ).fetchall():
        minutes[event, team][pid] = mins
    if audit is None:
        audit = Counter()
    status = defaultdict(dict)
    for event, team, pid, starter, played in db.execute(
        """SELECT game_id,team_id,player_id,starter,played
        FROM read_parquet(?) WHERE game_id LIKE '002%' ORDER BY game_id,team_id,player_id""",
        [str(file("player_game_status", year))],
    ).fetchall():
        team_rows = status[event, team]
        require(pid not in team_rows and (not starter or played), "invalid starter row")
        team_rows[pid] = (starter, played)
    rotation = defaultdict(list)
    bad = set()
    for event, team, pid, a, b, ok in db.execute(
        """SELECT game_id,team_id,player_id,in_time,out_time,matches_box_score
        FROM read_parquet(?) WHERE game_id LIKE '002%' ORDER BY game_id,team_id,player_id,in_time""",
        [str(file("game_rotations", year))],
    ).fetchall():
        rotation[event, team].append((pid, a, b))
        if not ok:
            bad.add(event)
    audit["source_flags"] = len(bad)
    mismatch = set()
    for key, reference in minutes.items():
        clock = Counter()
        for pid, a, b in rotation[key]:
            clock[pid] += (b - a) / 60
        if key[0] not in bad and any(
            abs(clock[p] - reference.get(p, 0)) > 0.5 for p in set(clock) | set(reference)
        ):
            mismatch.add(key[0])
    bad.update(mismatch)
    audit["additional_box_mismatch"] = len(mismatch)
    summaries = {}
    for key, raw in rotation.items():
        if key[0] not in bad:
            values = team_stints(raw)
            if values is None:
                bad.add(key[0])
            else:
                summaries[key] = values
    result = {}
    for (event, team), players in status.items():
        starters = {p for p, (s, _) in players.items() if s}
        active = {p for p, (_, a) in players.items() if a}
        if (event, team) in minutes:
            observed = {p for p, t in minutes[event, team].items() if t > 0}
            audit["status_discrepancies"] += len(active ^ observed)
            active = observed
        require(len(starters) == 5 and starters <= active, "starter coverage")
        rotation_data = None if event in bad else summaries.get((event, team))
        result[event, team] = (starters, active, rotation_data)
    return result


def aggregate(ids, records, play):
    n = len(ids)
    used = len(records)
    if not used:
        raise ValueError("no team games")
    starts = np.zeros((used, n))
    played = np.zeros_like(starts)
    z = np.zeros((used, n, WIDTH + len(GRID)))
    valid = np.zeros((used, n))
    for j, (starters, active, rot) in enumerate(records):
        for i, pid in enumerate(ids):
            starts[j, i] = pid in starters
            played[j, i] = pid in active
            if rot is not None and pid in rot:
                z[j, i] = rot[pid]
                valid[j, i] = 1
    count = played.sum(0)
    freq = (starts[-10:].sum(0) + 0.6) / (played[-10:].sum(0) + 2)
    recent = starts[-10:].mean(0)
    last = starts[-1]
    prior = starts.sum(0) / np.maximum(count, 1)
    chance = play * freq

    def others(v):
        return v.sum() - v

    role = np.column_stack(
        (
            freq,
            prior,
            recent,
            starts[-3:].mean(0),
            last,
            starts[-5:].sum(0) / np.maximum(played[-5:].sum(0), 1),
            np.cumprod(starts[::-1], axis=0).sum(0),
            np.cumprod(1 - starts[::-1], axis=0).sum(0),
            count,
            played[-1],
            chance,
            others(chance),
            others(recent - chance),
            others(last * (1 - play)),
            others((prior >= 0.5) * play),
            play * (last - recent),
        )
    )
    mean = z.sum(0) / np.maximum(valid.sum(0)[:, None], 1)
    last5 = z[-5:].sum(0) / np.maximum(valid[-5:].sum(0)[:, None], 1)
    exposure = mean[:, WIDTH:]
    demand = play[:, None] * exposure
    competition = demand.sum(0) - demand
    vacancy = 5 - competition
    overlap = exposure @ exposure.T / len(GRID)
    np.fill_diagonal(overlap, 0)
    sd = np.sqrt(
        np.maximum(
            0.0,
            (z[:, :, :WIDTH] ** 2).sum(0) / np.maximum(valid.sum(0)[:, None], 1)
            - mean[:, :WIDTH] ** 2,
        )
    )
    stint = np.column_stack(
        (
            mean[:, :WIDTH],
            sd,
            last5[:, :WIDTH] - mean[:, :WIDTH],
            z[-1, :, :WIDTH],
            valid.sum(0),
            valid[-1],
            overlap @ play,
            overlap @ (1 - play),
            (vacancy * exposure).mean(1),
            vacancy.min(1),
            vacancy.max(1),
            exposure.reshape(n, 4, 6).mean(2),
            vacancy.reshape(n, 4, 6).mean(2),
            others(play * mean[:, 9]),
            others(play * mean[:, 6]),
            others(play * mean[:, 8]),
        )
    )
    return role, stint


def roles(d):
    a = games()
    i = d["index"]
    g = a["pg"][i]
    team = np.where(get(a["px"][i], "home") > 0, a["home"][g], a["away"][g])
    require(
        np.array_equal(a["event"][g], d["event"]) and np.array_equal(d["pid"], a["pids"][i]),
        "alignment",
    )
    return a, g, team


def build(d):
    calendar, g, team = roles(d)
    arrays = {}
    diagnostics = {}
    starts = np.zeros(len(g), bool)
    positions = np.searchsorted(g, np.arange(len(calendar["event"]) + 1))
    with duckdb.connect(config={"threads": 1}) as db:
        for year in YEARS[1:]:
            audit = Counter()
            data = read(db, year, audit)
            ix = np.flatnonzero((calendar["year"] == year) & np.isfinite(calendar["ready"]))
            order = sorted(ix, key=lambda k: (calendar["ready"][k], calendar["event"][k]))
            stores = defaultdict(lambda: deque(maxlen=30))
            stalled = defaultdict(lambda: deque(maxlen=30))
            clocks = [0, 0]
            for j in ix:
                for k, (state, lag) in enumerate(((stores, 0), (stalled, 2 * 86400))):
                    while clocks[k] < len(order):
                        prev = order[clocks[k]]
                        if calendar["ready"][prev] + lag > calendar["cut"][j]:
                            break
                        require(prev < j, "future role")
                        for club in (calendar["home"][prev], calendar["away"][prev]):
                            state[club].append(data[calendar["event"][prev], club])
                        clocks[k] += 1
                event = calendar["event"][j]
                window = np.arange(positions[j], positions[j + 1])
                for club in (calendar["home"][j], calendar["away"][j]):
                    sel = window[team[window] == club]
                    five, players, stints = data[event, club]
                    audit["teams"] += 1
                    audit["no_stints"] += int(stints is None)
                    if not len(sel):
                        continue
                    ids = d["pid"][sel]
                    audit["profiled_teams"] += 1
                    audit["missing_starters"] += len(five - set(ids))
                    audit["appearance_discrepancies"] += int(
                        np.sum(np.array([p in players for p in ids]) != (d["y"][sel, 0] > 0))
                    )
                    starts[sel] = [p in five for p in ids]
                    if stints is not None:
                        for r, p in zip(sel, ids, strict=True):
                            if p in stints:
                                regulation = stints[p][5:9].sum()
                                audit["regulation_exceeds_box_30s"] += int(
                                    regulation - d["y"][r, 0] > 0.5
                                )
                    for prefix, state in (("", stores), ("delay_", stalled)):
                        if not state[club]:
                            require(prefix == "delay_", "empty role history")
                            audit["delayed_empty"] += 1
                            continue
                        z = aggregate(ids, state[club], d["play"][sel])
                        for name, v in zip(("role", "stint"), z, strict=True):
                            key = prefix + name
                            if key not in arrays:
                                arrays[key] = np.zeros((len(g), v.shape[1]))
                            arrays[key][sel] = v
            diagnostics[year] = dict(audit)
            print(year, dict(audit), flush=True)
    require(np.all(~starts | (d["y"][:, 0] > 0)), "starter without recorded minutes")
    return dict(**arrays, team=team, starter=starts), diagnostics


def run():
    fetch()
    d, _ = load()
    arrays, audit = build(d)
    np.savez(ROOT / "features.npz", **arrays)
    save(
        "history",
        dict(
            plan=checksum(HERE / "plan.md"),
            design=checksum(HERE / "design.md"),
            sources=checksum(HERE / "sources.json"),
            boxes={
                str(y): checksum(ROOT.parent / "nba" / f"player_game_logs-{y}.parquet")
                for y in YEARS[1:]
            },
            file=checksum(ROOT / "features.npz"),
            audit=audit,
        ),
    )


if __name__ == "__main__":
    run()
