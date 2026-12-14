"""W76. A bounded, network-free paper trial on recorded same-player questions."""

import argparse
import fcntl
import json
import os
import time
import traceback
from collections import defaultdict
from contextlib import closing
from datetime import timedelta
from itertools import combinations
from math import log

import numpy as np

from research.arena.data import checksum, require
from research.edge.live import Reader
from research.race.evaluate import facts
from research.race.store import Store
from research.redistribution.grade import LEAD, check, tight
from research.redistribution.pilot import LEDGER, UNTIL
from research.rotation.pilot import slate, state
from research.visibility.ledger import ReadOnly, valid
from statseye import Scope
from statseye.copula import BinaryJoint, ranks
from statseye.core import canonical, digest, instant, stamp
from statseye.prospective import now

from .data import HERE, ROOT
from .export import ARTIFACT, FREEZE, PIN

FILE = ROOT / "dec14.sqlite"
SCOPE = Scope("basketball", "nba", "2027")
FIELDS = ("event", "starts", "teams", "cutoff", "snapshot", "watermark")
MODELS = ("independent", "rank", "shared")


def setup():
    pin = json.loads(PIN.read_text())
    require(
        pin["latest"] <= FREEZE.timestamp()
        and checksum(ARTIFACT) == pin["artifact"]
        and checksum(HERE / "pilot.md") == pin["pilot"],
        "unregistered model",
    )
    with np.load(ARTIFACT) as f:
        density = dict(f)
    require(
        set(density) == {a + "_" + b for a, b in combinations(pin["stats"], 2)}
        and all(
            v.shape == (6, 6)
            and (v > 0).all()
            and np.allclose(v.mean(0), 1)
            and np.allclose(v.mean(1), 1)
            for v in density.values()
        ),
        "invalid dependence fit",
    )
    dependencies = [HERE / name for name in ("pilot.py", "pilot.md", "export.py", "export.json")]
    dependencies.extend(
        HERE.parent / name
        for name in (
            "visibility/ledger.py",
            "redistribution/grade.py",
            "receipt/grade.py",
            "race/store.py",
            "rotation/pilot.py",
            "../src/statseye/copula.py",
        )
    )
    identity = digest(canonical([checksum(f) for f in dependencies]))
    return pin, density, identity


def tables(x, y, density):
    name = x["stat"] + "_" + y["stat"]
    a, b = x["mid"], y["mid"]

    def table(both):
        return [1 - a - b + both, b - both, a - both, both]

    both = float(a * b * (ranks(1 - a, a) @ density[name] @ ranks(1 - b, b)))
    independent = table(a * b)
    rank = table(both)
    shared = rank if name == "pts_fg3m" or name.endswith("_pra") else independent
    conflict = False
    if shared is rank:
        reverse = name == "pts_fg3m"
        first, second = (y, x) if reverse else (x, y)
        if first["threshold"] * (3 if first["stat"] == "fg3m" else 1) >= second["threshold"]:
            conflict = first["mid"] > second["mid"]
            pair = BinaryJoint.implication(first["mid"], second["mid"], repair=True)
            shared = [pair.neither, pair.right_only, pair.left_only, pair.both]
            if reverse:
                shared[1], shared[2] = shared[2], shared[1]
    forecasts = dict(independent=independent, rank=rank, shared=shared)
    require(
        all(min(v) >= 0 and abs(sum(v) - 1) < 1e-10 for v in forecasts.values()),
        "invalid joint forecast",
    )
    return dict(forecasts, conflict=conflict)


def predict(parent, pin, density):
    deadline = instant(parent["starts"]) - LEAD
    lines = sorted(
        [v for v in parent["lines"] if tight(v, deadline)],
        key=lambda v: (v["player"], pin["stats"].index(v["stat"]), v["key"]),
    )
    require(
        len(set(x["key"] for x in lines)) == len(lines)
        and all(
            instant(x["published"]) <= instant(parent["cutoff"])
            and type(x["threshold"]) is int
            and x["threshold"] > 0
            and x["player"] in parent["players"]
            for x in lines
        ),
        "invalid lines",
    )
    pairs = []
    for i, j in combinations(range(len(lines)), 2):
        a, b = lines[i], lines[j]
        if a["player"] == b["player"] and a["stat"] != b["stat"]:
            pairs.append(dict(i=i, j=j, **tables(a, b, density)))
    return lines, pairs


def issue(feed, dest, s, pin, density, clock=now):
    parent = feed.latest(s.event_id)
    if not valid(parent, s, 30, clock()):
        return False
    key = digest(canonical(parent))
    old = dest.latest(s.event_id)
    if old and old["parent"] == key:
        return False
    check(parent, s, feed.trial)
    lines, pairs = predict(parent, pin, density)
    done = clock()
    if not valid(parent, s, 30, done):
        return False
    dest.append(
        dict(
            **{k: parent[k] for k in FIELDS},
            finished=stamp(done),
            model=dest.trial,
            parent=key,
            lines=lines,
            pairs=pairs,
        )
    )
    return True


