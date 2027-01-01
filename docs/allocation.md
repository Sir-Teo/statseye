# Adjusting forecasts when a player becomes unavailable

The [workload API](../src/statseye_lab/allocation.py) uses only the Python standard library.
Give it a mapping of participants to forecasts and a target for the team.
Use a single unit throughout. Minutes, touches, shifts and snaps each work
when the proposed total and individual bounds make sense for the sport.

```python
from statseye_lab.allocation import Workload, allocate

players = {
    "regular": Workload(participation=1, conditional=30, capacity=36, flexibility=1),
    "reserve": Workload(participation=.5, conditional=12, capacity=24, flexibility=2),
    "absent": Workload(participation=0, conditional=20, capacity=30),
}
adjusted = allocate(players, total=42)
assert adjusted["regular"].expected == 33
assert adjusted["reserve"].conditional == 18
assert adjusted["reserve"].expected == 9
assert adjusted["absent"].expected == 0
```

A forecast of 18 minutes if active with a 50% participation probability
contributes nine expected minutes. This distinction matters when a player is
questionable. The function preserves participation probabilities, original
objects and input order. A flexibility of zero fixes a player's conditional
workload. An absent player retains their conditional estimate for other
scenarios. The returned mapping is a new object.

For active candidates the solver minimizes the sum of squared changes to
conditional forecasts, weighted by participation divided by flexibility.
Each free player's change is proportional to flexibility. If a candidate
hits a bound, fix their workload and redistribute the remaining difference.
This takes at most one pass per free player. An impossible total, invalid
identifier, nonfinite value or invalid probability raises `ValueError`.
If the roster is incomplete, use a forecast for the covered total or
include an explicit reserve entry for unknown players.

The constraint applies in expectation. It does not guarantee a legal
lineup for every combination of absences. Model starting slots with the
[roster API](../src/statseye/roster.py) and record availability changes
in the [event ledger](engine.md). Scenario overrides are local inputs.

## Replay a historical NBA what-if

With the [research archives](../research/allocation/README.md#reproduction)
in place, run this from the repository root.

```sh
source .data/arena-env/bin/activate
OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 \
  python -m research.allocation.scenario --event 0022500260 --player 203999 --chance 0
```

The [saved scenario](../research/allocation/scenario.json) uses the
Denver at New Orleans projection at 00:30 UTC on November 20, 2025.
Setting Nikola Jokić's participation to zero frees 34.18 expected minutes.
Player 202685 receives 5.00 more expected minutes. Denver's estimated win
probability falls from 81.65% to 76.03%. The output lists each teammate,
both expected point forecasts, and the home margin and win probability.

This is a sensitivity calculation. It holds teammates' participation
fixed, uses W163's decreasing flexibility while preserving the original
projected total, applies the W159 partial rate adjustment and recomputes
the W15 game projection. The real team could change personnel or tactics.
The W166 historical test uses a different target learned from reported
availability. These calculations cannot establish the causal effect of a
scratch. The existing [forecast CLI](forecast.md) remains unchanged.
