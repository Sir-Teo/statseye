"""W236–238. Current-login observer, fixed deadlines and an independent journal."""

import argparse
import fcntl
import json
import os
import time
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing

from research.arena.data import checksum, require
from research.edge.live import Decisions, Reader
from research.matchups import pilot as w19
from research.race.evaluate import facts
from research.race.project import Engine
from research.receipt.grade import UNTIL, allowed, slate, validate
from research.receipt.pilot import FILE as W10
from research.receipt.pilot import identity
from research.retention.books import SCOPE, SEC, snapshot
from research.rotation.pilot import state
from research.visibility.ledger import ReadOnly
from statseye.core import canonical, instant, stamp
from statseye.journal import Journal
from statseye.nba_feeds import SOURCE
from statseye.prospective import now

from .books import SERIES, capture, read, tag_for
from .grade import box_score, delays, report, score_games, score_players
from .model import HERE, ROOT
from .project import advanced, artifacts, game, hashes, opportunity, players, questions, summarize

LEADS = (90, 30, 15, 5)
FILE = ROOT / "forward.sqlite"
PIN = HERE / "pilot.json"


def version(engine, art, src, receipt):
    check = json.loads((HERE / "check.json").read_text())
    require(
        check["plan"] == checksum(HERE / "pilot.md")
        and check["replay"] == checksum(HERE / "replay.json"),
        "unverified plan",
    )
    files = [*HERE.glob("*.py"), HERE / "check.json", HERE / "plan.md"]
    for path in (
        "teammates/gamebook.py",
        "teammates/control.py",
        "joint/model.py",
        "joint/overtime.py",
        "frontier/gamebook.py",
        "teamplay/games.py",
        "teamplay/players.py",
        "edge/capture.py",
        "edge/execution.py",
        "edge/live.py",
        "price_trial/project.py",
        "price_trial/export.json",
        "price_trial/export.py",
        "retention/books.py",
        "universal/tails.py",
        "receipt/grade.py",
        "race/store.py",
        "race/project.py",
        "race/evaluate.py",
        "redistribution/live.py",
        "possessions/live.py",
        "visibility/project.py",
        "stints/live.py",
    ):
        files.append(HERE.parent / path)
    files.extend(
        HERE.parent.parent / "src/statseye" / (k + ".py")
        for k in (
            "core",
            "ledger",
            "live",
            "journal",
            "sums",
            "evidence",
            "joint",
            "exchange",
            "nba_feeds",
        )
    )
    return dict(
        engine=engine.model,
        source=src,
        participation=receipt,
        matchup=w19.identity(art["late"]),
        code=hashes({p.name + ":" + p.parent.name: checksum(p) for p in files}),
    )


def active(schedule, tip, teams):
    return bool(
        schedule
        and slate(schedule)
        and schedule.data["status"] == "scheduled"
        and instant(schedule.data["starts_at"]) == tip
        and schedule.data["participants"] == teams
    )


def key(event, lead):
    return f"{event}/{lead}"


def eligible(db, event, tip, teams, at, watermark):
    snap = db.view(SCOPE, watermark=watermark).snapshot(event, at, inputs_only=False)
    if any(
        f.kind == "result" or (f.kind == "lineup" and f.data.get("game_status") in (2, 3))
        for f in snap.facts
    ):
        return False
    return any(
        f.source == SOURCE and f.kind == "schedule" and active(f, tip, teams) for f in snap.facts
    )


