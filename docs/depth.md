# Measuring displayed capacity

[Observed NBA study](../research/capacity/README.md) · [Source](../src/statseye_lab/depth.py)

Use this standard-library component with any two complementary contracts
that pay a combined dollar. It is independent of sport, book and clock.
A feed adapter supplies bids in dollars and sizes in contracts. A bid for
one side implies an ask for the other at the complementary price.

```python
from statseye_lab.depth import Book, UNITS, price_ticks

book = Book.from_bids(yes=[("0.55", "10")],
                      no=[("0.40", "1.41"), ("0.41", "0.75")])
assert book.two_sided
first = book.walk(0, size=1, limit=price_ticks("0.59"))
assert first.quantity / UNITS == 0.75 and not first.full
second = book.walk(0, size=1, limit=price_ticks("0.60"))
assert second.full and second.mean == 0.5925
```

Side 0 is YES and side 1 is NO. For direct offers, construct a
`Book` from two ascending tuples of `Level(price, quantity)`.
Prices use ten-thousandths of a dollar, quantities use hundredths
of one contract. Input strings preserve fractional precision. Crossed
ladders, duplicate prices and off-grid quantities are rejected. Empty
sides are preserved. Check `two_sided` before computing a midpoint.

Each walk is an independent counterfactual. The limit is inclusive.
The default limit includes every level. The cost in dollars before fees
is `sweep.notional / (PRICE * UNITS)`. The quantity-weighted price
is `None` when no size qualifies. A walk does not consume a level or
promise access. Multiple strategies looking at the same observation can
count the same capacity. Avoid adding them together.

Keep the forecast timestamp, original price limit, expiry, request start,
receipt and provider timestamp in the surrounding replay. Use only the
first admissible request. Distinguish missing observations from zero
visible quantity and expired decisions. Never add future volume to an
earlier book. See the [local capture plan](../research/capacity/plan.md)
for one concrete set of timing rules.
