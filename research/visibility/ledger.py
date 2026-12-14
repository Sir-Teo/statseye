"""Validate and pair issued records without relaxing a missed deadline."""

import json
from datetime import timedelta

import numpy as np

from research.arena.data import checksum, require
from research.edge.capture import read_db
from research.race.store import Store
from research.receipt.grade import allowed
from research.redistribution.grade import check as early_check
from research.redistribution.grade import tight
from research.rotation.pilot import match, slate
from research.stints.grade import check as late_check
from statseye.core import canonical, digest, instant, stamp
from statseye.prospective import now

from .archive import HERE, ROOT
from .export import FREEZE
from .project import questions

LEDGER = ROOT / "dec14.sqlite"
METHODS = {30: ("W4", "W12", "risk", "full"), 15: ("W12", "confirmed")}


class ReadOnly(Store):
    def __init__(self, path, trial):
        self.trial = trial
        self.db = read_db(path)


def identity(a):
    pin = json.loads((HERE / "check.json").read_text())
    require(pin["versions"] == a["versions"], "upstream drift")
    files = [
        HERE / file
        for file in (
            "check.json",
            "export.json",
            "pilot.md",
            "project.py",
            "export.py",
            "ledger.py",
            "grade.py",
            "pilot.py",
            "archive.py",
        )
    ]
    for dep in (
        "dispersion/calibration.py",
        "dispersion/risk.py",
        "dispersion/forecasts.py",
        "execution/live.py",
        "execution/pilot.md",
        "rotation/pilot.py",
        "next/depth.py",
        "edge/execution.py",
    ):
        files.append(HERE.parent / dep)
    return digest(canonical({str(p.relative_to(HERE.parent)): checksum(p) for p in files}))


def names(lead):
    return (*METHODS[lead], *("sports_" + k for k in METHODS[lead]))


def valid(row, s, lead, at):
    if (
        not row
        or lead not in METHODS
        or not slate(s)
        or not s.event_id.startswith("002")
        or s.data["status"] != "scheduled"
    ):
        return False
    tip = instant(s.data["starts_at"])
    deadline = tip - timedelta(minutes=lead)
    return (
        row["event"] == s.event_id
        and row["teams"] == s.data["participants"]
        and instant(row["starts"]) == tip
        and instant(row["cutoff"]).timestamp() >= FREEZE
        and allowed(instant(row["cutoff"]), instant(row["finished"]), deadline)
        and instant(row["finished"]) <= at <= deadline
    )


def validate(item, s, lead, model):
    tip = instant(s.data["starts_at"])
    cut, done = instant(item["cutoff"]), instant(item["finished"])
    deadline = tip - timedelta(minutes=lead)
    require(
        item["event"] == s.event_id
        and item["model"] == model
        and item["lead"] == lead
        and item["teams"] == s.data["participants"]
        and instant(item["starts"]) == tip
        and allowed(cut, done, deadline)
        and cut <= instant(item["source_finished"]) <= instant(item["parent_finished"]) <= done
        and cut.timestamp() >= FREEZE,
        "identity or timing drift",
    )
    keys = set()
    for v in item["lines"]:
        require(
            v["key"] not in keys
            and v["team"] in item["teams"]
            and instant(v["published"]) <= cut
            and instant(v["expires"]) > done
            and all(0 <= v[k] <= 1 for k in names(lead))
            and 0 < v["mid"] < 1
            and 0 <= v["width"] <= 1
            and all(0 < p < 1 for p in v["asks"])
            and np.allclose(
                v["asks"],
                [v["mid"] + v["width"] / 2, 1 - v["mid"] + v["width"] / 2],
                rtol=0,
                atol=1e-9,
            ),
            "invalid line",
        )
        keys.add(v["key"])
        if lead == 15 and not v["updated"]:
            require(
                v["confirmed"] == v["W12"] and v["sports_confirmed"] == v["sports_W12"],
                "unsupported lineup change",
            )


def issue(db, engine, a, src, feed, dest, s, lead, clock=now):
    parent = feed.latest(s.event_id)
    if not valid(parent, s, lead, clock()):
        return False
    key = digest(canonical(parent))
    previous = dest.latest(s.event_id)
    if previous and previous["parent"] == key:
        return False
    (early_check if lead == 30 else late_check)(parent, s, feed.trial)
    row = next(src.rows("AND hash=?", (parent["source"],)), None)
    require(
        row
        and src.trial == a["versions"]["source"]
        and feed.trial == a["versions"]["W11" if lead == 30 else "W12"],
        "missing source",
    )
    lines = questions(db, engine, a, row, parent, lead)
    finished = clock()
    if not valid(parent, s, lead, finished):
        return False
    item = dict(
        event=s.event_id,
        teams=row["teams"],
        starts=row["starts"],
        cutoff=row["cutoff"],
        finished=stamp(finished),
        lead=lead,
        model=dest.trial,
        snapshot=row["snapshot"],
        watermark=row["watermark"],
        parent=key,
        parent_finished=parent["finished"],
        source=parent["source"],
        source_finished=row["finished"],
        lines=[v for v in lines if instant(v["expires"]) > finished],
    )
    validate(item, s, lead, dest.trial)
    dest.append(item)
    return True


def choose(src, feed, w4, dest, s, lead):
    tip = instant(s.data["starts_at"])
    deadline = tip - timedelta(minutes=lead)
    event = s.event_id
    row = src.select(event, tip, deadline)
    parent = feed.select(event, tip, deadline)
    item = dest.select(event, tip, deadline)
    if not row:
        return "missing_source", None
    if not parent or parent["source"] != digest(canonical(row)):
        return "missing_parent", None
    if not item or item["parent"] != digest(canonical(parent)):
        return "missed", None
    validate(item, s, lead, dest.trial)
    require(
        item["source"] == digest(canonical(row))
        and item["source_finished"] == row["finished"]
        and item["parent_finished"] == parent["finished"]
        and all(item[k] == row[k] for k in ("cutoff", "watermark", "snapshot")),
        "unpaired decision",
    )
    selected = [r for r in item["lines"] if tight(r, deadline)]
    key = digest(canonical(item))
    if lead == 30:
        control = w4.select(event, tip, deadline)
        matched = match(control, row, deadline, w4.trial, src.trial)
        if matched is None:
            return "missing_W4", None
        quotes = {v["key"]: v for v in matched}
        require(
            {v["key"] for v in selected} == quotes.keys()
            and all(
                abs(v["W4"] - quotes[v["key"]]["corrected"]) < 1e-9
                and v["asks"] == quotes[v["key"]]["asks"]
                and abs(v["sports_W4"] - quotes[v["key"]]["sports"]) < 1e-9
                for v in selected
            ),
            "W4 mismatch",
        )
        key = digest(canonical(control))
    return "recorded", (deadline, key, selected)
