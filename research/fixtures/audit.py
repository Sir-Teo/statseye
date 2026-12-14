"""Rebuild committed batches from source bytes and recorded decision clocks."""

import json
import re
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory

from statseye import Ledger
from statseye.core import Fact, canonical, digest, instant, parse_json
from statseye.prospective import decide, now

from .feed import FIXTURES, GROUPS, LEAD, RESULTS, SCOPE, SOURCE, Batch
from .record import DB, FOLDER, ingest
from .trial import HERE, NAME, grade, state


def packet(raw, meta):
    if not re.fullmatch("[0-9a-f]{64}", meta["sha"]) or meta["file"] not in {
        FIXTURES,
        RESULTS,
        *(f"mmz4281/2627/{k}.csv" for k in GROUPS),
    }:
        raise ValueError("unexpected source")
    b = Batch(
        meta["file"],
        (raw / (meta["sha"] + ".csv")).read_bytes(),
        *(instant(meta[k]) for k in ("received", "modified", "server")),
    )
    if (
        b.metadata() != meta
        or b.modified > min(b.server, b.received)
        or b.server > b.received + timedelta(minutes=1)
    ):
        raise ValueError("source integrity failure")
    return b


def bodies(db, number):
    return [
        r[0]
        for r in db._db.execute("SELECT body FROM facts WHERE batch=? ORDER BY body", (number,))
    ]


def rebuild(db, raw, model, at, prefix=None):
    count = db.verify()
    chain = model.id
    sources = forecasts = 0
    mark = None
    with Ledger(":memory:") as fresh:
        for item in db.batches():
            number = item["watermark"]
            meta = item["provenance"]
            saved = bodies(db, number)
            fact = Fact.from_dict(parse_json(saved[0]))
            if "sha" in meta:
                b = packet(raw, meta)
                ingest(fresh, b, clock=lambda f=fact: f.ready_at)
                sources += 1
            else:
                cutoff = instant(fact.data["cutoff"])
                if (
                    fact.revision != 1
                    or fact.data["schedule_revision"] != 1
                    or fact.effective_at - fact.available_at < LEAD
                ):
                    raise ValueError("invalid first decision")
                clock = iter((cutoff, fact.available_at))
                view = fresh.view(SCOPE)
                decide(
                    fresh,
                    SCOPE,
                    fact.event_id,
                    SOURCE,
                    NAME,
                    lambda snap, v=view: model.prediction(v, snap),
                    state_id=model.id,
                    clock=clock.__next__,
                )
                if meta != dict(model=NAME, inputs=fact.data["inputs"]):
                    raise ValueError("prediction provenance mismatch")
                forecasts += 1
            if fresh.watermark != number or bodies(fresh, number) != saved:
                raise ValueError(f"batch {number} did not reproduce")
            chain = digest(canonical([chain, number, meta, saved]))
            if prefix is not None and prefix["watermark"] == number:
                mark = chain
        if prefix is not None and mark != prefix["chain"]:
            raise ValueError("initial receipt mismatch")
        report = grade(fresh, model, at)
        if report["verified"] != forecasts or fresh.verify() != count:
            raise ValueError("missing observations")
    return dict(
        chain=chain,
        watermark=db.watermark,
        model=model.id,
        source_batches=sources,
        predictions=forecasts,
        facts=count,
    )


def main():
    model = state()
    if not DB.is_file() or (FOLDER / "frozen.txt").read_text().strip() != model.id:
        raise ValueError("no matching trial")
    receipt = HERE / "first.json"
    prefix = json.loads(receipt.read_text())
    with TemporaryDirectory() as temp:
        path = Path(temp) / "copy.sqlite"
        with Ledger(DB) as live:
            live.backup(path)
        with Ledger(path) as db:
            print(json.dumps(rebuild(db, FOLDER / "raw", model, now(), prefix), indent=2))


if __name__ == "__main__":
    main()
