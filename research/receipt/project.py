"""Participation forecasts at a saved E1 input watermark, with local PDF enrichment."""

import gzip
import hashlib
import json
import re
from datetime import datetime, timedelta
from functools import lru_cache
from pathlib import Path

import numpy as np
from scipy.special import expit

from research.arena.data import checksum, require
from research.arena.rotation import evaluate, raw
from research.frontier.counts import get
from research.participation.data import COLS, NAMES, snapshot, team_history
from research.participation.fit import history, roster
from research.race.models import LIVE
from research.race.project import ROLE, SOURCE, Deadline, eligible, features
from statseye.core import canonical, digest, instant, stamp
from statseye.nba_feeds import ET, Catalog, norm, pdf_rows

from .transport import CACHE, HERE, ROOT, W9, mask_path

METHODS = ("B1", "full", "weekly", "compact", "stripped")


def reasons(rows, catalog, day):
    result = {}
    current = team = None
    rows = list(rows)

    def continuation(i):
        return 0 <= i < len(rows) and not any(rows[i][:5]) and bool(rows[i][5])

    for i, row in enumerate(rows):
        when, _, name, player, status, reason = row
        if when == "Game Date Game Time":
            continue
        if re.match(r"\d\d/\d\d/\d{4}", when):
            current = datetime.strptime(when[:10], "%m/%d/%Y").date().isoformat()
            team = None
        if current != day:
            continue
        if name:
            team = catalog.teams.get(catalog.names.get(norm(name)))
        if not team or not player or not status:
            continue
        # A two-line injury reason is centered around the name on its own two baselines.
        if not reason and continuation(i - 1) and continuation(i + 1):
            left, right = rows[i - 1][5], rows[i + 1][5]
            if left.startswith("Injury/Illness - ") and " - " not in right:
                reason = left + " " + right
        key = (team, player, status)
        value, _, detail = reason.partition(" - ")
        result[key] = (value, detail) if key not in result and value else None
    return result


@lru_cache(maxsize=1)
def catalog():
    return Catalog(Path(".data/nba"), 2027)


@lru_cache(maxsize=24)
def document(sha, publication):
    require(re.fullmatch("[0-9a-f]{64}", sha), "invalid provenance")
    content = gzip.decompress((LIVE.parent / "raw" / (sha + ".gz")).read_bytes())
    require(hashlib.sha256(content).hexdigest() == sha, "PDF hash mismatch")
    return reasons(
        pdf_rows(content, publication), catalog(), str(publication.astimezone(ET).date())
    )


def reports(view, event, cut):
    rows = []
    info = {}
    revision = 0
    sql = """SELECT f.available,f.revision,f.body,b.provenance FROM facts f JOIN batches b ON b.id=f.batch
            WHERE f.scope=? AND f.event=? AND f.source=? AND f.kind='availability' AND f.subject='_'
            AND f.basis='recorded' AND f.batch<=? AND +f.available<=? ORDER BY f.available,f.revision DESC"""
    params = (view.scope.key, event, SOURCE, view.watermark, stamp(cut))
    for available, rev, body, meta in view.ledger._db.execute(sql, params):
        if rev <= revision:
            continue
        revision = rev
        r = json.loads(body)
        if r["withdrawn"]:
            rows.clear()
            info = {}
            continue
        pub = instant(r["published_at"])
        require(
            pub <= instant(r["received_at"]) <= instant(available) <= cut,
            "invalid receipt sequence",
        )
        rows.append((pub.timestamp(), r["value"]["players"]))
        info = dict(
            publication=stamp(pub),
            received=r["received_at"],
            available=available,
            revision=rev,
            sha=json.loads(meta).get("sha256"),
            listed=len(rows[-1][1]),
            count=len(rows),
            coverage=r["value"]["coverage"],
            unresolved=len(r["value"]["unresolved"]),
        )
    if rows:
        info["recovered"] = 0
        try:
            lookup = document(info["sha"], instant(info["publication"]))
            for v in rows[-1][1].values():
                reason = lookup.get((v["team_id"], v["name"], v["status"]))
                if reason is not None:
                    v["reason"], v["detail"] = reason
                    info["recovered"] += 1
        except Exception as exc:
            info["pdf_error"] = str(exc)[:180]
    return rows, info


def past(view, game, prior, team):
    if game.event_id in prior:
        status = {p: s for p, (t, s) in prior[game.event_id].items() if t == team}
    else:
        old = view.snapshot(game.event_id, game.tip - timedelta(minutes=30), inputs_only=True)
        report = next(
            (f for f in old.facts if f.source == SOURCE and f.kind == "availability"), None
        )
        status = (
            {}
            if not report
            else {p: v["status"] for p, v in report.data["players"].items() if v["team_id"] == team}
        )
    return {p: (v["min"], v["pts"]) for p, v in game.players.items()}, status


