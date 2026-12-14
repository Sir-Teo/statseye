"""Convert visible prefixes into NBA count, participation and team features."""

import json
from collections import Counter, defaultdict
from math import exp

import numpy as np

from research.arena.data import checksum, require
from research.combinations.source import write
from research.intermission import archive as half
from research.intermission import plays
from research.realtime.archive import seconds
from research.restart.rotation import Rotation
from statseye.feedclock import FeedClock
from statseye.roster import roster

from .archive import HERE, HORIZONS, PLAN, ROOT, restart, verify

SPEC = "6314c1fdb0db30a6982f0826e2cecc383caea3a2c788be6d64ba4848d6b8678a"
LAGS = (5, 30)
BOX = "pts reb ast fg3m pra fga fta three foul".split()
COUNTS = BOX + "elapsed margin total".split()
FLOOR = "active started played since entries exits conflicts reversals".split()
TEAM = "prob known unseen missing fouls production overflow outsiders".split()
NAMES = COUNTS + FLOOR + TEAM


def rotation(seq):
    stats, clubs = defaultdict(Counter), {}
    tracker = Rotation()
    for v in seq:
        require(v["period"]["number"] == 3, "wrong period")
        elapsed = 720 - seconds(v["clock"]["displayValue"])
        require(0 <= elapsed <= 720, "invalid timer")
        tracker.advance(elapsed)
        kind = v["type"]["text"].lower()
        ids = [
            r["athlete"]["id"] for r in v.get("participants", []) if r.get("athlete", {}).get("id")
        ]
        if not ids or "technical foul" in kind:
            continue
        if kind == "substitution":
            if len(ids) != 2 or "enters the game for" not in v["text"].lower():
                continue
            moves = [(ids[0], "enter"), (ids[1], "exit")]
        else:
            plays.add_stat(v, kind, ids, stats)
            moves = [(ids[0], "touch")]
            if len(ids) >= 2 and "assists" in v["text"].lower():
                moves.append((ids[1], "touch"))
        for pid, action in moves:
            tracker.observe(pid, action)
            if club := v.get("team", {}).get("id"):
                clubs.setdefault(pid, club)
    for a in stats.values():
        a["pra"] = a["pts"] + a["reb"] + a["ast"]
    return tracker, stats, clubs


def lineup(d, rows, ids, tracker, stats, outside):
    states = {i: tracker.state(ids[i]) for i in rows}
    current = sum(p.active is True for p in states.values())
    known = current + outside
    unseen = sum(d["first"][i] for i, p in states.items() if p.active is None)
    if known >= 5:
        prob = {i: float(p.active is True) for i, p in states.items()}
    else:
        priors = {}
        for i, p in states.items():
            z = (
                3 * d["first"][i]
                + (d["minutes"][i] - 12) / 6
                + (d["prior_minutes"][i] - 24) / 18
                + 0.35 * d["finish"][i]
            )
            priors[ids[i]] = (1.0, 1 / (1 + exp(-z)) if p.active is None else float(p.active))
        post, _ = roster(priors, 5 - outside, unlisted=0.03)
        prob = {i: post[ids[i]].start for i in rows}
    missing = sum((1 - prob[i]) * d["first"][i] * d["prior_minutes"][i] for i in rows)
    foul = {i: int(d["foul"][i] + stats[ids[i]]["foul"] >= 4) for i in rows}
    pra = {i: stats[ids[i]]["pra"] for i in rows}
    for i, p in states.items():
        yield (
            i,
            (
                -1 if p.active is None else int(p.active),
                -1 if p.started is None else int(p.started),
                -1 if p.played is None else p.played,
                -1 if p.last_seen is None else tracker.elapsed - p.last_seen,
                p.entries,
                p.exits,
                p.conflicts,
                tracker.reversals,
                prob[i],
                known,
                unseen,
                missing,
                sum(foul.values()) - foul[i],
                sum(pra.values()) - pra[i],
                int(known > 5),
                outside,
            ),
        )


def build():
    verify()
    require(checksum(HERE / "state.md") == SPEC, "feature protocol drift")
    clocks = json.loads((ROOT / "clocks.json").read_text())
    d = plays.load()
    games = defaultdict(list)
    for i, e in enumerate(d["event"]):
        games[e].append(i)
    shape = (len(HORIZONS), len(LAGS), len(d["index"]))
    x = np.full((*shape, len(NAMES)), np.nan)
    cut = np.zeros((len(HORIZONS), shape[-1]), int)
    for prefix in ("previous_", ""):
        mapping = plays.names(prefix)
        for event, g, body in half.summaries(prefix):
            if event not in games or event not in clocks:
                continue
            rows = games[event]
            seq = body["plays"]
            r = clocks[event]
            end, at = half.marker(seq)
            require(
                at == r["half"]
                and (d["at"][rows] == at).all()
                and restart(seq, end, at) == (r["first"], r["cut"]),
                "clock drift",
            )
            feed = FeedClock(half.timestamp(p) for p in seq)
            bridge = {pid: key for key, pid in plays.athletes(body, mapping).items()}
            ids = {i: bridge[d["pid"][i]] for i in rows}
            panel = set(ids.values())
            require(len(panel) == len(rows), "repeated identity")
            for a, h in enumerate(HORIZONS):
                t = r["cut"] + 60 * h
                cut[a, rows] = t
                for b, lag in enumerate(LAGS):
                    j = feed.as_of(t, lag=lag)
                    if j is None or j < r["first"] or seq[j]["period"]["number"] != 3:
                        continue
                    tracker, stats, clubs = rotation(seq[r["first"] : j + 1])
                    home, away = seq[j]["homeScore"], seq[j]["awayScore"]
                    for club in body["header"]["competitions"][0]["competitors"]:
                        sign = 1 if club["homeAway"] == "home" else -1
                        team = str(mapping.teams[g[club["homeAway"]]])
                        members = [i for i in rows if d["team"][i] == team]
                        outside = sum(
                            tracker.state(k).active is True
                            for k, c in clubs.items()
                            if c == club["id"] and k not in panel
                        )
                        for i, features in lineup(d, members, ids, tracker, stats, outside):
                            x[a, b, i] = (
                                *(stats[ids[i]][k] for k in BOX),
                                tracker.elapsed,
                                sign * (home - away),
                                home + away,
                                *features,
                            )
    observed = np.isfinite(x).all(-1)
    ok = observed.all(1)
    require((d["ready"][None, :][0] > cut).all(), "outcome already known")
    path = ROOT / "state.npz"
    np.savez(path, index=d["index"], x=x, ok=ok, cut=cut, names=NAMES)
    report = dict(
        plan=PLAN,
        spec=SPEC,
        clocks=checksum(ROOT / "clocks.json"),
        plays=checksum(half.HERE / "plays.json"),
        file=checksum(path),
        n=shape[-1],
        available=observed.sum(-1).tolist(),
        paired=ok.sum(-1).tolist(),
        unknown=(x[:, :, :, NAMES.index("active")] == -1).sum(-1).tolist(),
        overflow=(x[:, :, :, NAMES.index("overflow")] == 1).sum(-1).tolist(),
    )
    write(ROOT / "state.json", report)
    print(report)


if __name__ == "__main__":
    build()
