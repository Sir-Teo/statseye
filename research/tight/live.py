"""Read-only matched live report. Does not retrain or change the active E1 trial."""

import json
from collections import Counter
from contextlib import closing
from datetime import timedelta

from research.arena.data import require
from research.race.evaluate import COMMON, EXTRA, facts, paired, sample
from research.race.models import LIVE
from research.race.models import ROOT as RACE
from research.race.store import Store
from statseye import Ledger
from statseye.core import instant, stamp
from statseye.exchange import EXCHANGE
from statseye.nba import scope
from statseye.prospective import now

from .fetch import ROOT


def slices(cases):
    cent = [c for c in cases if c["width"] <= 0.01 + 1e-12]
    fresh = [c for c in cent if 0 <= c["age"] <= 120]
    even = [c for c in fresh if abs(c["mid"] - 0.5) <= 0.05 + 1e-12]
    out = {}
    for name, values in [
        ("all", cases),
        ("one_cent", cent),
        ("fresh_cent", fresh),
        ("balanced", even),
    ]:
        metrics = paired(values, COMMON + EXTRA, interval=False)
        out[name] = dict(
            n=len(values),
            games=metrics["games"],
            brier={k: float(v["brier"]) for k, v in metrics.get("scores", {}).items()},
        )
    return out


def tracking(view, store, schedules, at):
    # Future quotes are diagnostic outcomes only. Use identical tickers even
    # if a different threshold has become the closest to even probability.
    errors = {k: [] for k in ("mid", "price", "informed", "width_model", "bounded", "independent")}
    games = set()
    available = 0
    for event, s in schedules.items():
        tip = instant(s.data["starts_at"])
        start = tip - timedelta(minutes=30)
        later = tip - timedelta(minutes=5)
        if later > at or s.data["status"] in ("cancelled", "postponed"):
            continue
        early = store.select(event, tip, start)
        late = store.select(event, tip, later)
        if not early or not late or early["teams"] != late["teams"]:
            continue

        def books(row):
            snap = view.ledger.view(view.scope, watermark=row["watermark"]).snapshot(
                row["event"], instant(row["cutoff"]), inputs_only=True
            )
            require(row["snapshot"] == snap.to_dict()["snapshot_id"], "tracking input changed")
            return {
                f.data["stat"]: f
                for f in snap.facts
                if f.source == EXCHANGE and f.kind == "player_book"
            }

        a, b = books(early), books(late)
        for line in early["lines"]:
            if (
                line["kind"] != "prop"
                or line["width"] > 0.01 + 1e-12
                or instant(line["expires"]) <= start
            ):
                continue
            source = a[line["stat"]]
            if not 0 <= (start - source.published_at).total_seconds() <= 120:
                continue
            available += 1
            f = b.get(line["stat"])
            if (
                not f
                or not 0 <= (later - f.published_at).total_seconds() <= 120
                or instant(f.data["expires_at"]) <= later
            ):
                continue
            quote = f.data["quotes"].get(line["key"])
            if not quote:
                continue
            pid, threshold, yes, no = quote
            require(pid == line["player"] and threshold == line["line"], "changed question")
            if yes + no > 1.05 + 1e-12:
                continue
            games.add(event)
            for k, v in errors.items():
                v.append((line[k] - (yes + 1 - no) / 2) ** 2)
    return dict(
        games=len(games),
        eligible=available,
        matched=len(errors["mid"]),
        mse={k: sum(v) / len(v) for k, v in errors.items() if v},
    )


def run(matched=None):
    s = json.loads((RACE / "status.json").read_text())
    require(LIVE.is_file() and (RACE / "decisions.sqlite").is_file(), "missing live data")
    with Ledger(LIVE) as db, closing(Store(RACE / "decisions.sqlite", s["trial"])) as store:
        db._db.execute("PRAGMA query_only=ON")
        store.db.execute("PRAGMA query_only=ON")
        at = now()
        view = db.view(scope(2027))
        labels = facts(view, at)
        out = dict(as_of=stamp(at), trial=store.trial, watermark=view.watermark, leads={})
        out["tracking"] = tracking(view, store, labels[0], at)
        for lead in (90, 30, 5):
            observed, groups, skip = sample(store, *labels, at, lead)
            cases = []
            states = Counter()
            for row, entries, _, _label in observed:
                snap = db.view(view.scope, watermark=row["watermark"]).snapshot(
                    row["event"], instant(row["cutoff"]), inputs_only=True
                )
                require(snap.to_dict()["snapshot_id"] == row["snapshot"], "changed forecast inputs")
                books = {
                    f.data["stat"]: f
                    for f in snap.facts
                    if f.source == EXCHANGE and f.kind == "player_book"
                }
                deadline = instant(row["starts"]) - timedelta(minutes=lead)
                for c in entries:
                    if c["kind"] != "prop":
                        continue
                    f = books[c["stat"]]
                    pid, line, yes, no = f.data["quotes"][c["key"]]
                    require(
                        pid == c["player"]
                        and line == c["line"]
                        and f.revision == c["revision"]
                        and abs(yes + no - 1 - c["width"]) < 1e-10,
                        "price identity mismatch",
                    )
                    c["age"] = (deadline - f.published_at).total_seconds()
                    cases.append(c)
                    states["healthy" if row["players"][pid]["healthy"] else "outage"] += 1
            if matched is not None and lead == 30:
                matched.extend(cases)
            out["leads"][str(lead)] = dict(
                events=groups, skipped=skip, states=states, slices=slices(cases)
            )
    return out


if __name__ == "__main__":
    result = run()
    (ROOT / "live.json").write_text(json.dumps(result, indent=2, allow_nan=False))
    print(result["as_of"])
    for lead, r in result["leads"].items():
        print(lead, r["events"])
        for k, m in r["slices"].items():
            print(
                k,
                m["n"],
                *[
                    round(m["brier"][n], 6)
                    for n in ("mid", "informed", "independent", "width_model", "bounded")
                    if n in m["brier"]
                ],
            )
