"""Repeatable single-process stress case for dense time series and event lookups."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from statseye import Deadline, Fact, Ledger, Scope, timeline

SCOPE = Scope("tennis", "demo", "2026")
BASE = datetime(2026, 1, 1, tzinfo=UTC)


def records():
    for i in range(500):
        start = BASE + timedelta(minutes=i)
        common = dict(scope=SCOPE, event_id=str(i), source="demo")
        yield Fact(
            **common,
            kind="schedule",
            revision=1,
            received_at=start,
            value={"status": "scheduled", "starts_at": (start + timedelta(minutes=5)).isoformat()},
        )
        for n in range(200):
            yield Fact(
                **common,
                kind="price",
                revision=n,
                received_at=start + timedelta(seconds=n),
                value={"x": n},
            )


def benchmark(db):
    start = perf_counter()
    receipt = db.append(records())
    written = perf_counter()
    assert receipt.inserted == 100_500
    count = 0
    for row in timeline(
        db.view(SCOPE),
        source="demo",
        until=BASE + timedelta(days=1),
        leads=[timedelta(seconds=115), timedelta(seconds=260)],
    ):
        if isinstance(row, Deadline):
            price, schedule = row.snapshot.facts
            assert schedule.kind == "schedule" and price.kind == "price"
            assert price.revision == 300 - row.lead.total_seconds()
            count += 1
    assert count == 1000
    print(f"{receipt.inserted} observations in {written - start:.3f}s")
    print(f"{count} deadlines replayed in {perf_counter() - written:.3f}s")


if __name__ == "__main__":
    with TemporaryDirectory() as tmp, Ledger(Path(tmp) / "data.sqlite") as ledger:
        benchmark(ledger)
