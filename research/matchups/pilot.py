"""Bounded W19 paper comparison. Read prior ledgers and append only new decisions."""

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
from research.arena.players import rps
from research.edge.live import Decisions, Reader
from research.frontier.counts import STATS5
from research.possessions import pilot as previous
from research.possessions.pilot import LEAD, SHARED, UNTIL
from research.race.evaluate import facts
from research.race.project import Engine
from research.race.store import Store
from research.redistribution.grade import tight
from research.rotation.pilot import slate, state
from research.visibility import ledger
from statseye.core import canonical, digest, instant, stamp
from statseye.prospective import now

from .live import forecast, setup
from .state import HERE, ROOT

LEDGER = ROOT / "dec14.sqlite"


def identity(a):
    require(a["parent"] == json.loads((HERE / "check.json").read_text())["parent"], "W17 drift")
    files = (
        "pilot.md",
        "pilot.py",
        "live.py",
        "replay.py",
        "state.py",
        "export.py",
        "export.json",
        "check.json",
    )
    return digest(canonical(dict(parent=a["parent"], files={k: checksum(HERE / k) for k in files})))


def verify(item, parent, trial, deadline):
    require(
        item["model"] == trial
        and item["parent"] == digest(canonical(parent))
        and all(item[k] == parent[k] for k in SHARED)
        and instant(parent["finished"]) <= instant(item["finished"]) <= deadline
        and item["players"].keys() == parent["players"].keys(),
        "unpaired W19 decision",
    )
    for pid, p in item["players"].items():
        ref = parent["players"][pid]
        require(p["team"] == ref["team"], "wrong team")
        for stat in STATS5:
            v = np.asarray(p["mass"][stat])
            require(
                v.shape == (len(ref["mass"]["full"][stat]),)
                and np.all(v >= 0)
                and abs(v.sum() - 1) < 1e-9,
                "invalid mass",
            )


def chain(stores, s, model, deadline):
    src, early, base = stores
    row, prev, parent = (
        store.select(s.event_id, instant(s.data["starts_at"]), deadline) for store in stores
    )
    if (
        not row
        or not prev
        or not parent
        or prev["source"] != digest(canonical(row))
        or parent["parent"] != digest(canonical(prev))
    ):
        return None
    previous.verify_parent(row, prev, s, model, early.trial)
    previous.verify(parent, prev, base.trial, deadline)
    return row, prev, parent


def issue(db, engine, a, stores, dest, s, clock=now):
    deadline = instant(s.data["starts_at"]) - LEAD
    records = chain(stores, s, engine.model, deadline)
    if records is None:
        return False
    row, prev, parent = records
    if not ledger.valid(parent, s, 30, clock()):
        return False
    key = digest(canonical(parent))
    old = dest.latest(s.event_id)
    if old and old["parent"] == key:
        return False
    players = forecast(db, engine, a, row, prev, parent)
    done = clock()
    if not ledger.valid(parent, s, 30, done):
        return False
    item = dict(
        **{k: parent[k] for k in SHARED},
        finished=stamp(done),
        model=dest.trial,
        parent=key,
        players=players,
        lines=[],
    )
    verify(item, parent, dest.trial, deadline)
    dest.append(item)
    return True


def scores(item, parent, prev, label, deadline):
    outcomes = label.data["players"]
    require(
        {p["team_id"] for p in outcomes.values() if p["min"] > 0} == set(parent["teams"]),
        "incomplete box",
    )
    rows = []
    quotes = []
    for pid, p in item["players"].items():
        y = outcomes.get(pid)
        if not y or y["min"] <= 0:
            continue
        require(p["team"] == y["team_id"], "wrong box team")
        y = dict(y, pra=sum(y[k] for k in ("pts", "reb", "ast")))
        mass = (parent["players"][pid]["mass"]["full"], p["mass"])
        rows.append(
            [[float(rps(np.array([v[k]]), np.array([y[k]]))[0]) for k in STATS5] for v in mass]
        )
        for line in prev["lines"]:
            if line["player"] != pid or not tight(line, deadline):
                continue
            stat, strike = line["stat"], line["threshold"]
            require(isinstance(strike, int) and strike > 0, "invalid strike")
            probs = np.array([sum(v[stat][strike:]) for v in mass] + [line["mid"]])
            quotes.append((probs - int(y[stat] >= strike)) ** 2)
    require(rows, "no matched players")
    return rows, quotes


