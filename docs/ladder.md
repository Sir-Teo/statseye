# Threshold forecasts in a stream

A ladder is a family of markets for the same quantity exceeding different thresholds. For an NBA points total, the chance of scoring at least 20 must be no greater than the chance of scoring at least 15. The same structure applies to goals or runs. Increasing the threshold must always make the event harder. Check that the time period, participants, venue, overtime, voids and settlement rules agree.

[W39–43](../research/bridge/README.md) tested five-minute prices. The portable API needs only Python's standard library. Keep a separate instance for each event, participant, statistic and settlement rule. Use the moment a quote became usable as its time. The example has illustrative prices.

```python
from datetime import datetime, timedelta, UTC
from statseye.ladder import COLUMNS, Ladder, Quote

at = datetime(2026, 12, 14, 22, 45, tzinfo=UTC)
ladder = Ladder()
for level, bid, ask in [(9.5, .70, .71), (14.5, .49, .50), (19.5, .34, .35)]:
    ladder.observe(Quote(level, at, bid, ask))

row = dict(zip(COLUMNS, ladder.features(at)[14.5], strict=True))
print(row["mid"], row["interpolation_gap"])  # approximately 0.495 and 0.030
ladder.observe(Quote(14.5, at + timedelta(seconds=10), None, None))
assert 14.5 not in ladder.features(at + timedelta(seconds=10))
```

The feature vector combines the current midpoint, width, age, one-minute change and its missingness, linear interpolation between the nearest available thresholds on either side, distance to those neighbors, monotonicity violations and mean movement on other thresholds. It includes interactions for quotes older than zero and wider than one cent. The output records discrepancies without forcing prices to obey an ordering.

The stream accepts ordered arrivals. Identical threshold and time pairs are rejected. Silence retains a valid quote for up to two minutes. Explicit invalidation clears it immediately. State retains the last three minutes of inputs as of the newest observation. Historical queries before that observation require replay. Use the ledger for durable history, deduplication and corrections.

## Apply research coefficients

The [W42 report](../research/bridge/transfer.json) stores weekly weights for checking the implementation. They are specific to the target and forecast horizon. In this example the final stored player fit was trained on earlier player quote changes. Use a new ladder populated at the decision time. No coefficient may use feedback later than that time.

```python
from pathlib import Path
import json
from statseye.ladder import PriceChange

report = json.loads(Path("research/bridge/transfer.json").read_text())
assert tuple(report["columns"]) == COLUMNS
fits = report["results"]["props_to_props"]["0"]["fit"]
fold = max(int(k) for k in fits if int(k) <= at.timestamp())
fit = fits[str(fold)]
model = PriceChange(datetime.fromtimestamp(fold, UTC), fit["bias"], tuple(fit["weights"]))
prices = Ladder()
prices.observe(Quote(9.5, at, .70, .71))
prices.observe(Quote(14.5, at, .49, .50))
prices.observe(Quote(19.5, at, .34, .35))
print(model.predict(prices, at))
```

Forecasts estimate the next midpoint on a probability scale. The correction is capped at five cents. Each price is clipped into the unit interval individually. The outputs need not constitute a coherent distribution of final scores. Measured book price improvements cannot establish outcome accuracy or profitability.

## Learn how much weight to give two forecasts

The [combiner](../src/statseye_lab/blend.py) learns from earlier decisions with observed targets. Keep a distinct state per task and horizon. It starts at the anchor. Each learned weight is nonnegative and the remaining weight belongs to the anchor. Each group shrinks toward the global fit. Five running sums per fit suffice. Use a stable group vocabulary.

```python
from statseye_lab.blend import Blend, Candidates

mix = Blend()
question = Candidates(at, "pts-tight", .495, .500, .512)
print(mix.predict(question))  # 0.495 before any feedback
# Only after a valid target arrives, update from the original saved forecasts.
mix.learn(question, .505, available_at=at + timedelta(minutes=6))
print(mix.weights(at + timedelta(minutes=6), "pts-tight"))
```

Apply feedback once per issued question, in release order. Skip absent targets. Simultaneous questions share the same state. Rebuild from the corrected sequence after a revision. The API rejects out-of-order updates and queries before its latest update. The caller handles association of the question with the correct observation. The adaptive comparison did not pass all W43 checks and is outside the current paper trial.
