"""Read-only replay of live decisions against subsequent size-screened asks."""

import json
from collections import defaultdict
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import numpy as np

from research.arena.data import require
from research.frontier.archive import Fetch
from research.race.evaluate import facts, sample
from research.race.models import ROOT as RACE
from research.race.project import ROLE, SOURCE, Deadline, Engine, eligible, features, predict
from research.race.store import Store
from statseye import Ledger
from statseye.core import canonical, digest, instant, stamp
from statseye.exchange import EXCHANGE
from statseye.prospective import now

from .capture import ROOT, epoch, read_db
from .execution import intents, report
from .validate import brier, correlation, joint_adjust
from .venues import recorded


class Decisions(Store):
    def __init__(self, trial):
        self.trial = trial
        self.db = read_db(RACE / "decisions.sqlite")


class Reader(Ledger):
    def __init__(self):
        self._db = read_db()


def after(series, at):
    # Do not skip an unavailable first book to find a more favorable price.
    for ready, source, expires, quotes in series:
        if source >= at and ready >= source:
            if ready <= at + 90 and ready < expires:
                return ready, quotes
            return None
    return None


def player_inputs(row, db, engine, deadline, observed):
    view = db.view(engine.scope, watermark=row["watermark"])
    cutoff = instant(row["cutoff"])
    engine.prepare(view, cutoff)
    snap = view.snapshot(row["event"], cutoff, inputs_only=True)
    require(snap.to_dict()["snapshot_id"] == row["snapshot"], "snapshot drift")
    tip = instant(row["starts"])
    schedule = eligible(snap, engine.base.archived)
    require(schedule and schedule.data["participants"] == row["teams"], "schedule mismatch")
    frame = features.frame(
        Deadline(snap, tip - cutoff, schedule.revision),
        engine.base.state,
        engine.prior,
        SOURCE,
        engine.base.control["first"],
    )
    _, profiles = features.inputs(frame)
    idx = {(row["event"], p): i for i, p in enumerate(profiles)}
    if not idx:
        return [], {}, {}
    pmfs = predict(
        engine.artifacts["independent"], np.array([[v[k] for k in ROLE] for v in profiles.values()])
    )
    books = {
        f.data["stat"]: f for f in snap.facts if f.source == EXCHANGE and f.kind == "player_book"
    }
    rows = []
    for line in row["lines"]:
        if line["kind"] != "prop" or instant(line["expires"]) <= deadline:
            continue
        p, s, k = line["player"], line["stat"], line["key"]
        f = books[s]
        pid, x, a, no = f.data["quotes"][k]
        require(
            f.revision == line["revision"]
            and pid == p
            and x == line["line"]
            and abs((a + 1 - no) / 2 - line["mid"]) < 1e-10,
            "quote identity",
        )
        require(
            abs(pmfs[s][idx[row["event"], p], int(x) + 1 :].sum() - line["independent"]) < 1e-6,
            "independent drift",
        )
        r = dict(
            line,
            event=row["event"],
            age=(deadline - f.published_at).total_seconds(),
            asks=[a, no],
            time=deadline.timestamp(),
        )
        if k in observed:
            r["y"] = observed[k]
        rows.append(r)
    return rows, idx, pmfs


def materialize(row, db, engine, lead, observed):
    deadline = instant(row["starts"]) - timedelta(minutes=lead)
    rows, idx, pmfs = player_inputs(row, db, engine, deadline, observed)
    if not rows:
        return []
    path = ROOT / "shadow" / (digest(canonical(row)) + ".json")
    if lead == 30 and path.exists():
        shadow = json.loads(path.read_text())
        spec = Path(__file__).with_name("frozen.json")
        from research.arena.data import checksum

        require(
            shadow["rule"] == checksum(spec)
            and shadow["decision"] == path.stem
            and instant(shadow["recorded_at"]) <= deadline,
            "late or inconsistent paper record",
        )
        for r in rows:
            if r["width"] <= 0.01 + 1e-10:
                r["recorded_G4"] = shadow["predictions"][r["key"]]
    joint_adjust(rows, pmfs, idx, correlation())
    return [r for r in rows if 0 <= r["age"] <= 120 and r["width"] <= 0.01 + 1e-10]


def payouts(rows):
    fetch = Fetch()
    fetch.folder = ROOT / "settlements"
    fetch.folder.mkdir(parents=True, exist_ok=True)
    results = {}
    for tag in sorted({r["key"].rsplit("-", 2)[0] for r in rows}):
        markets = fetch.get(event_ticker=tag, limit=1000)
        require(not markets["cursor"], "paginated event")
        for m in markets["markets"]:
            require(m["event_ticker"] == tag, "wrong event")
            if m["status"] == "finalized" and m.get("settlement_value_dollars") is not None:
                results[m["ticker"]] = float(m["settlement_value_dollars"])
        # Retry partial settlement on a subsequent online refresh.
        if any(m["status"] != "finalized" for m in markets["markets"]):
            key = next(reversed(fetch.hashes))
            source = fetch.folder / (key + ".gz")
            source.rename(fetch.folder / (key + "-" + fetch.hashes[key] + ".gz"))
    return results


