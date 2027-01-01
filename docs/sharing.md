# Partial pooling with delayed feedback

The [three-sport replay](../research/sharing/README.md) found a useful
case for sharing slopes when local training data were sparse. These
NumPy utilities need the `fit` extra. They have no trading interface.

## Train, freeze and predict

Use the same feature order, units and target definition in every
league. This example uses signed changes in probability as both
features and targets. Each call to `update` must contain only new
observations whose labels are already available at the fit boundary.

```python
from dataclasses import asdict
import json
from statseye.sharing import LinearForecast, SharedRidge
from statseye_lab.support import FeatureRange

trainer = SharedRidge(2)
limits = {}
for sport, x, y in [
    ("basketball", [[.01, .02], [-.01, 0.]], [.003, -.002]),
    ("hockey", [[0., .02], [0., -.01]], [.001, -.001]),
]:
    trainer.update(sport, x, y)
    observed = FeatureRange.fit(x)
    limits[sport] = limits[sport].merge(observed) if sport in limits else observed

model = trainer.freeze(shared=[True, False])["hockey"]
artifact = json.dumps(dict(model=asdict(model), limits=asdict(limits["hockey"])))
saved = json.loads(artifact)
bounds = FeatureRange(**saved["limits"])
safe = bounds.transform([[.03, .01]])
assert safe[0, 0] == 0 and safe[0, 1] == .01
frozen = LinearForecast(saved["model"]["intercept"], tuple(saved["model"]["slopes"]))
change = frozen.predict(safe)
assert len(change) == 1
```

[SharedRidge](../src/statseye/sharing.py) centers training features
and targets within each domain. It uses a separate free intercept
and population variance floored at 0.000001 per feature. The penalty
applies to squared standardized slopes and the common vector. Coupling
penalizes each selected standardized slope's squared distance from the
common vector. Local centering keeps each domain's predicted mean at
its own training mean. Exported coefficients are in original units.

- `freeze(coupling=0)` fits independent models.
- `freeze()` shares all slopes with penalty 500 and coupling 1500.
- `freeze(shared=mask, control=True)` keeps the extra penalty on the
  selected slopes and sets the common vector to zero. Use this to
  distinguish shared information from stronger regularization.
- Each update retains centered sums of products, with storage
  proportional to the number of domains times squared feature count.
  The shared solve eliminates local coefficient vectors first.
  Frozen predictions need one dot product per row.

The caller owns issue and release clocks, missing-label filtering,
input order and deduplication. Use one immutable fit and the matching
feature ranges for decisions at the same boundary. Never merge
validation features into training ranges. For a domain with no
released cases, choose a separate baseline. There is no fitted local
intercept. The [earlier replay API](transfer.md) supports an explicit
external-only benchmark.

## Limit extrapolation

[FeatureRange](../src/statseye_lab/support.py) copies its input matrix.
The default transformation fixes each constant column to the only
value observed locally. This matters when a shared effect is divided
by a very small local standard deviation. The optional `mode="clip"`
also restricts varying features to their training extrema. This is a
different forecasting rule, which should be evaluated separately.
Always store the training limits alongside the fitted coefficients.
The ridge model itself makes raw predictions and imposes no support
checks or probability bounds.

## Keep threshold forecasts consistent

For increasing levels of one statistic the probability of exceeding a
level cannot increase. [project_survival](../src/statseye_lab/survival.py)
merges adjacent violations using an unweighted least-squares fit.

```python
from statseye_lab.survival import project_survival

p = project_survival([20.5, 21.5, 22.5], [.60, .64, .40])
assert p == (.62, .62, .40)
```

For a consistent realized outcome this projection cannot increase
total squared error on those same levels. This follows from projection
onto a closed convex set containing the realized vector. The property
does not extend to a subset selected later or to order profitability.
