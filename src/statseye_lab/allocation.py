"""Bounded redistribution of expected workload with uncertain participation."""

from collections.abc import Mapping
from dataclasses import dataclass
from math import fsum, isfinite
from numbers import Real

from statseye.core import identifier


def _number(x):
    if isinstance(x, bool) or not isinstance(x, Real) or not isfinite(x) or x < 0:
        raise ValueError("expected a finite nonnegative number")
    return float(x)


@dataclass(frozen=True, slots=True)
class Workload:
    """One participant, in any consistent unit such as minutes, plays or shifts.

    Conditional and capacity apply if participating. Larger flexibility
    permits a larger change in the conditional forecast.
    """

    participation: float
    conditional: float
    capacity: float
    flexibility: float = 1.0

    def __post_init__(self):
        for key in ("participation", "conditional", "capacity", "flexibility"):
            object.__setattr__(self, key, _number(getattr(self, key)))
        if self.participation > 1 or self.conditional > self.capacity:
            raise ValueError("invalid probability or workload above capacity")

    @property
    def expected(self):
        return self.participation * self.conditional


def allocate(players: Mapping[str, Workload], total: float) -> dict[str, Workload]:
    """Reconcile expected workloads without changing participation probabilities.

    Minimize the sum of squared conditional changes weighted by participation
    divided by flexibility, under per-player bounds. Zero flexibility locks
    the conditional workload. Zero-probability players keep their conditional
    assumptions but have no effect on the total. Include an explicit reserve
    entry for uncovered workload. Reject infeasible totals.
    """
    target = _number(total)
    if not isinstance(players, Mapping) or not players:
        raise ValueError("empty allocation")
    remaining = {}
    result = {}
    for key, v in players.items():
        identifier(key)
        if not isinstance(v, Workload):
            raise ValueError("expected Workload")
        if v.participation and v.flexibility and v.capacity:
            remaining[key] = v
        else:
            result[key] = v
    floor = fsum(v.expected for v in result.values())
    ceiling = floor + fsum(v.capacity * v.participation for v in remaining.values())
    if not floor <= target <= ceiling:
        raise ValueError("infeasible total")
    while remaining:
        gap = target - fsum(v.expected for v in (*result.values(), *remaining.values()))
        scale = max(v.flexibility for v in remaining.values())
        weight = fsum(v.participation * (v.flexibility / scale) for v in remaining.values())
        step = gap / weight
        adjusted = {}
        bound = []
        for key, v in remaining.items():
            amount = v.conditional + step * (v.flexibility / scale)
            if not 0 <= amount <= v.capacity:
                bound.append(key)
            adjusted[key] = Workload(
                v.participation, min(v.capacity, max(0.0, amount)), v.capacity, v.flexibility
            )
        if not bound:
            result.update(adjusted)
            break
        for key in bound:
            result[key] = adjusted[key]
            del remaining[key]
    if abs(fsum(v.expected for v in result.values()) - target) > 1e-10 * max(1.0, target):
        raise ArithmeticError("allocation lost workload")
    return {key: result[key] for key in players}
