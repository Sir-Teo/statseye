# Forecasting lineup changes and variable choices

[Historical NBA experiments](../research/replacements/README.md) · [Player availability scenarios](peers.md) · [Joint probability constraints](evidence.md)

## Turn elapsed playing time into substitutions

The standard-library function below takes intervals for one team. Use
consistent elapsed time units. Convert remaining-time clocks first.
If the competition allows a variable number of players, split the
timeline into constant-size stretches before applying this function.

```python
from statseye_lab.substitutions import substitutions

shifts = [("a", 0, 10), ("b", 0, 4), ("c", 4, 10)]
moves = substitutions(shifts, slots=2, end=10)
assert list(moves[0].credits()) == [("b", "c", 1.0)]
```

The function checks lineup size and overlapping intervals through
the horizon. It ignores zero-duration shifts and time beyond the
horizon. Adjacent shifts by the same player are continuous. Pass
`breaks=(... ,)` to exclude changes at specified instants, such as
quarter boundaries. A two-for-two change gives each departing
player two possible replacements with weight 0.5 each. These
weights represent ambiguity. The timestamps cannot identify the
specific assignments.

## Model a different set of choices at each decision

`ConditionalChoice` uses the NumPy fit extra. It fits one shared
coefficient vector across decisions with different numbers of
eligible alternatives. Contiguous rows form a decision. Give each
decision a target totaling one, either one observed choice or
fractional credit. For example, two previous decisions had two
and three alternatives.

```python
import numpy as np
from statseye_lab.choice import ConditionalChoice

model = ConditionalChoice.fit(
    sizes=[2, 3],
    features=[[1], [0], [0], [1], [2]],
    target=[1, 0, 0, 0.5, 0.5],
    penalty=2,
)
p = np.exp(model.log_probabilities([3], [[1], [0], [2]]))
assert np.isclose(p.sum(), 1)
```

Pass `offset=np.log(prior)` to update a positive reference distribution.
Remove impossible options from the choice set before training or
prediction. The estimator adds the feature score to the log offset,
normalizes within each set and fits by penalized maximum likelihood.
Offsets and labels must have one value per alternative. The caller
chooses comparable feature scales and enforces the release clock.
Use the same feature order and offset convention at inference.
A feature constant within a decision has no predictive effect.

## Run the frozen NBA scorer

Use the project research environment and the W288 snapshot at
`.data/replacements/model.json`. The model was frozen on December 14,
2026 at 00:00 UTC. It is a local research artifact. The example uses
invented candidates and projections solely to demonstrate the interface.

```python
from research.replacements.export import read, score

model = read()
tables = score(
    model,
    at=model["asof"],
    team="1610612747",
    ids=["a", "b", "c"],
    play=[0.99, 0.9, 0.0],
    start_if_playing=[0.96, 0.1, 0.0],
    minutes=[34, 16, 0],
    attempts=[16, 6, 0],
)
pair = tables["balanced"]
leaver = pair.sum(axis=1)
entrant = pair.sum(axis=0)
assert pair.shape == (4, 4)
assert leaver[2] == entrant[2] == 0
```

Use real team and player IDs as strings, W9 participation, W218
conditional starting probabilities and W212 minutes and field goal
attempts conditional on appearance. Use the complete pregame candidate
set for one side, 15 minutes before scheduled tip. Supply Unix seconds
for `at`. Zero participation excludes that named player on both sides.

Rows are departures, columns are entries, and the last row and column
group unlisted players. Outside-to-outside can mean two different
people. Named self-pairs have zero probability. Each table sums to
one. For a simultaneous change the model represents a randomly selected
departure and entry from the group. Summing a row gives the probability
of selecting that player as the departure, which differs from the
probability they appear anywhere in a multi-player change.

The `history` table combines separate predictions. The `links` table
adjusts for specific pairs. The `balanced` table keeps the history
marginals while retaining pairing information. All tables describe
the first within-quarter change in regulation, conditional on one
occurring. This snapshot cannot refresh its stored rotations and does
not predict the time of the switch. Update its inputs and validate
forward performance before depending on it.
