# Updating a binary forecast with new evidence

[OddsUpdate](../src/statseye/offset.py) learns a correction to an
existing probability in log odds. It works with the optional NumPy
`fit` extra. The [NBA replay](../research/availability/README.md)
uses it to predict whether a player will play positive minutes.

```python
from dataclasses import asdict
import json
from statseye.offset import OddsUpdate

prior = [.70, .40, .70, .20]
listed = [[1], [0], [1], [0]]
played = [1, 0, 1, 1]
model = OddsUpdate.fit(prior, listed, played)
saved = json.dumps(asdict(model))
restored = OddsUpdate(**json.loads(saved))
updated = restored.predict([.65, .65], [[1], [0]])
assert updated[0] > updated[1] == .65
```

For prior p and feature row x, the fitted probability is the
logistic function of log(p / (1 − p)) + xβ. The prior acts as a fixed
offset. Fit minimizes summed binary log loss plus half the penalty
times the sum of squared coefficients. It uses Newton steps with
backtracking. Set a positive penalty and supply an explicit constant
column if the model needs an intercept. Keep feature scales and order
consistent. All columns are penalized.

Prediction clips the change in log odds to ±3 by default. A zero
feature row returns the original probability exactly. An empty
training matrix with the correct column count also keeps the prior.
Pass finite feature rows, binary labels and prior probabilities
strictly between zero and one.

## Replay and deployment

1. Store each original probability and its contemporaneous features.
   Freeze all rows at their decision times. Training with in-sample
   probabilities can make an unreliable prior look too strong.
2. At each fit boundary admit only earlier decisions with available
   results. Refit on the complete eligible training set, then reuse
   one frozen model for every decision in the block. The caller
   manages clocks, deduplication and missing labels.
3. Compare with the unchanged prior and a correction trained without
   the new evidence. Evaluate each group on identical observations.
   Resample at game and calendar level for correlated player outcomes.
4. Distinguish unavailable data from actual negative evidence. A
   missing product feed can cause a group of false negative features.
   The [receipt adapter](../research/availability/receipt.py) requires
   a complete, timely snapshot and preserves the base probability
   when the required source is unavailable.