class Experiment:
    def __init__(self, db, src, receipt, engine, a, settings):
        self.db = db
        self.src = src
        self.receipt = receipt
        self.engine = engine
        self.a = a
        self.settings = settings
        self.books = {}
        self.rows = {}
        self.grades = {}

    def project(self, event, tip, teams, lead, mark):
        cutoff = tip - lead * 60 * SEC
        deadline = cutoff + 60 * SEC
        book = self.books.get(key(event, lead))
        pages = {}
        if book and instant(book["starts"]) == tip and book["teams"] == teams:
            pages = book["pages"]
        quotes, coverage = read(pages, tag_for(teams, tip), cutoff)
        row = dict(
            event=event,
            starts=stamp(tip),
            teams=teams,
            lead=lead,
            mark=mark,
            cutoff=stamp(cutoff),
            deadline=stamp(deadline),
            book=hashes(book),
            quotes=quotes,
            coverage=coverage,
        )
        parent = self.src.select(event, tip, cutoff)
        if not parent or not allowed(
            instant(parent["cutoff"]), instant(parent["finished"]), cutoff
        ):
            return dict(row, missing="E1")
        require(
            parent["model"] == self.engine.model
            and parent["teams"] == teams
            and parent["watermark"] <= mark
            and parent["event"] == event
            and instant(parent["starts"]) == tip,
            "wrong source decision",
        )
        values = parent["estimates"]["independent"]
        row.update(
            parent=hashes(parent),
            estimates=values,
            laws=summarize(game(self.settings, values, quotes)),
        )
        if lead not in (30, 15):
            return row
        paired = self.receipt.select(event, tip, cutoff)
        if paired:
            validate(paired, self.receipt.trial, lead)
            require(
                paired["event"] == event
                and instant(paired["starts"]) == tip
                and paired["teams"] == teams
                and paired["source_trial"] == self.src.trial
                and paired["watermark"] <= mark,
                "wrong participation source",
            )
            original = self.src.select(event, tip, instant(paired["source_finished"]))
            require(
                original
                and original["model"] == self.engine.model
                and hashes(original) == paired["source"]
                and all(
                    original[k] == paired[k]
                    for k in (
                        "teams",
                        "starts",
                        "event",
                        "cutoff",
                        "feature",
                        "snapshot",
                        "watermark",
                    )
                ),
                "participation parent drift",
            )
            row["receipt"] = hashes(paired)
        if lead == 30:
            if not parent["players"]:
                return dict(row, missing="roster")
            roster = opportunity(self.db, self.engine, parent)
            row["roster"] = roster
            if not paired or paired["source"] != row["parent"]:
                return dict(row, missing="W24 parent mismatch")
            full, h = advanced(self.db, self.engine, self.a, parent, paired)
            require(full.keys() == roster.keys(), "different player identities")
            row["w19"] = h
            for pid in roster:
                roster[pid]["W24"] = full[pid]
        else:
            early = self.rows.get(key(event, 30))
            if not early or not early.get("roster") or not paired:
                return dict(row, missing="roster or participation")
            if early["starts"] != row["starts"] or early["teams"] != teams:
                return dict(row, missing="changed game")
            old = early["roster"]
            roster = paired["players"]
            if set(old) != set(roster) or any(old[k]["team"] != roster[k]["team"] for k in old):
                return dict(row, missing="roster changed")
            require(instant(early["finished"]) <= cutoff, "future player input")
            panel = players(self.settings, early, roster)
            props = snapshot(self.db, event, deadline, mark)
            row.update(
                early=hashes(early),
                panel=panel,
                prop_books=props["hashes"],
                questions=questions(panel, props["lines"]),
            )
        return row

    def resolve(self, row, at, mark):
        event = row["event"]
        tip = instant(row["starts"])
        require(mark >= row["check"] and at >= tip + 12 * 3600 * SEC, "early grade")
        schedules, labels = facts(self.db.view(SCOPE, watermark=mark), at)
        s = schedules.get(event)
        label = labels.get(event)
        result = dict(at=stamp(at), mark=mark, lead=row["lead"], source=hashes(row))
        if (
            not s
            or instant(s.data["starts_at"]) != tip
            or s.data["participants"] != row["teams"]
            or s.data["status"] in ("postponed", "cancelled")
        ):
            return dict(result, void=True)
        if not label or s.data["status"] != "final":
            return None
        require(tip == label.effective_at < label.available_at <= at, "invalid outcome clock")
        box = label.data
        y = box_score(row["teams"], box)
        result.update(
            void=False,
            revision=label.revision,
            available=stamp(label.available_at),
            actual=list(y),
            game=score_games(self.settings, row, y),
        )
        if "panel" in row:
            result.update(
                points=score_players(row["panel"], box, row["questions"]),
                prices=delays(self.db, row, at, mark),
            )
        return result