def simulate(rows, tape, result, lead):
    out = dict(tight=len(rows), retrospective=brier(rows))
    rs = [r for r in rows if r["key"] in result]
    out.update(
        settled=len(rs),
        no_minutes=sum("y" not in r for r in rs),
        different=sum("y" in r and result[r["key"]] != r["y"] for r in rs),
    )
    if not rs:
        return out
    events = np.array([r["event"] for r in rs])
    times = np.array([r["time"] for r in rs])
    asks = np.array([r["asks"] for r in rs])
    payouts = np.array([result[r["key"]] for r in rs])
    out["delays"] = {}
    for delay in [1, 3, 5, 15, 25]:
        if delay >= lead:
            continue
        later = np.full_like(asks, np.nan, dtype=float)
        lags = []
        for i, r in enumerate(rs):
            found = after(tape[r["event"], r["stat"]], r["time"] + delay * 60)
            if found and r["key"] in found[1]:
                ready, book = found
                pid, x, a, no = book[r["key"]]
                require(pid == r["player"] and x == r["line"], "execution identity")
                later[i] = [a, no]
                lags.append(ready - r["time"])
        scores = {}
        for k in ("mid", "independent", "informed", "fallback", "routed", "joint"):
            p = np.array([r[k] for r in rs])
            signals, side, _ = intents(p, asks, np.ones(len(rs), bool))
            scores[k] = report(
                signals, side, events, times, asks, later, payouts, np.full(len(rs), np.nan)
            )
        if lead == 30 and delay == 1:
            spec = json.loads(Path(__file__).with_name("frozen.json").read_text())
            forecasts = np.array(
                [r["mid"] + spec["independent_weight"] * (r["independent"] - r["mid"]) for r in rs]
            )
            logged = np.array(["recorded_G4" in r for r in rs])
            require(
                all(
                    abs(r["recorded_G4"] - forecasts[i]) < 1e-10
                    for i, r in enumerate(rs)
                    if logged[i]
                ),
                "shadow prediction drift",
            )
            for group, mask in [
                ("prior", times <= epoch(spec["decided_at"])),
                ("forward", times > epoch(spec["decided_at"])),
                ("logged", logged),
            ]:
                signals, side, _ = intents(forecasts, asks, mask, unit=spec["fee_unit"])
                scores["G4_" + group] = dict(
                    eligible=int(mask.sum()),
                    games_eligible=len(set(events[mask])),
                    **report(
                        signals,
                        side,
                        events,
                        times,
                        asks,
                        later,
                        payouts,
                        np.full(len(rs), np.nan),
                        unit=spec["fee_unit"],
                    ),
                )
        out["delays"][str(delay)] = dict(
            available=len(lags),
            median_seconds=float(np.median(lags)) if lags else None,
            scores=scores,
        )
    return out


def run():
    trial = json.loads((RACE / "status.json").read_text())["trial"]
    engine = Engine()
    tape = defaultdict(list)
    records = {}
    with Reader() as db, closing(Decisions(trial)) as store:
        store.db.execute("BEGIN")
        at = now()
        view = db.view(engine.scope)
        labels = facts(view, at)
        for e, t, f in recorded(db._db, view.watermark):
            r = f["value"]
            tape[e, r["stat"]].append(
                (t, epoch(f["published_at"]), epoch(r["expires_at"]), r["quotes"])
            )
        for lead in (90, 30, 5):
            observed, groups, skips = sample(store, *labels, at, lead)
            rows = []
            for row, cases, _, _ in sorted(observed, key=lambda a: a[0]["cutoff"]):
                rows.extend(
                    materialize(
                        row,
                        db,
                        engine,
                        lead,
                        {c["key"]: c["y"] for c in cases if c["kind"] == "prop"},
                    )
                )
            records[lead] = rows, groups
    values = payouts([r for rows, groups in records.values() for r in rows])
    return dict(
        as_of=stamp(at),
        trial=trial,
        watermark=view.watermark,
        leads={
            str(lead): dict(events=groups, **simulate(rows, tape, values, lead))
            for lead, (rows, groups) in records.items()
        },
    )


if __name__ == "__main__":
    result = run()
    (ROOT / "live.json").write_text(json.dumps(result, indent=2, allow_nan=False))
    print(result["as_of"], result["leads"]["30"]["events"])
