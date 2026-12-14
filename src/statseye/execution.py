"""Single-unit paper replay for complementary contracts. No network or order routing."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from math import ceil, isfinite
from numbers import Real
from typing import Literal

from .core import identifier, instant


def _number(value, high=None):
    if (
        isinstance(value, bool)
        or not isinstance(value, Real)
        or not isfinite(value)
        or value < 0
        or (high is not None and value > high)
    ):
        raise ValueError("expected a finite number in range")
    return float(value)


@dataclass(frozen=True, slots=True)
class Offers:
    """Both asks, with the time observed and optional volume for this interval."""

    contract: str
    at: datetime
    yes: float
    no: float
    volume: float | None = None

    def __post_init__(self):
        identifier(self.contract)
        object.__setattr__(self, "at", instant(self.at))
        for name in ("yes", "no"):
            value = _number(getattr(self, name), 1)
            if value in (0, 1):
                raise ValueError("price must be strictly between zero and one")
            object.__setattr__(self, name, value)
        if self.yes + self.no < 1 - 1e-12:
            raise ValueError("crossed market")
        if self.volume is not None:
            object.__setattr__(self, "volume", _number(self.volume))

    @property
    def midpoint(self):
        return (1 + self.yes - self.no) / 2


@dataclass(frozen=True, slots=True)
class PaperCosts:
    """Model a rounded all-in debit. Units are fractions of one full payout."""

    rate: float = 0.07
    ticks: int = 100
    minimum_edge: float = 0.01

    def __post_init__(self):
        object.__setattr__(self, "rate", _number(self.rate, 1))
        object.__setattr__(self, "minimum_edge", _number(self.minimum_edge, 1))
        if type(self.ticks) is not int or not 1 <= self.ticks <= 10**9:
            raise ValueError("invalid debit precision")

    def debit(self, price: float) -> float:
        v = _number(price, 1)
        return ceil((v + self.rate * v * (1 - v)) * self.ticks - 1e-9) / self.ticks

    def decide(
        self, quote: Offers, estimate: float, *, at: datetime, max_age: timedelta = timedelta(0)
    ):
        """Freeze a side and limit before any future observation, or abstain."""
        t = instant(at)
        p = _number(estimate, 1)
        if (
            not isinstance(quote, Offers)
            or not isinstance(max_age, timedelta)
            or max_age < timedelta(0)
        ):
            raise ValueError("invalid offer or age")
        if quote.at > t:
            raise ValueError("future offer")
        if t - quote.at > max_age:
            return None
        yes = p - self.debit(quote.yes)
        no = 1 - p - self.debit(quote.no)
        if max(yes, no) < self.minimum_edge - 1e-10:
            return None
        return PaperDecision(quote, t, p, self)


@dataclass(frozen=True, slots=True)
class PaperDecision:
    quote: Offers
    at: datetime
    estimate: float
    costs: PaperCosts

    def __post_init__(self):
        object.__setattr__(self, "at", instant(self.at))
        object.__setattr__(self, "estimate", _number(self.estimate, 1))
        if (
            not isinstance(self.quote, Offers)
            or not isinstance(self.costs, PaperCosts)
            or self.quote.at > self.at
            or self.edge < self.costs.minimum_edge - 1e-10
        ):
            raise ValueError("invalid paper decision")

    @property
    def yes(self):
        return self.estimate - self.costs.debit(
            self.quote.yes
        ) >= 1 - self.estimate - self.costs.debit(self.quote.no)

    @property
    def limit(self):
        return self.quote.yes if self.yes else self.quote.no

    @property
    def edge(self):
        return (self.estimate if self.yes else 1 - self.estimate) - self.costs.debit(self.limit)

    def observe(self, delay: timedelta, quote: Offers | None, *, minimum_volume: float = 1):
        """Test one exact later observation. Volume is only a proxy for activity."""
        return PaperObservation(self, delay, quote, minimum_volume)


@dataclass(frozen=True, slots=True)
class PaperObservation:
    decision: PaperDecision
    delay: timedelta
    quote: Offers | None
    minimum_volume: float

    def __post_init__(self):
        object.__setattr__(self, "minimum_volume", _number(self.minimum_volume))
        if (
            not isinstance(self.decision, PaperDecision)
            or not isinstance(self.delay, timedelta)
            or self.delay <= timedelta(0)
        ):
            raise ValueError("invalid decision or delay")
        q = self.quote
        if q is not None and (
            not isinstance(q, Offers)
            or q.contract != self.decision.quote.contract
            or q.at != self.decision.at + self.delay
        ):
            raise ValueError("expected the same contract at the exact delayed time")

    @property
    def price(self):
        if self.quote is None:
            return None
        return self.quote.yes if self.decision.yes else self.quote.no

    @property
    def status(self) -> Literal["missing", "worse", "inactive", "matched"]:
        if self.quote is None:
            return "missing"
        if self.price > self.decision.limit + 1e-9:
            return "worse"
        if self.minimum_volume and (
            self.quote.volume is None or self.quote.volume < self.minimum_volume
        ):
            return "inactive"
        return "matched"

    def net(self, contract: str, payout: float, *, available_at: datetime) -> float | None:
        """Value a matched proxy using the YES settlement, including fractional payouts."""
        value = _number(payout, 1)
        if (
            contract != self.decision.quote.contract
            or instant(available_at) < self.decision.at + self.delay
        ):
            raise ValueError("invalid settlement identity or time")
        if self.status != "matched":
            return None
        return (value if self.decision.yes else 1 - value) - self.decision.costs.debit(self.price)
