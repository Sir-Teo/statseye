"""Roll up completed events in effective-time order at each decision clock tick."""

from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Generic, TypeVar

from .core import Fact, Scope, canonical, digest, identifier, instant
from .replay import Deadline

T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Completed:
    """Latest visible result with event-local metadata from one trusted feed."""

    result: Fact
    context: tuple[Fact, ...]

    @property
    def order(self) -> tuple[datetime, str]:
        return self.result.effective_at or self.result.available_at, self.result.event_id


class EventFold(Generic[T]):
    """Incremental fold with deterministic rebuilding for corrections.

    A factory must return fresh state every time. The consumer owns the mutable
    state only during a callback. Materialize independent outputs at decisions.
    """

    def __init__(
        self,
        scope: Scope,
        source: str,
        factory: Callable[[], T],
        apply: Callable[[T, Completed], None],
        *,
        version: str,
        context: Iterable[str] = (),
        seed_id: str = "",
    ):
        self.scope = scope
        self.source = identifier(source)
        self._kinds = frozenset(identifier(k) for k in context) | {"result"}
        self._factory = factory
        self._apply = apply
        self._seed = digest(canonical([identifier(version), scope.key, source, seed_id]))
        self._events: dict[str, dict[tuple, Fact]] = {}
        self._todo: set[str] = set()
        self._last_time = None
        self._reset()

    def _reset(self):
        self._state = self._factory()
        self._state_id = self._seed
        self._done: set[str] = set()
        self._last_order = None

    def _advance(self, clock: datetime):
        at = instant(clock)
        if self._last_time is not None and at < self._last_time:
            raise ValueError("decision clock cannot go backwards")
        self._last_time = at

    def accept(self, fact: Fact):
        if fact.scope != self.scope:
            raise ValueError("mixed scopes in state stream")
        self._advance(fact.available_at)
        if fact.source != self.source or fact.kind not in self._kinds:
            return
        bucket = self._events.setdefault(fact.event_id, {})
        old = bucket.get(fact.key)
        if old is not None and old.revision >= fact.revision:
            if old.revision == fact.revision and old != fact:
                raise ValueError("conflicting revision in state stream")
            return
        bucket[fact.key] = fact
        self._todo.add(fact.event_id)

    def _completed(self, keys: Iterable[str]) -> list[Completed]:
        records = []
        for key in keys:
            bucket = self._events[key]
            result = bucket.get((key, self.source, "result", "_"))
            if result is None or result.withdrawn:
                continue
            context = tuple(
                f for _, f in sorted(bucket.items()) if not f.withdrawn and f.kind != "result"
            )
            records.append(Completed(result, context))
        return sorted(records, key=lambda event: event.order)

    def read(self, at: datetime) -> tuple[T, str]:
        self._advance(at)
        if self._todo:
            batch = self._completed(self._todo)
            # A correction can change later opponents' ratings recursively.
            if self._done.intersection(self._todo) or (
                self._last_order and batch and batch[0].order < self._last_order
            ):
                self._reset()
                batch = self._completed(self._events)
            try:
                for row in batch:
                    self._apply(self._state, row)
                    self._last_order = row.order
                    self._done.add(row.result.event_id)
                    self._state_id = digest(
                        canonical(
                            [
                                self._state_id,
                                row.result.to_dict(),
                                [f.to_dict() for f in row.context],
                            ]
                        )
                    )
            except Exception:
                # A failed reducer may already have mutated the state.
                self._reset()
                self._todo = set(self._events)
                raise
            self._todo.clear()
        return self._state, self._state_id

    def decisions(self, stream: Iterable[Fact | Deadline]) -> Iterator[tuple[Deadline, T, str]]:
        for item in stream:
            if isinstance(item, Fact):
                self.accept(item)
            else:
                if item.snapshot.scope != self.scope:
                    raise ValueError("mixed scopes in state stream")
                state, state_id = self.read(item.snapshot.cutoff)
                if item.snapshot.event_id in self._done:
                    raise ValueError("decision contains its own result")
                yield item, state, state_id


def update_rating(
    ratings: dict[str, float],
    sides: tuple[str, str],
    margin: float,
    *,
    home_bonus: float,
    rate: float,
):
    """Zero-sum, margin-based rating update for two-sided events."""
    a, b = sides
    delta = rate * (margin - rating_difference(ratings, sides, home_bonus))
    ratings[a] = ratings.get(a, 0.0) + delta
    ratings[b] = ratings.get(b, 0.0) - delta


def rating_difference(
    ratings: Mapping[str, float], sides: tuple[str, str], home_bonus: float
) -> float:
    a, b = sides
    return ratings.get(a, 0.0) - ratings.get(b, 0.0) + home_bonus
