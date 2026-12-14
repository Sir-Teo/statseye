"""Score one previously issued forecast per scheduled game after results mature."""

from collections import defaultdict
from datetime import timedelta

import numpy as np

from research.arena.data import require
from research.arena.metrics import binary
from research.arena.players import rps
from research.frontier.counts import STATS5
from research.race.evaluate import facts
from research.receipt.grade import allowed
from research.redistribution.grade import tight
from research.rotation.pilot import slate
from statseye.core import instant, stamp

LEAD = timedelta(minutes=15)
METHODS = ("W11", "pregame", "confirmed")


def check(row, s, trial):
    tip = instant(s.data["starts_at"])
    cut = instant(row["cutoff"])
    finished = instant(row["finished"])
    require(
        row["model"] == trial
        and row["teams"] == s.data["participants"]
        and row["event"] == s.event_id
        and instant(row["starts"]) == tip
        and row["players"]
        and allowed(instant(row["anchor_cutoff"]), instant(row["anchor_finished"]), tip - 2 * LEAD)
        and allowed(cut, finished, tip - LEAD)
        and cut <= instant(row["source_finished"]) <= finished,
        "identity or clock drift",
    )
    for team, info in row["lineups"].items():
        require(
            team in row["teams"]
            and len(set(info["five"])) == len(info["five"]) == 5
            and cut - timedelta(seconds=150) <= instant(row["heartbeat"]) <= cut
            and cut - timedelta(minutes=45)
            <= instant(info["received"])
            <= instant(info["available"])
            <= cut
            and (
                not info["published"]
                or cut - timedelta(minutes=45)
                <= instant(info["published"])
                <= instant(info["available"])
            ),
            "invalid confirmation",
        )
    for v in row["players"].values():
        require(
            v["team"] in row["teams"] and 0 <= v["play"] <= 1 and 0 <= v["starter"] <= 1,
            "player drift",
        )
        if v["team"] not in row["lineups"]:
            require(
                v["confirmed"] == v["pregame"] and v["mass"]["confirmed"] == v["mass"]["pregame"],
                "unconfirmed change",
            )
        for k in METHODS:
            require(
                len(v[k]) == 9
                and np.isfinite(v[k]).all()
                and min(v[k]) >= 0
                and all(
                    min(v["mass"][k][stat]) >= 0 and abs(sum(v["mass"][k][stat]) - 1) < 1e-8
                    for stat in STATS5
                ),
                "invalid forecast",
            )
    require(
        all(
            v["player"] in row["players"]
            and v["stat"] in STATS5
            and v["threshold"] > 0
            and instant(v["published"]) <= cut
            and instant(v["expires"]) > finished
            for v in row["lines"]
        ),
        "invalid offer",
    )


def summarize(batch, only=False):
    players = []
    lines = []
    for row, truth in batch:
        active = set()
        for pid, v in row["players"].items():
            if only and v["team"] not in row["lineups"]:
                continue
            actual = truth.get(pid)
            require(not actual or actual["team_id"] == v["team"], "changed team")
            if actual and actual["min"] > 0:
                active.add(pid)
                y = [actual[s] for s in ("min", *STATS5)]
            else:
                y = [0] * 6
            players.append((v, y))
        for line in row["lines"]:
            pid = line["player"]
            if pid not in active or not tight(line, instant(row["starts"]) - LEAD):
                continue
            stat, k = line["stat"], line["threshold"]
            mass = row["players"][pid]["mass"]
            lines.append(
                dict(
                    y=int(truth[pid][stat] >= k),
                    midpoint=line["mid"],
                    **{n: sum(mass[n][stat][k:]) for n in METHODS},
                )
            )
    result = dict(candidates=len(players), tight=len(lines), models={})
    if players:
        y = np.array([v for _, v in players])
        active = y[:, 0] > 0
        result["active"] = int(active.sum())
        p = np.array([v["play"] for v, _ in players])
        for n in METHODS:
            minutes = np.array([v[n][0] for v, _ in players])
            item = dict(unconditional_mae=np.abs(p * minutes - y[:, 0]).mean())
            if active.any():
                item["minutes_mae"] = np.abs(minutes[active] - y[active, 0]).mean()
                item["rps"] = {
                    s: rps(
                        np.array([v["mass"][n][s] for v, _ in players])[active], y[active, j]
                    ).mean()
                    for j, s in enumerate(STATS5, 1)
                }
            result["models"][n] = item
    if lines:
        result["quotes"] = {
            n: binary(np.clip([v[n] for v in lines], 0, 1), np.array([v["y"] for v in lines]))
            for n in (*METHODS, "midpoint")
        }
    return result


def grade(view, store, at):
    schedules, labels = facts(view, at)
    groups = defaultdict(list)
    errors = {}
    batch = []
    confirmed = {}
    for event, s in schedules.items():
        if not event.startswith("002") or not slate(s):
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
            confirmed[event] = sorted(row["lineups"])
            label = labels.get(event)
            if label is None or max(label.available_at, tip + timedelta(hours=12)) > at:
                groups["pending"].append(event)
                continue
            require(label.effective_at == tip and label.available_at > tip, "result timing")
            truth = label.data["players"]
            summarize([(row, truth)])
            batch.append((row, truth))
            groups["graded"].append(event)
        except Exception as exc:
            groups["invalid"].append(event)
            errors[event] = str(exc)[:200]
    return dict(
        model=store.trial,
        at=stamp(at),
        coverage=dict(groups),
        errors=errors,
        confirmed=confirmed,
        games=len(batch),
        all_players=summarize(batch),
        confirmed_only=summarize(batch, True),
    )
