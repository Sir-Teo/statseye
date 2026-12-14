"""Prospective soccer decisions and paired scoring from pinned ledger views."""

import hashlib
import json
import math
from datetime import timedelta
from pathlib import Path
from statistics import fmean

from statseye.consensus import Consensus
from statseye.core import canonical, digest, instant, stamp
from statseye.online import Key, Question
from statseye.prospective import SYSTEM, check_input, decide, now

from .feed import END, LEAD, SCOPE, SOURCE, START, TRAIN
from .teams import CLASSES, DAY, Form, Game, correct, probabilities, regressors

HERE = Path(__file__).parent
TRUST = HERE.parent / "trust"
ROOT = Path(".data/fixtures")
NAME = "soccer-w32"
CHOICES = ("anchor", "books", "history", "full", "outcome_fit", "independent")


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def state():
    replay = json.loads((HERE / "replay.json").read_text())
    archive = json.loads((HERE / "archive.json").read_text())
    if (
        replay["archive"] != sha(HERE / "archive.json")
        or sha(ROOT / "scores.jsonl") != archive["file"]
    ):
        raise ValueError("wrong history")
    book = Consensus.from_json((TRUST / "soccer.json").read_text())
    if book.version != json.loads((TRUST / "export.json").read_text())["2027"]["version"]:
        raise ValueError("wrong published price model")
    pins = dict(
        trial=sha(HERE / "pilot.md"),
        multisport=book.version,
        history=archive["file"],
        coefficients=replay["fits"]["2027"],
        logic={k: sha(HERE / k) for k in ("feed.py", "teams.py", "trial.py", "record.py")},
    )
    with (ROOT / "scores.jsonl").open() as f:
        games = [Game(**json.loads(line)) for line in f]
    if len(games) != archive["count"] or max(g.tip for g in games) >= START.timestamp():
        raise ValueError("invalid initial archive")
    return Trial(games, pins, book)


def results(view, at):
    return {f.event_id: f for f in view.at(at, kind="result") if f.source == SOURCE}


class Trial:
    def __init__(self, games, pins, book):
        self.id = digest(canonical(pins))
        self.coef = pins["coefficients"]["coef"]
        self.book = book
        self.base = Form()
        self.tail = {}
        for g in games:
            if g.tip < START.timestamp() - 7 * DAY:
                self.base.learn(g)
            else:
                self.tail[g.key] = g

    def context(self, view, snap, panel):
        if view.watermark != snap.watermark or view.mode != "recorded":
            raise ValueError("unexpected ledger view")
        league = panel["league"]
        tip = int(instant(panel["starts_at"]).timestamp())
        # Results accepted by the pinned view may replace earlier archive rows.
        games = dict(self.tail)
        for f in results(view, snap.cutoff).values():
            row = f.data
            if row["league"] != league:
                continue
            h, a = row["home"], row["away"]
            t = int(instant(row["starts_at"]).timestamp())
            if t < START.timestamp() - 7 * DAY or t + 7 * DAY > tip:
                continue
            g = Game(
                league,
                h,
                a,
                t,
                row["hg"],
                row["ag"],
                probabilities(row["early"]) if row["early"] else None,
                probabilities(row["close"]) if row["close"] else None,
            )
            games[g.key] = g
        form = Form()
        for k in ("teams", "leagues", "market"):
            setattr(form, k, getattr(self.base, k).copy())
        for g in sorted(games.values(), key=lambda v: (v.tip, v.key)):
            if g.league == league and g.tip + 7 * DAY <= tip:
                form.learn(g)
        return form.features(league, panel["home"], panel["away"], tip)

    def prediction(self, view, snap):
        facts = {f.kind: f for f in snap.facts if f.source == SOURCE}
        if set(facts) != {"schedule", "panel"} or snap.scope != SCOPE:
            raise ValueError("unexpected forecast inputs")
        fact = facts["panel"]
        d = fact.data
        start = instant(d["starts_at"])
        if (
            not START <= start < END
            or start - snap.cutoff < LEAD
            or any(
                facts["schedule"].data[k] != d[k] for k in ("league", "home", "away", "starts_at")
            )
        ):
            raise ValueError("ineligible forecast")
        prices = {
            k: dict(at=stamp(fact.received_at), decimal=dict(zip(CLASSES, v, strict=True)))
            for k, v in d["odds"].items()
        }
        q = Question(
            Key(SCOPE, snap.event_id, "closing"), snap.cutoff, CLASSES, dict(prices=prices)
        )
        forecast = self.book.explain(q)
        p = forecast["anchor"]
        f = self.context(view, snap, d)
        x = regressors(p, {k: probabilities(v) for k, v in d["odds"].items()}, f)
        estimates = dict(
            anchor=list(p),
            books=list(forecast["closing"]),
            history=correct(p, x[:4] + x[6:], self.coef["history"]),
            full=correct(p, x, self.coef["full"]),
            outcome_fit=correct(p, x, self.coef["outcome_fit"]),
            independent=[(a + b) / 2 for a, b in zip(*f["goals"], strict=True)],
        )
        return dict(
            probabilities=dict(zip(CLASSES, estimates["outcome_fit"], strict=True)),
            models=estimates,
            features=json.loads(canonical(f)),
            league=d["league"],
            home=d["home"],
            away=d["away"],
            received=stamp(fact.received_at),
            modified=stamp(fact.published_at),
            odds=d["odds"],
            missing=forecast["missing"],
        )


