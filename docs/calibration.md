# Correcting an ordered probability forecast

[RankCalibration](../src/statseye/calibration.py) uses NumPy from the `fit` extra. It works with full distributions of ordered outcomes such as goals, points, games won or a score margin. Give each row a consistent orientation and order. Keep one instance per competition, horizon, statistic and upstream model.

```python
from statseye.calibration import RankCalibration

cal = RankCalibration(bins=2, prior=2)
base = [[0.25, 0.50, 0.25]]  # probabilities for 0, 1, 2+ goals
issued = cal.apply(base)
cal.learn(base, [1])        # first result is available
cal.learn(base, [0])        # second result from another identical forecast
print(cal.weights)          # [1.25 0.75]
print(cal.apply(base))      # [[0.3125 0.5 0.1875]]
```

The middle outcome spans cumulative ranks 25% to 75%. Observing it adds half a count to each bin. Observing zero goals adds one to the lower bin. The next forecast assigns each possible count the integral of the learned density over its original rank interval. The default is ten bins with 2,000 prior observations split equally. State takes ten floating-point counts plus fixed edges. An update takes the original probability matrix and integer outcome indices starting at zero.

The caller must freeze the original distributions, release each label once, and replay from source records after corrections. The [chronological runner](../research/calibration/common.py) resolves the available observations before applying the same correction to every forecast at the new timestamp. A never-resolved row gets infinite release time. To model conditional counts for players, issue all candidate forecasts and learn only from confirmed appearances.

Structural zero probabilities remain zero. A realized outcome assigned zero mass raises an error. Add a justified overflow category or smooth the upstream model if the support is incomplete. This procedure gives no finite-sample coverage guarantee. Evaluate held-out calibration and predictive scores separately per task. See [the transfer tests](../research/calibration/README.md).
