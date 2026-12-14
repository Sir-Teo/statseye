# How uncertain is a point forecast?

Use [ErrorModel](../src/statseye/uncertainty.py) to estimate the size of future errors in the target's units. It runs on CPU with the `fit` extra. It expects a point prediction and two distinct participants. Maintain a separate instance per competition, forecast version, target and horizon. Keep a stable side convention when reporting the outcome.

```python
from datetime import UTC, datetime, timedelta
from statseye.uncertainty import ErrorModel

clock = datetime(2026, 1, 1, tzinfo=UTC)
model = ErrorModel(13, extra=("missing_minutes", "report_seen"))
forecast = model.issue(
    "game-1", clock, "2026", ("home", "away"), 4.5,
    {"missing_minutes": 24, "report_seen": 1},
)
assert forecast.samples == 0 and forecast.predicted == 13
# Advance this stream only when the result is available.
model.settle("game-1", clock + timedelta(hours=6), margin=-7)
following = model.issue(
    "game-2", clock + timedelta(days=2), "2026", ("away", "third"), -2.0,
    {"missing_minutes": 0, "report_seen": 0},
)
assert following.samples == 1
print(following.expanding, following.recent, following.predicted)
print(dict(following.contributions))
```

Supply timezone-aware timestamps in nondecreasing order. Group simultaneous decisions. Release results observable by that instant first, ordered by availability then event ID. Lock the feature values at issue time and settle each event once. Use immutable, globally unique IDs within a stream. A late result affects the following forecasts. To apply corrections or recover after a restart, replay the stored issuance and release records. This class is in memory, with a single writer. It retains IDs for duplicate detection.

The first argument is the nominal root mean square error (RMSE). The expanding and recent estimates start with 100 nominal squared errors. Recent weights decay with a default half-life of 500 releases. The predicted scale multiplies recent RMSE by the square root of a learned variance multiplier. Contributions add up to that multiplier before clipping to [0.6, 1.6]. Terms show associations. Changing a feature alone does not estimate the causal effect of an absence. For an injury scenario recompute both the upstream point forecast and its features on a separately replayed copy of the stream.

Learning starts at 100 released events. The response is squared error divided by recent variance frozen at issue, capped at nine. The model uses standardized ridge regression with an unpenalized intercept. Team histories reset per season. Rest uses elapsed time since the last issued game with a released result. With p features, updating the cross-products costs O(p²) per result. Coefficients are recomputed on demand and shared across simultaneous forecasts.

Use an explicit missingness flag with an agreed numeric fill when data are unavailable. Every configured field must be finite and present. The model estimates an error scale. Deriving prediction intervals or probabilities also requires a distribution assumption and validation. [The first walk-forward study](../research/uncertainty/README.md) found no convincing gain over expanding RMSE for game-specific adjustments.
