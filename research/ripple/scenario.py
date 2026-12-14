"""Replay one historical NBA decision with explicit participation overrides."""

import argparse
import json
from datetime import UTC, datetime

import numpy as np

from research.arena.data import require
from statseye.nba_features import STATS

from .data import chances, inputs, rolling, winner
from .fit import peer_features, rotations


def override(ids, p, changes):
    require(len(set(ids)) == len(ids) == len(p), "ambiguous candidate")
    result = p.copy()
    seen = set()
    for key, value in changes:
        require(
            key in ids and key not in seen and 0 <= value <= 1,
            "unknown, duplicate or invalid override",
        )
        seen.add(key)
        result[ids == key] = value
    return result


def estimate(a, g, p, game, h):
    """Only the selected event is rescored. Its responses cannot enter either fit."""
    rows = a["game"] == game
    cut = g["cut"][game]
    ix = a["cut"] <= cut
    x = np.column_stack((a["own"], a["prior" + h], a["status" + h], peer_features(a, p)))
    release = np.where(a["minutes"] > 0, a["ready"], np.inf)
    change = rolling(a["cut"][ix], release[ix], x[ix], (a["y"] - a["mu"])[ix], 2000, 1000)
    mu = np.maximum(0, a["mu"][rows] + change[rows[ix]])
    base = g["anchor"]
    design = np.column_stack((base, rotations(a, p, len(base))))
    ix = g["cut"] <= cut
    delta = rolling(
        g["cut"][ix], g["released"][ix], design[ix], (g["spread"] - base)[ix, None], 200, 100
    )
    margin = base[game] + delta[np.flatnonzero(ix).searchsorted(game), 0]
    return mu, dict(home_margin=float(margin), home_win=float(winner(margin)))


def simulate(event, changes, h="30"):
    a, g = inputs()
    arms, use = chances(a, h, 0)
    found = np.flatnonzero(g["event"] == event)
    require(len(found) == 1, "event outside research panel")
    game = found[0]
    rows = a["game"] == game
    require(use[rows].all() and len(set(a["team"][rows])) == 2, "warmup or incomplete game")
    ids = a["pid"][rows]
    prior = arms["combined"]
    updated = prior.copy()
    updated[rows] = override(ids, prior[rows], changes)
    details = []
    results = {}
    for key, p in (("baseline", prior), ("scenario", updated)):
        mu, results[key] = estimate(a, g, p, game, h)
        details.append(
            [
                dict(
                    play=float(q),
                    conditional=dict(zip(STATS, v.tolist(), strict=True)),
                    expected=dict(zip(STATS, (v * q).tolist(), strict=True)),
                )
                for q, v in zip(p[rows], mu, strict=True)
            ]
        )
    players = []
    for pid, team, b, c in zip(ids, a["team"][rows], *details, strict=True):
        delta = {k: c["expected"][k] - b["expected"][k] for k in STATS}
        players.append(dict(pid=str(pid), team=str(team), baseline=b, scenario=c, change=delta))
    return dict(
        event=event,
        as_of=datetime.fromtimestamp(g["cut"][game], UTC).isoformat(),
        report=h == "30",
        home=str(a["home"][rows][0]),
        away=str(a["away"][rows][0]),
        **results,
        players=sorted(players, key=lambda r: -abs(r["change"]["pts"])),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("event")
    parser.add_argument(
        "--set", dest="changes", action="append", default=[], metavar="PID=PROBABILITY"
    )
    parser.add_argument("--blind", action="store_true", help="withhold the injury report")
    args = parser.parse_args()
    try:
        changes = [(k, float(p)) for k, p in (v.split("=") for v in args.changes)]
        result = simulate(args.event, changes, "blind" if args.blind else "30")
    except ValueError as e:
        parser.error(str(e))
    print(json.dumps(result, allow_nan=False, indent=2))


if __name__ == "__main__":
    main()
