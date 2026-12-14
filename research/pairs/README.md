# W488–507 · Which part of a count forecast needs work?

December 14, 2026 · [Python guide](../../docs/count-tilt.md) · [Reproduce](replay.sh)

**Correcting the number of opportunities helped NFL passing.** It also
helped several recent panels, with reversals in older seasons. Adding
dependence between successive attempts yielded smaller gains and failed
the adjusted tests. Keep the existing live models.

## Opportunity calibration

[Protocol](tilt.md) · [Six panels](tilt-source.json) · [Sixteen more soccer divisions](tilt-extra.json) · [Input hashes](extra.json)

The model learns how much to sharpen or flatten the distribution and
whether to shift it toward more or fewer attempts. Each Monday it learns
only from prior released results. For each possible number of chances it
keeps the [existing conversion forecast](../stages/README.md). It then
averages over all possible workloads before scoring successes. The
calibrator gets its own parameters per panel. The 16 additional divisions
share one fit extending through the final partial season.

Lower scores are better. Joint log loss scores the exact pair of chances
and successes. Ranked probability score (RPS) averages threshold error
across forecasts, summing over all thresholds per forecast. Direct RPS
uses the existing dedicated success model.

| Panel | Rows | Joint original | Joint calibrated | Success RPS original | Calibrated | Direct |
|---|---:|---:|---:|---:|---:|---:|
| NBA threes, earlier | 12,652 | 2.25200 | 2.25212 | .38927 | .38920 | .38963 |
| NBA threes, recent | 6,637 | 2.21826 | 2.21661 | .37995 | .37960 | .37888 |
| NFL passing | 3,774 | 5.35513 | 5.34873 | 2.21301 | 2.19976 | 2.20975 |
| Soccer shots, original divisions | 10,510 | 4.89103 | 4.89102 | 1.25038 | 1.25027 | 1.25027 |
| ATP break points | 5,378 | 4.24086 | 4.25246 | 1.68041 | 1.69364 | 1.67857 |
| WTA break points | 5,154 | 4.50190 | 4.50103 | 1.72920 | 1.72947 | 1.72806 |
| Additional divisions, full seasons | 32,412 | 4.84797 | 4.84811 | 1.24512 | 1.24493 | 1.24478 |
| Additional divisions, partial season | 4,370 | 4.96545 | 4.96210 | 1.28314 | 1.28194 | 1.28415 |

* NFL improved in both halves and on 1,209 of 1,887 games. Changing
  joint log loss by −.00641 gave simultaneous 95% intervals of
  [−.01066, −.00205] by game and [−.01075, −.00158] by week.
  Adding 48 hours of delay retained −.00626. The full correction
  cleared power alone but failed to separate reliably from rank
  calibration. Its advantage over direct success RPS also fell short.
* Recent NBA attempts and makes improved on RPS against the workload
  model. The joint comparison failed. Direct success remained stronger
  on average. Earlier NBA showed no reliable advantage.
* Only the partial additional soccer season cleared all three primary
  workload comparisons on joint, opportunity and success scores as well
  as direct success RPS. The three full seasons failed. ATP got worse.

## Success dispersion

[Protocol](plan.md) · [All paired-trial scores](grade.json)

Across the original 44,105 rows, we kept the mean constant at every
possible workload. One model concentrated successes and one spread
them out. The third chose a direction each week and estimated how much
to blend it with independence using previously released likelihoods.
Adaptive joint loss improved on five panels. The largest decrease was
NFL, from 5.35513 to 5.35207. No comparison cleared all checks.

Both studies use the W443 chronological split, repeat with 48h extra
delay, remove the best game and resample games and weeks separately.
Intervals adjust over 56 calibration or 30 dispersion comparisons.
We perturbed future observations to verify that earlier forecasts did
not change. Repeated use of these historical panels still makes this
development evidence. Historical availability is approximate.

## NBA halftime three-point prices

[Follow-up protocol](market.md) · [Settlement and delay report](market.json) · [Prior comparison](../reconcile/README.md)

Use the same player, game, issue, quarter revision and eight-cent cap
as W461. Score actual contract payouts, retaining the two discrepancies
with official results on recent all-width lines.

| Brier score | Lines | Midpoint | Existing role | Original workload | Calibrated |
|---|---:|---:|---:|---:|---:|
| Earlier | 544 | .193417 | .189360 | .189520 | .189614 |
| Recent | 11,280 | .135958 | .134387 | .134476 | .134449 |
| Earlier, at most one cent | 20 | .232575 | .223687 | .225193 | .225249 |
| Recent, at most one cent | 2,909 | .145326 | .144856 | .144851 | .144832 |

The revision cleared midpoint on Brier and log loss in both all-width
panels and original workload in the recent one. It failed against role
and failed the recent tight tests. The earlier tight panel had only
18 games. There were 32 planned contrasts across prices and scores.

Of 55 recent tight signals after costs, five, four and three satisfied
the historical volume and price rules after one, three and five minutes.
Total simulated net dollars with a dollar payout per unit were +.52,
+1.16 and +.37. Removing the best game gave −.14 at one minute. The
12-way adjusted game interval there was [−3.35, +4.42]. No delay cleared
the economic tests. The [live depth study](../capacity/README.md)
separately checks visible size after publication.

Run `sh research/pairs/replay.sh` from the repository root in the
research environment with the W444, W452 and W461 caches available.
It rebuilds and byte-compares five local reports without network access.
