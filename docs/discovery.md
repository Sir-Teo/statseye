# Measuring a price change

[Historical NBA experiment](../research/discovery/README.md) · [Implementation](../src/statseye/discovery.py) · [Predicting availability](stages.md)

Use the fit extra. Each row contains the asks for two complementary claims paying one unit in total. Align the contract, participant and threshold first. Supply a pair of NaNs for a missing endpoint. The caller owns timestamp, market status and freshness checks.

```python
import numpy as np
from statseye.discovery import quote_change, revision

start = [[.50, .51], [.51, .50], [.51, .50]]
end = [[.61, .40], [.90, .50], [np.nan, np.nan]]
move = quote_change(start, end)
np.testing.assert_allclose(move.midpoint, [.11, .195, 0])
np.testing.assert_allclose(move.spread, [.10, 0, 0])
np.testing.assert_allclose(move.net, [.06, 0, 0])
assert move.observed.tolist() == [True, True, False]

r = revision([.495], [.55], [.605], [1.0])
np.testing.assert_allclose(r.gain, [(.495 - 1)**2 - (.55 - 1)**2])
```

Positive movement points toward the first claim. In row two the midpoint rose 19.5 cents entirely because one ask grew more expensive. Buying the first claim at the original ask and the complement later would cost 1.01 before fees. The quotes still overlap.

* `spread` measures the signed distance beyond both spreads. `net` removes both rounded charges using [PaperCosts](execution.md). Its default single-unit debit rounds price plus 0.07 times price times its complement up to a cent. The entry hurdle applies separately when making a decision.
* Missing endpoints contribute zero to these movement targets. Preserve the observation flag to report coverage. A zero here describes observable movement only.
* These measures assume perfect access with hindsight. Check side, delay, available size, entry limit and queue effects separately before drawing conclusions about execution.
* `revision` splits a frozen probability revision's Brier gain into alignment with the move to an intermediate probability, alignment with the remaining outcome difference and a squared penalty. The intermediate value cancels in the sum. Use a later price only during scoring.
