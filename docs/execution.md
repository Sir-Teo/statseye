# Paper execution at delayed observations

The standard-library [execution module](../src/statseye/execution.py)
models one unit of a two-sided contract paying a total of one. A
contract ID must uniquely identify the event, participant if relevant,
strike, market, provider and settlement rules. This code has no network
access or order-routing capability.

```python
from datetime import datetime, timedelta, UTC
from statseye.execution import Offers, PaperCosts

now = datetime(2026, 12, 14, 19, tzinfo=UTC)
key = "demo/game-7/athlete-4/points-20-plus/v1"
book = Offers(key, now, yes=.51, no=.50)
costs = PaperCosts(rate=.07, ticks=100, minimum_edge=.01)
order = costs.decide(book, estimate=.56, at=now)
assert order is not None and order.yes and order.limit == .51

lag = timedelta(minutes=1)
later = Offers(key, now + lag, yes=.50, no=.51, volume=3)
result = order.observe(lag, later)
assert result.status == "matched"
net = result.net(key, payout=.65, available_at=now + timedelta(hours=12))
assert round(net, 2) == .13
```

Supply offers as the prices for buying each side. For a market quoting
a YES bid and ask, the NO ask is one minus the YES bid. Record the
time when the system could use the quotes. If a forecast is older
than the decision time, the caller is responsible for verifying its
availability and identity. Set `max_age` explicitly to allow an older
quote. A newer quote raises an error. A quote too old or lacking a
sufficient surplus yields no decision.

**Fee assumption.** For price p the modeled debit is p + rate × p ×
(1 − p), rounded upward to the nearest 1/ticks. The defaults implement
the research convention for one contract. Verify actual venue rules,
quantity, fee rounding and rebates separately before interpreting them.

**Delayed checks.** Decide once at the original time. Evaluate each
positive delay independently with the exact later observation. Passing
a different contract or a mismatched time raises an error. Use
`order.observe(lag, None)` when a quote is missing. No automatically
carried prices or substitutions are made. Possible statuses are

| Status | Meaning |
| --- | --- |
| missing | No valid later two-sided quote |
| worse | Same-side ask exceeds the original limit |
| inactive | Price meets the limit but reported interval volume is missing or below the minimum |
| matched | Observed price and modeled volume conditions hold |

The default volume minimum is one. Use `minimum_volume=0` for a
price-only sensitivity. A reported trade anywhere in the interval
cannot establish queue position, quantity available at the quoted
price, or whether an order would have filled. A matched observation
therefore represents a simulation. The final value is the realized YES
payout, possibly fractional. The complement is used for a NO decision.
An unmatched observation returns `None` when graded. Count misses
explicitly and never silently drop them from an opportunity count.

The [late player market replay](../research/lateprops/README.md)
cross-checks the batch simulator against these decisions, including
all three delayed observations on each primary signal.
