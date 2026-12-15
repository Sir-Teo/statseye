"""A forecast as a set of weighted possible futures that answers many questions.

Every answer about quantities that one model component forecasts together
comes from the same weighted outcomes, so probabilities of related questions
cannot contradict each other. Quantities forecast by different components
have no modelled relationship. Combining them requires a stated assumption.
"""

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from math import exp, expm1, fsum, inf, log, log1p, nextafter
from types import MappingProxyType
from typing import NamedTuple

import numpy as np

from ..core import canonical, digest, stamp
from .query import RESULT, Event, Key, Quantity, _name

LIMIT = 4_000_000
"""Largest number of combined outcomes one query may enumerate."""
VOLATILE = frozenset({"watermark", "upstream_forecast_id"})
APART = "not related to the condition"


class Unsupported(ValueError):
    """The underlying model does not forecast this, here or at this time."""


class Unlinked(Unsupported):
    """The question spans forecasts that no model relates to each other."""


class Ambiguous(ValueError):
    """An event ID alone matches more than one season or competition."""


class EventKey(NamedTuple):
    """One event, identified across sports, competitions and seasons."""

    sport: str
    competition: str
    season: str
    event_id: str

    @classmethod
    def of(cls, scope, event_id: str) -> "EventKey":
        return cls(scope.sport, scope.competition, scope.season, event_id)

    def __str__(self):
        return " ".join(part for part in self[1:] if part)


class Change(NamedTuple):
    before: float
    after: float

    @property
    def delta(self) -> float:
        return self.after - self.before


class ProbabilityEstimate(NamedTuple):
    """A probability with the numerical error of the draws behind it.

    ``standard_error`` is zero for an enumerated forecast. It is None when
    the rows are not independent draws, as after combining simulated blocks.
    ``draws`` counts the draws the answer rests on. After conditioning these
    are only the draws where the condition held.
    """

    probability: float
    standard_error: float | None
    draws: int | None
    successes: int | None
    effective_draws: float | None
    exact: bool


class MeanEstimate(NamedTuple):
    """An expected value with the numerical error of the draws behind it."""

    value: float
    standard_error: float | None
    draws: int | None
    effective_draws: float | None
    exact: bool


class ChangeEstimate(NamedTuple):
    """A difference between two forecasts with its numerical error.

    ``paired`` means both forecasts drew the same games from the same random
    streams, so the error is that of the per-draw differences.
    """

    before: float
    after: float
    delta: float
    standard_error: float | None
    draws: int | None
    paired: bool
    exact: bool


def _frozen(values, dtype=None):
    a = np.array(values, dtype=dtype, copy=True)
    a.setflags(write=False)
    return a


@dataclass(frozen=True, slots=True, eq=False)
class Block:
    """Quantities one model component forecasts together.

    Row i is one possible outcome with probability ``weights[i]``. An exact
    block enumerates its outcomes. Otherwise rows are simulation draws.
    """

    columns: Mapping[Key, np.ndarray]
    weights: np.ndarray
    source: str
    exact: bool = True

    def __post_init__(self):
        w = _frozen(self.weights, float)
        if w.ndim != 1 or not len(w) or not np.isfinite(w).all() or (w < 0).any():
            raise ValueError("expected one nonnegative weight per outcome")
        if abs(float(w.sum()) - 1) > 1e-9:
            raise ValueError(f"{self.source}: outcome weights sum to {w.sum()!r}")
        columns = {}
        for key, values in self.columns.items():
            v = np.asarray(values)
            if v.shape != w.shape or v.dtype.kind not in "biuf" or not np.isfinite(v).all():
                raise ValueError(f"{self.source}: invalid values for {_name(key)}")
            # Simulators emit narrow unsigned counts. A margin computed in that type wraps
            # around below zero, so every count is widened to a signed integer here.
            if v.dtype.kind == "u" and v.size and int(v.max()) > np.iinfo(np.int64).max:
                raise ValueError(f"{self.source}: {_name(key)} exceeds the signed integer range")
            columns[tuple(key)] = _frozen(v, float if v.dtype.kind == "f" else np.int64)
        if not columns:
            raise ValueError("a block needs at least one quantity")
        object.__setattr__(self, "weights", w)
        object.__setattr__(self, "columns", MappingProxyType(columns))

    @classmethod
    def draws(cls, columns: Mapping[Key, Sequence], source: str):
        """Equal-weight simulated outcomes. Answers carry Monte Carlo noise."""
        n = len(next(iter(columns.values())))
        return cls(columns, np.full(n, 1 / n), source, exact=False)

    def __len__(self):
        return len(self.weights)

    def mean(self, key: Key) -> float:
        return float(self.weights @ self.columns[key])

    def fingerprint(self) -> str:
        h = hashlib.sha256(self.source.encode())
        h.update(np.ascontiguousarray(self.weights).tobytes())
        for key in sorted(self.columns):
            h.update(canonical(list(key)).encode())
            h.update(np.ascontiguousarray(self.columns[key], dtype=float).tobytes())
        return h.hexdigest()


