# Serve a frozen count model on CPU

[How count updates work](remainder.md) · [Implementation](../src/statseye/count_forest.py) · [Tests](../tests/test_count_forest.py) · [Halftime replay and live trial](../research/halftime/README.md)

A tree partitions comparable situations. Each leaf records a histogram
of final count minus current count. Predictions average the histograms
of nonempty leaves after normalizing each separately, then shift by
the observed count. Signed differences retain downward corrections.
The first and last bins absorb overflow.

## Export at a fixed decision time

Use a binary scikit-learn forest whose `apply` method returns local
node IDs. This short example uses synthetic observations. In a replay,
train the trees only on outcomes available at the first cutoff and
freeze the feature order. For each later cutoff rebuild histograms
with all outcomes released by that cutoff.

```python
import numpy as np
from sklearn.ensemble import ExtraTreesRegressor
from statseye.count_forest import CountForest

x = np.array([[1, 2], [3, 4], [1, 3], [3, 3]])
seen = np.array([1, 3, 1, 3])
final = np.array([2, 5, 4, 6])
released = np.array([4, 6, 8, 12])
warm = released <= 6
trees = ExtraTreesRegressor(n_estimators=8, random_state=7)
trees.fit(x[warm], (final - seen)[warm])
known = released <= 9
model = CountForest.export(trees, trees.apply(x[known]),
                           seen[known], final[known], size=10)
np.savez_compressed("counts.npz", **model.arrays())
```

## Predict with NumPy

```python
import numpy as np
from statseye.count_forest import CountForest

with np.load("counts.npz", allow_pickle=False) as f:
    frozen = CountForest(**dict(f))
probabilities = frozen.predict([[2, 3]], observed=[2])
print(probabilities[0, 4:].sum())
```

Inputs must be finite, with the fitted feature order and width.
Traversal casts features to float32. All-empty leaves require a
`fallback` distribution with shape (rows, size). Validate the file
hash, feature version and release cutoff in the caller. The array
format checks topology and counts but cannot verify data provenance.
Keep training, replay and live issue logs separate. The
[export check](../research/halftime/export.py) compares each weekly
snapshot against the incremental replay on both NBA and NFL data.
