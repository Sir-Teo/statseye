# From a total to its contributors

The [sum model](../src/statseye/sums.py) and [team model](../src/statseye_lab/team.py)
use the NumPy `fit` extra. They work on nonnegative integer counts.
Each probability vector starts at zero. Outcomes can include unused
values with zero probability. Components can have different supports.

## Predict goals by half

Suppose independent first- and second-half forecasts allow up to two
goals per half. You also have a better forecast for the final score.
Here is how to use it to revise both halves.

```python
import numpy as np
from statseye.sums import SumBridge

rng = np.random.default_rng(42)
model = SumBridge([[.65, .3, .05], [.55, .35, .1]])
final = [.35, .4, .18, .06, .01]
first, second = model.marginals(final)
assert np.isclose((first + second) @ np.arange(3), final @ np.arange(5))
assert np.isclose(model.probability([0, 1], final) +
                  model.probability([1, 0], final), final[1])
scores = rng.choice(5, size=500, p=final)
halves = model.sample(scores, rng=rng)
np.testing.assert_array_equal(halves.sum(axis=1), scores)
```

If an allocation has sum s, multiply its independent probability by
the new probability of s divided by the old probability of s.
This preserves relative likelihoods **within** each total, including
structural zeros. It cannot fix a poor allocation at a given total.
The updated components are generally dependent. Draw the total first
and sample the components together. Sampling each revised marginal
independently would lose this constraint.

The implementation caches prefix convolutions and integrates backward
over sums. For m components of width at most k and sum limit L, the
cached sums cost O(mL) space and convolution costs O(mkL) time.
For large simulations, pass totals in batches to bound workspace.
With `limit=L`, `retained` reports mass through L and `prior` is the
normalized sum law on this range. Truncation can change the marginals.
Targets above the configured or attainable maximum and positive weights
on impossible totals raise errors. Extreme probabilities are limited by
floating-point range. The code does not add a tail silently.

## Distinguish absences from scoreless appearances

```python
import numpy as np
from statseye_lab.team import TeamAllocation, playing_time

rng = np.random.default_rng(7)
team = TeamAllocation([.75, 1], [[.6, .4], [.55, .45]], [.8, .2])
total = [.25, .45, .25, .05]
play, conditional, reserve = team.revise(total)
assert np.isclose(play @ np.stack(conditional)[:, 1] + reserve[1],
                  total @ np.arange(4))
scores = rng.choice(4, 1000, p=total)
sample = team.sample(scores, rng=rng)
np.testing.assert_array_equal(sample.counts.sum(1) + sample.unlisted, scores)
time, rest = playing_time(sample.active, [3, 4], 40, slots=2,
                          unlisted=sample.unlisted > 0)
np.testing.assert_allclose(time.sum(1) + rest, 80)
```

Inputs are appearance probabilities, count distributions conditional on
playing, and one distribution for **all** unlisted contributors together.
`[1.0]` means no unlisted scoring. The score update can revise appearance
probabilities. It preserves the prior split between inactive and active
zeros. An impossible appearance retains the supplied conditional forecast
as a placeholder with zero weight. For a fixed chance of playing, model
both definite states and average their joint forecasts at that chance.
The [NBA study](../research/teamplay/README.md) tests these alternatives.

`playing_time` applies relative weights with per-participant caps and a
positive minimum (default 1/60 in minutes). Set the minimum in the same
unit as duration. An unlisted group absorbs time on short rosters and
when requested. This enforces a total time budget, without estimating
positions or substitution sequences. For signed or overlapping stats
such as plus-minus or team assists, first specify a compatible model.
