"""Turn successive snapshots of a source's play list into versioned actions in a ledger.

A source that is polled shows its whole play list each time. Between two
polls it may add plays, correct one in place, move one, drop one, or
show the same list again. ``Intake.take`` compares each snapshot with
what the ledger already holds for the event and writes only what
changed: an insertion, a correction, a move or a withdrawal, each as a
new revision of the action with that key.

Three times are kept apart and none is derived from another:

- when the snapshot was received, given by the caller and stored as each
  fact's ``received_at``. It is the time the action could first be used.
- the source's own time for the play, stored as ``effective_at``.
- when this ledger processed the snapshot, stored with its batch.

The receipt time is never made up here. A snapshot without one cannot be
taken, and an archive without receipt times stays on the ``estimated``
path of the translators.

Taking is idempotent and can be restarted. Each snapshot taken leaves a
record in the ledger, so the same snapshot offered again changes nothing
and one older than the last taken is passed over. A snapshot is written
in one transaction or not at all.

An intake writes only to a ledger of its own: one where every batch was
written by an intake. It refuses any other, so it cannot be pointed at a
collector's ledger by mistake. No collector calls it.
"""

from bisect import bisect_left
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime

from ..core import Fact, Scope, canonical, digest, identifier, instant, parse_json, stamp
from ..ledger import Conflict, Ledger
from ..prospective import _last
from .future import EventKey
from .grammar import FACT, KEYED, Action

WRITER = "statseye-intake-v1"
CURSOR = "intake"
"""The kind of the fact that records each snapshot taken for an event."""
STEP = 1024
"""The gap left between places, so later insertions need not move their neighbours."""


def _rising(places: Sequence[int]) -> list[int]:
    """Positions of one longest strictly rising run."""
    tails: list[int] = []
    ends: list[int] = []
    before = [-1] * len(places)
    for i, place in enumerate(places):
        at = bisect_left(tails, place)
        if at == len(tails):
            tails.append(place)
            ends.append(i)
        else:
            tails[at], ends[at] = place, i
        before[i] = ends[at - 1] if at else -1
    run, i = [], ends[-1] if ends else -1
    while i >= 0:
        run.append(i)
        i = before[i]
    return run[::-1]


