"""W269. Local pregame shadow forecasts on existing E1 inputs, no new network traffic."""

import argparse
import fcntl
import json
import os
import time
import traceback
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.edge.live import Decisions, Reader
from research.edge.models import week_start
from research.lateprops.grade import paired
from research.race.evaluate import facts, monday
from research.race.models import ROOT as RACE
from research.race.project import SOURCE, Engine
from research.race.store import Store
from research.receipt.grade import UNTIL, WINDOW, sample, slate, validate
from research.receipt.pilot import admissible, identity
from research.receipt.project import models
from research.receipt.seed import Trend
from research.rotation.pilot import state
from statseye.core import canonical, digest, instant, stamp
from statseye.nba_feeds import Catalog
from statseye.prospective import now

from .check import scores
from .data import HERE, ROOT
from .receipt import apply
from .transfer import frozen

FILE = ROOT / "forward.sqlite"
LEAD = 30


def register(engine):
    trial, w10 = identity(engine)
    check = json.loads((HERE / "check.json").read_text())
    require(
        check["engine"] == engine.model
        and check["source"] == trial
        and check["model"] == checksum(HERE / "model.json"),
        "wrong E1 source",
    )
    files = {
        name: checksum(HERE / name)
        for name in (
            "transfer.md",
            "check.json",
            "model.json",
            "transfer.json",
            "data.py",
            "models.py",
            "receipt.py",
            "transfer.py",
            "check.py",
            "pilot.py",
        )
    }
    for name in (
        "src/statseye/offset.py",
        "src/statseye/exchange.py",
        "research/prior/select.py",
        "research/lateprops/grade.py",
        "research/linked/data.py",
    ):
        files[name] = checksum(Path(name))
    return trial, digest(canonical([trial, w10, files]))


def verify(row, trial):
    validate(row, trial, LEAD)
    alt = row["alternative"]
    require(
        all(
            alt[k] == row[k]
            for k in (
                "event",
                "starts",
                "cutoff",
                "source",
                "source_finished",
                "teams",
                "watermark",
            )
        )
        and alt["players"].keys() == row["players"].keys(),
        "inconsistent comparison",
    )
    r = alt["receipt"]
    if r["reason"] is None:
        require(
            len(r["hashes"]) >= 5 and instant(r["finished"]) <= instant(row["cutoff"]),
            "missing receipt",
        )
    for pid, v in alt["players"].items():
        ref = row["players"][pid]
        require(
            v["team"] == ref["team"] and v["p"]["30"]["W9"] == ref["p"]["full"],
            "candidate mismatch",
        )
        for h in ("30", "blind"):
            p = v["p"][h]
            require(
                set(p) == {"W9", "sports", "listed", "combined"}
                and all(0 < x < 1 for x in p.values()),
                "invalid forecast",
            )
            if r["reason"] is not None:
                require(
                    p["combined"] == p["listed"] == p["W9"] and v["listed"] == 0, "unsafe fallback"
                )


def issue(engine, db, row, s, store, inputs, clock=now):
    if not admissible(row, s, LEAD, clock()):
        return False
    old = store.latest(s.event_id)
    if old and old["source"] == digest(canonical(row)):
        return False
    require(row["model"] == engine.model, "E1 model mismatch")
    alt, base = apply(engine, db, row, *inputs)
    at = clock()
    if not admissible(row, s, LEAD, at):
        return False
    base.update(
        week=stamp(monday(instant(row["cutoff"]))),
        finished=stamp(at),
        lead=LEAD,
        source_finished=row["finished"],
        model=store.trial,
        alternative=alt,
    )
    verify(base, store.trial)
    store.append(base)
    return True


