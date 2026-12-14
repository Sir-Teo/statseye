"""Independent W17 paired ledger. No network or order access."""

import argparse
import fcntl
import json
import os
import time
import traceback
from collections import defaultdict
from contextlib import ExitStack, closing
from datetime import timedelta

import numpy as np

from research.arena.data import checksum, require
from research.arena.metrics import binary
from research.arena.players import rps
from research.edge.live import Decisions, Reader
from research.frontier.counts import STATS5
from research.race.evaluate import facts
from research.race.project import Engine
from research.race.store import Store
from research.redistribution.grade import check, tight
from research.redistribution.pilot import LEDGER as PARENT
from research.rotation.pilot import slate, state
from research.stints.pilot import UNTIL
from research.visibility import ledger
from statseye.core import canonical, digest, instant, stamp
from statseye.prospective import now

from .data import HERE, ROOT
from .export import METHODS
from .live import forecast, setup

LEDGER = ROOT / "dec14.sqlite"
LEAD = timedelta(minutes=30)
SHARED = ("event", "teams", "starts", "snapshot", "watermark", "cutoff")


def identity(a):
    require(
        json.loads((HERE / "check.json").read_text())["versions"] == a["versions"],
        "upstream change",
    )
    files = [
        "pilot.md",
        "pilot.py",
        "export.json",
        "export.py",
        "live.py",
        "check.json",
        "isolation.py",
    ]
    return digest(
        canonical(dict(upstream=ledger.identity(a), files={k: checksum(HERE / k) for k in files}))
    )


def verify_parent(row, parent, s, source_model, trial):
    check(parent, s, trial)
    require(
        row
        and row["model"] == source_model
        and digest(canonical(row)) == parent["source"]
        and all(row[k] == parent[k] for k in SHARED)
        and instant(row["finished"]) <= instant(parent["finished"]),
        "unpaired source",
    )


def verify(record, parent, trial, deadline):
    require(
        record["model"] == trial
        and record["parent"] == digest(canonical(parent))
        and all(record[k] == parent[k] for k in SHARED)
        and instant(parent["finished"]) <= instant(record["finished"]) <= deadline
        and record["players"].keys() == parent["players"].keys(),
        "unpaired decision",
    )
    for pid, p in record["players"].items():
        require(p["team"] == parent["players"][pid]["team"], "wrong roster")
        for name in METHODS:
            for stat in STATS5:
                v = np.asarray(p["mass"][name][stat])
                require(
                    v.ndim == 1 and len(v) > 0 and v.min() >= 0 and abs(v.sum() - 1) < 1e-9,
                    "bad probability",
                )


def issue(db, engine, a, src, feed, dest, s, clock=now):
    parent = feed.latest(s.event_id)
    if not ledger.valid(parent, s, 30, clock()):
        return False
    key = digest(canonical(parent))
    old = dest.latest(s.event_id)
    if old and old["parent"] == key:
        return False
    require(
        src.trial == a["versions"]["source"] and feed.trial == a["versions"]["W11"],
        "trial mismatch",
    )
    row = next(src.rows("AND hash=?", (parent["source"],)), None)
    verify_parent(row, parent, s, engine.model, feed.trial)
    players = forecast(db, engine, a, row, parent)
    done = clock()
    if not ledger.valid(parent, s, 30, done):
        return False
    entry = dict(
        **{k: row[k] for k in SHARED},
        finished=stamp(done),
        model=dest.trial,
        parent=key,
        players=players,
        lines=[],
    )
    verify(entry, parent, dest.trial, instant(row["starts"]) - LEAD)
    dest.append(entry)
    return True


def summarize(batch):
    athletes = []
    quotes = []
    for record, parent, label in batch:
        deadline = instant(record["starts"]) - LEAD
        active = {}
        for k, v in record["players"].items():
            actual = label.data["players"].get(k)
            if not actual or actual["min"] <= 0:
                continue
            require(actual["team_id"] == v["team"], "outcome team")
            y = dict(actual, pra=sum(actual[s] for s in ("pts", "reb", "ast")))
            athletes.append((v["mass"], y))
            active[k] = y
        for line in parent["lines"]:
            key = line["player"]
            if key in active and tight(line, deadline):
                stat = line["stat"]
                strike = line["threshold"]
                mass = record["players"][key]["mass"]
                quotes.append(
                    dict(
                        midpoint=line["mid"],
                        outcome=active[key][stat] >= strike,
                        **{k: sum(mass[k][stat][strike:]) for k in METHODS},
                    )
                )
    result = dict(games=len(batch), appearances=len(athletes), tight=len(quotes))
    if athletes:
        result["rps"] = {
            name: {
                stat: float(
                    rps(
                        np.array([m[name][stat] for m, _ in athletes]),
                        np.array([y[stat] for _, y in athletes]),
                    ).mean()
                )
                for stat in STATS5
            }
            for name in METHODS
        }
    if quotes:
        y = np.array([q["outcome"] for q in quotes])
        result["brier"] = {
            k: float(binary(np.clip([q[k] for q in quotes], 0, 1), y)["brier"])
            for k in (*METHODS, "midpoint")
        }
    return result


