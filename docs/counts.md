# Exact distributions and simulations of linked counts

The [count API](../src/statseye/counts.py) in the NumPy `fit` extra
builds a joint model from three discrete distributions. One example
is the sum of a player's points, rebounds and assists. Another is the
total number of attempts by three teammates. The joint probability,
total distribution and simulated draws all use the same model.

## Start with three count distributions

```python
import numpy as np
from statseye.counts import CountTriple, fit_rank_cube

a = [.2, .5, .3]
b = [.8, .2]
c = [.6, .4]
ab = [[1.2, .8], [.8, 1.2]]
ac = [[1.1, .9], [.9, 1.1]]
bc = [[1.3, .7], [.7, 1.3]]
cube = fit_rank_cube(ab, ac, bc)
model = CountTriple(a, b, c, cube)
p = model.sum_mass()
assert np.isclose(sum(p), 1)
assert np.isclose(p[0], model.probability(0, 0, 0))
samples = model.sample(10_000, rng=np.random.default_rng(42))
assert samples.shape == (10_000, 3)
assert abs(samples.sum(1).mean() - p @ np.arange(len(p))) < .05
```

Each vector starts at count zero. The example densities are
illustrative. Fit a [rank copula](joint.md) for each oriented pair
from observations released before the decision. Keep the same bin
count across pairs. Rows correspond to the first member of the pair.
A density of one everywhere means independence. The returned cube
holds joint probabilities, with each pair summing to its input
density divided by the square of the number of bins.

Iterative proportional fitting starts from uniform probability.
Inconsistent pair supports and failure to converge raise an error.
A caller can explicitly choose a [simpler tree](conditioning.md)
or independence as its fallback and record that choice in the forecast.
A cube with one cell of probability one encodes independence.

The model splits each count across rank bins according to the
fraction of its probability interval in each bin. Given the three
bin indices, it draws the counts independently. The sum uses exact
convolutions on those conditional distributions. It avoids a dense
grid over possible counts and keeps only the rank table and the
component vectors between queries.

## Enforce a subset constraint

For a count B contributing three units each to total A, valid outcomes
satisfy 3B ≤ A. Here the first row represents zero points, and the
last column represents one made three.

```python
from statseye.counts import balanced_subset

points = [.1, .1, .2, .4, .2]
threes = [.7, .3]
joint = balanced_subset(points, threes, units=3, weighted=True)
assert (joint[:3, 1] == 0).all()
np.testing.assert_allclose(joint.sum(1), points)
np.testing.assert_allclose(joint.sum(0), threes)
```

Two options preserve total probabilities.

* `subset_joint` uses a rank density and renormalizes each row over
  feasible outcomes. It rejects rows with positive total probability
  and no feasible subset mass.
* `balanced_subset` caps the probability of at least k subset events
  at the chance of reaching the corresponding total, with a default
  0.1% reserve. It allocates larger subset counts first. The weighted
  variant gives higher scores larger assignment odds proportional to
  one plus the score. Set `reserve=0` to retain exactly feasible
  marginal tails, including binding constraints.

Inspect the returned column sums to see any adjustment to the subset
forecast. To combine the table with a triple, use the identical total
marginal in both models, then draw the subset from the normalized row
for the sampled total. This assumes no additional relationship with
the other two counts once the total is known. These constraints apply
to a single player. They do not enforce team-wide budgets.

[Historical performance and prospective protocol](../research/coherent/README.md)
