# W397–400 · Frozen transfer to individual sport

W396 found better joint probabilities on two NBA calendars, NFL and
soccer. Its comparison used the unweighted feasible allocation. Check
the stronger weighted allocation as well. Keep the original method.
Before looking at tennis count results we checked field names and
coverage. The tour files have previously been used for match winners.

* W397. Use the two W1 pinned tour feeds separately. Test break points
  faced and saved by each server. Use all paired complete nonnegative
  counts with saves no larger than opportunities, excluding walkovers.
  Keep retirements with valid counts. Report coverage and skipped rows.
  No rankings, odds, winner indicator, score, match length or slot in
  the source as features. Put players in deterministic outcome-blind
  order. Verify that reversing the source fields for participants and
  their paired stats leaves all rows identical.
* W398. Use W1 times, fit 2025 rows with 60-hour releases before first
  test Monday and score each 2026 row. Release after the greater of
  twelve hours and actual duration, repeat adding two days. Support
  0–63. Static surface one-hot (clay, hard, grass, other) and the
  same own and opponent summaries as soccer. Repeat W391–396 without
  retuning, including future corruption. Primary joint comparison is
  the fixed history rate against feasible unweighted allocation. Never
  pool tours. No expectations of improved marginal accuracy.
* W399. Repeat the primary joint test against W196 weighted allocation
  with one-unit cost on all six panels. Keep empirical frequencies,
  reserve and released histories unchanged. Verify numerical agreement
  with balanced_subset(weighted=True). Also test against the sport
  pooled conversion rate to see how much personal history contributes.
  Include success log loss and RPS. Use the original panel-specific
  chronology, adverse delay and simultaneous game and week tests for
  the additional two comparisons as one family per metric.
* W400. State separately whether the structure, the personalized rate
  and the marginal model each generalize. No changes to the current
  trials or price assumptions. Make a shared CPU forecast usable
  from a precomputed opportunity vector and a released history.
