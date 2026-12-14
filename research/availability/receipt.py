"""Reconstruct player listings and an injury-feed outage from a recorded decision."""

import json
from datetime import datetime

import numpy as np
from scipy.special import expit

from research.arena.data import require
from research.arena.games import no_report
from research.arena.rotation import raw as tree
from research.frontier.counts import get
from research.participation.data import team_history
from research.participation.fit import NAMES, history
from research.prior.select import parse
from research.receipt.project import ROLE, SOURCE, Deadline, eligible, features, past, project
from research.starters.audit import LIVE, raw
from statseye.core import canonical, digest, instant
from statseye.exchange import SERIES, url
from statseye.nba_feeds import ET

from .data import PRODUCTS
from .transfer import FREEZE, predict


def latest(records, cut, watermark):
    return max(
        (
            p
            for p in records
            if p.get("watermark", watermark + 1) <= watermark
            and instant(p["finished"]) <= cut
            and any(r.get("series") in SERIES for r in p["requests"])
        ),
        key=lambda p: instant(p["finished"]),
        default=None,
    )


def read_poll(cut, watermark):
    path = LIVE / f"polls-{cut.astimezone(ET).date()}.jsonl"
    if not path.exists():
        return None
    with path.open() as stream:
        return latest((json.loads(line) for line in stream if line.endswith("\n")), cut, watermark)


def listings(poll, row, cat, players, reader=raw):
    cut = instant(row["cutoff"])
    require(
        poll and poll["watermark"] <= row["watermark"] and instant(poll["finished"]) <= cut,
        "missing poll",
    )
    codes = {v: k for k, v in cat.teams.items()}
    home, away = [codes[k] for k in row["teams"]]
    tip = instant(row["starts"]).astimezone(ET)
    tag = f"{tip:%y%b%d}{away}{home}".upper()
    requests = [q for q in poll["requests"] if q.get("series") in SERIES]
    require(
        len(requests) == len(SERIES)
        and {q["series"] for q in requests} == set(SERIES)
        and set(poll.get("exchange", {})) == set(SERIES),
        "missing series",
    )
    seen = set()
    index = {pid: i for i, pid in enumerate(players)}
    count = np.zeros((len(players), 6))
    hashes = []
    for q in requests:
        s = q["series"]
        require(q.get("pages") and "error" not in q, "incomplete series")
        cursor = ""
        for j, page in enumerate(q["pages"]):
            require((j == 0 or cursor) and page["url"] == url(s, cursor), "incomplete pagination")
            source = instant(page["response_at"])
            received = instant(page["received_at"])
            require(
                source <= received <= instant(poll["finished"])
                and instant(q["requested_at"]) <= received
                and (cut - source).total_seconds() <= 180,
                "stale response",
            )
            payload = reader(page)
            cursor = payload["cursor"]
            hashes.append(page["sha256"])
            for r in payload["markets"]:
                if r["event_ticker"] != s + "-" + tag:
                    continue
                require(r["ticker"] not in seen, "duplicate market")
                seen.add(r["ticker"])
                item = parse(r, cat)
                if not item:
                    continue
                _, team, pid, stat, _ = item
                if pid not in index or players[pid]["team"] != team:
                    continue
                t = max(datetime.fromisoformat(r[k]) for k in ("created_time", "open_time"))
                if t > cut:
                    continue
                i = index[pid]
                count[i, PRODUCTS.index(stat)] += 1
                count[i, -1] = max(count[i, -1], (cut - t).total_seconds() / 3600)
        require(cursor == "", "missing page")
    require(count[:, :5].sum() > 0, "no matched listings")
    return count, dict(finished=poll["finished"], hashes=hashes, reason=None)


def profiles_at(engine, db, row, w9, players):
    cut = instant(row["cutoff"])
    view = db.view(engine.scope, watermark=row["watermark"])
    snap = view.snapshot(row["event"], cut, inputs_only=True)
    s = eligible(snap, engine.base.archived)
    frame = features.frame(
        Deadline(snap, instant(row["starts"]) - cut, s.revision),
        engine.base.state,
        engine.prior,
        SOURCE,
        engine.base.control["first"],
    )
    require(
        frame["feature_id"] == row["feature"] and frame["snapshot_id"] == row["snapshot"],
        "feature drift",
    )
    _, profiles = features.inputs(frame)
    ids = list(players)
    x = np.array([[profiles[pid][k] for k in ROLE] for pid in ids], float)
    blind = np.empty(len(ids))
    for team in row["teams"]:
        ix = [i for i, pid in enumerate(ids) if players[pid]["team"] == team]
        if not ix:
            continue
        games = [past(view, g, w9["prior"], team) for g in engine.base.state.teams[team]]
        h = team_history([ids[i] for i in ix], games)
        z = history(no_report(x[ix]), h)
        blind[ix] = expit([tree(w9["blind"], r) for r in z])
    return dict(
        event=np.full(len(ids), row["event"]),
        priorblind=blind,
        prior30=np.array([v["p"]["full"] for v in players.values()]),
        role=get(x, "role_min"),
        fraction=get(x, "fraction"),
        recent=get(x, "min_10"),
        status30=np.column_stack([get(x, k.lower()) for k in NAMES]),
        statusblind=np.zeros((len(ids), 5)),
    )


def apply(engine, db, row, w9, trend, cat, models):
    require(instant(row["cutoff"]).timestamp() >= FREEZE, "pre-training decision")
    source = project(engine, db, row, w9, trend)
    players = source["players"]
    a = profiles_at(engine, db, row, w9, players)
    try:
        poll = read_poll(instant(row["cutoff"]), row["watermark"])
        tab, receipt = listings(poll, row, cat, players)
    except (ValueError, KeyError, TypeError, OSError, EOFError) as exc:
        tab = np.zeros((len(players), 6))
        receipt = dict(finished=None, hashes=[], reason=str(exc)[:100])
    a["listing30"] = tab
    out = {h: predict(a, models, h)[0] for h in ("blind", "30")}
    result = {}
    for i, (pid, v) in enumerate(players.items()):
        values = {h: {k: float(p[i]) for k, p in arm.items()} for h, arm in out.items()}
        result[pid] = dict(
            team=v["team"], p=values, listed=int(tab[i, :5].sum()), missing=v["missing"]
        )
    return dict(
        event=row["event"],
        teams=row["teams"],
        starts=row["starts"],
        cutoff=row["cutoff"],
        watermark=row["watermark"],
        source=digest(canonical(row)),
        source_finished=row["finished"],
        receipt=receipt,
        players=result,
        lines=[],
    ), source
