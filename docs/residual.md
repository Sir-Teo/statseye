# Learning from delayed forecast errors

[Source](../src/statseye/residual.py) · [Tests](../tests/test_residual.py) · [Applied studies](../research/signals/README.md)

Use `statseye.residual.residual_replay` when each observation has an existing
numeric forecast and an eventual target. Examples include win probability,
a future market price, minutes or a score margin. It needs the NumPy
`fit` extra. Call it separately for each target and horizon. Share a fit
across sports only if the units, input definitions and error scales agree.

The model estimates a linear adjustment to the baseline by minimizing
weighted squared error with an L2 penalty. Each batch exposes the coefficient
vector and how many observations had been released. For an input row, the
product of each column and its coefficient gives that column's contribution
before capping. Features use their original units. Add a column of ones for
a penalized intercept.

```python
import numpy as np
from statseye.residual import residual_replay

# Hours on one timeline. The third question never gets feedback.
issued = [0, 1, 3, 3]
available = [3, 4, np.inf, 6]
market = np.array([.50, .40, .55, .60])
sports = np.array([.62, .38, .62, .58])
target = [1, 0, np.nan, 1]
x = (sports - market)[:, None]
out = np.empty(len(issued))
for batch in residual_replay(
    x, issued, available, market, target,
    penalty=10, max_change=.08, bounds=(0, 1),
):
    out[batch.indices] = batch.forecast
    print(batch.indices, batch.released, batch.coefficients)
```

The two hour-three forecasts can use the result released at hour three.
Neither can use the result arriving at hour four. Rows need no presorting.
Use matching numeric clock units. Each release must follow its own issue.
Add the observation delay or embargo explicitly. Use positive infinity to
withhold pending labels or freeze a fit. A zero weight suppresses the row's
influence on fitting while retaining its forecast and release count.

The learner sorts issue and release times once, adds each released row to
the normal equations once, and solves only after new feedback. Beyond the
input arrays it uses two row orders, a square feature matrix, and temporary
storage for each batch. Keep feature counts modest. Forecasts are scalar.
For a three-way soccer market the [example](../research/signals/cross.py)
adjusts the two sides in opposite directions, preserving the draw.

Supply features frozen at issue, including any upstream forecasts or
imputation. A valid clock cannot detect information leaked inside a column.
Keep one row per question. For revisions, rebuild the affected stream from
the original ledger with the appropriate as-of policy. The [online API](online.md)
handles event identities and revision-aware categorical streams.
