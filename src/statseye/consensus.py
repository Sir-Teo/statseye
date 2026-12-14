"""Portable forecast of a later consensus price from simultaneous decimal quotes."""

from dataclasses import dataclass
from datetime import datetime
from math import fsum, isfinite

from .core import canonical, digest, identifier, instant, parse_json, stamp
from .online import Question


def _finite(v):
    return type(v) in (int, float) and isfinite(v)


def _price(row, question):
    if not isinstance(row, dict) or set(row) != {"at", "decimal"}:
        raise ValueError("expected a timestamp and complete decimal odds")
    odds = row["decimal"]
    if (
        instant(row["at"]) > question.at
        or not isinstance(odds, dict)
        or set(odds) != set(question.classes)
        or any(not _finite(v) or v <= 1 for v in odds.values())
    ):
        raise ValueError("late or invalid price")
    raw = [1 / odds[k] for k in question.classes]
    total = fsum(raw)
    return tuple(v / total for v in raw)


@dataclass(frozen=True, slots=True)
class Consensus:
    """A fixed model for one sport, class order and price panel. No result updates."""

    sport: str
    classes: tuple[str, ...]
    anchor: str
    weights: tuple[tuple[str, float], ...]
    trained_through: datetime
    source_id: str

    def __post_init__(self):
        for s in (self.sport, self.anchor, self.source_id):
            identifier(s)
        if (
            not isinstance(self.classes, tuple)
            or len(self.classes) < 2
            or len({identifier(k) for k in self.classes}) != len(self.classes)
        ):
            raise ValueError("invalid classes")
        if (
            not isinstance(self.weights, tuple)
            or not self.weights
            or any(
                not isinstance(pair, tuple) or len(pair) != 2 or not _finite(pair[1])
                for pair in self.weights
            )
            or len({self.anchor, *(identifier(s) for s, _ in self.weights)})
            != len(self.weights) + 1
        ):
            raise ValueError("invalid provider weights")
        object.__setattr__(self, "trained_through", instant(self.trained_through))

    def to_dict(self):
        return dict(
            format="consensus-v1",
            sport=self.sport,
            classes=self.classes,
            anchor=self.anchor,
            weights=dict(self.weights),
            trained_through=stamp(self.trained_through),
            source_id=self.source_id,
        )

    @property
    def version(self):
        return digest(canonical(self.to_dict()))

    @classmethod
    def from_json(cls, text):
        data = parse_json(text)
        if (
            not isinstance(data, dict)
            or data.pop("format", None) != "consensus-v1"
            or set(data)
            != {"sport", "classes", "anchor", "weights", "trained_through", "source_id"}
        ):
            raise ValueError("invalid consensus model")
        if not isinstance(data["classes"], list) or not isinstance(data["weights"], dict):
            raise ValueError("invalid consensus model fields")
        data["classes"] = tuple(data["classes"])
        data["weights"] = tuple(sorted(data["weights"].items()))
        return cls(**data)

    def explain(self, q: Question):
        if (
            q.key.scope.sport != self.sport
            or q.key.target != "closing"
            or q.classes != self.classes
            or q.at < self.trained_through
        ):
            raise ValueError("model does not match question or cutoff")
        prices = q.data.get("prices")
        if (
            not isinstance(prices, dict)
            or self.anchor not in prices
            or set(prices) - {self.anchor} - set(dict(self.weights))
        ):
            raise ValueError("missing anchor or unknown provider")
        base = _price(prices[self.anchor], q)
        effects = {}
        missing = []
        for name, coef in self.weights:
            if name not in prices:
                missing.append(name)
                continue
            v = _price(prices[name], q)
            effects[name] = tuple(coef * (p - a) for p, a in zip(v, base, strict=True))
        raw = [
            max(1e-6, a + max(-0.05, min(0.05, fsum(v[i] for v in effects.values()))))
            for i, a in enumerate(base)
        ]
        total = fsum(raw)
        return dict(
            anchor=base,
            effects=effects,
            missing=sorted(missing),
            closing=tuple(v / total for v in raw),
        )

    def predict(self, q: Question):
        row = self.explain(q)
        return {k: row[k] for k in ("anchor", "closing")}
