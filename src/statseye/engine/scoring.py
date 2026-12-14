"""Grade forecasts from any sport and model with one set of scores."""

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from math import fsum, log

import numpy as np

from .future import Future
from .query import Event, Quantity

ORIGINS = ("released", "supplied")
"""Where a graded outcome came from: an adapter's own release-aware record, or the caller."""


def default_group(future: Future) -> str:
    p = future.provenance
    return f"{p.sport} {p.competition} · {p.adapter} · {p.checkpoint}"


class _Tally:
    def __init__(self, kind, bins):
        self.kind = kind
        self.n = 0
        self.zeros = 0
        self.origins = Counter()
        self.loss = []
        self.squared = []
        self.ranked = []
        self.count = np.zeros(bins)
        self.forecast = np.zeros(bins)
        self.observed = np.zeros(bins)

    def record(self):
        n = self.n
        body = {
            "kind": self.kind,
            "scored": n,
            "log_loss": fsum(self.loss) / n if n and not self.zeros else None,
            "zero_probability": self.zeros,
            "outcomes": dict(sorted(self.origins.items())),
        }
        if self.kind == "event":
            bins = len(self.count)
            body["brier"] = fsum(self.squared) / n if n else None
            body["observed_rate"] = float(self.observed.sum() / n) if n else None
            body["calibration"] = [
                {
                    "low": i / bins,
                    "high": (i + 1) / bins,
                    "n": int(c),
                    "forecast": float(self.forecast[i] / c),
                    "observed": float(self.observed[i] / c),
                }
                for i, c in enumerate(self.count)
                if c
            ]
        else:
            body["half_brier"] = fsum(self.squared) / n if n else None
            body["rps"] = fsum(self.ranked) / n if n else None
        return body


class Scorecard:
    """Running scores by forecast group and question family.

    Events get the Brier score, log loss and a calibration table. Quantities
    get the multi-class half Brier score, log loss of the realized value and
    the ranked probability score. Lower is better for all of them.

    Every record counts its outcomes by origin. A released outcome came from
    an adapter that knows when each result and correction arrived, so a
    bounded scorecard used only what was known by its bound. A supplied
    outcome was passed in by the caller and taken as given.
    """

    def __init__(self, bins: int = 10):
        if type(bins) is not int or bins < 2:
            raise ValueError("expected at least two calibration bins")
        self.bins = bins
        self.pending = 0
        self.unscored = 0
        self.outcomes = Counter()
        self._tallies: dict[tuple[str, str], _Tally] = {}

    def add(
        self,
        future: Future,
        actual: Mapping,
        questions: Iterable[Event | Quantity],
        *,
        assume: str | None = None,
        group: str | Callable[[Future], str] | None = None,
        origin: str = "supplied",
    ) -> None:
        """Score one forecast against what happened. ``actual`` maps quantity keys to values."""
        if future.provenance.counterfactual:
            raise ValueError("a scenario forecast has no observed outcome to score")
        if origin not in ORIGINS:
            raise ValueError(f"expected one of {ORIGINS}")
        self.outcomes[origin] += 1
        name = group(future) if callable(group) else group or default_group(future)
        world = {k: np.array([v]) for k, v in actual.items()}
        for question in questions:
            if not question.needs <= world.keys():
                self.unscored += 1
                continue
            family = question.family or question.label
            if isinstance(question, Event):
                tally = self._tally(name, family, "event")
                p = future.probability(question, assume=assume)
                y = bool(question.holds(world)[0])
                chance = p if y else 1 - p
                tally.squared.append((p - y) ** 2)
                i = min(self.bins - 1, int(p * self.bins))
                tally.count[i] += 1
                tally.forecast[i] += p
                tally.observed[i] += y
            else:
                tally = self._tally(name, family, "quantity")
                d = future.distribution(question, assume=assume)
                y = float(question.values(world)[0])
                chance = d.probability(y)
                tally.squared.append(0.5 * (float(d.probabilities @ d.probabilities) + 1) - chance)
                support = np.union1d(d.values, [y])
                cdf = np.array([d.cdf(v) for v in support[:-1]])
                tally.ranked.append(float(((cdf - (support[:-1] >= y)) ** 2).sum()))
            tally.n += 1
            tally.origins[origin] += 1
            if chance > 0:
                tally.loss.append(-log(chance))
            else:
                tally.zeros += 1

    def _tally(self, group, family, kind):
        tally = self._tallies.setdefault((group, family), _Tally(kind, self.bins))
        if tally.kind != kind:
            raise ValueError(f"{family} mixes events and quantities")
        return tally

    def summary(self) -> dict:
        groups: dict[str, dict] = {}
        for (group, family), tally in sorted(self._tallies.items()):
            groups.setdefault(group, {})[family] = tally.record()
        return {
            "pending": self.pending,
            "unscored": self.unscored,
            "outcomes": dict(sorted(self.outcomes.items())),
            "groups": groups,
        }

    def track(self, group: str | None = None) -> dict:
        """Records by question family, to attach to an adapter as its reliability history."""
        groups = self.summary()["groups"]
        if group is None:
            if len(groups) != 1:
                raise ValueError(f"choose one group from {sorted(groups)}")
            group = next(iter(groups))
        return {family: dict(record, group=group) for family, record in groups[group].items()}