def summarize(batches, final):
    out = dict(games=len(batches), passed=None)
    if not batches:
        return out
    out["missing"] = sum(r["receipt"]["reason"] is not None for r, _ in batches)
    out.update(scores(batches))
    if not final:
        return out
    frame = []
    for row, mins in batches:
        for pid, v in row["players"].items():
            frame.append(
                (row["event"], instant(row["cutoff"]).timestamp(), mins[pid] > 0, v["p"]["blind"])
            )
    event, t, y, odds = zip(*frame, strict=True)
    d = dict(event=np.array(event), cut=np.array(t))
    y = np.array(y)
    pairs = [("combined", k) for k in ("sports", "W9")]
    loss = {k: (np.array([p[k] for p in odds]) - y) ** 2 for k in odds[0]}
    out["tests"] = paired(d, loss, pairs)
    ref = out["scores"]["blind"]
    out["passed"] = bool(
        len(np.unique(event)) > 1
        and len(np.unique(week_start(d["cut"]))) > 1
        and all(v[g]["interval"][1] < 0 for v in out["tests"].values() for g in ("game", "week"))
        and all(ref["combined"]["log"] <= ref[k]["log"] for _, k in pairs)
    )
    return out


def grade(store, view, at):
    schedules, labels = facts(view, at)
    rows, coverage = sample(store, schedules, labels, at, LEAD)
    for _, r, _ in rows:
        verify(r, store.trial)
    final = at >= UNTIL
    return dict(
        at=stamp(at),
        model=store.trial,
        coverage=coverage,
        final=final,
        result=summarize([(r["alternative"], m) for _, r, m in rows], final),
    )


def run(engine, db, src, store, inputs):
    refresh = 0
    while now() < UNTIL:
        at = now()
        pause = 45
        status = dict(
            at=stamp(at),
            until=stamp(UNTIL),
            model=store.trial,
            pid=os.getpid(),
            errors=[],
            active=0,
        )
        try:
            state_e1 = json.loads((RACE / "status.json").read_text())
            require(
                state_e1["trial"] == src.trial and state_e1["model"] == engine.model, "changed E1"
            )
            status["stale"] = at - instant(state_e1["finished"]) > timedelta(seconds=150)
            view = db.view(engine.scope)
            games = [
                s
                for s in view.at(at, kind="schedule")
                if s.source == SOURCE and slate(s) and s.data["status"] == "scheduled"
            ]
            status["scheduled"] = len(games)
            for s in games:
                deadline = instant(s.data["starts_at"]) - timedelta(minutes=LEAD)
                if not deadline - WINDOW - timedelta(seconds=60) <= at <= deadline:
                    continue
                pause = 4
                status["active"] += 1
                try:
                    issue(engine, db, src.latest(s.event_id), s, store, inputs)
                except Exception as exc:
                    status["errors"].append([s.event_id, str(exc)[:180]])
                    traceback.print_exc()
            status["issued"] = store.db.execute(
                "SELECT count(*) FROM decisions WHERE trial=?", (store.trial,)
            ).fetchone()[0]
            if pause > 4 and time.monotonic() >= refresh:
                state(ROOT / "grade.json", grade(store, view, at))
                refresh = time.monotonic() + 300
        except Exception as exc:
            status["errors"].append(str(exc)[:180])
            traceback.print_exc()
        state(ROOT / "status.json", status)
        time.sleep(max(0, min(pause, (UNTIL - now()).total_seconds())))
    state(ROOT / "grade.json", grade(store, db.view(engine.scope), now()))
    state(ROOT / "status.json", dict(at=stamp(now()), model=store.trial, completed=True))


def main(record):
    engine = Engine()
    trial, model = register(engine)
    w9 = models(engine)
    inputs = w9, Trend(w9["trend"]), Catalog(Path(".data/nba"), 2027), frozen()
    if not record:
        print(canonical(dict(model=model, trial=trial, until=stamp(UNTIL))))
        return
    with (ROOT / "pilot.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with Reader() as db, closing(Decisions(trial)) as src, closing(Store(FILE, model)) as store:
            require(
                not store.db.execute(
                    "SELECT 1 FROM decisions WHERE trial<>? LIMIT 1", (model,)
                ).fetchone(),
                "different trial",
            )
            run(engine, db, src, store, inputs)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    main(parser.parse_args().record)
