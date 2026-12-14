"""Matured prospective scores and weekly relearning from the exact issued vectors."""

from collections import defaultdict
from datetime import timedelta

import numpy as np

from research.arena.data import require
from research.arena.metrics import binary
from research.race.evaluate import facts, monday
from statseye.core import instant, stamp

from .project import METHODS
from .seed import Trend

START = instant("2026-12-14T05:00:00Z")
END = instant("2027-01-11T05:00:00Z")
UNTIL = END + timedelta(hours=14)
LEADS = (90, 30, 15, 5)
WINDOW = timedelta(seconds=180)


def slate(s):
    return START <= instant(s.data["starts_at"]) < END and s.event_id.startswith("002")


def allowed(cut, issued, deadline):
    return deadline - WINDOW <= cut <= issued <= deadline


def validate(row, trial, lead):
    cutoff = instant(row["cutoff"])
    deadline = instant(row["starts"]) - timedelta(minutes=lead)
    require(
        row["model"] == trial
        and row["lead"] == lead
        and row["players"]
        and row["week"] == stamp(monday(cutoff))
        and allowed(cutoff, instant(row["finished"]), deadline)
        and cutoff <= instant(row["source_finished"]) <= instant(row["finished"]),
        "trial or clock mismatch",
    )
    report = row["report"]
    if report:
        require(
            instant(report["publication"])
            <= instant(report["received"])
            <= instant(report["available"])
            <= cutoff,
            "late availability",
        )
    for v in row["players"].values():
        require(
            v["team"] in row["teams"]
            and v["p"].keys() == set(METHODS)
            and all(0 <= p <= 1 for p in v["p"].values())
            and v["conditional"] >= 0
            and v["design"][3] == v["p"]["full"],
            "invalid player row",
        )


def sample(store, schedules, labels, at, lead):
    batches = []
    coverage = defaultdict(list)
    seen = {
        r["event"]: r["starts"]
        for r in store.rows("AND issued<=? ORDER BY issued", (stamp(at),))
        if r["lead"] == lead
    }
    for event, s in schedules.items():
        if not slate(s):
            if event in seen:
                coverage["changed"].append(event)
            continue
        tip = instant(s.data["starts_at"])
        deadline = tip - timedelta(minutes=lead)
        if s.data["status"] in ("cancelled", "postponed"):
            coverage["excluded"].append(event)
            continue
        if deadline > at:
            coverage["upcoming"].append(event)
            continue
        row = store.select(event, tip, deadline)
        if row is None:
            coverage["changed" if event in seen else "missed"].append(event)
            continue
        validate(row, store.trial, lead)
        if row["teams"] != s.data["participants"]:
            coverage["changed"].append(event)
            continue
        label = labels.get(event)
        if label is None or label.available_at > at or tip + timedelta(hours=12) > at:
            coverage["pending"].append(event)
            continue
        box = label.data
        if (
            label.available_at <= deadline
            or label.effective_at != tip
            or set(box["teams"]) != set(row["teams"])
            or any(
                not any(p["team_id"] == t and p["min"] > 0 for p in box["players"].values())
                for t in row["teams"]
            )
        ):
            coverage["invalid"].append(event)
            continue
        minutes = {pid: float(box["players"].get(pid, {}).get("min", 0)) for pid in row["players"]}
        if any(
            v < 0
            or not np.isfinite(v)
            or (v > 0 and box["players"][k]["team_id"] != row["players"][k]["team"])
            for k, v in minutes.items()
        ):
            coverage["invalid"].append(event)
            continue
        coverage["graded"].append(event)
        batches.append((max(tip + timedelta(hours=12), label.available_at), row, minutes))
    coverage["removed"] = sorted(set(seen) - set(schedules))
    return sorted(batches, key=lambda b: (b[0], b[1]["event"])), dict(coverage)


def adapt(seed, batches):
    trend = Trend(seed)
    for _, row, minutes in batches:
        players = row["players"]
        ids = list(players)
        trend.update(
            ids,
            [players[p]["team"] for p in ids],
            [row["event"]] * len(ids),
            np.array([players[p]["design"] for p in ids]),
            np.array([minutes[p] > 0 for p in ids], float),
        )
    return trend


def weekly(store, view, at, seed):
    boundary = monday(at)
    games, labels = facts(view, boundary)
    batches, _ = sample(store, games, labels, boundary, 30)
    return adapt(seed, batches)


def summarize(batches):
    if not batches:
        return dict(n=0, games=0)
    cases = [
        (row["event"], v, minutes[pid])
        for _, row, minutes in batches
        for pid, v in row["players"].items()
    ]
    events, groups = np.unique([c[0] for c in cases], return_inverse=True)
    mins = np.array([c[2] for c in cases])
    y = (mins > 0).astype(float)
    duration = np.array([c[1]["conditional"] for c in cases])
    p = {k: np.array([c[1]["p"][k] for c in cases]) for k in METHODS}
    scores = {
        k: dict(**binary(v, y), minutes_mae=np.abs(duration * v - mins).mean())
        for k, v in p.items()
    }
    counts = np.bincount(groups)
    rows = {}
    draws = None
    if len(events) >= 5:
        draws = np.random.default_rng(20261214).multinomial(
            len(events), np.full(len(events), 1 / len(events)), size=4000
        )
    for k in METHODS[1:]:
        delta = (p[k] - y) ** 2 - (p["B1"] - y) ** 2
        sums = np.bincount(groups, weights=delta)
        rows[k] = dict(
            delta=delta.mean(),
            better_games=int((sums < 0).sum()),
            interval95=None
            if draws is None
            else np.quantile((draws @ sums) / (draws @ counts), [0.025, 0.975]).tolist(),
        )
    reports = [row["report"] for _, row, _ in batches if row["report"]]
    lag = [(instant(r["available"]) - instant(r["publication"])).total_seconds() for r in reports]
    return dict(
        n=len(cases),
        games=len(events),
        scores=scores,
        vs_B1=rows,
        missing_players=sum(1 for c in cases if c[1]["missing"]),
        without_report=len(events) - len(reports),
        pdf_errors=sum("pdf_error" in r for r in reports),
        median_receipt_seconds=float(np.median(lag)) if lag else None,
    )


def grade(store, view, at):
    games, labels = facts(view, at)
    table = {}
    for lead in LEADS:
        batches, coverage = sample(store, games, labels, at, lead)
        table[lead] = dict(coverage=coverage, **summarize(batches))
    return dict(at=stamp(at), model=store.trial, leads=table)
