# W388–401 and W404–409 · Forecasting opportunities and successes together

December 14, 2026 · [Run the CLI](../../docs/chances.md) · [First plan](plan.md) · [Transfer plan](transfer.md) · [Offline replay](replay.sh)

**A shared conversion model improved joint probabilities in all six
historical panels.** Its value comes from modeling which outcomes go
together. We did not establish a general improvement in the number
of successes alone. No prices or financial returns enter this experiment.

## What transferred

Each test starts with new trees trained inside the sport. A forest
predicts how many opportunities remain. For each possible count of
opportunities, distribute successes using the binomial law with the
entity's rate over the last 15 released appearances, shrunk toward
the pooled rate with 100 pseudo-attempts. Use all subjects, including
those with zero subsequent attempts. The two allocation controls use
a second forest to predict successes, then reconcile the distributions
with [feasibility constraints](../../docs/counts.md). The weighted
version assigns high counts greater odds of receiving more successes.
All methods use identical opportunity distributions.

Mean joint log loss in natural units, lower is better. The interval
is the primary model minus the stronger weighted allocation by week.
Separate game intervals also excluded zero in every row.

| Panel | Games | Participant rows | Independent | Feasible | Weighted | Conversion | Week 95% interval |
|---|---:|---:|---:|---:|---:|---:|---:|
| NBA threes, Jan–Apr 2026 | 663 | 12,652 | 2.5315 | 2.3287 | 2.2868 | 2.2557 | [−.0340, −.0281] |
| NBA threes, Oct–Dec 2026 | 338 | 6,637 | 2.4907 | 2.2990 | 2.2560 | 2.2223 | [−.0385, −.0294] |
| NFL passing | 1,887 | 3,774 | 5.9634 | 5.7435 | 5.6314 | 5.3657 | [−.2917, −.2415] |
| Soccer shots on target | 5,255 | 10,510 | 5.1549 | 5.1047 | 4.9964 | 4.9070 | [−.1019, −.0767] |
| ATP break points saved | 2,689 | 5,378 | 5.1944 | 4.4837 | 4.3998 | 4.2594 | [−.1823, −.1071] |
| WTA break points saved | 2,577 | 5,154 | 5.3344 | 4.8679 | 4.7538 | 4.5659 | [−.2070, −.1692] |

The independent model assigned 4.45% to 28.43% probability to impossible
pairs, depending on panel. The feasible controls already eliminate
these pairs. The conversion model improved further. Only the NFL test
showed a clear joint benefit of entity-specific conversion rates over
the pooled conversion rate. The pooled model had slightly better mean
joint scores on both tennis tours. Either model can still use personal
history when forecasting the number of opportunities.

[Initial scores](grade.json) · [Tennis scores](tennis.json) · [Weighted and pooled controls](controls.json)

## What did not transfer

For a standalone player prop, sum over all possible future attempts
before scoring the made count. On the recent NBA test, ranked probability
score for final made threes was .379016 versus .378435 for the existing
role forecast. On WTA, RPS for break points saved was 1.73871 versus
1.72806 under the unweighted feasible control. Across panels, the
primary method failed the paired marginal tests. Keep the direct model
for marginal questions. Scores marked conditional disclose the realized
number of opportunities as a separate information diagnostic.

## Clock and data checks

* [NBA](../intermission/README.md) and [earlier calendar](../replication/README.md)
  use the same first-half players and prediction inputs as W340 and
  W354. The target counts three-point shooting plays and makes after
  the original Q2 end. The sum of credited and subsequent makes differed
  from official final makes twice per calendar. Official scoring keeps
  these discrepancies with a small probability floor for corrections.
* [NFL](../field/README.md) uses team possession flags through the end
  of play, including overtime. The pass attempt flag includes sacks.
  The implementation verifies W351's completion counts and period order.
  Fit 2010–19 and test 2020 through December 10, 2026.
* [Soccer](../universal/README.md) uses five leagues, with the first
  four seasons from 2019–20 for fitting and the last three for testing.
  Two matches had missing or inconsistent paired fields, one in each
  span. Soccer and tennis use the scheduled start minus 30 minutes.
* [Tennis](tours.json) uses 2025 for fitting and 2026 for testing. Each
  tour reuses the approach fixed before the count replay. Reversing
  winner and loser source slots leaves every feature and label aligned.
  ATP excluded 21 walkovers and 121 missing pairs in the test year.
  WTA excluded 22 and 128. Retirements with valid counts stay in the
  test. Outcomes are conditional on source coverage.
* Use a Monday UTC refit cutoff with 12-hour result releases after
  scheduled start or later for longer tennis matches. Repeat with two
  extra days of delay. Replacing unreleased pairs with a fixed score
  left earlier predictions identical and changed later predictions.
  All context is historical. Original arrival clocks are unavailable.
* Compare 20,000 paired resamples by game and separately by week.
  Intervals adjust within each panel, metric and planned comparison
  family. Require a favorable sign in both halves and with delayed
  labels. The first four panels are development data. The two tours
  had been studied for winners before these count tests.

## From replay to the installed model

[Service verification](service.json) reproduces all **44,105** forecasts
over 377 panel-weeks. Every opportunity probability and rate matched
the independent replay exactly. The last snapshot for each panel was
saved, digest-checked, reloaded with NumPy and queried without labels.
These compressed models ranged from 105,093 to 293,046 bytes. See
[the installable API](../../src/statseye/chances.py) and the
[standalone example](../../examples/chances.jsonl).

Use `sh research/conversion/replay.sh` from the root in the research
environment with the W1, W323, W338 and W354 caches present. It
regenerates and compares [panel counts](data.json), [fits](fit.json),
[tour fits](tennis-fit.json), loss reports and serving checks.

## W404–409 · Does this help answer a specific question?

[Threshold plan](questions.md) · [All six panels](questions.json) · [Calibration follow-up](calibrate.md) · [Released-only calibration](calibrate.json)

For each row we used the positive thresholds closest to a 50% tail
in the two direct forecasts. The primary question asks whether both
thresholds are reached. These are analytic thresholds chosen without
prices. We also checked the full four possibilities and the case
where only opportunities meet the threshold.

| Both thresholds reached | Observed | Forecast | Brier multiplying same marginals | Brier weighted control | Brier conversion | Passed against weighted on both scores |
|---|---:|---:|---:|---:|---:|---|
| Earlier NBA | 29.41% | 29.44% | .204882 | .193811 | .193120 | Yes |
| Recent NBA | 29.09% | 29.86% | .200626 | .191143 | .191028 | No |
| NFL | 37.15% | 41.72% | .247188 | .235242 | .234850 | No |
| Soccer | 36.48% | 37.36% | .244132 | .234726 | .230817 | Yes |
| ATP | 43.99% | 43.38% | .280582 | .247802 | .246637 | No |
| WTA | 43.27% | 42.25% | .273637 | .249373 | .245514 | Yes |

The conversion forecast passed both Brier and log loss tests against
multiplying its own marginal probabilities on every panel. The benefit
over the stronger weighted allocation was less consistent. Count-level
accuracy alone would have overstated the case for binary questions.

The bias in NFL prompted an exploratory check with [OddsUpdate](../../docs/odds-update.md).
A shift in log odds learned each Monday from previously released test
questions reduced average overprediction from 4.57 to 1.72 percentage
points and Brier from .234850 to .233024. A separate slope and
intercept also passed. Neither correction qualified on another
panel. No shared calibration change. These are repeated historical
analyses. Independent confirmation is still needed.
