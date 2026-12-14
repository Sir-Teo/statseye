"""Sport-independent predict-then-learn replay with delayed and corrected feedback."""

from collections.abc import Callable, Iterable, Mapping, Sequence, Set
from dataclasses import InitVar, dataclass, field
from datetime import datetime
from itertools import groupby
from math import fsum, isfinite, log
from numbers import Real
from types import MappingProxyType
from typing import Protocol

from .core import Fact, Scope, canonical, digest, identifier, instant, parse_json, stamp
from .replay import Deadline


@dataclass(frozen=True, slots=True, order=True)
class Key:
    """Unique question within a run. Use distinct targets for different horizons."""

    scope: Scope = field(compare=False)
    event: str
    target: str
    subject: str = "_"
    _scope_key: str = field(init=False, repr=False)

    def __post_init__(self):
        if not isinstance(self.scope, Scope):
            raise ValueError("invalid scope")
        for value in (self.event, self.target, self.subject):
            identifier(value)
        object.__setattr__(self, "_scope_key", self.scope.key)

    def fields(self):
        return (self._scope_key, self.event, self.target, self.subject)


def _payload(data):
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    text = canonical(data)
    if parse_json(text) != data:
        raise ValueError("payload must round-trip through JSON")
    return text


@dataclass(frozen=True, slots=True)
class Question:
    key: Key
    at: datetime
    classes: tuple[str, ...]
    inputs: InitVar[dict]
    ordered: bool = False
    _json: str = field(init=False, repr=False)

    def __post_init__(self, inputs):
        if not isinstance(self.key, Key) or type(self.ordered) is not bool:
            raise ValueError("invalid question")
        if (
            not isinstance(self.classes, tuple)
            or len(self.classes) < 2
            or len({identifier(k) for k in self.classes}) != len(self.classes)
        ):
            raise ValueError("expected at least two distinct outcome names")
        object.__setattr__(self, "at", instant(self.at))
        object.__setattr__(self, "_json", _payload(inputs))

    @property
    def data(self):
        return parse_json(self._json)

    @classmethod
    def from_deadline(
        cls,
        deadline: Deadline,
        target: str,
        classes: tuple[str, ...],
        *,
        subject="_",
        ordered=False,
    ):
        snap = deadline.snapshot
        if any(
            f.kind == "result"
            or f.available_at > snap.cutoff
            or f.event_id != snap.event_id
            or f.scope != snap.scope
            for f in snap.facts
        ):
            raise ValueError("invalid pregame snapshot")
        inputs = snap.to_dict()
        # Future and unrelated imports may move the database watermark.
        inputs.pop("watermark")
        return cls(
            Key(snap.scope, snap.event_id, target, subject),
            snap.cutoff,
            classes,
            inputs,
            ordered,
        )


@dataclass(frozen=True, slots=True)
class Resolution:
    """A single authoritative outcome stream per key. None retracts feedback."""

    key: Key
    at: datetime
    outcome: str | None
    revision: int
    details: InitVar[dict | None] = None
    _json: str = field(init=False, repr=False)

    def __post_init__(self, details):
        if not isinstance(self.key, Key) or type(self.revision) is not int or self.revision < 0:
            raise ValueError("invalid resolution")
        if self.outcome is not None:
            identifier(self.outcome)
        object.__setattr__(self, "at", instant(self.at))
        object.__setattr__(self, "_json", _payload({} if details is None else details))

    @property
    def data(self):
        return parse_json(self._json)

    @classmethod
    def from_result(cls, fact: Fact, target: str, outcome: str | None, *, subject="_"):
        if fact.kind != "result" or fact.withdrawn != (outcome is None):
            raise ValueError("inconsistent result")
        return cls(
            Key(fact.scope, fact.event_id, target, subject),
            fact.available_at,
            outcome,
            fact.revision,
            fact.to_dict(),
        )


@dataclass(frozen=True, slots=True)
class Forecast:
    question: Question
    probabilities: Mapping[str, tuple[float, ...] | None]
    trained: int
    history_id: str
    forecast_id: str


class Model(Protocol):
    """predict must not update training state. learn sees only released outcomes."""

    def predict(self, question: Question) -> Mapping[str, Sequence[float] | None]: ...
    def learn(self, forecast: Forecast, result: Resolution) -> None: ...


def _probabilities(raw, n):
    if raw is None:
        return None
    if isinstance(raw, (str, bytes, Mapping, Set)):
        raise ValueError("expected probabilities in question class order")
    try:
        values = tuple(raw)
        if any(isinstance(v, bool) or not isinstance(v, Real) for v in values):
            raise ValueError("expected real numbers")
        p = tuple(float(v) for v in values)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("invalid probability") from exc
    if len(p) != n or not all(isfinite(v) and 0 <= v <= 1 for v in p) or abs(fsum(p) - 1) > 1e-9:
        raise ValueError("invalid probability vector")
    return p


