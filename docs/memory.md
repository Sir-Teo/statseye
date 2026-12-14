# Historical rates when data arrives late

[DecayBank](../src/statseye/memory.py) keeps a weighted numerator and
exposure for each entity, statistic and half-life. It requires NumPy
from the `fit` extra. The model has no league or sport presets.

A statistic might be goals per shot, offensive snaps per appearance,
or a player's signed error per game. Store a numerator and its own
denominator. A pair of 1/1 and 0/9 shooting performances at the same
time should produce a combined rate of 1/10.

```python
import numpy as np
from statseye.memory import DecayBank

# Units here are days. The two columns measure makes per shot and
# minutes per appearance. Use stable integer IDs starting at zero.
bank = DecayBank(entities=100, features=2, half_lives=[7, 60])
bank.release([42, 42], [[1, 20], [0, np.nan]],
             exposure=[[1, 1], [9, 1]], observed_at=[1, 1], at=3)
h = bank.snapshot([42, 7], at=8)
assert h.numerator.shape == (2, 2, 2)
np.testing.assert_allclose(h.rate()[0], [[.1, 20], [.1, 20]])
np.testing.assert_allclose(h.exposure[0, 0], [5, .5])
estimate = h.rate(prior=[.36, 15], strength=[20, 3])
np.testing.assert_allclose(estimate[1], [[.36, 15], [.36, 15]])
```

## Clocks and units

* The release timestamp `at` is the earliest decision that can use a
  batch. Submit eligible updates before reading that decision. Both
  operations advance a shared, nondecreasing clock. All timestamps and
  half-lives must use the same unit.
* A contribution ages from `observed_at`. An older event reported
  today has already decayed. Out-of-order observations are fine when
  submitted in release order. An interval of one half-life halves
  both numerator and exposure. This reduces confidence without
  changing an unregularized rate for an isolated observation.
* Each numerator row corresponds to one ID. Exposure may be scalar,
  one value per feature, or a broadcastable matrix. For one exposure
  per row across all columns, pass a column shaped (rows, 1).
  A missing numerator or exposure, encoded as NaN, skips that feature.
  A measured zero with positive exposure contributes information.
  Zero exposure requires zero or missing numerator.
* A prior has rate units. Strength is measured in units of exposure.
  A missing history returns the prior, which defaults to zero. Inspect
  `h.exposure` to distinguish no observations from a measured zero.
  Snapshots are detached from the bank.
* Events are additive, including repeated IDs. The caller owns stable
  ID assignment, deduplication and correction handling. Apply only the
  visible version of each observation. Use the [replay engine](engine.md)
  to rebuild after corrections. Partition banks by competition, key
  type and model version when they need separate histories.

The persistent arrays use roughly 16 bytes per entity × half-life ×
feature, plus one timestamp per entity. Batch work scales with the IDs
touched. Full replay output may be much larger. Stream small batches
when only current estimates are needed.

See the [NBA and NFL comparison](../research/memory/README.md) for
the effects of changing historical release times and missing games.
