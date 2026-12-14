# Forecasting an outcome when the observation can be missing

Some outcomes require two forecasts. A roster may arrive late, and a
player could be absent from a roster that arrived on time. A feed can
also refresh normally while a particular price changes or disappears.
Conflating these cases rewards a model for predicting system downtime.

[ObservationModel](../src/statseye/observation.py) estimates the probability
of observing a group and, conditional on that observation, a positive
result for a particular question. Their product is the probability of
a **recorded positive result**. It also fits a direct benchmark with the
same question context. All three use the [hierarchical count
model](sequence.md), available without third-party dependencies.

## Example across sports

For a lineup feed, define a positive result as a named player being
listed as a starter on a timely official report. The feed group is
shared by the two players. Freeze all contexts when issuing.

```python
from datetime import UTC, datetime, timedelta
from statseye.observation import ObservationModel

at = datetime(2026, 12, 1, 17, tzinfo=UTC)
due = at + timedelta(minutes=15)
model = ObservationModel()
group = ("official-lineups", "weekday")
paths = [("regular", "questionable"), ("reserve", "healthy")]
issued = [model.forecast(group, p, at=at) for p in paths]
assert issued[0].joint == 0.25  # each binary model starts at 0.5

# No report arrived in the predeclared interval.
model.observe(group, [(p, None) for p in paths],
              observed=False, issued_at=at, available_at=due)
updated = model.forecast(group, paths[0], at=due)
assert updated.coverage[0] == 1 / 3
assert updated.conditional[0] == 0.5
assert updated.direct[0] == 0.25
```

With a complete timely report, supply one boolean per player, such as
`[(paths[0], True), (paths[1], False)]` and set `observed=True`. One
group advances coverage exactly once regardless of its size. Missing
reports leave the conditional model unchanged. The direct model counts
each unobserved question as a failure by definition of the recorded
target. These probabilities cannot estimate the true chance of starting
under nonrandom missingness without further assumptions.

Update once per group in actual availability order. Collect simultaneous
forecasts before their feedback, and declare an expiry for each missing
target. Inputs supplied by the caller must already be point-in-time
safe. A faster polling interval can change these rates.

## Recovery and audit

[Journal](../src/statseye/journal.py) stores issued questions and feedback
in an ordered SQLite journal. One file belongs to one version. Each
append requires the last replayed hash. A stale writer must reread the
new entries and update its own state first. The following example uses
a temporary file.

```python
from pathlib import Path
from tempfile import TemporaryDirectory
from statseye.journal import Journal

with TemporaryDirectory() as folder:
    db = Path(folder) / "trial.sqlite"
    with Journal(db, "starter-v1") as log:
        head = log.append("issue", "match-42", {"p": .4}, after=log.initial)
        head = log.append("feedback", "match-42", {"observed": False}, after=head)
    with Journal(db, "starter-v1", read_only=True) as log:
        entries = list(log.replay())
        assert entries[-1].head == head
```

Use JSON objects with string keys. The caller owns event identity,
chronology, release rules and the forecast reconstruction check. The
journal verifies order, keys, version and payload hashes on replay.
The chain alone cannot detect truncation without a previously saved
head or authenticate an external timestamp. The [NBA example](../research/retention/pilot.py)
replays both input and label watermarks, checks the recorded forecasts
and resumes outstanding questions. See the [measurement results](../research/retention/README.md).
