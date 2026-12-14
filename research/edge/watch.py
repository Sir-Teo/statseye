"""Bounded read-only shadow study. Write only under .data/edge."""

import argparse
import json
import time
import traceback
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

from research.arena.data import checksum, require
from research.race.models import ROOT as RACE
from statseye.core import canonical, digest, stamp
from statseye.nba_feeds import Catalog
from statseye.prospective import now

from .capture import ROOT, capture, endpoints, epoch, read_db, schedule
from .live import Decisions
from .live import run as scores
from .venues import run as venues

SPEC = Path(__file__).with_name("frozen.json")
IDENTITY = "434cfebf53079d90a822904b875740d5abe22654be804a0e8d4e1c27a0164eed"


def publish(name, data):
    with NamedTemporaryFile("w", dir=ROOT, delete=False) as f:
        json.dump(data, f, indent=2, allow_nan=False)
    Path(f.name).replace(ROOT / name)


def forward(row, spec):
    # Log every version. The replay independently selects only the final
    # original E1 row before the deadline under its original timing rules.
    deadline = epoch(row["starts"]) - 60 * spec["lead_minutes"]
    if not epoch(spec["decided_at"]) < epoch(row["finished"]) <= deadline:
        return None
    predictions = {}
    for r in row["lines"]:
        if (
            r["kind"] != "prop"
            or r["width"] > spec["max_width"] + 1e-10
            or epoch(r["expires"]) <= epoch(row["finished"])
        ):
            continue
        predictions[r["key"]] = r["mid"] + spec["independent_weight"] * (
            r["independent"] - r["mid"]
        )
    return dict(
        event=row["event"],
        issued=row["finished"],
        decision=digest(canonical(row)),
        rule=IDENTITY,
        predictions=predictions,
    )


def record(spec, trial, ends):
    with closing(Decisions(trial)) as store:
        for event in ends:
            row = store.latest(event)
            if not row:
                continue
            item = forward(row, spec)
            if item is None:
                continue
            at = now()
            if at.timestamp() > epoch(row["starts"]) - spec["lead_minutes"] * 60:
                continue
            folder = ROOT / "shadow"
            folder.mkdir(exist_ok=True)
            path = folder / (item["decision"] + ".json")
            if not path.exists():
                item["recorded_at"] = stamp(at)
                publish(path.relative_to(ROOT), item)


def main(until):
    require(checksum(SPEC) == IDENTITY, "changed G4")
    spec = json.loads(SPEC.read_text())
    trial = json.loads((RACE / "status.json").read_text())["trial"]
    codes = {v: k for k, v in Catalog(Path(".data/nba"), 2027).teams.items()}
    refresh = 0
    last = 0
    while time.time() < until:
        active = {}
        try:
            with closing(read_db()) as db:
                events = schedule(db)
            active = {
                k: s
                for k, s in events.items()
                if s["status"] == "scheduled"
                and 0 < epoch(s["starts_at"]) - time.time() < 10800
                and epoch(s["starts_at"]) <= until
            }
            record(spec, trial, active)
            if time.time() - last >= 60:
                last = time.time()
                # If the session capture ends early, keep the public feeds running to tip.
                if active and last - (ROOT / "requests.jsonl").stat().st_mtime > 100:
                    for e, s in active.items():
                        for kind, url in endpoints(s, codes).items():
                            capture(e, kind, url)
            if time.time() >= refresh:
                refresh = time.time() + 300
                publish("live.json", scores())
                publish("venues.json", venues())
            publish(
                "watch.json",
                dict(
                    at=stamp(now()),
                    until=until,
                    trial=trial,
                    active=list(active),
                    snapshots=len(list((ROOT / "shadow").glob("*.json"))),
                ),
            )
        except Exception:
            traceback.print_exc()
            publish("watch.json", dict(at=stamp(now()), until=until, error=True))
        time.sleep(max(0, min(15 if active else 120, until - time.time())))


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--until", type=epoch, required=True)
    main(p.parse_args().until)
