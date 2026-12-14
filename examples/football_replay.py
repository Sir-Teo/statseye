"""Exercise the same ledger, clock and state API against pinned NFL regular seasons."""

import argparse
import csv
import hashlib
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from io import StringIO
from pathlib import Path
from zoneinfo import ZoneInfo

from statseye import Fact, Ledger, Scope, timeline
from statseye.core import canonical, stamp
from statseye.state import EventFold, rating_difference, update_rating

SOURCE = "nflverse-schedule-v1"
START = 2019
END = 2025
LEADS = (1440, 30, 5)
LAG = timedelta(hours=12)
EASTERN = ZoneInfo("America/New_York")


def game(row):
    season = int(row["season"])
    tip = datetime.strptime(row["gameday"] + " " + row["gametime"], "%Y-%m-%d %H:%M")
    tip = tip.replace(tzinfo=EASTERN).astimezone(UTC)
    home, away = row["home_team"], row["away_team"]
    scores = [int(row[k]) for k in ("home_score", "away_score")]
    if min(scores) < 0 or scores[0] - scores[1] != int(row["result"]):
        raise ValueError("invalid score or margin")
    if row["location"] not in ("Neutral", "Home"):
        raise ValueError("unknown venue")
    base = dict(
        scope=Scope("american-football", "nfl", str(season)),
        source=SOURCE,
        event_id=row["game_id"],
        effective_at=tip,
        basis="estimated",
        revision=1,
    )
    yield Fact(
        **base,
        kind="schedule",
        ready_at=tip - timedelta(days=2),
        value={
            "participants": [home, away],
            "starts_at": stamp(tip),
            "status": "scheduled",
            "neutral": row["location"] == "Neutral",
        },
    )
    yield Fact(
        **base,
        kind="result",
        ready_at=tip + LAG,
        value={"points": dict(zip((home, away), scores, strict=True))},
    )


def sides(schedule):
    return tuple("LV" if p == "OAK" else p for p in schedule["participants"])


def update(state, completed):
    (schedule,) = completed.context
    data = schedule.data
    h, a = data["participants"]
    score = completed.result.data["points"]
    delta = score[h] - score[a]
    update_rating(state, sides(data), delta, home_bonus=0 if data["neutral"] else 2, rate=0.06)
    state["games"] += 1
    state["ties"] += int(delta == 0)


def verify(db, season, rows):
    scope = Scope("american-football", "nfl", str(season))
    view = db.view(scope, mode="historical")
    end = datetime(season + 1, 3, 1, tzinfo=UTC)
    if any(db.view(scope).changes(end)):
        raise ValueError("unexpected recorded observations")
    stream = timeline(view, source=SOURCE, until=end, leads=[timedelta(minutes=n) for n in LEADS])
    fold = EventFold(
        scope, SOURCE, Counter, update, version="football-example-v1", context=["schedule"]
    )
    # Reference computed directly from the CSV. Compare every game, deadline and result count.
    by_id = {
        r["game_id"]: datetime.fromisoformat(r["gameday"] + "T" + r["gametime"])
        .replace(tzinfo=EASTERN)
        .astimezone(UTC)
        for r in rows
    }
    arrivals = sorted((by_id[r["game_id"]] + LAG, r["game_id"], r) for r in rows)
    seen = set()
    reference = defaultdict(float)
    cursor = 0
    for decision, state, _ in fold.decisions(stream):
        snap = decision.snapshot
        key = (snap.event_id, decision.lead // timedelta(minutes=1))
        if key in seen or snap.cutoff != by_id[snap.event_id] - decision.lead:
            raise ValueError("unexpected or repeated deadline")
        seen.add(key)
        while cursor < len(arrivals) and arrivals[cursor][0] <= snap.cutoff:
            _, _, past = arrivals[cursor]
            h, a = (past[k] if past[k] != "OAK" else "LV" for k in ("home_team", "away_team"))
            surprise = int(past["result"]) - (
                reference[h] - reference[a] + 2 * (past["location"] == "Home")
            )
            reference[h] += 0.06 * surprise
            reference[a] -= 0.06 * surprise
            cursor += 1
        (schedule,) = snap.facts
        if schedule.kind != "schedule" or state["games"] != cursor:
            raise ValueError("incorrect as-of history")
        h, a = sides(schedule.data)
        if abs(rating_difference(state, (h, a), 0) - (reference[h] - reference[a])) > 1e-9:
            raise ValueError("rating mismatch")
    state, _ = fold.read(end)
    if seen != {(event, lead) for event in by_id for lead in LEADS} or state["games"] != len(rows):
        raise ValueError("incomplete replay")
    return {"games": state["games"], "ties": state["ties"], "deadlines": len(seen)}


def run(path, ledger):
    manifest = Path(__file__).resolve().parents[1] / "research/trials.sha256"
    (sha,) = [
        line.split()[0] for line in manifest.read_text().splitlines() if line.endswith("  nfl.csv")
    ]
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != sha:
        raise ValueError("NFL sample checksum mismatch")
    groups = defaultdict(list)
    for r in csv.DictReader(StringIO(payload.decode())):
        if r["game_type"] == "REG" and START <= int(r["season"]) <= END:
            groups[int(r["season"])].append(r)
    if len(groups) != 7 or sum(map(len, groups.values())) != 1871:
        raise ValueError("incomplete football archive")
    with Ledger(ledger) as db:
        db.append(
            (f for rows in groups.values() for r in rows for f in game(r)),
            provenance={"sha256": sha, "adapter": SOURCE},
        )
        db.verify()
        return {n: verify(db, n, rows) for n, rows in groups.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path(".data/nfl.csv"))
    parser.add_argument("--db", type=Path, default=Path(".data/nfl.sqlite"))
    args = parser.parse_args()
    print(canonical(run(args.input, args.db)))
