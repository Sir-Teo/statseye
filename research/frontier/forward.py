"""One research snapshot from recorded inputs. Never writes predictions into the worker."""

import argparse
import json
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from statseye import Ledger
from statseye import nba_features as features
from statseye.core import canonical, digest, instant, stamp
from statseye.exchange import central
from statseye.learn import ROLE
from statseye.live_nba import Predictor
from statseye.nba import scope
from statseye.nba_feeds import SOURCE
from statseye.prospective import now
from statseye.replay import Deadline

from .archive import PLAN, ROOT
from .diagnostics import PROTOCOL
from .gamebook import verify
from .robustness import predict

LIVE = Path(".data/live/observations.sqlite")
NAMES = ("market", "control", "opportunity", "augmented")


def fit(at):
    # Same D3 estimator as the weekly comparison. All training labels must have matured.
    with np.load(ROOT / "kalshi.npz") as a:
        b = a["cut"] + 45000 <= at.timestamp()
        q, p, y = (a[k][b] for k in ("market", "opportunity", "y"))
    require(len(y) > 0, "no training lines")
    x = np.column_stack((np.ones(len(q)), q - 0.5, p - q))
    return np.linalg.solve(x.T @ x + 25 * np.eye(3), x.T @ (y - q))


def proposals(pred, model, snap, coef, schedule):
    deadline = Deadline(snap, instant(schedule.data["starts_at"]) - snap.cutoff, schedule.revision)
    frame = features.frame(deadline, pred.state, pred.state_id, SOURCE, pred.control["first"])
    _, profiles = features.inputs(frame)
    control = pred(snap)
    require(control["feature_id"] == frame["feature_id"], "changed inputs")
    idx = {pid: i for i, pid in enumerate(profiles)}
    if not idx:
        return []
    pmf = predict(model, np.array([[r[k] for k in ROLE] for r in profiles.values()]))
    rows = []
    for stat, book in control.get("books", {}).items():
        for ticker in sorted(central(book["quotes"])):
            pid, line, ask, no, base = book["quotes"][ticker]
            q = ask / (ask + no)
            p = float(pmf[stat][idx[pid], int(line) + 1 :].sum())
            mix = float(np.clip(q + coef @ np.array([1.0, q - 0.5, p - q]), 0.01, 0.99))
            rows.append(
                dict(
                    player=pid,
                    stat=stat,
                    line=line,
                    ticker=ticker,
                    market=q,
                    control=base,
                    opportunity=p,
                    augmented=mix,
                    expires=book["expires_at"],
                    revision=book["revision"],
                )
            )
    return rows


def capture():
    verify()
    artifact = ROOT / "opportunity-2027.npz"
    require(
        checksum(artifact)
        == json.loads((ROOT / "robustness.json").read_text())["costs"]["2027"]["sha256"],
        "model drift",
    )
    with np.load(artifact, allow_pickle=False) as model:
        frozen = dict(model)
    pred = Predictor(
        Path(".data/dec13.sqlite"),
        Path(".data/models/nba-2027.json"),
        "2026-12-13T05:00:00Z",
        Path(".data/arena/minutes-2027.json"),
    )
    require(LIVE.is_file(), "no recorded inputs")
    with Ledger(LIVE) as db:
        view = db.view(pred.scope)
        at = now()
        coef = fit(at)
        pred.prepare(view, at)
        games = {}
        for f in view.at(at, kind="schedule"):
            if (
                f.source != SOURCE
                or f.data["status"] != "scheduled"
                or instant(f.data["starts_at"]) <= at
            ):
                continue
            snap = view.snapshot(f.event_id, at, inputs_only=True)
            rows = proposals(pred, frozen, snap, coef, f)
            if rows:
                games[f.event_id] = dict(
                    snapshot=snap.to_dict()["snapshot_id"], starts=f.data["starts_at"], rows=rows
                )
        finished = now()
        require(finished >= at, "clock regression")
        for g in games.values():
            require(instant(g["starts"]) > finished, "past tip")
            g["rows"] = [r for r in g["rows"] if instant(r["expires"]) > finished]
        games = {k: v for k, v in games.items() if v["rows"]}
        require(games, "no fresh thresholds")
        payload = dict(
            cutoff=stamp(at),
            finished=stamp(finished),
            watermark=view.watermark,
            state=pred.state_id,
            control=pred.model,
            plan=PLAN,
            calibration=PROTOCOL,
            model=checksum(artifact),
            coefficients=coef.tolist(),
            training_data=checksum(ROOT / "kalshi.npz"),
            games=games,
        )
    key = digest(canonical(payload))
    path = ROOT / f"forward-{key}.json"
    with path.open("x") as stream:
        stream.write(canonical(payload))
    print(path, len(games), sum(len(g["rows"]) for g in games.values()))


def grade(data, labels, schedules):
    finished = instant(data["finished"])
    cases = []
    pending = []
    excluded = []
    skipped = 0
    for event, g in data["games"].items():
        require(instant(g["starts"]) > finished >= instant(data["cutoff"]), "late forecast")
        if (
            event not in schedules
            or schedules[event]["starts_at"] != g["starts"]
            or schedules[event]["status"] in ("postponed", "cancelled")
        ):
            excluded.append(event)
            continue
        if event not in labels:
            pending.append(event)
            continue
        released, box = labels[event]
        require(released > finished, "premature result")
        for row in g["rows"]:
            require(instant(row["expires"]) > finished, "stale forecast")
            actual = box.get(row["player"])
            if not actual or actual["min"] <= 0:
                skipped += 1
                continue
            y = int(actual[row["stat"]] > row["line"])
            cases.append([(row[k] - y) ** 2 for k in NAMES])
    scores = dict(zip(NAMES, np.mean(cases, axis=0).tolist(), strict=True)) if cases else {}
    return dict(pending=pending, excluded=excluded, skipped=skipped, n=len(cases), brier=scores)


def score(path):
    data = json.loads(path.read_text())
    require(path.stem == "forward-" + digest(canonical(data)), "forecast changed")
    require(LIVE.is_file(), "no recorded inputs")
    with Ledger(LIVE) as db:
        view = db.view(scope(2027))
        at = now()
        labels = {
            f.event_id: (f.available_at, f.data["players"])
            for f in view.at(at, kind="result")
            if f.source == SOURCE
        }
        schedules = {f.event_id: f.data for f in view.at(at, kind="schedule") if f.source == SOURCE}
        print(canonical(grade(data, labels, schedules)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--grade", type=Path)
    args = parser.parse_args()
    if args.grade:
        score(args.grade)
    else:
        capture()