def issue(db, trial, clock=now):
    at = clock()
    view = db.view(SCOPE)
    previous = {f.event_id for f in view.at(at, kind="prediction") if f.subject == NAME}
    count = 0
    for row in view.at(at, kind="schedule"):
        event = row.event_id
        if row.source != SOURCE or event in previous or row.revision != 1:
            continue
        start = instant(row.data["starts_at"])
        if not START <= start < END or start - clock() < LEAD + timedelta(seconds=1):
            continue
        pinned = db.view(SCOPE)
        count += decide(
            db,
            SCOPE,
            event,
            SOURCE,
            NAME,
            lambda s, pin=pinned: trial.prediction(pin, s),
            state_id=trial.id,
            clock=clock,
            watermark=pinned.watermark,
        )
    return count


def stats(rows, key):
    eligible = [r for r in rows if r.get(key) is not None]
    out = {}
    for model in CHOICES:
        values = [(r["models"][model], r[key]) for r in eligible]
        if not values:
            continue
        brier = fmean(
            0.5 * math.fsum((v - y) ** 2 for v, y in zip(p, t, strict=True)) for p, t in values
        )
        out[model] = dict(
            half_brier=brier, change=brier - out.get("anchor", {}).get("half_brier", brier)
        )
        if key == "outcome":
            out[model]["log_loss"] = fmean(-math.log(p[t.index(1)]) for p, t in values)
    return dict(n=len(eligible), scores=out)


def grade(db, trial, at):
    view = db.view(SCOPE)
    labels = results(view, at)
    schedules = {f.event_id: f for f in view.at(at, kind="schedule") if f.source == SOURCE}
    seen = set()
    rows = []
    for f in view.changes(at, kind="prediction"):
        if f.source != SYSTEM or f.subject != NAME:
            continue
        event = f.event_id
        body = f.data
        snap = check_input(db, f)
        prior = db.view(SCOPE, watermark=snap.watermark)
        output = body["output"]
        if (
            event in seen
            or f.revision != 1
            or body["state_id"] != trial.id
            or canonical(trial.prediction(prior, snap)) != canonical(output)
        ):
            raise ValueError("prediction audit failed")
        seen.add(event)
        lead = (instant(body["starts_at"]) - f.available_at).total_seconds()
        row = dict(
            event=event,
            league=output["league"],
            home=output["home"],
            away=output["away"],
            starts_at=body["starts_at"],
            issued=stamp(f.available_at),
            lead_seconds=lead,
            file_age_seconds=(f.available_at - instant(output["modified"])).total_seconds(),
            transfer=output["league"] not in TRAIN,
            models=output["models"],
            snapshot=body["snapshot_id"],
            state="pending",
        )
        label = labels.get(event)
        if (
            lead < LEAD.total_seconds()
            or event not in schedules
            or schedules[event].revision != 1
            or not snap.cutoff <= f.available_at
            or f.effective_at != instant(body["starts_at"])
        ):
            row["state"] = "invalid"
        elif label:
            r = label.data
            if label.available_at <= instant(body["starts_at"]) or any(
                r[k] != row[k] for k in ("league", "home", "away", "starts_at")
            ):
                row["state"] = "invalid"
            else:
                h, a = r["hg"], r["ag"]
                row.update(
                    state="graded",
                    outcome=[int(a > h), int(a == h), int(a < h)],
                    close=probabilities(r["close"]) if r["close"] else None,
                    changed=r["early"] != output["odds"]["Avg"],
                    result_revision=label.revision,
                )
        rows.append(row)
    groups = {}
    for k, v in (("transfer", True), ("source", False)):
        sample = [r for r in rows if r["transfer"] == v]
        groups[k] = dict(
            issued=len(sample),
            pending=sum(r["state"] == "pending" for r in sample),
            invalid=sum(r["state"] == "invalid" for r in sample),
            early_changed=sum(bool(r.get("changed")) for r in sample),
            close=stats(sample, "close"),
            outcome=stats(sample, "outcome"),
        )
    return dict(
        as_of=stamp(at),
        model=trial.id,
        watermark=view.watermark,
        verified=len(rows),
        unissued=sorted(set(schedules) - seen),
        groups=groups,
        rows=rows,
    )