def _codes(keys, *blocks):
    """Label each row by its values of the shared quantities."""
    stacked = np.concatenate(
        [np.stack([np.asarray(b.columns[k], dtype=float) for k in keys], axis=1) for b in blocks]
    )
    groups, codes = np.unique(stacked, axis=0, return_inverse=True)
    codes = codes.reshape(-1)
    cuts = np.cumsum([len(b) for b in blocks])[:-1]
    return len(groups), np.split(codes, cuts)


def _join(a: Block, b: Block) -> Block:
    """Combine two blocks, independent given any quantities they share."""
    shared = sorted(set(a.columns) & set(b.columns))
    if shared:
        n, (ca, cb) = _codes(shared, a, b)
        pa = np.bincount(ca, weights=a.weights, minlength=n)
        pb = np.bincount(cb, weights=b.weights, minlength=n)
        if not np.allclose(pa, pb, rtol=0, atol=1e-9):
            names = ", ".join(_name(k) for k in shared)
            raise Unlinked(f"{a.source} and {b.source} disagree about {names}")
    else:
        n, ca, cb, pa = 1, np.zeros(len(a), int), np.zeros(len(b), int), np.ones(1)
    size = int(np.bincount(ca, minlength=n) @ np.bincount(cb, minlength=n))
    if size > LIMIT:
        raise Unsupported(f"combining {a.source} with {b.source} needs {size:,} outcomes")
    left, right, weight = [], [], []
    for g in range(n):
        ia, ib = np.flatnonzero(ca == g), np.flatnonzero(cb == g)
        if not len(ia) or not len(ib) or pa[g] <= 0:
            continue
        left.append(np.repeat(ia, len(ib)))
        right.append(np.tile(ib, len(ia)))
        weight.append(np.outer(a.weights[ia], b.weights[ib]).ravel() / pa[g])
    left, right = np.concatenate(left), np.concatenate(right)
    columns = {k: v[right] for k, v in b.columns.items()}
    columns.update({k: v[left] for k, v in a.columns.items()})
    w = np.concatenate(weight)
    return Block(columns, w / w.sum(), f"{a.source} × {b.source}", a.exact and b.exact)


def _reweight(block: Block, old: Block, new: Block) -> Block | None:
    """Pass a change in the shared quantities' probabilities on to a linked block."""
    shared = sorted(set(block.columns) & set(old.columns))
    if not shared:
        return None
    n, (cb, co, cn) = _codes(shared, block, old, new)
    before = np.bincount(co, weights=old.weights, minlength=n)
    after = np.bincount(cn, weights=new.weights, minlength=n)
    ratio = np.divide(after, before, out=np.zeros(n), where=before > 0)
    w = block.weights * ratio[cb]
    if not w.sum() > 0:
        raise ValueError("conditioning left a linked forecast without possible outcomes")
    w = w / w.sum()
    if np.allclose(w, block.weights, rtol=0, atol=1e-15):
        return None
    return replace(block, weights=w)