def arrange(held: Mapping[str, int], order: Sequence[str]) -> dict[str, int]:
    """Places for a snapshot's actions that keep as many earlier places as its order allows.

    ``held`` gives the place each known action has now and ``order`` the
    snapshot's own order. Actions whose earlier places still rise in the
    new order keep them. A new or moved action takes a free place between
    its neighbours. Only when no place is free are all renumbered.
    """
    if len(set(order)) != len(order):
        raise ValueError("an action appears twice in one snapshot")
    known = [i for i, name in enumerate(order) if name in held]
    anchors = {known[j] for j in _rising([held[order[i]] for i in known])}
    placed: dict[str, int] = {}
    previous, i, n = 0, 0, len(order)
    while i < n:
        if i in anchors:
            previous = placed[order[i]] = held[order[i]]
            i += 1
            continue
        j = i
        while j < n and j not in anchors:
            j += 1
        count = j - i
        if j == n:
            places = [previous + STEP * (m + 1) for m in range(count)]
        else:
            span = held[order[j]] - previous
            if span <= count:
                return {name: STEP * (m + 1) for m, name in enumerate(order)}
            places = [previous + span * (m + 1) // (count + 1) for m in range(count)]
        placed.update(zip(order[i:j], places, strict=True))
        i = j
    return placed


@dataclass(frozen=True)
class Taken:
    """What one snapshot did to the ledger.

    ``status`` is ``taken``, ``repeat`` for a snapshot already taken, or
    ``stale`` for one received before the last taken. The counts are of
    actions: ``inserted`` new or restored after a withdrawal, ``corrected``
    with changed content, ``moved`` to another place with the same
    content, ``withdrawn`` because the snapshot no longer shows them, and
    ``unchanged``.
    """

    event: str
    received: datetime
    status: str
    digest: str
    watermark: int
    inserted: int = 0
    corrected: int = 0
    moved: int = 0
    withdrawn: int = 0
    unchanged: int = 0

    @property
    def changed(self) -> int:
        return self.inserted + self.corrected + self.moved + self.withdrawn

    def to_dict(self) -> dict:
        return {
            "event": self.event,
            "received": stamp(self.received),
            "status": self.status,
            "digest": self.digest,
            "watermark": self.watermark,
            "inserted": self.inserted,
            "corrected": self.corrected,
            "moved": self.moved,
            "withdrawn": self.withdrawn,
            "unchanged": self.unchanged,
        }


class Intake:
    """Writes one source's snapshots into a ledger of its own, as versioned actions.

    Read the result like any other ledger of actions: register a view of
    it with the sport's event rules.
    """

    def __init__(
        self,
        ledger: Ledger,
        scope: Scope,
        source: str,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self.ledger = ledger
        self.scope = scope
        self.source = identifier(source)
        self.clock = clock
        self._checked = 0
        self._alone()

    def _alone(self) -> None:
        """Refuse a ledger that holds a batch some other writer made."""
        rows = self.ledger._db.execute(
            "SELECT id, provenance FROM batches WHERE id>? ORDER BY id", (self._checked,)
        )
        for batch, text in rows:
            if parse_json(text).get("writer") != WRITER:
                raise ValueError(
                    f"this ledger holds a batch ({batch}) that no intake wrote. "
                    "Take snapshots only into a ledger of its own"
                )
            self._checked = batch

    def _held(self, event_id: str) -> dict[str, Fact]:
        """The latest version of each of the event's actions from this source."""
        rows = self.ledger._db.execute(
            """SELECT body FROM facts f WHERE scope=? AND event=? AND source=? AND kind=?
            AND revision=(SELECT max(revision) FROM facts g WHERE g.scope=f.scope
                AND g.event=f.event AND g.source=f.source AND g.kind=f.kind
                AND g.subject=f.subject)""",
            (self.scope.key, event_id, self.source, FACT),
        )
        facts = (Fact.from_dict(parse_json(body)) for (body,) in rows)
        return {f.subject[len(KEYED) :]: f for f in facts if f.subject.startswith(KEYED)}

    def take(
        self,
        event_id: str,
        actions: Iterable[Action],
        *,
        received: datetime,
        complete: bool = True,
        provenance: Mapping | None = None,
    ) -> Taken:
        """Take one snapshot of an event's actions, as the source showed them at one time.

        Every action needs a ``key``, the source's stable name for it. Their
        order is the snapshot's order. ``received`` is when the snapshot
        was received, and must be a time that was recorded then. With
        ``complete``, an action the ledger holds and the snapshot lacks is
        withdrawn. Pass ``complete=False`` for a page of a longer list.
        ``provenance`` is kept with the batch, for instance the address
        asked and a checksum of the response.
        """
        event_id = identifier(event_id)
        received = instant(received)
        wanted = EventKey.of(self.scope, event_id)
        ordered = sorted(actions, key=lambda a: (a.sequence, a.key or ""))
        for action in ordered:
            if action.key is None:
                raise ValueError("a snapshot's actions need keys, the source's own stable names")
            if action.event != wanted:
                raise ValueError(f"{action.event} is not {wanted}")
            if action.withdrawn:
                raise ValueError("a snapshot shows actions. Leave out what the source dropped")
        names = [a.key for a in ordered]
        if len(set(names)) != len(names):
            raise ValueError(f"{event_id}: a key appears twice in one snapshot")
        effective = [a.effective_at and stamp(a.effective_at) for a in ordered]
        content = [[a.key, a._content(), at] for a, at in zip(ordered, effective, strict=True)]
        mark = digest(canonical([content, complete]))
        counts = dict(inserted=0, corrected=0, moved=0, withdrawn=0, unchanged=0)
        status = ["taken"]

        def version(prior: Fact | None, **fields) -> Fact:
            if prior is not None and (prior.basis != "recorded" or prior.received_at > received):
                raise ValueError(f"{event_id}: an earlier receipt, or facts of another time basis")
            return Fact(
                scope=self.scope,
                event_id=event_id,
                source=self.source,
                revision=prior.revision + 1 if prior else 1,
                received_at=received,
                **fields,
            )

        def records():
            # Everything below runs inside the ledger's write lock, as one transaction.
            self._alone()
            last = _last(self.ledger, self.scope, (event_id, self.source, CURSOR, "_"))
            if last is not None and last.received_at >= received:
                if last.received_at > received:
                    status[0] = "stale"
                    return
                if last.data["digest"] != mark:
                    raise Conflict(
                        f"two different snapshots of {event_id} received at {stamp(received)}"
                    )
                status[0] = "repeat"
                return
            held = self._held(event_id)
            live = {name: fact for name, fact in held.items() if not fact.withdrawn}
            placed = arrange({name: fact.data["sequence"] for name, fact in live.items()}, names)
            for action in ordered:
                value = {**action._content(), "sequence": placed[action.key]}
                prior, was = held.get(action.key), live.get(action.key)
                if was is not None and was.effective_at == action.effective_at:
                    old = was.data
                    if old == value:
                        counts["unchanged"] += 1
                        continue
                    same = {**old, "sequence": value["sequence"]} == value
                    counts["moved" if same else "corrected"] += 1
                else:
                    counts["inserted" if was is None else "corrected"] += 1
                yield version(
                    prior,
                    kind=FACT,
                    subject=action.id,
                    value=value,
                    effective_at=action.effective_at,
                )
            if complete:
                for name, fact in live.items():
                    if name not in placed:
                        counts["withdrawn"] += 1
                        yield version(
                            fact, kind=FACT, subject=fact.subject, value=None, withdrawn=True
                        )
            yield version(
                last,
                kind=CURSOR,
                value={"digest": mark, "actions": len(ordered), "complete": complete, **counts},
            )

        note = {
            **(provenance or {}),
            "writer": WRITER,
            "event": event_id,
            "source": self.source,
            "received_at": stamp(received),
            "processed_at": stamp(self.clock()),
            "digest": mark,
        }
        receipt = self.ledger.append(records(), provenance=note)
        if status[0] != "taken":
            counts = {}
        else:
            self._checked = max(self._checked, receipt.watermark)
        return Taken(event_id, received, status[0], mark, receipt.watermark, **counts)

    def taken(self, event_id: str) -> list[dict]:
        """Every snapshot taken for an event, in order: when received and what it changed."""
        rows = self.ledger._db.execute(
            """SELECT f.body, b.created FROM facts f JOIN batches b ON b.id=f.batch
            WHERE f.scope=? AND f.event=? AND f.source=? AND f.kind=? ORDER BY f.revision""",
            (self.scope.key, identifier(event_id), self.source, CURSOR),
        )
        found = []
        for body, created in rows:
            fact = Fact.from_dict(parse_json(body))
            found.append({"received": fact.received_at, "processed": instant(created), **fact.data})
        return found


__all__ = ["CURSOR", "STEP", "WRITER", "Intake", "Taken", "arrange"]