class Trial:
    def __init__(self, exp, log):
        self.exp = exp
        self.log = log
        self.head = log.initial
        for entry in log.replay():
            self.accept(entry.kind, entry.key, entry.payload, verify=True)
            self.head = entry.head

    def accept(self, kind, k, payload, verify=False):
        exp = self.exp
        if kind == "grade":
            parent = exp.rows[k]
            require(k not in exp.grades and "laws" in parent, "bad grade")
            if verify:
                expected = exp.resolve(parent, instant(payload["at"]), payload["mark"])
                require(expected and canonical(payload) == canonical(expected), "grade drift")
            exp.grades[k] = payload
            # Retain the audit identity, not every resolved dense player vector.
            for field in ("roster", "panel", "questions"):
                parent.pop(field, None)
            exp.books.pop(k, None)
            return
        event, lead = payload["event"], payload["lead"]
        tip = instant(payload["starts"])
        teams = payload["teams"]
        cut = tip - lead * 60 * SEC
        require(
            lead in LEADS and k == key(event, lead) and k not in exp.rows,
            "duplicate or invalid key",
        )
        if kind == "book":
            require(k not in exp.books and set(payload["pages"]) == set(SERIES), "duplicate book")
            require(
                cut - 75 * SEC
                <= instant(payload["start"])
                <= instant(payload["done"])
                <= cut + 40 * SEC,
                "book clock",
            )
            for page in payload["pages"].values():
                if "error" not in page:
                    require(
                        instant(payload["start"])
                        <= instant(page["start"])
                        <= instant(page["received"])
                        <= instant(payload["done"]),
                        "snapshot outside capture",
                    )
            exp.books[k] = payload
            return
        require(kind == "forecast", "unknown entry")
        start = instant(payload["began"])
        finish = instant(payload["finished"])
        require(
            cut + 45 * SEC <= start <= finish <= cut + 59 * SEC
            and payload["check"] >= payload["mark"],
            "forecast outside window",
        )
        if verify:
            expected = exp.project(event, tip, teams, lead, payload["mark"])
            expected.update(
                began=payload["began"], finished=payload["finished"], check=payload["check"]
            )
            require(
                canonical(expected) == canonical(payload)
                and eligible(exp.db, event, tip, teams, start, payload["mark"])
                and eligible(exp.db, event, tip, teams, finish, payload["check"]),
                "forecast drift",
            )
        exp.rows[k] = payload

    def save(self, kind, k, payload):
        self.head = self.log.append(kind, k, payload, after=self.head)
        self.accept(kind, k, payload)

    def step(self, s, lead, clock=now):
        event = s.event_id
        tip = instant(s.data["starts_at"])
        teams = s.data["participants"]
        k = key(event, lead)
        cut = tip - 60 * lead * SEC
        exp = self.exp
        if k in exp.rows:
            return
        at = clock()
        if k not in exp.books and cut - 75 * SEC <= at < cut:
            tag = tag_for(teams, tip)
            with ThreadPoolExecutor(max_workers=3) as pool:
                pages = dict(
                    zip(
                        SERIES,
                        pool.map(lambda series: capture(series, tag, cut, clock=clock), SERIES),
                        strict=True,
                    )
                )
            done = clock()
            if at <= done <= cut + 40 * SEC:
                self.save(
                    "book",
                    k,
                    dict(
                        event=event,
                        teams=teams,
                        starts=stamp(tip),
                        lead=lead,
                        start=stamp(at),
                        done=stamp(done),
                        pages=pages,
                    ),
                )
            return
        if not cut + 45 * SEC <= at <= cut + 59 * SEC:
            return
        mark = exp.db.watermark
        if not eligible(exp.db, event, tip, teams, at, mark):
            return
        row = exp.project(event, tip, teams, lead, mark)
        check = exp.db.watermark
        if not eligible(exp.db, event, tip, teams, clock(), check):
            return
        done = clock()
        if at <= done <= cut + 59 * SEC:
            row.update(began=stamp(at), finished=stamp(done), check=check)
            self.save("forecast", k, row)

    def cycle(self, clock=now):
        at = clock()
        exp = self.exp
        schedules, _ = facts(exp.db.view(SCOPE), at)
        games = [s for s in schedules.values() if slate(s)]
        errors = {}
        active_now = 0
        missed = []
        for s in games:
            tip = instant(s.data["starts_at"])
            for lead in LEADS:
                k = key(s.event_id, lead)
                if k in exp.rows:
                    continue
                left = (tip - lead * 60 * SEC - at).total_seconds()
                if left < -60:
                    missed.append(k)
                elif left <= 120 and s.data["status"] == "scheduled":
                    active_now += 1
                    try:
                        self.step(s, lead, clock)
                    except Exception as e:
                        traceback.print_exc()
                        errors[k] = str(e)[:170]
        if not active_now:
            for k, r in exp.rows.items():
                if k in exp.grades or "laws" not in r or instant(r["starts"]) + 43200 * SEC > at:
                    continue
                try:
                    value = exp.resolve(r, at, exp.db.watermark)
                    if value:
                        self.save("grade", k, value)
                except Exception as e:
                    traceback.print_exc()
                    errors[k] = str(e)[:170]
        return dict(
            scheduled=len(games),
            active=active_now,
            issued=sum("laws" in r for r in exp.rows.values()),
            paired=sum("early" in r for r in exp.rows.values()),
            w24=sum("w19" in r for r in exp.rows.values()),
            captured=sum(bool(r["quotes"]) for r in exp.rows.values()),
            upcoming=[
                dict(event=s.event_id, starts=s.data["starts_at"])
                for s in games
                if instant(s.data["starts_at"]) > at and s.data["status"] == "scheduled"
            ],
            pending=sorted(k for k, r in exp.rows.items() if "laws" in r and k not in exp.grades),
            book_failures=dict(
                Counter(
                    f"{series}/{v}"
                    for r in exp.rows.values()
                    for series, v in r["coverage"].items()
                    if not isinstance(v, int)
                )
            ),
            missing={k: v["missing"] for k, v in exp.rows.items() if "missing" in v},
            missed=missed,
            resolved=len(exp.grades),
            errors=errors,
            summary=report(exp.grades.values()),
            head=self.head,
        )