@dataclass(frozen=True, slots=True)
class Branch:
    """One fully specified case. A forecast averages its branches.

    Blocks within a branch are separate model components. Estimates are
    point forecasts for quantities that have no distribution.
    """

    weight: float
    blocks: tuple[Block, ...]
    estimates: Mapping[Key, float] = field(default_factory=dict)
    label: str = ""
    detached: tuple[Block, ...] = ()
    """Forecasts left without a known relationship to ``condition``."""
    condition: str = ""

    def has(self, key: Key) -> bool:
        return any(key in b.columns for b in self.blocks)

    def cover(self, needs, assume, describe) -> Block:
        """Find or build one block containing every needed quantity."""
        missing = [k for k in needs if not self.has(k)]
        if missing:
            apart = sorted(_name(k) for k in missing if any(k in b.columns for b in self.detached))
            if apart:
                raise Unlinked(
                    f"no model relates {', '.join(apart)} to the condition {self.condition}. "
                    "Condition with given(..., assume='independent') to keep separately "
                    "forecast quantities unchanged"
                )
            raise Unsupported(describe(missing))
        whole = [b for b in self.blocks if needs <= b.columns.keys()]
        if whole:
            return min(whole, key=len)
        left, chosen = set(needs), []
        while left:
            best = max(self.blocks, key=lambda b: len(left & b.columns.keys()))
            chosen.append(best)
            left -= best.columns.keys()
        if assume != "independent":
            parts = " and ".join(sorted({b.source for b in chosen}))
            raise Unlinked(
                f"no model relates {parts}. Pass assume='independent' to combine them as "
                "independent given any shared quantity, or use a model that forecasts them together"
            )
        joined = chosen[0]
        for block in chosen[1:]:
            joined = _join(joined, block)
        return joined


@dataclass(frozen=True, slots=True)
class Distribution:
    """Probabilities of each possible value, in increasing order."""

    values: np.ndarray
    probabilities: np.ndarray
    exact: bool = True

    @property
    def mean(self) -> float:
        return float(self.probabilities @ self.values)

    @property
    def variance(self) -> float:
        return float(self.probabilities @ (self.values - self.mean) ** 2)

    @property
    def sd(self) -> float:
        return self.variance**0.5

    def probability(self, value) -> float:
        return float(self.probabilities[self.values == value].sum())

    def at_least(self, value) -> float:
        return float(self.probabilities[self.values >= value].sum())

    def over(self, line) -> float:
        return float(self.probabilities[self.values > line].sum())

    def under(self, line) -> float:
        return float(self.probabilities[self.values < line].sum())

    def cdf(self, value) -> float:
        return float(self.probabilities[self.values <= value].sum())

    def quantile(self, q: float) -> float:
        if not 0 <= q <= 1:
            raise ValueError("expected a probability")
        i = int(np.searchsorted(np.cumsum(self.probabilities), q - 1e-12))
        return float(self.values[min(i, len(self.values) - 1)])

    def interval(self, level: float = 0.8) -> tuple[float, float]:
        tail = (1 - level) / 2
        return self.quantile(tail), self.quantile(1 - tail)

    def to_dict(self) -> dict:
        return {
            "values": self.values.tolist(),
            "probabilities": self.probabilities.tolist(),
            "mean": self.mean,
            "exact": self.exact,
        }


@dataclass(frozen=True, slots=True)
class Provenance:
    """Where a forecast came from and what it assumed."""

    sport: str
    competition: str
    season: str
    event_id: str
    home: str
    away: str
    as_of: datetime | None
    checkpoint: str
    horizon: str
    adapter: str
    models: tuple[tuple[str, str], ...]
    references: Mapping[str, object] = field(default_factory=dict)
    scenario: Mapping[str, object] | None = None
    assumptions: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    inputs: Mapping[str, object] = field(default_factory=dict)

    @property
    def counterfactual(self) -> bool:
        return self.scenario is not None

    @property
    def event(self) -> EventKey:
        return EventKey(self.sport, self.competition, self.season, self.event_id)

    @property
    def simulation(self) -> Mapping[str, object] | None:
        """Seed, draw count, generator and sampling method, for a simulated forecast."""
        return self.references.get("simulation")

    def to_dict(self) -> dict:
        return {
            "sport": self.sport,
            "competition": self.competition,
            "season": self.season,
            "event_id": self.event_id,
            "home": self.home,
            "away": self.away,
            "as_of": stamp(self.as_of) if self.as_of else None,
            "checkpoint": self.checkpoint,
            "horizon": self.horizon,
            "adapter": self.adapter,
            "models": [list(m) for m in self.models],
            "references": dict(self.references),
            "scenario": None if self.scenario is None else dict(self.scenario),
            "assumptions": list(self.assumptions),
            "warnings": list(self.warnings),
            "inputs": dict(self.inputs),
        }


