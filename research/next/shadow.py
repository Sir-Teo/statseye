"""Prospective, timestamped H1 estimates. Never rescore a missed pregame window."""

import argparse
import json
import time
import traceback
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import numpy as np

from research.arena.data import checksum, require
from research.edge.execution import intents, report
from research.edge.live import Decisions, Reader, payouts, player_inputs
from research.edge.news import changes
from research.race.evaluate import facts
from research.race.models import ROOT as RACE
from research.race.project import Engine
from statseye.core import canonical, digest, instant, stamp
from statseye.prospective import now

from .depth import ROOT, epoch, walk
from .experiment import estimate, indicators
from .liquidity import load, observation, summarize

HERE = Path(__file__).parent
MODEL = HERE / "model.json"
FOLDER = ROOT / "forecasts"


def recent(db, row):
    updates = db._db.execute(
        """SELECT event,available,body FROM facts WHERE event=? AND kind='availability'
     AND source='nba-observed-v1' AND batch<=? AND available<=? ORDER BY available,revision""",
        (row["event"], row["watermark"], row["cutoff"]),
    )
    return list(
        changes((event, epoch(ts), json.loads(body)["value"]) for event, ts, body in updates)
    )


def forecast(db, row, engine, model):
    cutoff = instant(row["cutoff"])
    require(epoch(row["cutoff"]) > model["start"] >= model["released"], "release time")
    lines, idx, pmfs = player_inputs(row, db, engine, instant(row["finished"]), {})
    if not lines:
        return []
    for r in lines:
        r.update(
            cut=cutoff.timestamp(),
            pid=r["player"],
            threshold=int(r["line"] + 0.5),
            midpoint=r["mid"],
            ticker=r["key"],
            age=r["age"] - (epoch(row["finished"]) - epoch(row["cutoff"])),
        )
    signals = estimate(lines, idx, pmfs, indicators(lines, recent(db, row)), model)
    return [
        dict(
            key=r["key"],
            width=r["width"],
            mid=r["mid"],
            independent=r["independent"],
            informed=r["informed"],
            asks=r["asks"],
            expires=r["expires"],
            published=r["cut"] - r["age"],
            **{k: float(v[i]) for k, v in signals.items()},
        )
        for i, r in enumerate(lines)
    ]


def record(db, store, engine, model, games):
    for event, s in games.items():
        if s.data["status"] != "scheduled":
            continue
        deadline = instant(s.data["starts_at"]) - timedelta(minutes=30)
        if not deadline - timedelta(minutes=90) <= now() < deadline:
            continue
        row = store.latest(event)
        if (
            not row
            or row["teams"] != s.data["participants"]
            or row["starts"] != s.data["starts_at"]
        ):
            continue
        key = digest(canonical(row))
        path = FOLDER / (key + ".json")
        if path.exists() or not 0 <= (now() - instant(row["finished"])).total_seconds() <= 180:
            continue
        lines = forecast(db, row, engine, model)
        at = now()
        if at > deadline or not lines:
            continue
        item = dict(
            issued=stamp(at),
            decision=key,
            trial=store.trial,
            model=checksum(MODEL),
            event=event,
            lines=[r for r in lines if instant(r["expires"]) > at],
        )
        if item["lines"]:
            with path.open("x") as f:
                print(canonical(item), file=f)


def select(row, deadline, store):
    key = digest(canonical(row))
    path = FOLDER / (key + ".json")
    if not path.exists():
        return None
    item = json.loads(path.read_text())
    require(
        item["decision"] == key
        and item["model"] == checksum(MODEL)
        and item["event"] == row["event"]
        and item["trial"] == store.trial
        and instant(row["finished"]) <= instant(item["issued"]) <= deadline,
        "invalid paper record",
    )
    return [
        r
        for r in item["lines"]
        if r["width"] <= 0.01 + 1e-10
        and 0 <= deadline.timestamp() - r["published"] <= 120
        and instant(r["expires"]) > deadline
    ]


def evaluate(lines, at, series, settled):
    prices = np.full((len(lines), 2), np.nan)
    lags = []
    for i, r in enumerate(lines):
        tick = observation(series, r["key"], at + 60)
        if tick and tick[1]:
            lags.append(tick[0] - at)
            for side, ladder in enumerate(tick[1]):
                value = walk(ladder, 1, r["asks"][side])
                if value["full"]:
                    prices[i, side] = value["mean"]
    out = dict(
        n=len(lines), observations=len(lags), median_lag=float(np.median(lags)) if lags else None
    )
    if not lines:
        return out
    actual = np.array([settled.get(r["key"], np.nan) for r in lines])
    asks = np.array([r["asks"] for r in lines])
    valid = np.isfinite(actual)
    out["settled"] = int(valid.sum())
    for name in ["independent", "informed", "discrete", "revision", "mid"]:
        p = np.array([r[name] for r in lines])
        use, side, _ = intents(p, asks, np.ones(len(lines), bool), unit=10000)
        choice = prices[np.arange(len(lines)), side]
        out[name] = dict(
            signals=int(use.sum()),
            visible_at_limit=int(np.sum(use & np.isfinite(choice))),
            graded=report(
                use & valid,
                side,
                np.zeros(len(lines)),
                np.full(len(lines), at),
                asks,
                prices,
                actual,
                np.full(len(lines), np.nan),
                unit=10000,
            ),
        )
    return out


def evaluate_day(store, games, labels, first):
    tape, _, _ = load()
    results = {}
    for event, s in games.items():
        tip = instant(s.data["starts_at"])
        deadline = tip - timedelta(minutes=30)
        if not first <= deadline <= now() or s.data["status"] in ("postponed", "cancelled"):
            continue
        row = store.select(event, tip, deadline)
        lines = (
            select(row, deadline, store) if row and row["teams"] == s.data["participants"] else None
        )
        if lines is None:
            results[event] = dict(missed=True)
            continue
        verified = event in labels and labels[event].available_at > deadline
        actual = payouts(lines) if verified and lines else {}
        results[event] = evaluate(lines, deadline.timestamp(), tape[event], actual)
    return results


def main(until):
    FOLDER.mkdir(parents=True, exist_ok=True)
    marker = ROOT / "started"
    if not marker.exists():
        marker.write_text(stamp(now()))
    first = instant(marker.read_text())
    trial = json.loads((RACE / "status.json").read_text())["trial"]
    model = json.loads(MODEL.read_text())
    require(
        checksum(MODEL) == json.loads((HERE / "experiment.json").read_text())["model"],
        "unregistered fit",
    )
    engine = Engine()
    refresh = 0
    results = {}
    with Reader() as db, closing(Decisions(trial)) as store:
        while time.time() < until:
            try:
                games, labels = facts(db.view(engine.scope), now())
                record(db, store, engine, model, games)
                if time.time() >= refresh:
                    refresh = time.time() + 180
                    summarize()
                    results = evaluate_day(store, games, labels, first)
                status = dict(
                    at=stamp(now()),
                    until=until,
                    trial=trial,
                    model=checksum(MODEL),
                    snapshots=len(list(FOLDER.glob("*.json"))),
                    events=results,
                )
            except Exception as err:
                traceback.print_exc()
                status = dict(at=stamp(now()), error=str(err))
            tmp = ROOT / "shadow.tmp"
            tmp.write_text(json.dumps(status, indent=2, allow_nan=False))
            tmp.replace(ROOT / "shadow.json")
            time.sleep(max(0, min(20, until - time.time())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--until", type=epoch, required=True)
    main(parser.parse_args().until)