@dataclass(frozen=True, slots=True)
class Evaluation:
    forecasts: Mapping[Key, Forecast]
    results: Mapping[Key, Resolution]
    rebuilds: int
    models: tuple[str, ...]

    def report(self, *, select: Callable[[Question], bool] | None = None):
        """Score all declared models on their common intersection, retaining coverage."""
        names = self.models
        totals = {k: [0.0, 0.0, 0.0] for k in names}
        missing = dict.fromkeys(names, 0)
        zeros = dict.fromkeys(names, 0)
        questions = pending = withdrawn = paired = ordered = 0
        for key, forecast in self.forecasts.items():
            q = forecast.question
            if select is not None and not select(q):
                continue
            questions += 1
            for name, p in forecast.probabilities.items():
                missing[name] += int(p is None)
            result = self.results.get(key)
            if result is None:
                pending += 1
                continue
            if result.outcome is None:
                withdrawn += 1
                continue
            if any(p is None for p in forecast.probabilities.values()):
                continue
            paired += 1
            ordered += int(q.ordered)
            y = q.classes.index(result.outcome)
            for name, p in forecast.probabilities.items():
                if p[y] == 0:
                    zeros[name] += 1
                else:
                    totals[name][0] -= log(p[y])
                totals[name][1] += 0.5 * fsum((v - int(i == y)) ** 2 for i, v in enumerate(p))
                if q.ordered:
                    cdf = 0.0
                    for i, v in enumerate(p[:-1]):
                        cdf += v
                        totals[name][2] += (cdf - int(i >= y)) ** 2
        scores = {
            name: dict(
                log_loss=a / paired if paired and not zeros[name] else None,
                zero_probability=zeros[name],
                half_brier=b / paired if paired else None,
                rps=c / ordered if ordered else None,
            )
            for name, (a, b, c) in totals.items()
        }
        return dict(
            questions=questions,
            pending=pending,
            withdrawn=withdrawn,
            missing=missing,
            paired=paired,
            ordered=ordered,
            scores=scores,
        )


def evaluate(
    stream: Iterable[Question | Resolution],
    factory: Callable[[], Model],
    *,
    models: Sequence[str],
    version: str,
    until: datetime | None = None,
) -> Evaluation:
    """Consume a chronological stream, exposing only released feedback to the model.

    Equal-time resolutions precede predictions. Rebuild on corrections from the
    original forecasts, in first-release order. A factory returns a fresh model.
    """
    if (
        not isinstance(models, Sequence)
        or isinstance(models, (str, bytes))
        or not models
        or len({identifier(k) for k in models}) != len(models)
    ):
        raise ValueError("declare distinct models")
    names = tuple(models)
    end = instant(until) if until is not None else None
    seed = digest(canonical([identifier(version), names]))
    forecasts = {}
    results = {}
    current = factory()
    trained = rebuilds = 0
    state = seed
    last = None

    def learn(r):
        nonlocal trained, state
        if r.outcome is None:
            return
        issued = forecasts[r.key]
        current.learn(issued, r)
        trained += 1
        state = digest(
            canonical([state, issued.forecast_id, r.revision, stamp(r.at), r.outcome, r._json])
        )

    for at, tick in groupby(stream, key=lambda row: row.at):
        if end is not None and at > end:
            break
        if last is not None and at < last:
            raise ValueError("stream is not chronological")
        last = at
        asks = []
        updates = {}
        for row in tick:
            if isinstance(row, Question):
                asks.append(row)
            elif isinstance(row, Resolution):
                if row.key not in forecasts:
                    raise ValueError("resolution before or at its own forecast")
                if (
                    row.outcome is not None
                    and row.outcome not in forecasts[row.key].question.classes
                ):
                    raise ValueError("unknown outcome")
                pair = row.key, row.revision
                if updates.setdefault(pair, row) != row:
                    raise ValueError("conflicting resolution")
            else:
                raise ValueError("unexpected stream item")
        latest = {}
        for r in sorted(updates.values(), key=lambda r: (r.key, r.revision)):
            old = results.get(r.key)
            if old and old.revision >= r.revision:
                if old.revision == r.revision and old != r:
                    raise ValueError("conflicting resolution")
                continue
            latest[r.key] = r
        rebuild = any(k in results for k in latest)
        results.update(latest)
        if rebuild:
            current = factory()
            trained = 0
            state = seed
            rebuilds += 1
        for r in (results if rebuild else latest).values():
            learn(r)
        for q in sorted(asks, key=lambda q: q.key):
            if q.key in forecasts:
                raise ValueError("duplicate question")
            raw = current.predict(q)
            if not isinstance(raw, Mapping) or set(raw) != set(names):
                raise ValueError("declare a forecast or explicit abstention for each model")
            p = {k: _probabilities(raw[k], len(q.classes)) for k in names}
            token = digest(
                canonical([state, q.key.fields(), stamp(q.at), q.classes, q.ordered, q._json, p])
            )
            forecasts[q.key] = Forecast(q, MappingProxyType(p), trained, state, token)
    return Evaluation(MappingProxyType(forecasts), MappingProxyType(results), rebuilds, names)