def grade(schedules, labels, src, feed, dest, at, source_model):
    batch = []
    groups = defaultdict(list)
    errors = {}
    for event, s in schedules.items():
        if not slate(s) or not event.startswith("002"):
            continue
        tip = instant(s.data["starts_at"])
        deadline = tip - LEAD
        if at <= deadline:
            groups["upcoming"].append(event)
            continue
        try:
            row, parent, record = (
                store.select(event, tip, deadline) for store in (src, feed, dest)
            )
            if (
                not row
                or not parent
                or not record
                or parent["source"] != digest(canonical(row))
                or record["parent"] != digest(canonical(parent))
            ):
                groups["missed"].append(event)
                continue
            verify_parent(row, parent, s, source_model, feed.trial)
            verify(record, parent, dest.trial, deadline)
            label = labels.get(event)
            if not label or at < max(tip + timedelta(hours=12), label.available_at):
                groups["pending"].append(event)
                continue
            require(
                label.effective_at == tip and label.available_at > tip and label.event_id == event,
                "result identity",
            )
            item = (record, parent, label)
            summarize([item])
            batch.append(item)
            groups["graded"].append(event)
        except Exception as exc:
            errors[event] = str(exc)[:160]
            groups["invalid"].append(event)
    return dict(
        model=dest.trial, at=stamp(at), coverage=dict(groups), errors=errors, **summarize(batch)
    )


def cycle(db, engine, a, src, feed, dest, refresh):
    at = now()
    games, labels = facts(db.view(engine.scope), at)
    slate_games = [
        s
        for s in games.values()
        if s.event_id.startswith("002") and slate(s) and s.data["status"] == "scheduled"
    ]
    errors = []
    busy = 0
    for s in slate_games:
        seconds = (instant(s.data["starts_at"]) - LEAD - at).total_seconds()
        if 0 <= seconds <= 240:
            busy += 1
            if seconds <= 180:
                try:
                    issue(db, engine, a, src, feed, dest, s)
                except Exception as exc:
                    traceback.print_exc()
                    errors.append([s.event_id, str(exc)[:160]])
    if not busy and time.monotonic() >= refresh:
        report = grade(games, labels, src, feed, dest, at, engine.model)
        state(ROOT / "grade.json", report)
        if report["errors"]:
            errors.append(["grade", report["errors"]])
        refresh = time.monotonic() + 300
    issued = dest.db.execute(
        "SELECT count(*) FROM decisions WHERE trial=?", (dest.trial,)
    ).fetchone()[0]
    return dict(scheduled=len(slate_games), active=busy, errors=errors, issued=issued), refresh


def run(write):
    engine = Engine()
    with ExitStack() as stack:
        db = stack.enter_context(Reader())
        a = setup(db, engine)
        model = identity(a)
        src = stack.enter_context(closing(Decisions(a["versions"]["source"])))
        feed = stack.enter_context(closing(ledger.ReadOnly(PARENT, a["versions"]["W11"])))
        print(model, a["versions"], flush=True)
        if not write:
            return
        require(now() < UNTIL, "closed pilot")
        lock = stack.enter_context((ROOT / "pilot.lock").open("a"))
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        dest = stack.enter_context(closing(Store(LEDGER, model)))
        require(
            not dest.db.execute(
                "SELECT 1 FROM decisions WHERE trial<>? LIMIT 1", (model,)
            ).fetchone(),
            "trial drift",
        )
        refresh = 0
        while now() < UNTIL:
            try:
                status, refresh = cycle(db, engine, a, src, feed, dest, refresh)
            except Exception as exc:
                traceback.print_exc()
                status = dict(active=1, errors=[["cycle", str(exc)[:160]]])
            state(
                ROOT / "status.json",
                dict(status, at=stamp(now()), model=model, pid=os.getpid(), until=stamp(UNTIL)),
            )
            time.sleep(max(0, min(1 if status["active"] else 45, (UNTIL - now()).total_seconds())))
        schedules, labels = facts(db.view(engine.scope), now())
        state(ROOT / "grade.json", grade(schedules, labels, src, feed, dest, now(), engine.model))
        state(ROOT / "status.json", dict(status, at=stamp(now()), model=model, completed=True))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    run(parser.parse_args().record)
