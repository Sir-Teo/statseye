"""Read-only injury propagation from actual NBA reports and size-screened books."""

import argparse
import json
import os
import time
import traceback
from collections import Counter
from datetime import timedelta

import numpy as np

from research.arena.data import checksum, require
from research.edge.live import Reader
from research.frontier.robustness import predict
from research.race.evaluate import facts
from research.race.models import BUNDLE
from research.race.project import ROLE, SOURCE, Deadline, Engine, eligible, features
from research.rotation.pilot import END, START, UNTIL, state
from statseye.core import canonical, digest, instant, stamp
from statseye.exchange import EXCHANGE
from statseye.nba_feeds import Catalog
from statseye.prospective import now

from .models import adjust
from .project import MODELS
from .select import D1, HERE, ROOT, shock, team_report

FOLDER = ROOT / "dec14"


def policy(engine):
    require(
        checksum(BUNDLE / "opportunity-2027.npz") == MODELS[2027], "different independent forecast"
    )
    return digest(
        canonical(
            [engine.model, checksum(HERE / "pilot.md"), checksum(HERE / "pilot.py"), MODELS[2027]]
        )
    )


def history(db, event, pin, until):
    records = db._db.execute(
        """SELECT available,body FROM facts WHERE event=? AND kind='availability'
         AND source=? AND batch<=? AND available<=? ORDER BY available,revision""",
        (event, SOURCE, pin, stamp(until)),
    )
    prev = None
    for ts, body in records:
        r = json.loads(body)
        if r["withdrawn"] or not r.get("published_at"):
            prev = None
            continue
        r["at"] = ts
        if (
            prev
            and 0
            < (instant(r["published_at"]) - instant(prev["published_at"])).total_seconds()
            <= 1800
        ):
            yield prev, r
        prev = r


def books(db, event, pin, until):
    for at, body in db._db.execute(
        """SELECT available,body FROM facts WHERE event=? AND kind='player_book'
        AND source=? AND subject='KXNBAPTS' AND batch<=? AND available<=? ORDER BY available,revision""",
        (event, EXCHANGE, pin, stamp(until)),
    ):
        r = json.loads(body)
        if not r["withdrawn"]:
            yield instant(at), instant(r["published_at"]), r


def source(tape, report):
    publication = instant(report["published_at"])
    seen = set()
    for at, ts, book in tape:
        if at <= publication - timedelta(minutes=11):
            seen.update(book["value"]["quotes"])
        if ts >= instant(report["at"]):
            return at, book, seen
    return None


def candidates(frame, prior, latest, book, seen, codes, model):
    output = []
    players = book["value"]["quotes"]
    for team, values in frame["teams"].items():
        if any(
            r["coverage"].get(team) != "reported"
            or any(v["team_id"] == team for v in r.get("unresolved", []))
            for r in (prior, latest)
        ):
            continue
        roles = values["roles"]
        old, new = [team_report(r["players"], team) for r in (prior, latest)]
        require(new == values["listed"], "report mismatch")
        changed, delta = shock({p: v["role_min"] for p, v in roles.items()}, old, new)
        if abs(delta) < 5:
            continue
        strikes = {}
        for key, (p, line, yes, no) in players.items():
            if key not in seen or p not in roles or key.split("-")[2][:3] != codes[team]:
                continue
            if (
                old.get(p) != new.get(p)
                or new.get(p) in ("Out", "Doubtful")
                or roles[p]["role_min"] < 10
            ):
                continue
            require(
                0 < yes < 1 and 0 < no < 1 and yes + no >= 1 - 1e-9 and line % 1 == 0.5,
                "invalid quote",
            )
            item = (abs(line - roles[p]["pts_10"]), key)
            strikes[p] = min(strikes.get(p, item), item)
        profiles = []
        for listed in (old, new):
            teams = {**frame["teams"], team: dict(values, listed=listed)}
            profiles.append(features.inputs(dict(frame, teams=teams))[1])
        for pid in sorted(strikes, key=lambda p: (-roles[p]["pts_10"], p))[:2]:
            key = strikes[pid][1]
            _, line, yes, no = players[key]
            if yes + no > 1.05 + 1e-9:
                continue
            k = int(line + 0.5)
            x = np.array([[r[pid][name] for name in ROLE] for r in profiles])
            before, after = predict(model, x)["pts"][:, k:].sum(axis=1)
            q = (yes + 1 - no) / 2
            output.append(
                dict(
                    key=key,
                    stat="pts",
                    pid=pid,
                    team=team,
                    threshold=k,
                    asks=[yes, no],
                    changed=changed,
                    delta=delta,
                    mid=q,
                    old=float(before),
                    new=float(after),
                    half=float(adjust(q, 0.5 * (after - before))),
                    full=float(adjust(q, after - before)),
                )
            )
    return output


