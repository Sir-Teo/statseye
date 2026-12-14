"""Bounded W121 measurement. Local, read-only parents, append-only forecasts."""

import argparse
import fcntl
import json
import os
import time
import traceback
from collections import Counter, defaultdict
from contextlib import ExitStack, closing
from datetime import timedelta

import numpy as np

from research.arena.data import checksum, require
from research.edge.live import Decisions, Reader
from research.matchups import pilot as w19
from research.possessions.pilot import LEAD, SHARED, UNTIL
from research.race.evaluate import facts
from research.race.project import Engine
from research.race.store import Store
from research.rotation.pilot import slate, state
from research.visibility.ledger import ReadOnly, valid
from statseye.core import canonical, digest, instant, stamp
from statseye.prospective import now

from .export import FILE, HERE, ROOT
from .project import identity, load, project, receipts, targets

LEDGER = ROOT / "dec14.sqlite"
NAMES = ("initial", "price", "sports")


def chain(stores, s, model, deadline):
    trail = w19.chain(stores[:3], s, model, deadline)
    if trail is None:
        return None
    _, early, base = trail
    parent = stores[3].select(s.event_id, instant(s.data["starts_at"]), deadline)
    if not parent or parent["parent"] != digest(canonical(base)):
        return None
    w19.verify(parent, base, stores[3].trial, deadline)
    return early, parent


def verify(row, parent, model, deadline):
    require(
        row["model"] == model
        and row["parent"] == digest(canonical(parent))
        and all(row[k] == parent[k] for k in SHARED)
        and instant(parent["finished"]) <= instant(row["finished"]) <= deadline,
        "invalid W121 chain",
    )


def issue(stores, dest, s, model, pin, clock=now):
    deadline = instant(s.data["starts_at"]) - LEAD
    pair = chain(stores, s, model, deadline)
    if not pair:
        return False
    early, parent = pair
    if not valid(parent, s, 30, clock()):
        return False
    key = digest(canonical(parent))
    prior = dest.latest(s.event_id)
    if prior and prior["parent"] == key:
        return False
    predictions = project(pin, early, parent, deadline)
    done = clock()
    if not valid(parent, s, 30, done):
        return False
    row = dict(
        **{k: parent[k] for k in SHARED},
        model=dest.trial,
        finished=stamp(done),
        parent=key,
        predictions=predictions,
        lines=[],
    )
    verify(row, parent, dest.trial, deadline)
    dest.append(row)
    return True


def summarize(pairs):
    status = Counter()
    total = 0
    results = {}
    for p, y in pairs:
        require([r["key"] for r in p] == [r["key"] for r in y], "unpaired targets")
        status.update(r["status"] for r in y)
        total += len(y)
    for rule in ("exact", "flat"):
        samples = []
        for p, y in pairs:
            game = []
            for pred, target in zip(p, y, strict=True):
                v = target["target"]
                if v is None:
                    if rule == "exact":
                        continue
                    v = pred["initial"]
                game.append([(pred[k] - v) ** 2 for k in NAMES])
            if game:
                samples.append(np.array(game))
        if samples:
            values = np.concatenate(samples)
            results[rule] = dict(
                n=len(values),
                games=len(samples),
                mse=dict(zip(NAMES, values.mean(0).tolist(), strict=True)),
                equal_game=dict(
                    zip(NAMES, np.mean([g.mean(0) for g in samples], axis=0).tolist(), strict=True)
                ),
            )
    return dict(issued=total, status=dict(status), scores=results)


def grade(db, engine, pin, stores, dest, schedules, at):
    coverage = defaultdict(list)
    errors = {}
    pairs = []
    details = {}
    for s in schedules:
        event = s.event_id
        tip = instant(s.data["starts_at"])
        deadline = tip - LEAD
        target = deadline + timedelta(minutes=5)
        if at <= deadline:
            coverage["upcoming"].append(event)
            continue
        try:
            pair = chain(stores, s, engine.model, deadline)
            row = dest.select(event, tip, deadline)
            if not pair or not row or row["parent"] != digest(canonical(pair[1])):
                coverage["missed"].append(event)
                continue
            early, parent = pair
            verify(row, parent, dest.trial, deadline)
            p = row["predictions"]
            require(
                canonical(p) == canonical(project(pin, early, parent, deadline)), "prediction drift"
            )
            if not p:
                coverage["empty"].append(event)
                continue
            if at < target + timedelta(seconds=90):
                coverage["pending"].append(event)
                continue
            books = receipts(db, engine.scope, event, target, at)
            y = targets(p, books)
            details[event] = dict(
                decision=digest(canonical(row)),
                books={k: v[0] for k, v in books.items()},
                targets=y,
            )
            pairs.append((p, y))
            coverage["graded"].append(event)
        except Exception as exc:
            errors[event] = str(exc)[:240]
            coverage["invalid"].append(event)
    return dict(
        model=dest.trial,
        at=stamp(at),
        coverage=dict(coverage),
        errors=errors,
        details=details,
        summary=None if errors else summarize(pairs),
    )


def cycle(db, engine, pin, stores, dest, refresh, at):
    games, _ = facts(db.view(engine.scope), at)
    selected = [s for s in games.values() if s.event_id.startswith("002") and slate(s)]
    active = 0
    errors = []
    for s in selected:
        remaining = (instant(s.data["starts_at"]) - LEAD - at).total_seconds()
        if s.data["status"] == "scheduled" and 0 <= remaining <= 240:
            active += 1
            if remaining <= 180:
                try:
                    issue(stores, dest, s, engine.model, pin)
                except Exception as exc:
                    traceback.print_exc()
                    errors.append([s.event_id, str(exc)[:160]])
    if not active and time.monotonic() >= refresh:
        report = grade(db, engine, pin, stores, dest, selected, at)
        state(ROOT / "grade.json", report)
        if report["errors"]:
            errors.append(["grade", report["errors"]])
        refresh = time.monotonic() + 240
    count = dest.db.execute(
        "SELECT count(*) FROM decisions WHERE trial=?", (dest.trial,)
    ).fetchone()[0]
    return dict(slate=len(selected), active=active, errors=errors, issued=count), refresh


def run(write):
    pin = load()
    engine = Engine()
    with ExitStack() as stack:
        db = stack.enter_context(Reader())
        a = w19.setup(db, engine)
        upstream = w19.identity(a)
        check = json.loads((HERE / "check.json").read_text())
        require(
            check["parent"] == upstream and check["export"] == checksum(FILE), "W121 input change"
        )
        model = identity(upstream)
        sources = (
            Decisions(a["versions"]["source"]),
            ReadOnly(w19.previous.PARENT, a["versions"]["W11"]),
            ReadOnly(w19.previous.LEDGER, a["parent"]),
            ReadOnly(w19.LEDGER, upstream),
        )
        stores = tuple(stack.enter_context(closing(s)) for s in sources)
        print(model, upstream, flush=True)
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
        while True:
            at = now()
            done = at >= UNTIL
            try:
                status, refresh = cycle(db, engine, pin, stores, dest, 0 if done else refresh, at)
            except Exception as exc:
                traceback.print_exc()
                status = dict(active=1, errors=[["cycle", str(exc)[:160]]])
            state(
                ROOT / "status.json",
                dict(
                    status,
                    at=stamp(now()),
                    model=model,
                    pid=os.getpid(),
                    until=stamp(UNTIL),
                    complete=done,
                ),
            )
            if done:
                return
            time.sleep(max(0, min(1 if status["active"] else 45, (UNTIL - now()).total_seconds())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    run(parser.parse_args().record)