def models(engine):
    pin = json.loads((HERE / "seed.json").read_text())
    fit = json.loads((W9 / "fit.json").read_text())
    transfer = json.loads((HERE / "transport.json").read_text())
    forest = CACHE / "forest-2027.json"
    require(
        checksum(ROOT / "initial.json") == pin["initial"]
        and pin["input"] == fit["file"]
        and checksum(ROOT / "compact.json") == transfer["artifact"]
        and checksum(HERE / "plan.md") == transfer["plan"]
        and checksum(forest) == fit["fits"]["2027"]["model"],
        "unregistered inputs",
    )
    initial = json.loads((ROOT / "initial.json").read_text())
    require(set(initial["prior"]) == engine.base.archived, "archive drift")
    return dict(
        **initial,
        **json.loads(forest.read_text()),
        compact=json.loads((ROOT / "compact.json").read_text()),
    )


def project(engine, db, row, a, trend):
    event = row["event"]
    cut = instant(row["cutoff"])
    tip = instant(row["starts"])
    view = db.view(engine.scope, watermark=row["watermark"])
    engine.prepare(view, cut)
    snap = view.snapshot(event, cut, inputs_only=True)
    s = eligible(snap, engine.base.archived)
    require(
        s and instant(s.data["starts_at"]) == tip and s.data["participants"] == row["teams"],
        "different schedule",
    )
    frame = features.frame(
        Deadline(snap, tip - cut, s.revision),
        engine.base.state,
        engine.prior,
        SOURCE,
        engine.base.control["first"],
    )
    require(
        frame["feature_id"] == row["feature"] and frame["snapshot_id"] == row["snapshot"],
        "input drift",
    )
    _, profiles = features.inputs(frame)
    require(profiles and profiles.keys() == row["players"].keys(), "candidate drift")
    items, info = reports(view, event, cut)
    require(
        info.get("publication") == row["report"] and info.get("available") == frame["report_at"],
        "report drift",
    )
    results = {}
    for team in row["teams"]:
        ids = list(frame["teams"][team]["roles"])
        if not ids:
            continue
        x = np.array([[profiles[pid][k] for k in ROLE] for pid in ids], float)
        games = [past(view, g, a["prior"], team) for g in engine.base.state.teams[team]]
        h = team_history(ids, games)
        path = snapshot(items, team, ids, h[:, 0], h[:, 1], cut.timestamp())
        require(
            np.allclose(h[:, 0], get(x, "role_min"), atol=1e-9, rtol=0)
            and np.allclose(path[:, : len(COLS)], x[:, COLS], atol=1e-9, rtol=0),
            "history or report drift",
        )
        missing = not bool(get(x, "team_report")[0])
        club = np.zeros(len(ids), int)
        p = {}
        for key, model in (("full", "full"), ("compact", "compact"), ("stripped", "full")):
            z = mask_path(path, compact=key == "compact", blind=key == "stripped")
            m = history(x, h) if missing else roster(x, h, z, club)
            tree = a["blind" if missing else model]
            p[key] = expit([raw(tree, r) for r in m])
        flags = np.column_stack([get(x, k.lower()) for k in NAMES])
        design = trend.design(ids, [team] * len(ids), p["full"], flags)
        p["weekly"] = trend.forecast(design)
        for i, pid in enumerate(ids):
            entry, duration = evaluate(engine.base.shadow, x[i], missing=missing)
            other = row["players"][pid]
            source = "fallback" if missing else "independent"
            require(
                other["team"] == team and abs(entry - other[source]["play"]) < 1e-10, "B1 drift"
            )
            values = dict(B1=float(entry), **{k: float(v[i]) for k, v in p.items()})
            require(all(0 <= v <= 1 for v in values.values()), "invalid probability")
            results[pid] = dict(
                team=team,
                missing=missing,
                conditional=float(duration),
                p=values,
                design=design[i].tolist(),
            )
    require(results.keys() == profiles.keys(), "lost candidates")
    return dict(
        event=event,
        starts=row["starts"],
        cutoff=row["cutoff"],
        watermark=row["watermark"],
        teams=row["teams"],
        source=digest(canonical(row)),
        snapshot=row["snapshot"],
        feature=row["feature"],
        heartbeat=row["heartbeat"],
        health=row["health"],
        report=info,
        players=results,
        lines=[],
    )