def project(db, engine, pin, event, tip, pair, tape, at, codes):
    prior, latest = pair
    pub = instant(latest["published_at"])
    deadline = min(tip, pub + timedelta(minutes=5))
    found = source(tape, latest)
    if not found:
        return None if at < deadline else dict(reason="no_book")
    cutoff, book, seen = found
    stop = min(deadline, cutoff + timedelta(seconds=60), instant(book["value"]["expires_at"]))
    if at >= stop:
        return dict(reason="late")
    view = db.view(engine.scope, watermark=pin)
    snap = view.snapshot(event, cutoff, inputs_only=True)
    schedule = eligible(snap, engine.base.archived)
    if schedule is None or instant(schedule.data["starts_at"]) != tip:
        return dict(reason="schedule")
    selected = {(f.kind, f.source, f.subject): f for f in snap.facts}
    a = selected.get(("availability", SOURCE, "_"))
    b = selected.get(("player_book", EXCHANGE, "KXNBAPTS"))
    if not a or not b or a.revision != latest["revision"] or b.revision != book["revision"]:
        return dict(reason="superseded")
    engine.prepare(view, cutoff)
    frame = features.frame(
        Deadline(snap, tip - cutoff, schedule.revision),
        engine.base.state,
        engine.prior,
        SOURCE,
        engine.base.control["first"],
    )
    lines = candidates(
        frame, prior["value"], latest["value"], book, seen, codes, engine.artifacts["independent"]
    )
    return dict(
        reason="ready",
        lines=lines,
        cutoff=stamp(cutoff),
        expires=stamp(stop),
        book=digest(canonical(book)),
        snapshot=frame["snapshot_id"],
    )


def setup():
    engine = Engine()
    codes = {v: k for k, v in Catalog(D1.parent / "nba", 2027).teams.items()}
    return engine, codes, policy(engine)


def preflight():
    engine, codes, pin = setup()
    count = Counter()
    with Reader() as db:
        games, _ = facts(db.view(engine.scope), START)
        for event, s in games.items():
            tip = instant(s.data["starts_at"])
            if not START - timedelta(days=1) <= tip < START:
                continue
            tape = list(books(db, event, db.watermark, tip))
            for pair in history(db, event, db.watermark, tip):
                lead = (tip - instant(pair[1]["published_at"])).total_seconds()
                if not 900 <= lead <= 5400:
                    continue
                found = source(tape, pair[1])
                at = found[0] + timedelta(seconds=2) if found else tip
                result = project(db, engine, db.watermark, event, tip, pair, tape, at, codes)
                count[result["reason"]] += 1
                count["lines"] += len(result.get("lines", []))
    print(pin, count)


def decisions(folder, model):
    rows = []
    used = set()
    for path in folder.glob("*.json"):
        item = json.loads(path.read_text())
        require(path.stem == digest(canonical(item)) and item["model"] == model, "decision drift")
        if item["reason"] == "ready":
            require(
                instant(item["cutoff"])
                <= instant(item["issued"])
                < instant(item["expires"])
                <= instant(item["tip"]),
                "late decision",
            )
        else:
            require(not item.get("lines"), "missed window")
        for r in item.get("lines", []):
            require(r["key"] not in used, "repeated decision")
            used.add(r["key"])
        rows.append(item)
    return rows


def record(db, engine, codes, model, folder):
    at = now()
    pin = db.watermark
    games, labels = facts(db.view(engine.scope, watermark=pin), at)
    prior = decisions(folder, model)
    seen = {(r["event"], r["published"]) for r in prior}
    used = {v["key"] for r in prior for v in r.get("lines", [])}
    active = 0
    for event, s in games.items():
        tip = instant(s.data["starts_at"])
        if not START <= tip < END or s.data["status"] in ("cancelled", "postponed"):
            continue
        remaining = (tip - at).total_seconds()
        if remaining > 5460:
            continue
        active += int(0 < remaining <= 5460)
        tape = None
        for pair in history(db, event, pin, at):
            latest = pair[1]
            pub = latest["published_at"]
            if (event, pub) in seen or not 900 <= (tip - instant(pub)).total_seconds() <= 5400:
                continue
            if tape is None:
                tape = list(books(db, event, pin, at))
            result = project(db, engine, pin, event, tip, pair, tape, at, codes)
            if result is None:
                continue
            issued = now()
            if result["reason"] == "ready":
                if (
                    issued >= instant(result["expires"])
                    or event in labels
                    or s.data["status"] != "scheduled"
                ):
                    result = dict(reason="late_or_ineligible")
                else:
                    result["lines"] = [r for r in result["lines"] if r["key"] not in used]
            row = dict(
                event=event,
                tip=stamp(tip),
                watermark=pin,
                model=model,
                issued=stamp(issued),
                published=pub,
                received=latest["at"],
                reports=digest(canonical(pair)),
                **result,
            )
            with (folder / (digest(canonical(row)) + ".json")).open("x") as f:
                print(canonical(row), file=f)
            used.update(r["key"] for r in row.get("lines", []))
            seen.add((event, pub))
    return dict(
        at=stamp(now()),
        pid=os.getpid(),
        active=active,
        reports=len(seen),
        issued=len(used),
        model=model,
        until=stamp(UNTIL),
    )


def run():
    FOLDER.mkdir(exist_ok=True, parents=True)
    engine, codes, model = setup()
    with Reader() as db:
        while now() < UNTIL:
            pause = 45
            try:
                result = record(db, engine, codes, model, FOLDER)
                if result["active"]:
                    pause = 8
            except Exception as exc:
                traceback.print_exc()
                result = dict(at=stamp(now()), error=str(exc), pid=os.getpid(), model=model)
            state(ROOT / "status.json", result)
            time.sleep(max(0, min(pause, (UNTIL - now()).total_seconds())))
    from .grade import grade

    grade(model)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    if parser.parse_args().record:
        run()
    else:
        preflight()
