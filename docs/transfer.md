# Testing transfer across sports

Use the optional `fit` extra for the NumPy APIs in
[transfer.py](../src/statseye/transfer.py) and
[attribution.py](../src/statseye/attribution.py).
The [NBA, NFL and NHL replay](../research/crossclock/README.md)
compares the same model trained locally, across all leagues and on
other leagues only.

## What can be shared?

Define the same target, observation unit, horizon and feature order
for every row. For example, measure a change in probability over five
minutes. A two-point change in a basketball score has a different
meaning from a two-goal change in hockey. Keep an identity for every
forecast so you can pair outcomes and cluster comparisons by event.

```python
import numpy as np
from statseye.transfer import transfer_replay

features = np.array([[.01], [-.01], [.02], [.01]])
league = ["nba", "nfl", "nba", "nfl"]
issued = [0, 0, 5, 5]
available = [2, 5, 8, 9]
change = [.006, -.003, np.nan, np.nan]
first, second = transfer_replay(features, league, issued, available, change)
assert np.isnan(first.local).all()
assert second.released == {"nba": 1, "nfl": 1}
np.testing.assert_allclose(second.local, [.006, -.003])
np.testing.assert_allclose(second.external, [-.003, .006])
```

- Use signed integer times in one unit and one timezone. Feedback
  must arrive after its own forecast. A result arriving at a fit
  boundary enters that fit. Add one tick for strict exclusion.
- Set `fit_at` per row to reuse earlier fits, for example every Monday
  at 00:00 UTC. Each boundary must be at or before issue. New features
  may still arrive between fit and issue. Freeze features at issue.
- `indices` maps each batch back to input rows. Predictions are raw
  estimates. Apply any residual cap or probability bounds explicitly.
  Missing targets never train. Empty fits predict NaN.
- `local` uses rows in the same domain. `external` excludes the domain
  entirely. `pooled` gives every training row equal weight. Repeated
  thresholds give larger markets more influence. These are distinct
  questions, so report all three.
- Centered sufficient statistics are updated only for newly released
  labels. The ridge penalty is multiplied by each training feature's
  population variance with a floor of 0.000001. The intercept is free.
  Each domain retains a square matrix of feature moments. The batch
  replay also holds input arrays and sorted indices in memory. Use
  domains like leagues or market families with a modest number of
  distinct values. Each external fit merges the other domains.

The caller must verify event identity, label revision timestamps,
pregame availability and matching settlement rules. A replay clock
cannot repair a feature computed from final lineups or a future price.

## Forecast accuracy and simulated orders

```python
from statseye.attribution import execution_terms, score_terms

score = score_terms(.60, .55, 0.)
# YES paid zero. The simulated order bought NO.
trade = execution_terms(.60, 0., False, .41, .40, .02)
assert abs(score.gain - (.60**2 - .55**2)) < 1e-12
assert abs(trade.net - .58) < 1e-12
```

Use aligned arrays or scalars, with prices as fractions of a full
payout. For a forecast change d from reference q and observation y,
squared error improves by 2d(y − q) − d². The first term measures
alignment and the second penalizes large revisions. Sum both over
the same mask before comparing skipped and selected forecasts.

For a simulated match, supply the YES midpoint and YES payout.
The Boolean side selects YES when true and NO when false. Limit,
price and fee are per unit of the selected side. Net equals payout
relative to midpoint, less the initial spread cost, plus any price
improvement, less the fee. Only pass validated matches. These APIs
do not infer fills from candles or send orders.