class Future:
    """What may happen in one event, as seen from one moment."""

    def __init__(
        self,
        branches: Sequence[Branch],
        provenance: Provenance,
        *,
        absent: Mapping[Key, str] | None = None,
        explanation: Mapping[str, object] | None = None,
        track: Mapping[str, Mapping] | None = None,
        raw: object = None,
    ):
        branches = tuple(branches)
        total = fsum(b.weight for b in branches)
        if not branches or any(b.weight < 0 for b in branches) or abs(total - 1) > 1e-9:
            raise ValueError("branch weights must be probabilities")
        self.branches = branches
        self.provenance = provenance
        self.absent = dict(absent or {})
        self.explanation = dict(explanation or {})
        self.raw = raw
        self._track = dict(track or {})
        # Identify content. A ledger watermark moves with unrelated later imports.
        described = provenance.to_dict()
        described["references"] = {
            k: v for k, v in described["references"].items() if k not in VOLATILE
        }
        body = [
            described,
            [[b.weight, b.label, [x.fingerprint() for x in b.blocks]] for b in branches],
            [sorted((list(k), v) for k, v in b.estimates.items()) for b in branches],
        ]
        if any(b.detached for b in branches):
            body.append([[x.fingerprint() for x in b.detached] for b in branches])
        self.forecast_id = digest(canonical(body))

    @classmethod
    def mix(cls, parts: Sequence[tuple[float, "Future"]], provenance: Provenance, **kwargs):
        """Average whole forecasts, for example over whether a player appears."""
        branches = [
            replace(b, weight=w * b.weight, label=b.label or f.forecast_id[:8])
            for w, f in parts
            for b in f.branches
            if w * b.weight > 0
        ]
        return cls(branches, provenance, **kwargs)

    # Questions

    def _describe(self, missing):
        names = ", ".join(sorted(_name(k) for k in missing))
        reasons = sorted({self.absent[k] for k in missing if k in self.absent})
        text = f"{self.provenance.adapter} at {self.provenance.checkpoint} has no forecast for"
        if reasons:
            return f"{text} {names}. {' '.join(reasons)}"
        return f"{text} {names}. See .quantities() for what it covers"

    def _frames(self, needs, assume):
        for branch in self.branches:
            yield branch.weight, branch.cover(frozenset(needs), assume, self._describe)

    def probability(self, event: Event, *, assume: str | None = None) -> float:
        if not isinstance(event, Event):
            raise TypeError("expected an event such as home.wins() or player(x).points >= 25")
        total = fsum(
            w * float(block.weights[event.holds(block.columns)].sum())
            for w, block in self._frames(event.needs, assume)
        )
        return min(1.0, max(0.0, total))

    def distribution(self, quantity: Quantity, *, assume: str | None = None) -> Distribution:
        if not isinstance(quantity, Quantity):
            raise TypeError("expected a quantity such as home.score or player(x).points")
        self._distributed(quantity)
        values, weights, exact = [], [], True
        for w, block in self._frames(quantity.needs, assume):
            values.append(np.broadcast_to(quantity.values(block.columns), block.weights.shape))
            weights.append(w * block.weights)
            exact = exact and block.exact
        support, index = np.unique(np.concatenate(values), return_inverse=True)
        mass = np.bincount(index.reshape(-1), weights=np.concatenate(weights))
        return Distribution(_frozen(support), _frozen(mass), exact)

    def _distributed(self, quantity):
        only_points = [
            k
            for k in quantity.needs
            if not any(b.has(k) for b in self.branches)
            and any(k in b.estimates for b in self.branches)
        ]
        if only_points:
            names = ", ".join(_name(k) for k in only_points)
            raise Unsupported(
                f"{self.provenance.adapter} gives only a point estimate for {names}. "
                "Use .expected()"
            )

    def expected(self, quantity: Quantity, *, assume: str | None = None) -> float:
        """Mean over possible futures. Sums need no assumption about dependence."""
        if not isinstance(quantity, Quantity):
            raise TypeError("expected a quantity")
        if quantity.linear is None:
            return self.distribution(quantity, assume=assume).mean
        terms, constant = quantity.linear
        total = [constant]
        for branch in self.branches:
            for key, coefficient in terms.items():
                block = next((b for b in branch.blocks if key in b.columns), None)
                if block is not None:
                    value = block.mean(key)
                elif key in branch.estimates:
                    value = branch.estimates[key]
                else:
                    value = branch.cover(frozenset([key]), assume, self._describe).mean(key)
                total.append(branch.weight * coefficient * value)
        return fsum(total)

    def _sampled(self, needs, assume, values):
        """Each branch's weight, block, per-outcome values and whether rows are draws."""
        rows = []
        for branch in self.branches:
            block = branch.cover(frozenset(needs), assume, self._describe)
            x = np.broadcast_to(np.asarray(values(block.columns), dtype=float), block.weights.shape)
            # A block built by combining others repeats each draw, so its rows are not draws.
            rows.append((branch.weight, block, x, any(block is b for b in branch.blocks)))
        return rows

    @staticmethod
    def _error(rows):
        """Standard error, draw count and effective draw count over sampled rows."""
        drawn = [(w, block, x, own) for w, block, x, own in rows if not block.exact]
        if not drawn:
            return 0.0, None, None
        draws = sum(len(block) for _, block, _, _ in drawn)
        if not all(own for *_, own in drawn):
            return None, draws, None
        variance = fsum(
            w**2 * float(block.weights**2 @ (x - float(block.weights @ x)) ** 2)
            for w, block, x, _ in drawn
        )
        mass = fsum(w for w, *_ in drawn)
        squares = fsum(w**2 * float(block.weights @ block.weights) for w, block, _, _ in drawn)
        return variance**0.5, draws, mass**2 / squares

    def estimate_probability(
        self, event: Event, *, assume: str | None = None
    ) -> ProbabilityEstimate:
        """A probability with its Monte Carlo error. The error belongs to this question.

        For equally weighted draws the standard error is ``sqrt(p (1 - p) / n)``.
        Weighted draws use their effective count. Model error is not included.
        """
        if not isinstance(event, Event):
            raise TypeError("expected an event such as home.wins() or player(x).points >= 25")
        rows = self._sampled(event.needs, assume, event.holds)
        error, draws, effective = self._error(rows)
        # The same sum as probability(), so the two always agree exactly.
        chance = fsum(w * float(block.weights[x > 0].sum()) for w, block, x, _ in rows)
        hits = None
        if draws is not None:
            hits = sum(int(np.count_nonzero(x)) for _, block, x, _ in rows if not block.exact)
        return ProbabilityEstimate(
            min(1.0, max(0.0, chance)), error, draws, hits, effective, draws is None
        )

    def estimate_expected(self, quantity: Quantity, *, assume: str | None = None) -> MeanEstimate:
        """An expected value with its Monte Carlo error."""
        if not isinstance(quantity, Quantity):
            raise TypeError("expected a quantity")
        value = self.expected(quantity, assume=assume)
        if all(block.exact for branch in self.branches for block in branch.blocks):
            return MeanEstimate(value, 0.0, None, None, True)
        error, draws, effective = self._error(
            self._sampled(quantity.needs, assume, quantity.values)
        )
        return MeanEstimate(value, error, draws, effective, draws is None)

    def estimate(self, quantity: Quantity) -> float:
        """The upstream model's own point forecast, where it publishes one."""
        key = quantity.key if isinstance(quantity, Quantity) else None
        if key is None or not all(key in b.estimates for b in self.branches):
            raise Unsupported("no upstream point estimate for this quantity")
        return fsum(b.weight * b.estimates[key] for b in self.branches)

    def table(self, first: Event, second: Event, *, log_odds: float | None = None) -> np.ndarray:
        """Two-by-two probabilities indexed [first][second], false then true.

        Events from one component use its joint forecast. Otherwise supply the
        log cross-product ratio learned from earlier games. Zero is independence.
        """
        try:
            both = self.probability(first & second)
        except Unlinked:
            if log_odds is None:
                raise
            from ..association import binary_joint

            return binary_joint(self.probability(first), self.probability(second), log_odds)
        a, b = self.probability(first), self.probability(second)
        return np.array([[1 - a - b + both, b - both], [a - both, both]])

    def given(self, event: Event, *, assume: str | None = None) -> "Future":
        """The same forecast restricted to futures where the event happens.

        Quantities forecast together with the event are conditioned exactly.
        No model says how the others change. They stay unanswerable unless
        ``assume='independent'`` keeps them as they were, updated only through
        quantities they share with the event's own forecast.
        """
        if not isinstance(event, Event):
            raise TypeError("expected an event")
        if assume not in (None, "independent"):
            raise ValueError("assume accepts 'independent'")
        branches = []
        for branch in self.branches:
            source = branch.cover(event.needs, assume, self._describe)
            keep = event.holds(source.columns)
            chance = float(source.weights[keep].sum())
            if chance <= 0:
                continue
            kept = Block(
                {k: v[keep] for k, v in source.columns.items()},
                source.weights[keep] / chance,
                source.source,
                source.exact,
            )
            blocks, apart = self._propagate(branch.blocks, source, kept, event, assume)
            # Point estimates describe the unconditional case only.
            branches.append(
                Branch(
                    branch.weight * chance,
                    tuple(blocks),
                    {},
                    branch.label,
                    (*branch.detached, *apart),
                    " and ".join(filter(None, (branch.condition, event.label))),
                )
            )
        if not branches:
            raise ValueError(f"{event.label} has zero probability in this forecast")
        scale = fsum(b.weight for b in branches)
        branches = [replace(b, weight=b.weight / scale) for b in branches]
        note = f"conditioned on {event.label}"
        if assume == "independent":
            note += ", with separately forecast quantities assumed independent of it"
        provenance = replace(
            self.provenance,
            assumptions=(*self.provenance.assumptions, note),
            scenario={**(self.provenance.scenario or {}), "given": event.label},
        )
        return Future(branches, provenance, absent=self.absent, explanation=self.explanation)

    def restrict(self, allowed, *, rule: str) -> "Future":
        """The same forecast without the outcomes a rule of the sport forbids.

        ``allowed`` is given one block's columns and returns which of its
        outcomes can happen, or None when the block does not say. What is
        removed is no scenario: the forecast still describes the event as
        it is. The rest is rescaled, blocks that share a quantity with a
        changed one follow it, and the share removed is recorded with the
        forecast. A forecast that loses nothing is returned as it is, and
        one left with nothing is refused.
        """
        # For each case: its blocks after removal and the log of the share of it kept.
        # None for the log when nothing in the case can happen.
        cases, changed = [], False
        for branch in self.branches:
            blocks, steps, dead = list(branch.blocks), [], False
            while not dead:
                # One block at a time: removing from it reweights those that share a quantity.
                found = None
                for source in blocks:
                    keep = allowed(source.columns)
                    if keep is not None and float(source.weights[~keep].sum()) > 0:
                        found = source, keep
                        break
                if found is None:
                    break
                source, keep = found
                share, out = float(source.weights[keep].sum()), float(source.weights[~keep].sum())
                if share <= 0:
                    dead = True
                    break
                # Either part may be too small to survive one less the other, so the log of
                # the share kept is taken from whichever of the two is the small one.
                steps.append(log1p(-out) if out < 0.5 else log(share))
                kept = Block(
                    {k: v[keep] for k, v in source.columns.items()},
                    source.weights[keep] / share,
                    source.source,
                    source.exact,
                )
                blocks, _ = self._propagate(blocks, source, kept, None, "independent")
            changed = changed or dead or bool(steps)
            cases.append((branch, tuple(blocks), None if dead else fsum(steps), bool(steps)))
        if not changed:
            return self
        # Rescaled in logs: what is left of a case may be far smaller than any float near 1.
        logs = [
            log(branch.weight) + kept if kept is not None and branch.weight > 0 else -inf
            for branch, _, kept, _ in cases
        ]
        top = max(logs)
        if top == -inf:
            raise Unsupported(f"this forecast leaves no outcome that {rule}")
        left = fsum(exp(held - top) for held in logs)
        branches = []
        for (branch, blocks, kept, touched), held in zip(cases, logs, strict=True):
            if kept is None:
                continue
            weight = exp(held - top) / left
            if touched:
                # A point estimate described the forecast before anything was removed.
                branches.append(replace(branch, weight=weight, blocks=blocks, estimates={}))
            else:
                branches.append(replace(branch, weight=weight))
        removed = fsum(
            branch.weight * (1.0 if kept is None else -expm1(kept)) for branch, _, kept, _ in cases
        )
        # Something was kept, however little, so not all of it was removed.
        removed = min(removed, nextafter(1.0, 0.0))
        provenance = replace(
            self.provenance,
            warnings=(
                *self.provenance.warnings,
                f"{removed:.4g} of the model's probability lay on outcomes other than those "
                f"{rule}. They were removed and the rest rescaled",
            ),
            references={**self.provenance.references, "removed_by_rules": removed},
        )
        return Future(
            branches,
            provenance,
            absent=self.absent,
            explanation=self.explanation,
            track=self._track,
            raw=self.raw,
        )

    @staticmethod
    def _propagate(blocks, source, kept, event, assume):
        """Condition the other blocks. Return those updated and those left unrelated."""
        parts = [b for b in blocks if not b.columns.keys() <= source.columns.keys()]
        if assume != "independent":
            # Only a block that forecasts the event itself has an exact conditional.
            together = [b for b in parts if event.needs <= b.columns.keys()]
            apart = [b for b in parts if not event.needs <= b.columns.keys()]
            return [kept, *(_reweight(b, source, kept) or b for b in together)], apart
        queue, done = [(source, kept)], set()
        while queue:
            old, new = queue.pop()
            for i, block in enumerate(parts):
                if i in done:
                    continue
                changed = _reweight(block, old, new)
                if changed is None:
                    continue
                done.add(i)
                parts[i] = changed
                queue.append((block, changed))
        return [kept, *parts], []

    # Description

    def quantities(self) -> dict[str, str]:
        """Each available quantity and whether it has a distribution or a point estimate."""
        found = {}
        for branch in self.branches:
            for key in branch.estimates:
                found[_name(key)] = "point estimate"
        for branch in self.branches:
            for block in branch.detached:
                for key in block.columns:
                    found[_name(key)] = APART
        for branch in self.branches:
            for block in branch.blocks:
                for key in block.columns:
                    found[_name(key)] = "distribution" if block.exact else "simulated distribution"
        return dict(sorted(found.items()))

    def outcome(self) -> dict[str, float]:
        """Away, draw and home probabilities when the forecast covers the result."""
        from .query import away, draw, home

        return {
            "away": self.probability(away.wins()),
            "draw": self.probability(draw()),
            "home": self.probability(home.wins()),
        }

    def reliability(self, question: Event | Quantity | str | None = None):
        """How forecasts of this kind scored on past released outcomes."""
        if question is None:
            return dict(self._track)
        family = question if isinstance(question, str) else question.family
        record = self._track.get(family)
        if record is None:
            return {"family": family, "scored": 0, "note": "no scored history for this question"}
        return dict(record, family=family)

    def explain(self) -> dict:
        body = {
            "forecast_id": self.forecast_id,
            "as_of": stamp(self.provenance.as_of) if self.provenance.as_of else None,
            "checkpoint": self.provenance.checkpoint,
            "horizon": self.provenance.horizon,
            "models": dict(self.provenance.models),
            "drivers": self.explanation,
            "assumptions": list(self.provenance.assumptions),
            "warnings": list(self.provenance.warnings),
            "scenario": self.provenance.scenario,
        }
        if self.provenance.simulation is not None:
            body["simulation"] = dict(self.provenance.simulation)
        return body

    def compare(self, other: "Future") -> "Comparison":
        return Comparison(self, other)

    def to_dict(self) -> dict:
        body = {"forecast_id": self.forecast_id, "provenance": self.provenance.to_dict()}
        if all(b.has(RESULT) for b in self.branches):
            body["outcome"] = self.outcome()
        body["quantities"] = self.quantities()
        return body

    def __repr__(self):
        p = self.provenance
        return f"Future({p.sport} {p.event_id} at {p.checkpoint}, {self.forecast_id[:12]})"


