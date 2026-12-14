"""Read-only paired scoring for recorded, timestamp-matched W4 forecasts."""

import json
from collections import Counter, defaultdict
from contextlib import closing
from datetime import timedelta

import numpy as np

from research.arena.data import require
from research.dynamic.market import execution
from research.edge.capture import epoch, read_db
from research.edge.live import Decisions, Reader, after, payouts
from research.race.evaluate import facts
from research.race.models import ROOT as RACE
from research.race.project import Engine
from statseye.core import instant, stamp
from statseye.prospective import now

from .pilot import FILE, load, match, slate


def tape(db, event, deadline, asof):
    books = defaultdict(list)
    entries = db._db.execute(
        """SELECT available,body FROM facts WHERE event=? AND kind='player_book'
        AND available>=? AND available<=? ORDER BY available,batch,revision""",
        (event, stamp(deadline), stamp(min(asof, deadline + timedelta(seconds=390)))),
    )
    for available, body in entries:
        f = json.loads(body)
        if f["withdrawn"]:
            continue
        r = f["value"]
        books[r["stat"]].append(
            (epoch(available), epoch(f["published_at"]), epoch(r["expires_at"]), r["quotes"])
        )
    return books


def delayed(lines, books, deadline):
    result = np.full((len(lines), 3, 2), np.nan)
    for i, r in enumerate(lines):
        for j, m in enumerate((1, 3, 5)):
            observation = after(books.get(r["stat"], []), deadline.timestamp() + m * 60)
            if observation and r["key"] in observation[1]:
                pid, line, yes, no = observation[1][r["key"]]
                require(pid == r["pid"] and line + 0.5 == r["threshold"], "changed question")
                result[i, j] = yes, no
    return result


def grade(games, labels, db, src, dest, model, asof):
    counts = Counter()
    questions = []
    events = {}
    for event, s in games.items():
        if not slate(s):
            continue
        tip = instant(s.data["starts_at"])
        deadline = tip - timedelta(minutes=30)
        if deadline > asof:
            counts["scheduled"] += 1
            continue
        row = src.select(event, tip, deadline)
        if not row or row["teams"] != s.data["participants"]:
            counts["missing_source"] += 1
            continue
        lines = match(dest.select(event, tip, deadline), row, deadline, model, src.trial)
        if lines is None:
            counts["missed"] += 1
            continue
        counts["recorded"] += 1
        counts["tight"] += len(lines)
        events[event] = dict(tight=len(lines))
        if event not in labels:
            counts["ungraded_games"] += 1
            continue
        label = labels[event]
        require(deadline < label.available_at <= asof, "invalid result clock")
        books = tape(db, event, deadline, asof)
        quotes = delayed(lines, books, deadline)
        settlements = payouts(lines) if lines else {}
        for r, future in zip(lines, quotes, strict=True):
            player = label.data["players"].get(r["pid"])
            played = player is not None and player["min"] > 0
            counts["dnp"] += int(not played)
            actual = int(player[r["stat"]] >= r["threshold"]) if played else np.nan
            questions.append(
                dict(
                    r,
                    event=event,
                    cut=deadline.timestamp(),
                    y=actual,
                    future=future,
                    paid=settlements.get(r["key"], np.nan),
                )
            )
    report = dict(asof=stamp(asof), trial=src.trial, model=model, counts=counts, events=events)
    if questions:
        d = {k: np.asarray([r[k] for r in questions]) for k in questions[0]}
        b = np.isfinite(d["y"])
        counts["scored"] = int(b.sum())
        counts["pending_settlement"] = int((~np.isfinite(d["paid"])).sum())
        if b.any():
            report["brier"] = {
                k: float(np.mean((d[k][b] - d["y"][b]) ** 2))
                for k in ("mid", "D1", "sports", "corrected")
            }
        if not counts["pending_settlement"]:
            report["execution"] = execution(
                d,
                {k: d[k] for k in ("sports", "corrected")},
                np.zeros(len(b)),
                np.arange(len(b)),
                d["asks"],
                d["future"],
                d["paid"],
            )
    return report


class PilotReader(Decisions):
    def __init__(self, model):
        self.db = read_db(FILE)
        self.trial = model


def run():
    _, model = load()
    engine = Engine()
    trial = json.loads((RACE / "status.json").read_text())["trial"]
    with Reader() as db, closing(Decisions(trial)) as src, closing(PilotReader(model)) as dest:
        asof = now()
        games, labels = facts(db.view(engine.scope), asof)
        print(
            json.dumps(grade(games, labels, db, src, dest, model, asof), indent=2, allow_nan=False)
        )


if __name__ == "__main__":
    run()
