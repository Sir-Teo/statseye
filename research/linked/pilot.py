"""W89. Offline sidecar for one slate. Never writes to the source ledger."""

import argparse
import fcntl
import json
import os
import time
import traceback
from collections import defaultdict
from contextlib import closing
from datetime import timedelta
from math import log
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.edge.live import Reader
from research.joint import pilot as w76
from research.race.evaluate import facts
from research.race.store import Store
from research.redistribution.grade import LEAD, check, tight
from research.redistribution.pilot import LEDGER, UNTIL
from research.rotation.pilot import slate, state
from research.visibility.ledger import ReadOnly, valid
from statseye import events
from statseye.core import canonical, digest, instant, stamp
from statseye.prospective import now

from .data import HERE, ROOT
from .space import vector

MODELS = ("base", "feasible", "tree")
FILE = ROOT / "dec14.sqlite"


def setup():
    pin, tables, parent = w76.setup()
    files = [HERE / k for k in ("pilot.md", "pilot.py", "space.py", "replication.json", "data.py")]
    files.extend(
        [
            Path(events.__file__),
            HERE.parent / "edge/live.py",
            HERE.parent / "race/evaluate.py",
            HERE.parent / "redistribution/pilot.py",
        ]
    )
    key = digest(canonical([parent, *[checksum(p) for p in files]]))
    return pin, tables, key


def predict(parent, pin, tables):
    cut = instant(parent["cutoff"])
    deadline = instant(parent["starts"]) - LEAD
    best = {}
    seen = set()
    for v in parent["lines"]:
        if not tight(v, deadline):
            continue
        require(
            v["key"] not in seen
            and instant(v["published"]) <= cut
            and v["player"] in parent["players"]
            and type(v["threshold"]) is int
            and v["stat"] in pin["stats"],
            "invalid quote",
        )
        seen.add(v["key"])
        key = (v["player"], pin["stats"].index(v["stat"]))
        rank = (round(abs(v["mid"] - 0.5), 10), v["threshold"], v["key"])
        if key not in best or rank < best[key][0]:
            best[key] = (rank, v)
    lines = [best[k][1] for k in sorted(best)]
    groups = defaultdict(list)
    for j, v in enumerate(lines):
        groups[v["player"]].append(j)
    rows = []
    for pid, ix in groups.items():
        if len(ix) < 2:
            continue
        questions = [lines[j] for j in ix]
        models, _ = vector(
            [v["stat"] for v in questions],
            [v["threshold"] for v in questions],
            np.array([v["mid"] for v in questions]),
            tables,
        )
        rows.append(dict(player=pid, ix=ix, **{k: v.mass.tolist() for k, v in models.items()}))
    return lines, rows


def issue(feed, dest, s, pin, tables, clock=now):
    parent = feed.latest(s.event_id)
    if not valid(parent, s, 30, clock()):
        return False
    key = digest(canonical(parent))
    old = dest.latest(s.event_id)
    if old and old["parent"] == key:
        return False
    check(parent, s, feed.trial)
    lines, rows = predict(parent, pin, tables)
    done = clock()
    if not valid(parent, s, 30, done):
        return False
    dest.append(
        dict(
            **{k: parent[k] for k in w76.FIELDS},
            finished=stamp(done),
            parent=key,
            model=dest.trial,
            lines=lines,
            vectors=rows,
        )
    )
    return True


def resolve(item, parent, label):
    losses = []
    for v in item["vectors"]:
        pid = v["player"]
        player = label.data["players"].get(pid)
        if not player or player["min"] <= 0:
            continue
        require(player["team_id"] == parent["players"][pid]["team"], "team mismatch")
        stats = dict(player, pra=sum(player[k] for k in ("pts", "reb", "ast")))
        lines = [item["lines"][i] for i in v["ix"]]
        index = sum(
            int(stats[line["stat"]] >= line["threshold"]) << j for j, line in enumerate(lines)
        )
        require(all(v[k][index] > 0 for k in MODELS), "impossible realized outcome")
        losses.append({k: -log(v[k][index]) for k in MODELS})
    return losses