class Comparison:
    """Two forecasts of the same event, such as before and after an absence."""

    def __init__(self, before: Future, after: Future):
        if before.provenance.event != after.provenance.event:
            raise ValueError("forecasts describe different events")
        self.before = before
        self.after = after

    def probability(self, event: Event, **kwargs) -> Change:
        return Change(
            self.before.probability(event, **kwargs), self.after.probability(event, **kwargs)
        )

    def expected(self, quantity: Quantity, **kwargs) -> Change:
        return Change(
            self.before.expected(quantity, **kwargs), self.after.expected(quantity, **kwargs)
        )

    def distribution(self, quantity: Quantity, **kwargs) -> tuple[Distribution, Distribution]:
        return (
            self.before.distribution(quantity, **kwargs),
            self.after.distribution(quantity, **kwargs),
        )

    def _matched(self, needs, assume, values):
        """Per-draw values from both forecasts, when they drew the same games."""
        a, b = self.before.provenance.simulation, self.after.provenance.simulation
        if not a or not b or not a.get("paired") or not b.get("paired"):
            return None
        if any(a.get(k) != b.get(k) for k in ("seed", "draws", "generator")):
            return None
        sides = []
        for future, run in ((self.before, a), (self.after, b)):
            rows = future._sampled(needs, assume, values)
            if len(rows) != 1:
                return None
            _, block, x, own = rows[0]
            # A conditioned forecast keeps only some draws, so its rows no longer line up.
            if block.exact or not own or len(block) != run["draws"]:
                return None
            sides.append(x)
        return sides

    def _estimate(self, first, second, needs, assume, values) -> ChangeEstimate:
        delta = second[0] - first[0]
        exact = first[-1] and second[-1]
        pair = self._matched(needs, assume, values)
        if pair is not None:
            gap = pair[1] - pair[0]
            error = float(gap.std() / len(gap) ** 0.5)
            return ChangeEstimate(first[0], second[0], delta, error, len(gap), True, exact)
        error = None
        if first[1] is not None and second[1] is not None:
            error = (first[1] ** 2 + second[1] ** 2) ** 0.5
        return ChangeEstimate(first[0], second[0], delta, error, None, False, exact)

    def estimate_probability(self, event: Event, *, assume: str | None = None) -> ChangeEstimate:
        """The change in a probability with its Monte Carlo error."""
        return self._estimate(
            self.before.estimate_probability(event, assume=assume),
            self.after.estimate_probability(event, assume=assume),
            event.needs,
            assume,
            event.holds,
        )

    def estimate_expected(self, quantity: Quantity, *, assume: str | None = None) -> ChangeEstimate:
        """The change in an expected value with its Monte Carlo error."""
        return self._estimate(
            self.before.estimate_expected(quantity, assume=assume),
            self.after.estimate_expected(quantity, assume=assume),
            quantity.needs,
            assume,
            quantity.values,
        )

    def movers(self, limit: int = 10, *, kind: str | None = None) -> list[tuple[str, Change]]:
        """Largest changes in expected value across quantities both forecasts cover."""
        rows = []
        a, b = self.before.quantities(), self.after.quantities()
        for name in a.keys() & b.keys():
            if APART in (a[name], b[name]):
                continue
            key = _key(self.before, name)
            if key is None or key == RESULT or (kind and key[-1] != kind):
                continue
            q = Quantity.column(key)
            rows.append((name, Change(self.before.expected(q), self.after.expected(q))))
        rows.sort(key=lambda row: (-abs(row[1].delta), row[0]))
        return rows[:limit]

    def inputs(self) -> dict[str, Change]:
        """Model inputs that differ between the two forecasts."""
        a, b = self.before.provenance.inputs, self.after.provenance.inputs
        return {
            k: Change(a.get(k), b.get(k))
            for k in sorted(a.keys() | b.keys())
            if a.get(k) != b.get(k)
        }

    def summary(self) -> dict:
        body = {
            "before": self.before.forecast_id,
            "after": self.after.forecast_id,
            "as_of": [
                stamp(f.provenance.as_of) if f.provenance.as_of else None
                for f in (self.before, self.after)
            ],
            "scenario": [self.before.provenance.scenario, self.after.provenance.scenario],
            "inputs": {k: list(v) for k, v in self.inputs().items()},
            "movers": [[n, *c, c.delta] for n, c in self.movers()],
        }
        try:
            a, b = self.before.outcome(), self.after.outcome()
            body["outcome"] = {k: [a[k], b[k], b[k] - a[k]] for k in a}
        except Unsupported:
            pass
        return body


def _key(future: Future, name: str) -> Key | None:
    for branch in future.branches:
        for key in (*branch.estimates, *(k for b in branch.blocks for k in b.columns)):
            if _name(key) == name:
                return key
    return None
