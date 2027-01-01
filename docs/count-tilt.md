# Separate the number of chances from the pattern of successes

The research examples below run from the repository root in the development environment.

[Cross-sport results](../research/pairs/README.md) · [Count calibration](../research/pairs/count_tilt.py) · [Dependent trials](../src/statseye_lab/pairs.py)

Use the `fit` extra. A row is a normalized vector over 0 through M
opportunities, for example remaining passes, shots or attempts. The
second input gives the probability of a success for each possible
workload in that row. Include all possible workloads at prediction time.

```python
import numpy as np
from research.pairs.count_tilt import CountTilt
from statseye_lab.pairs import paired_joint
from statseye_lab.efficiency import workload_joint

# Use archived, out-of-sample forecasts and only results already released.
past = np.array([[.1, .4, .5], [.2, .6, .2], [.1, .3, .6]])
model = CountTilt.fit(past, [2, 1, 2])
current = np.array([[.2, .3, .5]])
rates = np.array([[.5, .45, .4]])
calibrated = model.apply(current)
joint = workload_joint(calibrated, rates)
alternative = paired_joint(calibrated, rates, dependence=-.5)
assert np.allclose(joint.sum(2), alternative.sum(2))
assert np.allclose(joint @ np.arange(3), alternative @ np.arange(3))
probability_of_two = joint[0, :, 2].sum()
```

## Calibrate chances

For each count k, multiply its original probability by
`p(k)**power * exp(location * z(k))`, then normalize. The standardized
count uses the original mean, standard deviation floored at one, and
clipping at four standard deviations. Power ranges from −0.75 to 0.75.
Positive power concentrates probability near the modes. Location ranges
from −1 to 1. Positive location shifts mass toward larger counts.
Both coefficients default to zero. Structural zeros remain zero.

`fit` minimizes log loss plus half the specified penalty times squared
coefficient length. The default penalty is 100. Use `location=False`
for power alone. An earlier model can initialize the solver. Refit on
the whole eligible training window. Passing a starting model alone
does not carry historical evidence forward. The caller owns time
ordering and eligibility. The [weekly replay](../research/pairs/tilt.py)
shows the release check. Avoid training on realized counts unavailable
at the decision cutoff or applying a second correction to the same row.

## Vary the spread of successes

With n chances and success rate p, group the trials into independent
pairs and leave any odd trial independent. Move the probability of two
successes from p² toward max(0, 2p−1) for negative dependence or toward
p for positive dependence. The absolute parameter gives the fraction
of the feasible distance. Zero recovers the binomial. The probability
of a single success is twice the difference between p and the probability
of two. The remaining mass gives zero successes.

This family keeps each conditional mean at np. It changes dispersion
and tail probabilities without assuming an observed order of play.
Computation takes O(rows × M³) time and O(rows × M²) memory. Batch
large panels. Use `workload_joint` when independent conversions suffice.
