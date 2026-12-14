"""Grade actual issued forecasts after the release gate. Athletic labels only."""

from collections import Counter
from datetime import UTC, datetime

import numpy as np

from research.arena.data import require
from research.calibration.props import score
from research.intermission.market import losses
from research.race.evaluate import facts
from statseye.core import canonical, digest

from .export import ARMS, STATS
from .forecast import forecast
from .inputs import Stream


def replay(rows, sources, receipt_db, models):
    stream = Stream(sources.rows)
    for row in rows:
        stream.read(receipt_db, through=row["through"])
        tracker = stream.games[row["espn"]]
        require(tracker.state(row["finished"]) == "ready", "invalid issue time")
        parent = sources.parent(tracker.game)
        require(parent is not None, "missing original pregame")
        check = forecast(tracker, parent, sources.mapping, models)
        require(
            canonical(row) == canonical(dict(check, finished=row["finished"], through=stream.seq)),
            "forecast mismatch",
        )
    return dict(games=len(rows), last_receipt=stream.seq, verified=digest(canonical(rows)))


def released(row, label, at):
    if label is None or at < max(label.available_at.timestamp(), row["tip"] + 43200):
        return None
    require(
        label.event_id == row["event"]
        and label.effective_at.timestamp() == row["tip"]
        and label.available_at.timestamp() > row["tip"],
        "wrong outcome",
    )
    actual = label.data["players"]
    require(
        {a["team_id"] for a in actual.values() if a["min"] > 0} == set(row["teams"]),
        "incomplete box",
    )
    result = {}
    for pid, p in row["people"].items():
        r = actual.get(pid)
        if not r:
            continue
        require(r["team_id"] == p["team"], "wrong player team")
        counts = {k: r[k] for k in STATS[:-1]}
        counts["pra"] = sum(counts[k] for k in ("pts", "reb", "ast"))
        require(all(x >= 0 and x == int(x) for x in counts.values()), "invalid count")
        result[pid] = {k: int(v) for k, v in counts.items()}
    return result


def summarize(rows, labels, at):
    errors = {}
    pending = []
    graded = []
    people = []
    lines = []
    skipped = Counter()
    for r in rows:
        key = r["event"]
        try:
            outcomes = released(r, labels.get(key), at)
            if outcomes is None:
                pending.append(key)
                continue
            valid = []
            for pid, truth in outcomes.items():
                masses = r["people"][pid]["mass"]
                require(all(truth[k] < len(masses[k]["role"]) for k in STATS), "out of range")
                valid.append((masses, truth))
            people.extend(valid)
            skipped["missing_box"] += len(r["people"]) - len(valid)
            for line in r["lines"]:
                if line["pid"] in outcomes:
                    lines.append((line, int(outcomes[line["pid"]]["pts"] >= line["strike"])))
                else:
                    skipped["ungraded_line"] += 1
            graded.append(key)
        except (KeyError, TypeError, ValueError) as exc:
            errors[key] = str(exc)[:100]
    sports = {}
    if people:
        for stat in STATS:
            y = np.array([y[stat] for _, y in people])
            sports[stat] = {}
            for arm in ("half", *ARMS):
                p = np.array([q[stat][arm] for q, _ in people])
                sports[stat][arm] = {k: float(v.mean()) for k, v in score(p, y).items()}
    markets = {}
    for group in ("all", "tight"):
        pairs = [(r, y) for r, y in lines if group == "all" or r["width"] <= 0.010000001]
        markets[group] = dict(n=len(pairs))
        if pairs:
            y = np.array([y for _, y in pairs])
            for arm in ("mid", "quarter", "half25", "role"):
                p = np.array([r[arm] for r, _ in pairs])
                markets[group][arm] = {k: float(v.mean()) for k, v in losses(y, p).items()}
    return dict(
        at=at,
        graded=graded,
        pending=pending,
        errors=errors,
        issued=len(rows),
        scored_players=len(people),
        skipped=dict(skipped),
        sports=sports,
        points=markets,
    )


def grade(rows, sources, t):
    _, labels = facts(sources.db.view(sources.engine.scope), datetime.fromtimestamp(t, UTC))
    return summarize(rows, labels, t)
