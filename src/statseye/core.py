"""Immutable, versioned observations. All persisted times sort chronologically in UTC."""

import hashlib
import json
import re
from dataclasses import InitVar, asdict, dataclass, field
from datetime import UTC, datetime
from typing import Any, Self

_TIME = re.compile(
    r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)"
)


def instant(value: str | datetime) -> datetime:
    if isinstance(value, str) and _TIME.fullmatch(value):
        value = datetime.fromisoformat(value)
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError("expected timestamp with seconds and UTC offset")
    return value.astimezone(UTC)


def stamp(value: str | datetime) -> str:
    return instant(value).isoformat(timespec="microseconds").replace("+00:00", "Z")


def identifier(value: str) -> str:
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 256
        or value.strip() != value
        or not value.isprintable()
    ):
        raise ValueError(f"invalid identifier: {value!r}")
    return value


def canonical(obj: Any) -> str:
    return json.dumps(
        obj, sort_keys=True, allow_nan=False, ensure_ascii=False, separators=(",", ":")
    )


def parse_json(text: str) -> Any:
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError(f"duplicate JSON field {k!r}")
            result[k] = v
        return result

    return json.loads(text, object_pairs_hook=unique)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _validate_json(value):
    if isinstance(value, dict):
        for k, v in value.items():
            if not isinstance(k, str):
                raise ValueError("JSON object keys must be strings")
            _validate_json(v)
    elif isinstance(value, list):
        for item in value:
            _validate_json(item)
    elif value is not None and type(value) not in (bool, int, str, float):
        raise ValueError("expected JSON values")


@dataclass(frozen=True, slots=True)
class Scope:
    sport: str
    competition: str
    season: str

    def __post_init__(self):
        for value in (self.sport, self.competition, self.season):
            identifier(value)

    @property
    def key(self):
        return canonical(asdict(self))


@dataclass(frozen=True, slots=True, kw_only=True)
class Fact:
    """An entire replacement for one source key. Only higher revisions supersede it."""

    scope: Scope
    event_id: str
    source: str
    kind: str
    revision: int
    value: InitVar[dict | None]
    subject: str = "_"
    basis: str = "recorded"
    published_at: datetime | None = None
    received_at: datetime | None = None
    ready_at: datetime | None = None
    effective_at: datetime | None = None
    withdrawn: bool = False
    available_at: datetime = field(init=False)
    _json: str = field(init=False, repr=False)

    def __post_init__(self, value):
        if not isinstance(self.scope, Scope):
            raise ValueError("scope must be a Scope")
        for key in self.key:
            identifier(key)
        if type(self.revision) is not int or not 0 <= self.revision < 2**63:
            raise ValueError("revision must be a non-negative signed 64-bit integer")
        if self.basis not in ("recorded", "reported", "estimated"):
            raise ValueError("unknown time basis")
        for name in ("published_at", "received_at", "ready_at", "effective_at"):
            v = getattr(self, name)
            if v is not None:
                object.__setattr__(self, name, instant(v))
        if self.basis == "recorded" and self.received_at is None:
            raise ValueError("recorded facts require received_at")
        if self.basis == "reported" and self.published_at is None:
            raise ValueError("reported facts require published_at")
        if self.basis == "estimated" and self.ready_at is None:
            raise ValueError("estimated facts require ready_at")
        times = (self.published_at, self.received_at, self.ready_at)
        object.__setattr__(self, "available_at", max(t for t in times if t is not None))
        if type(self.withdrawn) is not bool or (value is None) != self.withdrawn:
            raise ValueError("use null value only for a withdrawal")
        if not self.withdrawn and not isinstance(value, dict):
            raise ValueError("value must be a JSON object")
        if self.kind in ("schedule", "result") and self.subject != "_":
            raise ValueError("schedule and result require the event-level subject")
        if self.kind == "schedule" and value is not None:
            value = dict(value)
            if value.get("status") not in (
                "scheduled",
                "postponed",
                "cancelled",
                "started",
                "final",
            ):
                raise ValueError("invalid schedule status")
            if value["status"] == "scheduled" or "starts_at" in value:
                value["starts_at"] = stamp(value.get("starts_at"))
            if "participants" in value:
                ids = value["participants"]
                if not isinstance(ids, list) or len({identifier(p) for p in ids}) != len(ids):
                    raise ValueError("participants must be a list of unique IDs")
        if self.kind == "price_quote" and value is not None:
            from .markets import validate_quote

            value = validate_quote(value, self.published_at)
        _validate_json(value)
        object.__setattr__(self, "_json", canonical(value))

    @property
    def key(self) -> tuple[str, str, str, str]:
        return self.event_id, self.source, self.kind, self.subject

    @property
    def data(self) -> dict | None:
        """A mutable copy. Editing it cannot modify historical data."""
        return json.loads(self._json)

    def to_dict(self) -> dict:
        d = {
            "scope": asdict(self.scope),
            "event_id": self.event_id,
            "kind": self.kind,
            "source": self.source,
            "subject": self.subject,
            "revision": self.revision,
            "basis": self.basis,
            "withdrawn": self.withdrawn,
            "value": self.data,
        }
        for k in ("received_at", "published_at", "ready_at", "effective_at"):
            t = getattr(self, k)
            if t is not None:
                d[k] = stamp(t)
        return d

    @classmethod
    def from_dict(cls, record: dict) -> Self:
        if not isinstance(record, dict) or not isinstance(record.get("scope"), dict):
            raise ValueError("expected object with scope")
        fields = record.copy()
        try:
            fields["scope"] = Scope(**fields["scope"])
            return cls(**fields)
        except TypeError as exc:
            raise ValueError(f"invalid fact: {exc}") from exc


@dataclass(frozen=True, slots=True)
class Snapshot:
    scope: Scope
    event_id: str
    cutoff: datetime
    mode: str
    watermark: int
    facts: tuple[Fact, ...]

    def to_dict(self) -> dict:
        body = {
            "schema": 1,
            "scope": asdict(self.scope),
            "event_id": self.event_id,
            "cutoff": stamp(self.cutoff),
            "mode": self.mode,
            "facts": [f.to_dict() for f in self.facts],
        }
        # A watermark pins the database, but unrelated later imports don't alter content.
        return {**body, "snapshot_id": digest(canonical(body)), "watermark": self.watermark}
