# Link forecasts for two competitors

[Results across sports](../research/opponents/README.md) · [Order statistics](../src/statseye_lab/orderstats.py) · [Two counts per side](../src/statseye_lab/rankgrid.py)

These components use NumPy from the `fit` extra. They accept already
issued probabilities and preserve structural zeros. They contain no
team IDs, league rules or market-specific assumptions.

## When you have one count per side

Start from two probability vectors over counts starting at zero. Draw
four hypothetical values for each side. Sort each side's draws. Choosing
the same random position on both sides makes large values more likely
to occur together. Reversing one side gives negative dependence.
Choosing positions independently reproduces the original product.

The implementation integrates over those possibilities directly.
It follows [Baker's construction](https://www.sciencedirect.com/science/article/pii/S0047259X08000596)
and integrates the order-statistic densities across the probability
interval of each discrete outcome. It uses no simulation.

```python
import numpy as np
from statseye_lab.orderstats import (
    order_laws, likelihood_ratios, fit_strength, couple, superiority,
)

# Rows from earlier forecasts whose two outcomes have both been released.
a = order_laws([[.2, .5, .3], [.3, .6, .1], [.4, .3, .3]])
b = order_laws([[.4, .3, .3], [.1, .5, .4], [.3, .3, .4]])
archive = likelihood_ratios(a, b, [0, 1, 2], [2, 1, 0])
weight = fit_strength(archive)

# New fixture. Each side has its own count forecast.
left = order_laws([[.2, .5, .3]])
right = order_laws([[.45, .35, .20]])
joint = couple(left, right, weight)
np.testing.assert_allclose(joint.sum(2), [[.2, .5, .3]])
np.testing.assert_allclose(joint.sum(1), [[.45, .35, .20]])
p_more = np.tril(joint[0], -1).sum()
p_less = np.triu(joint[0], 1).sum()
np.testing.assert_allclose(superiority(left, right, weight), p_more - p_less)
```

The signed weight gives the fraction assigned to matching or reversed
ranks. It is not a correlation coefficient. The default fit penalizes
ten times the squared weight and starts at independence without data.
Keep all released ratios for a cumulative fit. Score out of sample
before incorporating new outcomes.

For different supports use `couple`. For a shared support,
`superiority` computes the signed probability difference in time
linear in the number of possible counts for fixed rank count. You can
also pass each rank law through a conditional probability matrix before
coupling. The [workload example](../research/opponents/grade.py)
integrates over all possible shot counts to predict shots on target.

## When each side has two related counts

Start with a joint table for each player. For a player with n chances
and k successes, one useful ordering is unconverted chances followed
by successes. Change coordinates from (n, k) to (n−k, k) before
learning in that order. A 3 × 3 grid first divides the probability
interval of unconverted chances into thirds. Within each count it
divides the conditional probability of successes into thirds. A
discrete outcome can span more than one cell.

```python
import numpy as np
from statseye.copula import RankCopula
from statseye_lab.rankgrid import observed_ranks, rank_mass, conditional_counts

# Rows are unconverted chances. Columns are successes.
first = np.array([[.25, .20], [.15, .40]])
second = np.array([[.40, .10], [.20, .30]])
model = RankCopula(bins=9)
# Toy history using the same issued tables for two past fixtures.
u = observed_ranks([first, first], [0, 1], [1, 0])
v = observed_ranks([second, second], [1, 0], [1, 0])
model.learn(u, v)

# A scenario in which the first side has one unconverted chance.
mass = rank_mass(first)
event = mass[1].sum(0)
evidence = event / event.sum()
scenario = conditional_counts(second, model.density, evidence)
np.testing.assert_allclose(scenario.sum(), 1)
np.testing.assert_allclose(
    conditional_counts(second, model.density, mass.sum((0, 1))), second
)
```

The last check averages over all possibilities for the first side and
recovers the original second forecast. For a joint event, sum each
side's rank mass over its qualifying states and compute
`left_event @ model.density @ right_event`. Keep these two vectors
unnormalized. This avoids allocating a four-dimensional table.

Use a positive-probability event for conditioning. Use the transpose
of the density to condition in reverse. Record scenarios separately
from predictions made with observed information. A final count used
in a hypothetical scenario must never become an earlier replay input.
Changing playing time or availability is an intervention and requires
a separate roster model. This relationship describes association.

The caller owns participant identity, release times, revisions and the
training population. Apply each pair once, after both releases. Keep
the original issued distributions with the outcomes. Rebuild from
the journal after a correction. See [the weekly implementation](../research/opponents/four.py).
