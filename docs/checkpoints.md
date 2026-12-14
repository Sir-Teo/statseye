# Training on multiple snapshots from each event

The research examples below run from the repository root in the development environment.

A game can have many updates and only one final result. If a game
supplies 12 snapshots and another supplies two, training on every row
equally gives the first game six times as much influence. Use
[fit_checkpoints](../research/field/checkpoints.py) when the target is a
terminal probability and games should have equal influence.

The caller selects snapshots and handles time. Keep every row of an
event out of fitting until its result has been released. Within each
event, a snapshot may use only information known when it was issued.
Use [FeedClock](feedclock.md) for a dependent play sequence. Store the
selected inputs and the pre-update prediction even when no price is
available.

```python
import numpy as np
from research.field.checkpoints import fit_checkpoints, game_weights

# Each row is a previously issued state. The second feature is
# possession from the home perspective, signed +1 or −1.
features = np.array([[1, 1], [3, -1], [-1, 1], [0, -1]])
games = ["a", "a", "b", "c"]
terminal = [1, 1, 0, 0.5]
assert game_weights(games).tolist() == [0.5, 0.5, 1.0, 1.0]

model = fit_checkpoints(features, terminal, games, penalty=2)
forecast = model.predict([0.5], [[2, 1]])[0]
```

The fit minimizes weighted binary cross-entropy plus half the penalty
times squared coefficients. It accepts terminal values between zero
and one, with a single consistent target per game. A target of 0.5
here means half credit for a draw. This does not estimate the draw
probability separately. Use multiclass models if that distinction
matters. Include a constant column to fit an intercept. Without one,
reversing every signed input and complementing the prior complements
the prediction.

With `prior=` supply one probability strictly inside (0, 1) per row.
The learned change is in log odds. Use a comparable prior at inference.
With no prior, call `predict` with 0.5 for every row. The fitted object
is an [OddsUpdate](../src/statseye/offset.py) with a configurable
maximum change in log odds. Pass the previous slopes as `initial` when
refitting on a later batch of released rows. Keep the full history
required by your fitting policy.

The fit uses CPU NumPy and dense linear algebra. Memory grows with
the number of rows times feature width plus a square matrix of feature
width. Keep the matrix compact. Group weighting handles repeated
measurements in training. For evaluation, still compare models on the
same states and account for dependence within games and time periods.

[Seventeen NFL seasons and ten college seasons](../research/field/README.md)
 · [Offline scenario tool](../research/field/scenario.html)
