# Forecasting with teammates

[Research results](../research/ripple/README.md) · [Injury scenarios in the main NBA CLI](forecast.md) · [Constrained allocation](allocation.md)

## Change a historical roster

With the research environment and pinned W9 and W262 caches, run from the project root.

```sh
.data/arena-env/bin/python -m research.ripple.scenario 0022600112 --set 1629029=0
```

This replays the October 25, 2026 decision at 20:30 UTC, 30 minutes
before scheduled tip. Omitting the override lists candidates and
leaves the forecast unchanged. Repeat `--set PID=PROBABILITY` for
multiple players. Supply `--blind` to replay with injury reports
withheld. The command rejects unknown and duplicate players, out-of-range
probabilities, warmup events and games missing a side.

For this example the away player's baseline participation probability
is 99.23%. Ruling him out reduces his expected points from 32.29 to
zero. The largest teammate increase is 3.48 points. The projected
home margin moves from −6.39 to −2.25 and the model's home win
probability moves from 31.79% to 43.37%.

* Each player has a probability of appearing, a conditional box score
  if they appear and an expected box score including absences. Changes
  are differences between expected values. PRA is fitted separately.
* This sensitivity calculation changes only the specified probabilities.
  It holds reports, personal histories, opponents and model coefficients
  fixed. A single override changes that player's expected total and
  the conditional workloads of teammates. It leaves the player's own
  conditional projection unchanged. All predictions use historical
  inputs with simulated release times.
* The team margin model learns from previously released point spreads.
  It does not sum player predictions. Roster coverage is incomplete,
  minutes are unconstrained and large overrides may extrapolate. The
  scenario cannot measure the causal effect of an absence or justify
  a trade. No live state is modified.

## Use the same operation in another sport

Install the `fit` extra. Give each participant one row per decision.
Assign a unique key to each combination of event, side, decision time
and optional role. In a football example these groups are two positions
on the same team at one decision.

```python
import numpy as np
from statseye_lab.peers import peer_totals

group = ["game1/home/WR", "game1/home/RB", "game1/home/WR"]
p = np.array([0.8, 0.95, 0.5])
snaps_if_active = np.array([60, 40, 22])
other = peer_totals(group, np.column_stack([p, p * snaps_if_active]))
np.testing.assert_allclose(other, [[0.5, 11], [0, 0], [0.8, 48]])
```

Columns here represent expected active peers and expected snaps by
peers. Addition of expectations permits dependence. Estimating the
variance of total snaps would also require covariances. Group keys
must be integers or strings. Contributions must be finite. Inputs
are sorted once, scanned in both directions and returned in row order.
No all-pairs matrix is needed. The target value never enters either
partial sum used for its own row.

The caller owns identity, missingness and release times. A singleton
returns zero. Keep a coverage indicator when a missing feed could
produce a false singleton. Each input must itself respect the intended
exclusion. For example, a teammate probability normalized using the
target's listing could indirectly put that listing back in the model.
