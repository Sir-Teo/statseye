# Comparing forecasts as results arrive

The [score monitor](../src/statseye_lab/sequence.py) and the
[categorical baseline](../src/statseye/backoff.py) use the Python
standard library. Both accept timezone-aware timestamps. Keep the
issued probabilities, frozen features, outcome versions and actual
release timestamps in the event store. These small in-memory objects
rebuild from the ordered log. On a correction, create a new replay
version. Avoid injecting corrected labels into the original live run.

## Questions with delayed feedback

Here is a three-way match with another question still pending when its
result arrives. A binary probability means the probability of class 1.
Use the same class order throughout each question. Fractional labels
are supported. Group every question for the same comparison and issue
time in one call, including simultaneous lines on the same game.

```python
from datetime import UTC, datetime, timedelta
from statseye_lab.sequence import ConcurrentScores

t = datetime(2026, 12, 1, 18, tzinfo=UTC)
hour = timedelta(hours=1)
monitor = ConcurrentScores(rho=0.01, alpha=0.05)
game = monitor.issue(t, {"match": [.3, .3, .4]}, {"match": [.3, .2, .5]})
prop = monitor.issue(t + hour, {"attempts": .4}, {"attempts": .5})
partial = monitor.resolve(t + 2*hour, game, {"match": [0, 0, 1]})
assert partial.pending_blocks == 1
final = monitor.resolve(t + 4*hour, prop, {"attempts": None})
assert final.resolved_rows == 2 and final.missing == 1
```

Resolve with every ID once. Decide up front when a missing observation
becomes final. Here it contributes zero improvement and retains its
weight. This differs from substituting an unchanged price. At any
timestamp process releases before new issues. Never resolve a block
until all labels are public or the timeout has elapsed. Interim intervals
cover the resolved blocks only. Slow outcomes can differ systematically
from fast ones. Always show pending counts and report a final grade.

Each row's gain is half the squared error of the reference vector minus
half the squared error of the challenger, summed over classes. For a
binary forecast this equals the difference in ordinary Brier scores.
Positive favors the challenger. Average over rows within a block, then
give every issue time equal weight. Duplicating the entire block's
contents cannot increase precision. The estimand differs from an
equal-game or equal-contract average.

## Interpreting evidence

Use `ScoreSequence` directly for a single stream with no unresolved
overlap. The call to `issue` takes the same arguments. Call
`resolve(at, outcomes)` without a ticket. For each block the forecasts
determine a lower and upper gain before feedback. Average the rowwise
extrema over possible classes including zero for a missing label.
For a fractional realization the gain is a weighted average of the
class gains. The running variance bound V adds the squared half-range
of each block. The two-sided normal-mixture radius on the cumulative
gain is

```text
sqrt((rho + V) * (log(1 + V/rho) - 2 log(alpha)))
```

Divide by completed blocks for the mean. Choose a positive tuning
scale rho and family error budget before issuing. The target is the
average of conditional expected gains given available information at
each issue. Monitoring over time is allowed under the bounded
predictable protocol. Retrospective model search, changing eligibility
after seeing results or inspecting several models without allocating
error can invalidate the guarantee. See Choe and Ramdas,
[Comparing Sequential Forecasters](https://arxiv.org/abs/2110.00115).

For unresolved overlap, `ConcurrentScores` assigns the first free
stream at issue. Stream k (starting at 1) receives alpha / (k (k+1)).
These budgets sum to alpha. A union bound permits dependence between
streams. Weight their interval endpoints by completed block counts.
This conservative construction can give wide bounds with many
simultaneous games. The monitor uses memory proportional to pending
questions plus peak concurrent streams. Aggregating a report costs
linear time in the number of streams.

A single stream also returns log evidence for a separate, stronger null
that every conditional expected gain is nonpositive. For gain g and
predictable lower bound L the implementation averages eight products
of factors `1 + f*g/max(-L, 1e-12)` over fixed fractions f. Under this
null each product is a nonnegative supermartingale. Compare the peak
log evidence to log(1/alpha) for this test. It cannot establish a
positive average, future profitability or an advantage on a new sport.
See the general betting approach in Waudby-Smith and Ramdas,
[Estimating means of bounded random variables by betting](https://arxiv.org/abs/2010.09686).

## A transparent categorical baseline

```python
from statseye.backoff import Backoff

model = Backoff(("out", "bench", "starter"), strength=30)
path = ("league-a", "questionable", "short-rest")
before = model.forecast(path, at=t)
model.observe(path, "bench", issued_at=t, available_at=t + hour)
after = model.forecast(path, at=t + 2*hour)
assert after[-1][1] > before[-1][1]
```

The first vector is global, with one prior count per class by default.
Each additional group receives 30 pseudo-observations in its parent's
proportions. A new group inherits the parent forecast. Return every
level to let a caller test whether extra detail helps. Keep a separate
instance per population, horizon and target. Use bounded categories
to control memory. The caller orders releases, deduplicates labels
and preserves the original context. The object rejects time travel
behind an observed release. It cannot detect a feature that used the
future before being passed in.

See the [historical checks](../research/liquidity/README.md) for real
and simulated data and the [one-slate pilot](../research/price_trial/README.md)
for a separate example of forecast capture.