def run(record):
    ROOT.mkdir(exist_ok=True, parents=True)
    engine = Engine()
    source, receipt = identity(engine)
    with ExitStack() as stack:
        db = stack.enter_context(Reader())
        a = artifacts(db, engine)
        pin = version(engine, a, source, receipt)
        if not record and not FILE.exists():
            print(canonical(pin))
            return
        require(pin == json.loads(PIN.read_text()), "unregistered experiment")
        if record:
            require(now() < UNTIL, "closed trial")
            lock = stack.enter_context((ROOT / "pilot.lock").open("a"))
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        settings = json.loads((HERE / "replay.json").read_text())["settings"]
        require(settings["engine"] == engine.model, "E1 version drift")
        exp = Experiment(
            db,
            stack.enter_context(closing(Decisions(source))),
            stack.enter_context(closing(ReadOnly(W10, receipt))),
            engine,
            a,
            settings,
        )
        log = stack.enter_context(Journal(FILE, hashes(pin), read_only=not record))
        trial = Trial(exp, log)
        if not record:
            print(
                canonical(
                    dict(
                        head=trial.head,
                        records=len(exp.rows),
                        resolved=len(exp.grades),
                        report=report(exp.grades.values()),
                    )
                )
            )
            return
        while True:
            end = now() >= UNTIL
            try:
                status = trial.cycle()
            except Exception as e:
                traceback.print_exc()
                status = dict(errors={"cycle": str(e)[:180]}, active=1)
            state(
                ROOT / "status.json",
                dict(
                    status,
                    pid=os.getpid(),
                    model=hashes(pin),
                    at=stamp(now()),
                    completed=end,
                    until=stamp(UNTIL),
                ),
            )
            if end:
                return
            time.sleep(
                max(0, min(0.6 if status["active"] else 40, (UNTIL - now()).total_seconds()))
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", action="store_true")
    run(parser.parse_args().record)