def resolve(record, parent, label):
    cases = []
    failures = []
    misses = 0
    for pair in record["pairs"]:
        a, b = [record["lines"][pair[k]] for k in ("i", "j")]
        pid = a["player"]
        v = label.data["players"].get(pid)
        if not v or v["min"] <= 0:
            misses += 1
            continue
        require(parent["players"][pid]["team"] == v["team_id"], "different team")
        stats = dict(v, pra=sum(v[s] for s in ("pts", "reb", "ast")))
        truth = 2 * int(stats[a["stat"]] >= a["threshold"]) + int(
            stats[b["stat"]] >= b["threshold"]
        )
        if any(pair[k][truth] <= 0 for k in MODELS):
            failures.append([a["key"], b["key"], truth])
            continue
        cases.append(
            {k: [-log(pair[k][truth]), (pair[k][3] - int(truth == 3)) ** 2] for k in MODELS}
        )
    return dict(
        pairs=len(cases),
        nonparticipants=misses,
        failures=failures,
        conflicts=sum(v["conflict"] for v in record["pairs"]),
        scores={k: np.mean([v[k] for v in cases], axis=0).tolist() for k in MODELS}
        if cases and not failures
        else {},
    )


def grade(games, labels, feed, dest, pin, density, at):
    coverage = defaultdict(list)
    rows = {}
    errors = {}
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
            row = dest.select(event, tip, deadline)
            if not parent or not row or row["parent"] != digest(canonical(parent)):
                coverage["missed"].append(event)
                continue
            check(parent, s, feed.trial)
            require(
                row["model"] == dest.trial
                and all(parent[k] == row[k] for k in FIELDS)
                and instant(parent["finished"]) <= instant(row["finished"]) <= deadline
                and predict(parent, pin, density) == (row["lines"], row["pairs"]),
                "replay mismatch",
            )
            if not row["pairs"]:
                coverage["empty"].append(event)
                continue
            label = labels.get(event)
            if not label or at < max(tip + timedelta(hours=12), label.available_at):
                coverage["pending"].append(event)
                continue
            require(
                label.event_id == event and label.effective_at == tip and label.available_at > tip,
                "wrong result",
            )
            item = resolve(row, parent, label)
            rows[event] = item
            if item["failures"]:
                raise ValueError("zero probability on observed combination")
            coverage["graded" if item["pairs"] else "no_minutes"].append(event)
        except Exception as exc:
            coverage["invalid"].append(event)
            errors[event] = str(exc)[:160]
    graded = [r["scores"] for r in rows.values() if r["scores"]]
    scores = (
        {k: np.mean([g[k] for g in graded], axis=0).tolist() for k in MODELS}
        if graded and not errors
        else {}
    )
    return dict(
        model=dest.trial,
        at=stamp(at),
        coverage=dict(coverage),
        events=rows,
        errors=errors,
        metrics=["log_loss", "both_brier"],
        scores=scores,
    )


def run(record=False):
    pin, density, trial = setup()
    print(trial, flush=True)
    if not record:
        return
    require(now() < UNTIL, "pilot ended")
    with (
        (ROOT / "pilot.lock").open("a") as lock,
        Reader() as db,
        closing(ReadOnly(LEDGER, pin["upstream"])) as feed,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with closing(Store(FILE, trial)) as dest:
            require(
                not dest.db.execute(
                    "SELECT 1 FROM decisions WHERE trial<>? LIMIT 1", (trial,)
                ).fetchone(),
                "trial drift",
            )
            refresh = 0
            while True:
                at = now()
                complete = at >= UNTIL
                active = 0
                status = dict(
                    at=stamp(at),
                    model=trial,
                    pid=os.getpid(),
                    until=stamp(UNTIL),
                    errors=[],
                    complete=complete,
                )
                try:
                    games, labels = facts(db.view(SCOPE), at)
                    current = [
                        s
                        for e, s in games.items()
                        if e.startswith("002") and slate(s) and s.data["status"] == "scheduled"
                    ]
                    status["scheduled"] = len(current)
                    for s in current:
                        seconds = (instant(s.data["starts_at"]) - LEAD - at).total_seconds()
                        if 0 <= seconds <= 240 and not complete:
                            active += 1
                            try:
                                issue(feed, dest, s, pin, density)
                            except Exception as exc:
                                traceback.print_exc()
                                status["errors"].append([s.event_id, str(exc)[:160]])
                    if complete or (not active and time.monotonic() >= refresh):
                        report = grade(games, labels, feed, dest, pin, density, at)
                        state(ROOT / "grade.json", report)
                        if report["errors"]:
                            status["errors"].append(["grade", report["errors"]])
                        refresh = time.monotonic() + 300
                    status["issued"] = dest.db.execute("SELECT count(*) FROM decisions").fetchone()[
                        0
                    ]
                except Exception as exc:
                    traceback.print_exc()
                    status["errors"].append(["cycle", str(exc)[:160]])
                state(ROOT / "status.json", status)
                if complete:
                    return
                time.sleep(max(0, min(1 if active else 45, (UNTIL - now()).total_seconds())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    run(parser.parse_args().record)