def grade(games, labels, feed, dest, pin, tables, at):
    coverage = defaultdict(list)
    errors = {}
    results = {}
    losses = []
    for event, s in games.items():
        if not event.startswith("002") or not slate(s):
            continue
        tip = instant(s.data["starts_at"])
        deadline = tip - LEAD
        if at <= deadline:
            coverage["upcoming"].append(event)
            continue
        try:
            parent = feed.select(event, tip, deadline)
            item = dest.select(event, tip, deadline)
            if not parent or not item or item["parent"] != digest(canonical(parent)):
                coverage["missed"].append(event)
                continue
            check(parent, s, feed.trial)
            require(
                item["model"] == dest.trial
                and all(item[k] == parent[k] for k in w76.FIELDS)
                and instant(parent["finished"]) <= instant(item["finished"]) <= deadline
                and predict(parent, pin, tables) == (item["lines"], item["vectors"]),
                "prediction drift",
            )
            if not item["vectors"]:
                coverage["empty"].append(event)
                continue
            label = labels.get(event)
            if not label or at < max(tip + timedelta(hours=12), label.available_at):
                coverage["pending"].append(event)
                continue
            require(
                label.event_id == event and label.effective_at == tip and label.available_at > tip,
                "wrong label",
            )
            rows = resolve(item, parent, label)
            losses.extend(rows)
            results[event] = dict(losses=rows, skipped=len(item["vectors"]) - len(rows))
            coverage["graded" if rows else "no_minutes"].append(event)
        except Exception as exc:
            errors[event] = str(exc)[:180]
            coverage["invalid"].append(event)
    scores = (
        {k: sum(v[k] for v in losses) / len(losses) for k in MODELS}
        if losses and not errors
        else {}
    )
    return dict(
        at=stamp(at),
        model=dest.trial,
        coverage=dict(coverage),
        errors=errors,
        events=results,
        graded=len(losses),
        log_loss=scores,
    )


def run(record):
    pin, tables, key = setup()
    print(key, flush=True)
    if not record:
        return
    registered = json.loads((HERE / "pilot.json").read_text())
    require(
        registered == dict(model=key, until=stamp(UNTIL)) and now() < UNTIL,
        "unregistered or expired",
    )
    ROOT.mkdir(exist_ok=True, parents=True)
    with (
        (ROOT / "pilot.lock").open("a") as lock,
        Reader() as db,
        closing(ReadOnly(LEDGER, pin["upstream"])) as feed,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with closing(Store(FILE, key)) as dest:
            require(
                dest.db.execute("SELECT 1 FROM decisions WHERE trial<>? LIMIT 1", (key,)).fetchone()
                is None,
                "unexpected decisions",
            )
            refresh = 0
            while True:
                at = now()
                complete = at >= UNTIL
                active = False
                status = dict(
                    at=stamp(at), pid=os.getpid(), complete=complete, errors=[], **registered
                )
                try:
                    games, labels = facts(db.view(w76.SCOPE), at)
                    current = [
                        s
                        for k, s in games.items()
                        if k.startswith("002") and slate(s) and s.data["status"] == "scheduled"
                    ]
                    status["scheduled"] = len(current)
                    for s in current:
                        seconds = (instant(s.data["starts_at"]) - LEAD - at).total_seconds()
                        if not complete and 0 <= seconds <= 240:
                            active = True
                            try:
                                issue(feed, dest, s, pin, tables)
                            except Exception as exc:
                                status["errors"].append([s.event_id, str(exc)[:180]])
                                traceback.print_exc()
                    if complete or (not active and time.monotonic() >= refresh):
                        report = grade(games, labels, feed, dest, pin, tables, at)
                        state(ROOT / "grade.json", report)
                        if report["errors"]:
                            status["errors"].append(["grade", report["errors"]])
                        refresh = time.monotonic() + 300
                    status["issued"] = dest.db.execute("SELECT count(*) FROM decisions").fetchone()[
                        0
                    ]
                except Exception as exc:
                    status["errors"].append(["cycle", str(exc)[:180]])
                    traceback.print_exc()
                state(ROOT / "status.json", status)
                if complete:
                    break
                time.sleep(max(0, min(1 if active else 45, (UNTIL - now()).total_seconds())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    run(parser.parse_args().record)
