"""Grade prospectively issued W8 paper forecasts using only known outcomes."""

from collections import Counter

import numpy as np

from research.arena.data import require
from research.dynamic.market import execution
from research.edge.live import Reader
from research.frontier.archive import Fetch
from research.race.evaluate import facts
from research.rotation.grade import delayed, tape
from research.rotation.pilot import state
from statseye.core import instant, stamp
from statseye.nba import scope
from statseye.prospective import now

from .pilot import FOLDER, ROOT, UNTIL, decisions, setup


def settlements(rows):
    fetch = Fetch()
    fetch.folder = ROOT / "settlements"
    fetch.folder.mkdir(exist_ok=True)
    result = {}
    for tag in sorted({r["key"].rsplit("-", 2)[0] for r in rows}):
        page = fetch.get(event_ticker=tag, limit=1000)
        require(not page.get("cursor"), "partial settlements")
        complete = True
        for m in page["markets"]:
            require(m["event_ticker"] == tag, "wrong payout event")
            if m["status"] == "finalized" and m.get("settlement_value_dollars") is not None:
                result[m["ticker"]] = float(m["settlement_value_dollars"])
            else:
                complete = False
        if not complete or any(
            r["key"] not in result for r in rows if r["key"].rsplit("-", 2)[0] == tag
        ):
            key = next(reversed(fetch.hashes))
            raw = fetch.folder / (key + ".gz")
            raw.replace(fetch.folder / (key + "-" + fetch.hashes[key] + ".gz"))
    return result


def grade(model):
    at = now()
    require(at >= UNTIL, "await end of measurement")
    data = decisions(FOLDER, model)
    counts = Counter()
    items = []
    with Reader() as db:
        games, labels = facts(db.view(scope(2027)), at)
        for r in data:
            counts[r["reason"]] += 1
            if not r.get("lines"):
                continue
            event = r["event"]
            t = instant(r["issued"])
            if event not in games or instant(games[event].data["starts_at"]) != instant(r["tip"]):
                counts["rescheduled"] += 1
                continue
            if event not in labels:
                counts["pending_games"] += 1
                continue
            result = labels[event]
            require(t < result.available_at <= at, "premature result")
            future = delayed(r["lines"], tape(db, event, t, at), t)
            for i, line in enumerate(r["lines"]):
                box = result.data["players"].get(line["pid"])
                actual = np.nan
                if box and box["min"] > 0:
                    require(box["team_id"] == line["team"], "changed team")
                    actual = float(box["pts"] >= line["threshold"])
                items.append(dict(line, event=event, cut=t.timestamp(), future=future[i], y=actual))
    report = dict(asof=stamp(at), model=model, counts=counts, lines=len(items))
    if items:
        d = {
            k: np.array([r[k] for r in items])
            for k in ("event", "cut", "future", "asks", "y", "mid", "old", "new", "full", "half")
        }
        played = np.isfinite(d["y"])
        counts["played"] = int(played.sum())
        if played.any():
            report["brier"] = {
                k: np.mean((d[k][played] - d["y"][played]) ** 2)
                for k in ("old", "new", "mid", "half", "full")
            }
        report["observed_by_delay"] = np.isfinite(d["future"]).all(2).sum(0).tolist()
        state(ROOT / "grade.json", report)
        paid = settlements(items)
        actual = np.array([paid.get(r["key"], np.nan) for r in items])
        counts["unknown"] = int(np.isnan(actual).sum())
        if not counts["unknown"] and not counts["pending_games"]:
            report["execution"] = execution(
                d,
                {k: d[k] for k in ("half", "full")},
                np.zeros(len(items)),
                np.arange(len(items)),
                d["asks"],
                d["future"],
                actual,
            )
    state(ROOT / "grade.json", report)


if __name__ == "__main__":
    grade(setup()[2])
