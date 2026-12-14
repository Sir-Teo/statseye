"""Merge observations with deadlines from the schedule as it was known at each step."""

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from heapq import heappop, heappush
from itertools import groupby

from .core import Fact, Snapshot, identifier, instant
from .ledger import View


@dataclass(frozen=True, slots=True)
class Deadline:
    snapshot: Snapshot
    lead: timedelta
    schedule_revision: int


def timeline(
    view: View,
    *,
    source: str,
    until: datetime,
    leads: Iterable[timedelta],
    since: datetime | None = None,
) -> Iterator[Fact | Deadline]:
    """Inclusive window. Earlier observations still flow through for model warm-up."""
    identifier(source)
    end = instant(until)
    start = instant(since) if since is not None else None
    if start is not None and start > end:
        raise ValueError("since must be <= until")
    offsets = set(leads)
    if not offsets or any(not isinstance(t, timedelta) or t <= timedelta(0) for t in offsets):
        raise ValueError("at least one positive lead is required")
    queue = []
    active = {}
    finished = set()

    def due(boundary, inclusive=False):
        while queue and (queue[0][0] < boundary or (inclusive and queue[0][0] == boundary)):
            at, key, lead, revision = heappop(queue)
            if active.get(key) == revision and key not in finished:
                yield Deadline(view.snapshot(key, at), lead, revision)

    for now, updates in groupby(view.changes(end), key=lambda f: f.available_at):
        yield from due(now)
        # All eligible updates, including cancellations, precede decisions at this timestamp.
        for fact in updates:
            key = fact.event_id
            if fact.kind == "result" and not fact.withdrawn:
                finished.add(key)
            if fact.kind == "schedule" and fact.source == source:
                active.pop(key, None)
                payload = fact.data
                if payload and payload["status"] == "scheduled":
                    active[key] = fact.revision
                    tip = instant(payload["starts_at"])
                    for lead in offsets:
                        at = tip - lead
                        if at >= now and (start is None or at >= start) and at <= end:
                            heappush(queue, (at, key, lead, fact.revision))
            yield fact
        yield from due(now, True)
    yield from due(end, True)
