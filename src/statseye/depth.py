"""Displayed liquidity for complementary $1 contracts. No feed or order routing."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

PRICE = 10_000
UNITS = 100


def _fixed(value, scale):
    if type(value) not in (str, int, float, Decimal) or len(str(value)) > 64:
        raise ValueError("expected a decimal")
    try:
        d = Decimal(str(value))
    except InvalidOperation as exc:
        raise ValueError("invalid decimal") from exc
    if not d.is_finite() or not -4 <= d.adjusted() <= 18 or d <= 0:
        raise ValueError("invalid depth value")
    n, denominator = d.as_integer_ratio()
    result, rem = divmod(n * scale, denominator)
    if rem:
        raise ValueError("excess precision")
    return result


def price_ticks(price):
    """Convert dollar prices to positive ticks, rejecting off-grid quotes."""
    value = _fixed(price, PRICE)
    if value >= PRICE:
        raise ValueError("price outside contract range")
    return value


@dataclass(frozen=True, slots=True, order=True)
class Level:
    price: int
    quantity: int

    def __post_init__(self):
        if type(self.price) is not int or not 0 < self.price < PRICE:
            raise ValueError("invalid price ticks")
        if type(self.quantity) is not int or self.quantity <= 0:
            raise ValueError("invalid quantity in hundredths")


def _asks(bids):
    if not isinstance(bids, (tuple, list)):
        raise ValueError("expected a sequence of bids")
    levels = []
    for row in bids:
        if not isinstance(row, (tuple, list)) or len(row) != 2:
            raise ValueError("expected price and quantity")
        levels.append(Level(PRICE - price_ticks(row[0]), _fixed(row[1], UNITS)))
    return tuple(sorted(levels))


@dataclass(frozen=True, slots=True)
class Sweep:
    """Quantity in hundredths. Notional in price ticks times hundredths."""

    requested: int
    quantity: int
    notional: int

    @property
    def full(self):
        return self.requested == self.quantity

    @property
    def mean(self):
        return self.notional / (PRICE * self.quantity) if self.quantity else None


@dataclass(frozen=True, slots=True)
class Book:
    """Increasing YES and NO ask ladders. An empty ladder is allowed."""

    yes: tuple[Level, ...]
    no: tuple[Level, ...]

    @classmethod
    def from_bids(cls, yes, no):
        """Parse dollar bids and contract sizes. Each bid offers the opposite side."""
        return cls(_asks(no), _asks(yes))

    def __post_init__(self):
        for ladder in (self.yes, self.no):
            if type(ladder) is not tuple or not all(isinstance(x, Level) for x in ladder):
                raise ValueError("expected immutable levels")
            if any(b.price <= a.price for a, b in zip(ladder, ladder[1:], strict=False)):
                raise ValueError("duplicate or unsorted prices")
        if self.two_sided and self.yes[0].price + self.no[0].price < PRICE:
            raise ValueError("crossed book")

    @property
    def two_sided(self):
        return bool(self.yes and self.no)

    def walk(self, side: int, size, limit: int = PRICE) -> Sweep:
        """Inspect one snapshot, with size in contracts and inclusive limit in ticks."""
        if type(side) is not int or side not in (0, 1):
            raise ValueError("invalid side")
        if type(limit) is not int or not 0 < limit <= PRICE:
            raise ValueError("invalid limit in ticks")
        requested = _fixed(size, UNITS)
        quantity = notional = 0
        for level in (self.yes, self.no)[side]:
            if level.price > limit:
                break
            take = min(requested - quantity, level.quantity)
            quantity += take
            notional += take * level.price
            if quantity == requested:
                break
        return Sweep(requested, quantity, notional)
