# Using related forecasts when a market is missing

The optional [conditioning module](../src/statseye/conditioning.py) needs NumPy from
the `fit` extra. It works on one snapshot and one group of related
quantities at a time. [Replay results](../research/conditional/README.md)
cover NBA players and team scores in three sports.

## Withhold an individual probability

A soccer model estimates a 45% chance of a home win and a 50% chance
of three or more goals. Suppose only the goals estimate is updated.
The numbers here are illustrative.

```python
import numpy as np
from statseye.conditioning import RelatedForecast

model = RelatedForecast([.45, .50], [[.04, .01], [.01, .04]])
p = model.estimate([np.nan, .60], variance=.01)
np.testing.assert_allclose(p, [.47, .50])
```

The correction is the covariance with the observed quantity divided
by its variance plus observation noise, times the surprise. With many
inputs the same calculation solves a linear system. Each prediction
excludes its own observation, including its precision. To withhold
all thresholds of the target statistic, pass
`exclude=np.equal.outer(stat_ids, stat_ids)`. A true cell in row i,
column j excludes observation j from prediction i.

Use a covariance of forecast deviations estimated from earlier data.
The NBA experiments use outcome dependence as an approximation.
`model.discarded` reports the magnitude of negative eigenvalues removed
by the positive semidefinite projection. Large values deserve investigation.
Clipped individual predictions can disagree across nested thresholds.

## Update an entire discrete distribution

For a consistent survival curve, supply a prior tail probability at
each observed threshold and its statistic index. The correlation matrix
indexes statistics, so a statistic without any observations still gets
an output. Here the second count has no quote.

```python
from statseye.conditioning import adjust_mass, location_scale

offsets = location_scale(
    prior=[.60, .20],
    stat=[0, 0],
    observations=[.68, .25],
    variance=[.01, .02],
    correlation=[[1., .45], [.45, 1.]],
    mode="cross",
)
second = adjust_mass([.40, .35, .25], *offsets[1])
assert second[0] < .40
assert abs(sum(second) - 1) < 1e-12
```

The default `all` mode uses every observation. `cross` drops the
target's entire statistic. `same` retains its own statistic only.
Each pair of offsets adjusts the location and slope of a normal
quantile transform of the survival curve. Zero shifts preserve the
prior. By default 5% of the original probability mass stays in the
forecast to protect tails. A zero-probability count stays impossible.

## Add related counts

```python
from statseye.conditioning import rank_sum

a = [.50, .50]
b = [.50, .50]
density = [[1.6, .4], [.4, 1.6]]
total = rank_sum(a, [(b, density)])
np.testing.assert_allclose(total, [.40, .20, .40])
```

Each array starts at count zero. The first distribution is the anchor.
A density cell weights two equal-probability rank bins relative to
independence. Rows index the anchor, columns the other quantity.
Row and column means must equal one. All ones gives independent
convolution. Fit oriented densities with [RankCopula](joint.md)
using only released outcomes. The implementation splits discrete
atoms across bins, convolves within each anchor bin, then sums all
bins. It assumes conditional independence of the other counts given
the anchor bin. The returned support includes the largest possible
sum. Handle overflow explicitly before comparing different supports.

## Integration requirements

* Filter evidence by receipt time before grouping. Keep event, entity,
  cutoff and scenario IDs with the output. Missing observations use
  NaN and a positive placeholder variance. Never encode missing as zero.
* Distinguish probabilities conditional on participation from expected
  contract payouts. Account for fractional settlements separately.
* Keep the base distribution and the update. A late injury scenario
  can change the base while the quoted price still reflects an earlier
  roster. Explicitly exclude stale evidence in that scenario.
* Use small groups. Dense solves scale cubically in retained thresholds.
  Sum convolution costs grow with the supports and number of rank bins.
  Neither operation needs GPU hardware.
