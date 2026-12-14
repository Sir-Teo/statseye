"""Paired grading of one precommitted roster per game after the release deadline."""

from collections import defaultdict
from datetime import timedelta

import numpy as np

from research.arena.data import require
from research.arena.metrics import binary
from research.arena.players import rps
from research.frontier.counts import STATS5
from research.race.evaluate import facts
from research.receipt.grade import allowed
from research.rotation.pilot import slate
from statseye.core import instant, stamp

from .live import box

METHODS = ("W4", "pairs")
COLS = [0, 6, 7, 8]
LEAD = timedelta(minutes=30)


def check(row, s, trial):
    tip = instant(s.data["starts_at"])
    require(
        row["model"] == trial
        and row["teams"] == s.data["participants"]
        and row["event"] == s.event_id
        and instant(row["starts"]) == tip
        and row["players"]
        and allowed(instant(row["cutoff"]), instant(row["finished"]), tip - LEAD)
        and instant(row["cutoff"]) <= instant(row["receipt_finished"]) <= instant(row["finished"]),
        "identity or clock drift",
    )
    for v in row["players"].values():
        require(v["team"] in row["teams"] and 0 <= v["play"] <= 1, "player drift")
        for key in METHODS:
            require(
                len(v[key]) == 9
                and np.isfinite(v[key]).all()
                and min(v[key]) >= 0
                and all(
                    min(v["mass"][key][stat]) >= 0 and abs(sum(v["mass"][key][stat]) - 1) < 1e-8
                    for stat in STATS5
                ),
                "distribution drift",
            )


def tight(line, deadline):
    return (
        0 <= line["width"] <= 0.01 + 1e-10
        and 0 < line["mid"] < 1
        and (0 <= (deadline - instant(line["published"])).total_seconds() <= 120)
        and deadline < instant(line["expires"])
    )


def summarize(batch):
    players = []
    lines = []
    for row, truth in batch:
        actual = {}
        for pid, r in row["players"].items():
            values = truth[r["team"]].get(pid, [0.0] * 9)
            require(
                values[0] > 0 or not any(pid in team for team in truth.values()), "changed team"
            )
            actual[pid] = values
            players.append((r, values))
        for line in row["lines"]:
            if not tight(line, instant(row["starts"]) - LEAD):
                continue
            pid = line["player"]
            if actual[pid][0] <= 0:
                continue
            stat, k = line["stat"], line["threshold"]
            mass = row["players"][pid]["mass"]
            lines.append(
                dict(
                    midpoint=line["mid"],
                    y=int(actual[pid][1 + STATS5.index(stat)] >= k),
                    **{name: sum(mass[name][stat][k:]) for name in METHODS},
                )
            )
    if not players:
        return dict(games=0, candidates=0)
    y = np.array([v for _, v in players])
    active = y[:, 0] > 0
    result = dict(
        games=len(batch),
        candidates=len(players),
        active=int(active.sum()),
        tight=len(lines),
        models={},
    )
    if active.any():
        for name in METHODS:
            p = np.array([r["play"] for r, _ in players])
            means = np.array([r[name] for r, _ in players])
            score = []
            for j, s in enumerate(STATS5, 1):
                mass = np.array([r["mass"][name][s] for r, _ in players])
                score.append(rps(mass[active], y[active, j]).mean())
            result["models"][name] = dict(
                rps=dict(zip(STATS5, score, strict=True)),
                mae=np.abs(means[active] - y[active]).mean(0).tolist(),
                unconditional=np.abs(means[:, COLS] * p[:, None] - y[:, COLS]).mean(0).tolist(),
            )
    if lines:
        result["quotes"] = {
            name: binary(np.clip([r[name] for r in lines], 0, 1), np.array([r["y"] for r in lines]))
            for name in (*METHODS, "midpoint")
        }
    return result


def grade(view, store, at):
    schedules, labels = facts(view, at)
    groups = defaultdict(list)
    errors = {}
    batch = []
    for event, s in schedules.items():
        if not slate(s):
            if store.latest(event):
                groups["excluded"].append(event)
            continue
        tip = instant(s.data["starts_at"])
        if tip - LEAD > at:
            groups["upcoming"].append(event)
            continue
        row = store.select(event, tip, tip - LEAD)
        if not row:
            groups["changed" if store.latest(event) else "missed"].append(event)
            continue
        try:
            check(row, s, store.trial)
            label = labels.get(event)
            if label is None or max(label.available_at, tip + timedelta(hours=12)) > at:
                groups["pending"].append(event)
                continue
            require(label.effective_at == tip and label.available_at > tip, "result timing")
            truth = box(view, s, label)
            summarize([(row, truth)])
            batch.append((row, truth))
            groups["graded"].append(event)
        except Exception as exc:
            groups["invalid"].append(event)
            errors[event] = str(exc)[:200]
    return dict(
        model=store.trial, at=stamp(at), coverage=dict(groups), errors=errors, **summarize(batch)
    )
