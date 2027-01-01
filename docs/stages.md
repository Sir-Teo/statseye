# Forecasting successive events and workload

[Results across sports](../research/stages/README.md) · [Stage model](../src/statseye_lab/stages.py) · [Workload model](../src/statseye_lab/efficiency.py)

Both APIs run on CPU with NumPy from the fit extra. Keep separate populations for different sports, meanings and horizons.

## Successive binary questions

Suppose a player can miss the game, play without starting, or start. Use outcome 0, 1 or 2 for the number of successive conditions met. Give each condition its own integer context matrix, one row per decision and columns from broad categories to narrow groups. Keep all decision rows even when participation later proves impossible.

```python
import numpy as np
from statseye_lab.stages import stage_replay

availability = [[0], [0], [0], [1]]
role = [[2], [1], [2], [2]]
p = stage_replay([availability, role], [0, 0, 3, 4],
                 [3, 4, 6, np.inf], [0, 2, 1, -1])
np.testing.assert_allclose(p.probabilities[0], [.5, .25, .25])
np.testing.assert_allclose(p.conditional[2], [50 / (3 * 51), .5])
np.testing.assert_allclose(p.probabilities.sum(1), 1)
```

The third forecast has learned one absence and has seen no starting decision among participants. All equal-time decisions use the same information. A released result at that timestamp counts. A pending row may use outcome −1 and release time +∞. Resolve corrections by replaying the appropriate input vintage. Use a common numeric time unit and keep all features as they were at issue.

The prior at each stage adds one observation on each side. Each narrower group borrows 50 observations by default from its parent's current distribution. Pass an integer array of shape (rows, 0) for global rates. `categorical_replay` also handles unordered outcomes and returns predictions at all context depths. For incremental use the same estimates can be obtained with one [Backoff](../src/statseye/backoff.py) per stage and matching strength.

`StageForecast.losses` accepts resolved outcomes. Each unreached stage contributes zero. Sum over stages to get joint negative log likelihood. For a conditional score average only over rows reaching that stage. The batch implementation sorts issue and release times within each context, so memory grows with the rows, stages and category counts. Keep history when splitting a training replay.

## Efficiency at different workloads

A player with more attempts than forecast may convert them at a different rate. Learn from previous out-of-sample distributions and released counts. Supply prior conversion rates inside (0, 1) and two distributions on the same integer support starting at zero. Derive a conversion curve across **all** possible attempt counts before observing a result.

```python
import numpy as np
from statseye_lab.efficiency import WorkloadAdjustment, workload_joint

attempts = [[.1, .5, .4], [.2, .5, .3]]
made = [[.6, .3, .1], [.5, .4, .1]]
model = WorkloadAdjustment.fit(attempts, made, [.35, .4], [1, 2], [1, 0])
future = [[.2, .3, .5]]
rates = model.rates(future, [[.5, .4, .1]], [.4])
joint = workload_joint(future, rates)
np.testing.assert_allclose(joint.sum(axis=2), future)
made_distribution = joint.sum(axis=1)
assert joint[0, 1, 2] == 0
```

The fitted log odds adjustment uses the historical rate, a second rate implied by both forecast means and the standardized workload. The direct success distribution supplies information about efficiency. The joint law preserves the opportunity distribution. Its success marginal may differ from the direct forecast. Compare both on held-out decisions.

Only fit with records released through the refit time. A zero-attempt row contributes no conversion trials. The fitter expands one row per observed trial. Limit it to modest counts. Generate joint tensors in batches because each row uses a square table. Use `varying=False` for the constant-rate control. [Historical replay](../research/stages/efficiency.py) shows the Monday cutoff and extra two-day delay.
