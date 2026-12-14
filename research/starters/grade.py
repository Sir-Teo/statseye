"""Validate each issue by replaying the upstream decision and recorded prefix."""

import json
from collections import defaultdict
from datetime import timedelta

import numpy as np

from research.arena.data import require
from research.arena.metrics import binary
from research.race.evaluate import facts
from research.receipt.grade import allowed
from research.receipt.project import catalog
from research.redistribution.grade import check
from research.rotation.pilot import slate
from statseye.core import canonical, digest, instant, stamp
from statseye.nba_feeds import SOURCE, final

from .audit import raw, starters
from .project import DAY, METHODS, external, project

LEAD = timedelta(minutes=30)


def labels(view, s, label):
    q = view.ledger._db.execute(
        """SELECT batches.provenance FROM facts JOIN batches ON facts.batch=batches.id
           WHERE scope=? AND event=? AND source=? AND kind='result' AND subject='_' AND revision=? AND batch<=?""",
        (view.scope.key, s.event_id, SOURCE, label.revision, view.watermark),
    ).fetchone()
    require(q and label.event_id == s.event_id, "missing provenance")
    data = raw(json.loads(q[0]))
    lookup = catalog()
    require(final(data, lookup, s.event_id, s.data).value == label.data, "changed label")
    return starters(data, lookup, s.event_id, s.data)


def derive(a, coef, old):
    news, meta = external(catalog(), DAY, old["event"], instant(old["cutoff"]))
    players = project(a, old, coef, news)
    return dict(news=news, receipt=meta, players=players)


def verify(row, trial, s, src, a, coef):
    require(row["model"] == trial and row["source_trial"] == src.trial, "trial identity")
    old = next(src.rows("AND hash=?", (row["source"],)), None)
    require(old is not None and digest(canonical(old)) == row["source"], "missing W11")
    check(old, s, src.trial)
    require(
        all(
            old[k] == row[k]
            for k in ("starts", "teams", "event", "cutoff", "snapshot", "watermark")
        )
        and old["finished"] == row["source_finished"]
        and instant(old["finished"]) <= instant(row["finished"])
        and allowed(
            instant(row["cutoff"]), instant(row["finished"]), instant(row["starts"]) - LEAD
        ),
        "source mismatch",
    )
    expected = derive(a, coef, old)
    require(all(expected[k] == row[k] for k in expected), "forecast drift")


def summarize(batch):
    target = []
    forecasts = defaultdict(list)
    missed = 0
    for row, truth in batch:
        require(set(truth) == set(row["teams"]), "unknown team")
        for five in truth.values():
            require(len(five) == 5, "incomplete label")
            missed += len(five - set(row["players"]))
        for pid, v in row["players"].items():
            require(
                v["team"] in truth
                and not any(pid in f for t, f in truth.items() if t != v["team"]),
                "player traded",
            )
            target.append(float(pid in truth[v["team"]]))
            for k in METHODS:
                forecasts[k].append(v["p"][k])
    return dict(
        games=len(batch),
        candidates=len(target),
        outside=missed,
        scores={k: binary(np.array(v), np.array(target)) for k, v in forecasts.items()},
    )


def grade(view, store, src, a, coef, at):
    games, results = facts(view, at)
    status = defaultdict(list)
    batch = []
    errors = {}
    audited = 0
    for event, s in games.items():
        if not slate(s) or not event.startswith("002"):
            continue
        try:
            tip = instant(s.data["starts_at"])
            if at < tip - LEAD:
                status["upcoming"].append(event)
                continue
            candidates = list(
                store.rows("AND event=? AND starts=? ORDER BY issued", (event, stamp(tip)))
            )
            for row in candidates:
                verify(row, store.trial, s, src, a, coef)
                audited += 1
            if not candidates:
                status["missed"].append(event)
                continue
            label = results.get(event)
            if label is None or at < max(label.available_at, tip + timedelta(hours=12)):
                status["pending"].append(event)
                continue
            require(label.available_at > tip and s.data["status"] == "final", "invalid result")
            batch.append((candidates[-1], labels(view, s, label)))
            status["graded"].append(event)
        except Exception as exc:
            errors[event] = str(exc)[:300]
    return dict(
        at=stamp(at),
        model=store.trial,
        status=dict(status),
        errors=errors,
        audited=audited,
        **summarize(batch),
    )
