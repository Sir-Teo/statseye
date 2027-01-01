# Combining forecasts for related outcomes

The research examples below run from the repository root in the development environment.

[Multi-sport results](../research/reconcile/README.md) · [Conditional workload model](stages.md) · [Count reconciliation](../src/statseye_lab/reconcile.py)

Use the fit extra. These examples run locally on CPU. Keep one model per population, train from released labels and save issued forecasts before joining outcomes.

## One table for attempts and successes

Suppose we have a forecast of the number of shots, a separate forecast of shots on target and an estimated conversion rate for each possible shot count. With three possible counts, arrays are in the order 0, 1, 2.

```python
import numpy as np
from statseye_lab.efficiency import workload_joint
from statseye_lab.reconcile import anchor_success, feasible_success, reconcile_counts

attempts = np.array([[.3, .5, .2]])
on_target = np.array([[.6, .3, .1]])
prior = workload_joint(attempts, [[.4, .4, .35]])
table = reconcile_counts(prior, on_target)
np.testing.assert_allclose(table.sum(2), attempts)
np.testing.assert_allclose(table.sum(1), on_target)
assert table[0, 1, 2] == 0
both_positive = table[0, 1:, 1:].sum()
assert np.isclose(both_positive, .4)

# Keeping the conversion model's conditional attempt probabilities
# instead allows the forecast of attempts to change.
alternative = anchor_success(prior, on_target)
np.testing.assert_allclose(alternative.sum(1), on_target)
```

Each row of the output table is an attempt count. Each column is a success count. No entry above the diagonal can have mass. Before reconciling, check how far the requested success distribution is from feasibility.

```python
import numpy as np
from statseye_lab.reconcile import feasible_success

adjusted = feasible_success([[.7, .2, .1]], [[.1, .3, .6]], reserve=0)
np.testing.assert_allclose(adjusted, [[.7, .2, .1]])
```

The probability of at least two successes cannot exceed the probability of at least two attempts. The same condition applies at every positive threshold. By default, multiply the available attempt tail by .999 before capping. This leaves some room for misses. Zero reserve allows a constraint to bind.

`reconcile_counts` starts with eight alternating column and row rescalings. The final allocation works from the highest success count down. Within each eligible attempt row it uses the reference odds of that count versus smaller counts. It multiplies the odds by a common factor chosen to match the target column's mass. It puts the remainder in column zero. This enforces the requested feasible totals, with no claim of a global optimum. The input needs a positive reference probability for every legal success count in each positive attempt row. Incomplete support and unresolved accuracy raise errors. Batch by participant to bound memory.

Restoring a marginal can worsen the joint forecast. In the [six-panel comparison](../research/reconcile/grade.json), the workload table was a stronger joint predictor. Validate the distribution against the specific questions you intend to answer.

## Track results relative to expectations

[RelativeForm](../research/reconcile/form.py) accepts a vector with one sign convention for the first participant. The second receives the opposite balance. Use the same definitions for every event. Supply the original decision time and the time the data became usable. A result updates both participants together.

```python
import numpy as np
from research.reconcile.form import RelativeForm

history = RelativeForm(2, window=15, strength=5)
history.observe("A", "B", [.6, -.3],
                issued_at="2026-01-01T12:00:00Z",
                available_at="2026-01-01T16:00:00Z")
estimate = history.difference("A", "C", at="2026-01-02T12:00:00Z")
np.testing.assert_allclose(estimate, [.1, -.05])
```

Each participant retains up to 15 released vectors. Five zero observations shrink the mean. A new participant starts at zero. Feed each event once and rebuild on correction. [Match replay](../research/reconcile/outcome.py) shows the separate decision and feedback queues.

## Which part of an accuracy gain survives fees?

[PricePath](../research/reconcile/price_path.py) starts at a complementary market's midpoint. Follow a forecast revision through the original quoted interval, then through the fee-adjusted interval and finally beyond that interval. A forecast that stops inside the original spread has zero contribution in the last two columns.

```python
import numpy as np
from research.reconcile.price_path import price_path

path = price_path([[.51, .50], [.51, .50]], [.58, .503])
actual = np.array([1., 0.])
parts = path.attribution(actual)
np.testing.assert_allclose(path.surplus, [.05, 0])
np.testing.assert_allclose(parts.sum(1),
                           (path.midpoint-actual)**2 - (path.forecast-actual)**2)
e = path.surplus
np.testing.assert_allclose(parts[:, 2], 2*e*path.immediate(actual) - e**2)
```

For a one-unit payout the last contribution weights the hypothetical immediate net by twice the predicted surplus and subtracts a squared penalty. A model can improve overall Brier score while losing on this component. Even a positive last component assumes immediate access. A separate [execution replay](execution.md) must check order timing, ask, volume, fees and failures. The caller owns clock alignment, threshold identity and minimum signal hurdle.
