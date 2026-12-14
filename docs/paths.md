# Paired forecasts and NBA injury scenarios

[Experiment results](../research/paths/README.md) · [Python API](../src/statseye/association.py) · [NBA command](../research/paths/scenario.py)

## Combining two forecasts in any sport

Suppose the home team has a 60% chance to win and a player has a 40%
chance to reach a points threshold. Multiplying gives 24% for both.
If those events tend to happen together, the joint probability can be
higher even when both individual forecasts stay fixed.

```python
import numpy as np
from statseye.association import binary_joint, JointMixture

table = binary_joint(0.60, 0.40, np.log(2.0))
print(table[1, 1])  # Both happen, about 0.279
print(table[1].sum(), table[:, 1].sum())  # 0.60 and 0.40
```

The last argument is the natural log of the cross-product ratio
`P11 P00 / (P10 P01)`. Zero means independence. Positive values put
more probability on agreement. Rows index the first event, columns the
second, in false then true order. Inputs broadcast. The routine searches
within the feasible range for the joint probability and handles fixed
outcomes. Finite precision limits extreme ratios. Exact logical constraints
such as one event implying the other require explicit support rules.

## Learning a relationship from earlier games

This example creates three candidates with identical single-event
probabilities. Each game contributes one likelihood update. Use negative
values too when the events may move in opposite directions.

```python
model = JointMixture(3)
ratios = np.array([-1.0, 0.0, 1.0])
issued = binary_joint(0.60, 0.40, ratios)[None, ...]
prediction = model.predict(issued)  # shape (1, 2, 2)

# After the original game settles and the result becomes available
model.update(issued, first=[True], second=[True])
next_game = binary_joint(0.55, 0.52, ratios)[None, ...]
print(model.weights, model.predict(next_game)[0, 1, 1])
```

Keep the candidate order fixed. Store the issued tables with the decision
and match them to results using stable event IDs. Pass batches shaped
`(games, candidates, 2, 2)`. Each update adds the observed cell's log
probability to each candidate's cumulative evidence. Zero probability
eliminates a candidate. An unsupported batch raises without changing state.
Weights start equal. State size depends only on the candidate count.

The caller controls the clock and deduplication. At each forecast cutoff,
release only newly available outcomes. Replay after a revision. Multiple
player thresholds within the same game can give a single game too much
influence. The [three-sport test](../research/paths/sports.py) uses one
question per game and one model per sport. The API needs NumPy only.

## Inspecting a historical rotation

The simulator uses a separate NBA-specific set of rules. Run from the
repository root in the research environment with a C++17 compiler,
DuckDB and the pinned local NBA and research archives. See the
[replay prerequisites](../research/paths/README.md#reproduce).
The sample covers archived games with paired pregame rosters.

```sh
python -m research.paths.scenario 0022600112 --set 1629029=0 \
  --draws 16384 --html .data/paths/utah-example.html
```

Choose a new filename for each report. Omit `--html` for JSON including
the roster IDs, inputs, means, first simulated box scores and minute
traces. Omit `--set` to inspect the unchanged roster. Repeat it for
multiple players. Each value is an appearance probability from zero to
one. The override must refer to an existing candidate. The report uses
2026–27 display names where available and falls back to IDs. An anonymous
reserve fills missing roster coverage. The allowed draw range is 2 to
65,536. The default seed is 290.

Home scores appear first. A trace row gives period (zero for regulation,
then the overtime number), zero-based minute within that period, paired
possessions so far in that period, both scores and five zero-based roster
slots per side. Player averages include zero minutes for absences.
Only the first sampled path is shown in the timeline. The controls switch
between that path and its paired scenario.

The difference in win rates uses matched random seeds. Its standard
error measures Monte Carlo variability conditional on this model.
The pregame scoring environment and the other listed players' inputs
stay fixed. The rotation, reserve usage and scoring adjustment respond
to the override. This model has no evidence about a particular injury's
causal effect, coaching response or a tradable price.