def grade(games, labels, stores, dest, at, model):
    groups = defaultdict(list)
    errors = {}
    appearances = []
    quotes = []
    for k, s in games.items():
        if not k.startswith("002") or not slate(s):
            continue
        tip = instant(s.data["starts_at"])
        deadline = tip - LEAD
        if at <= deadline:
            groups["upcoming"].append(k)
            continue
        try:
            records = chain(stores, s, model, deadline)
            item = dest.select(k, tip, deadline)
            if records is None or not item or item["parent"] != digest(canonical(records[-1])):
                groups["missed"].append(k)
                continue
            _, prev, parent = records
            verify(item, parent, dest.trial, deadline)
            label = labels.get(k)
            if label is None or at < max(tip + timedelta(hours=12), label.available_at):
                groups["pending"].append(k)
                continue
            require(
                label.effective_at == tip and label.available_at > tip and label.event_id == k,
                "wrong outcome",
            )
            rows, prices = scores(item, parent, prev, label, deadline)
            appearances.extend(rows)
            quotes.extend(prices)
            groups["graded"].append(k)
        except Exception as exc:
            errors[k] = str(exc)[:160]
            groups["invalid"].append(k)
    report = dict(
        model=dest.trial,
        at=stamp(at),
        coverage=dict(groups),
        errors=errors,
        appearances=len(appearances),
        tight=len(quotes),
    )
    if appearances:
        report["rps"] = {
            name: dict(zip(STATS5, avg.tolist(), strict=True))
            for name, avg in zip(("W17", "W19"), np.mean(appearances, axis=0), strict=True)
        }
    if quotes:
        report["brier"] = dict(
            zip(("W17", "W19", "midpoint"), np.mean(quotes, axis=0).tolist(), strict=True)
        )
    return report


def cycle(db, engine, a, stores, dest, refresh, at):
    games, labels = facts(db.view(engine.scope), at)
    planned = [
        s
        for k, s in games.items()
        if k.startswith("002") and slate(s) and s.data["status"] == "scheduled"
    ]
    active = 0
    errors = []
    for s in planned:
        seconds = (instant(s.data["starts_at"]) - LEAD - at).total_seconds()
        if 0 <= seconds <= 240:
            active += 1
            if seconds <= 180:
                try:
                    issue(db, engine, a, stores, dest, s)
                except Exception as exc:
                    traceback.print_exc()
                    errors.append([s.event_id, str(exc)[:160]])
    if not active and time.monotonic() >= refresh:
        report = grade(games, labels, stores, dest, at, engine.model)
        state(ROOT / "grade.json", report)
        if report["errors"]:
            errors.append(["grade", report["errors"]])
        refresh = time.monotonic() + 300
    issued = dest.db.execute(
        "SELECT count(*) FROM decisions WHERE trial=?", (dest.trial,)
    ).fetchone()[0]
    return dict(scheduled=len(planned), active=active, errors=errors, issued=issued), refresh


def run(write):
    engine = Engine()
    with ExitStack() as stack:
        db = stack.enter_context(Reader())
        a = setup(db, engine)
        model = identity(a)
        src = stack.enter_context(closing(Decisions(a["versions"]["source"])))
        feed = stack.enter_context(closing(ledger.ReadOnly(previous.PARENT, a["versions"]["W11"])))
        base = stack.enter_context(closing(ledger.ReadOnly(previous.LEDGER, a["parent"])))
        stores = (src, feed, base)
        require(
            not base.db.execute(
                "SELECT 1 FROM decisions WHERE trial<>? LIMIT 1", (base.trial,)
            ).fetchone(),
            "unexpected W17 records",
        )
        print(model, base.trial, flush=True)
        if not write:
            return
        require(now() < UNTIL, "pilot closed")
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
            completed = at >= UNTIL
            try:
                status, refresh = cycle(
                    db, engine, a, stores, dest, 0 if completed else refresh, at
                )
            except Exception as exc:
                traceback.print_exc()
                status = dict(active=1, errors=[["cycle", str(exc)[:160]]])
            state(
                ROOT / "status.json",
                dict(
                    status,
                    completed=completed,
                    at=stamp(now()),
                    model=model,
                    pid=os.getpid(),
                    until=stamp(UNTIL),
                ),
            )
            if completed:
                break
            time.sleep(max(0, min(1 if status["active"] else 45, (UNTIL - now()).total_seconds())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    run(parser.parse_args().record)
