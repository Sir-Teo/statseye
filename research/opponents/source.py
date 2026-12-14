"""Matched opponents and teammate selections fixed before the rest of the game."""

import json
from collections import defaultdict
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.pairs import grade
from research.reconcile import source, transfer
from research.workload.calendar import panel

HERE = Path(__file__).parent
ROOT = Path(".data/opponents")
PLAN = "20f02d4867357ec16df5ebf4c65d0aa7eba69efe6e6833221d6862772c119663"
PANELS = (*source.PANELS, "earlier_team", "recent_team", "extra")


def leaders(event, teams, who, minutes, teammates):
    require(np.isfinite(minutes).all() and (minutes >= 0).all(), "bad playing time")
    games = defaultdict(lambda: defaultdict(list))
    for i, (game, club) in enumerate(zip(event, teams, strict=True)):
        games[game][club].append(i)
    selected = []
    for groups in games.values():
        require(1 <= len(groups) <= 2, "invalid teams")
        players = []
        for club in sorted(groups):
            rows = groups[club]
            require(len(set(who[rows])) == len(rows) and len(rows) >= 2, "invalid roster")
            best = sorted(rows, key=lambda i: (-minutes[i], who[i]))[:2]
            players.append(best[0])
            if teammates:
                selected.append(best)
        if not teammates and len(players) == 2:
            selected.append(players)
    return np.array(selected, dtype=int)


def inputs(name):
    require(name in PANELS and checksum(HERE / "plan.md") == PLAN, "unknown panel or protocol")
    tag = name.removesuffix("_team")
    if name == "extra":
        pin = json.loads((grade.HERE / "extra.json").read_text())
        require(
            pin["fixtures"] == checksum(grade.INPUT / "fixtures.json")
            and pin["file"] == checksum(grade.ROOT / "extra.npz"),
            "changed fixtures",
        )
        raw = transfer.observations()
        d = {k: v[raw["test"]] for k, v in raw.items()}
        with np.load(grade.ROOT / "extra.npz") as cache:
            f = dict(cache)
    else:
        d, f, _ = source.load(tag)
    if tag in ("recent", "earlier"):
        q, _, test = panel(tag)
        for k, j in (("index", "index"), ("event", "event"), ("who", "pid"), ("cut", "at")):
            np.testing.assert_array_equal(d[k], q[j][test])
        ix = leaders(d["event"], q["team"][test], d["who"], q["minutes"][test], tag != name)
    else:
        ix = np.arange(len(d["a"])).reshape(-1, 2)
        require(len(set(d["event"])) == len(ix), "duplicate fixture")
    i, j = ix.T
    for k in ("cut", "ready", "event", "first", "year"):
        if k in d:
            np.testing.assert_array_equal(d[k][i], d[k][j])
    if "opponent" in d:
        np.testing.assert_array_equal(d["who"][ix], d["opponent"][ix[:, ::-1]])
    require((d["who"][i] != d["who"][j]).all(), "self-opponent")
    frame = {k: d[k][i] for k in ("cut", "ready", "event", "first", "year", "league") if k in d}
    for k in ("a", "b"):
        frame[k] = d[k][ix]
    frame["unpaired"] = sorted(set(d["event"]) - set(frame["event"]))
    return frame, {k: v[ix] for k, v in f.items() if k in ("a", "curve", "lag_a", "lag_curve")}
