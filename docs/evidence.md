# One distribution for overlapping predictions

A forecast can assign probabilities to final scores, race finishes,
starting groups or any other finite collection of scenarios. An
observation may cover many scenarios at once. Two reports can overlap,
conflict, or be absent. Use the NumPy `fit` extra for these operations.

## Noisy reports

Suppose a competition has four possible outcomes. Two forecasts
concern the first and third outcomes, and the second and third
outcomes. A third question has no estimate yet.

```python
import numpy as np
from statseye.evidence import reconcile_events

prior = np.array([.35, .25, .15, .25])
events = np.array([
    [True, False, True, False],
    [False, True, True, False],
    [False, False, False, True],
])
fit = reconcile_events(prior, events, [.65, .45, np.nan], [.02, .08, np.nan])
np.testing.assert_allclose(fit.probabilities, events @ fit.mass)
assert fit.residual <= 1e-10
```

Each Boolean mask has the shape of the original distribution. Missing
estimates have no influence. Their implied probabilities are still
returned. The objective for updated mass `x`, prior `p`, flattened
mask rows `A`, targets `q` and variances `v` is

```text
KL(x || p) + 0.5 * sum_i ((A x)_i - q_i)^2 / v_i
```

Positive variances determine how much error is tolerable. The solver
compresses scenarios that have identical event memberships, solves a
damped Newton system in the number of supplied estimates, then restores
the prior proportions within each group. Impossible scenarios stay
impossible. The residual measures convergence of the optimization.
Individual estimates may still disagree with the fitted distribution.

The dense solve is best for tens to hundreds of estimates. Repeating a
report increases its influence. To give a group of identical reports
the weight of one, multiply each variance by the group size. Validate
weights on later events, especially for correlated sources. Do not
use quotes as independent evidence of an advantage over those same
quotes.

## Fixed probabilities

Use `match_partitions` for exact requirements. Each label array gives
one zero-based category per scenario. The fit alternately rescales
category probabilities until every constraint holds.

```python
import numpy as np
from statseye.evidence import match_partitions

prior = np.array([[.1, .3], [.4, .2]])
row, column = np.indices(prior.shape)
fixed = match_partitions(prior, [
    (row, [.6, .4]),
    (column, [.2, .8]),
])
np.testing.assert_allclose(fixed.sum(1), [.6, .4])
np.testing.assert_allclose(fixed.sum(0), [.2, .8])
```

Both routines return a new distribution and leave the input alone.
A category with no support cannot receive positive probability.
Inconsistent constraints or slow convergence can exhaust the iteration
limit. This raises an exception so the caller can decide whether to
relax a constraint. Fixing one set of probabilities after a soft fit
can change other implied events. Recompute downstream probabilities
from the final distribution.

## Withholding one contributor's evidence

A team total may inform a player even when that player's own reports
are unavailable. Use a [sum bridge](sums.md) over the updated player
distributions, supplying a separate baseline for each player.

```python
from statseye.sums import SumBridge

updated = [[.2, .8], [.6, .4]]
baseline = [[.5, .5], [.4, .6]]
bridge = SumBridge(updated)
first, second = bridge.leave_one_out([.1, .6, .3], baseline)
```

The first forecast uses the first baseline and second update. The
second uses the second baseline and first update. Each replacement
must have the same support length as the corresponding original.
Prefix and suffix convolutions exclude the target directly, including
when the original distribution contains zeros. The caller must also
keep target-specific information out of the total, other inputs and
selection rules. Use `marginals` for a single coherent allocation.
The leave-one-out forecasts answer different questions and generally
do not add up to the same total.

See the [NBA and soccer replays](../research/teammates/README.md)
for missing observations, held-out inputs, feedback delays and
same-price comparisons.
