# Change a player's remaining workload

[Minutes lab](../research/workload/scenario.html) · [NBA evidence](../research/workload/README.md) · [Implementation](../src/statseye_lab/exposure.py) · [Tests](../tests/test_exposure.py)

Suppose a player has two assists and the coach says the player can
return for at most one more stint. Put the current workload forecast
and the final assists forecast on grids of consecutive integers from
zero. Each row represents the same player and information cutoff.
Only the first grid represents remaining activity.

```python
import numpy as np
from statseye_lab.exposure import ExposureBridge

stints = [[.1, .3, .4, .2]]
assists = [[0., .01, .24, .35, .30, .10]]
model = ExposureBridge(stints, assists, observed=[2])

one = model.given([1])           # exactly one more stint
limited = model.at_most([1])     # information that the player gets zero or one
new = model.change([[.3, .7, 0., 0.]])  # externally supplied forecast
chance_four = new[0, 4:].sum()
np.testing.assert_allclose(model.change(stints), assists, atol=2e-11)

# If play definitely stops and no scoring changes are possible
out = np.eye(len(assists[0]))[[2]]
risk = .35 * out + .65 * limited
```

A hard stop freezes the current count. Observing the lowest rounded
workload bin allows short appearances, scoring corrections and other
exceptions. Conditioning on a limit retains relative probabilities
below it. Censoring at a limit would instead move the excess mass to
the last allowed bin. Supply that distribution to `change` if desired.

## Assumptions to review for each sport

Two separate forecasts cannot identify their joint law. This model
assumes greater opportunity generally accompanies higher production.
For each workload bin it scores possible additional counts by multiplying
centered log workload with centered remaining count, divided by `unit`.
It exponentiates this score and iteratively rescales rows and columns
to preserve both forecasts. The mean workload is the reference for
log ratios with padding 0.5. Log ratios and centered event counts
are clipped to ±3 and ±10. The default adds 2% independence. Set
`strength=0` for an independent baseline.

Use the same time units throughout. Choose `unit` for the scoring
scale, such as two for NBA points. Check that the association makes
sense for each statistic. A made attempt needs an attempt. This
smooth model cannot guarantee that constraint. Use a joint model
with explicit support for such applications. A conditional forecast
does not establish the causal effect of an injury or coaching change.

`tilt_workloads(rows, total)` adjusts one team's probability rows to
a target sum of expected workloads. It preserves support and rejects
infeasible targets. Individual draws can still violate a team budget.
Redistributing a teammate's missed minutes this way made NBA minute
forecasts worse. The Minutes lab leaves teammates unchanged.

The solver uses NumPy on CPU. Memory grows with the product of row count,
workload bins and count bins. The NBA experiments used 128 rows per batch.
