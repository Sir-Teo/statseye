# W323–329 · Testing the last period across sports

December 14, 2026. After the NBA W310–322 work. Inspected 2025 NFL
schema and a dozen sample rows before fixing these choices. No
evaluation results seen. Exploratory, offline, no orders.

* W323. Download nflverse play-by-play parquet for 2010 through the
  available part of 2026. Match the pinned schedule by game and teams,
  through December 10, 2026. Audit final score, ties and missing fields.
  Keep all scheduled games with a final score including postseason.
  The response is home win, ties valued at half. Retain source file
  order within game. Never use current play outcome or play type.
* W324. Use only ordinary down states in Q4 with clock above zero,
  identifiable possession, score and field position. Include all such
  plays regardless of subsequent penalties or attempted play. Select
  the first observation at or below 900, 300 and 120 seconds, separately.
  Primary is 300. Train from earlier seasons and released games only.
  Use 2010–19 warm-up and grade 2020–22, 2023–25 and partial 2026
  separately and overall. Freeze the NFL model specification before
  scoring. Use the same signed logistic structure and odds, score and
  possession comparisons as NBA. Include a separate football-specific
  adapter for down, distance, field position, clock and critical leads.
  Compare transfer of the NBA law after fixed scale conversion, local
  coefficients and an augmented local fit. Keep pregame spread variants
  separate. Compare to archived home_wp and vegas_home_wp only on
  matched states. No assumptions about their training or availability.
* W325. Estimate the value of timing. Use wall-time pre-play states
  with the same strict FeedClock as basketball. At each full minute use
  a five-second lag and maximum age 60 seconds. Keep the first qualifying
  state in each window, independent of book status. Retain flags for
  reversals, missing timestamps and no eligible state. No post-play
  score at the timestamp of a snap. Keep same-minute 0/5/15/30 second
  delay comparisons on jointly available states distinct.
* W326. Acquire 2025 and 2026 NFL winner contracts and public minute
  quotes. Primary is the home contract. Check identities, payouts and
  missing markets. Exclude tied payouts from binary execution only.
  Match the selected minute exactly. Report one-cent lines separately.
  Reuse W314 fixed quarter and full revisions, fee assumptions, one
  contract and delays 1/3/5. Use the W322 range and original-limit
  sensitivity. Veto matches lacking fresh Q4 evidence at the later
  time. Report each sample and delay separately.
* W327. Compare probability accuracy with paired game and week
  bootstrap intervals for Brier and log loss within each primary
  metric family. Require both intervals and consistently favorable
  results across test periods against the local score/clock control
  to claim value from game state. Require the same against midpoint
  and net after removing the best game at every delay and price
  assumption for any market promotion. No selection from secondary
  horizons. No pooling of overlapping decisions.
* W328–329. Check feedback by mutating future outcomes, extend the
  artificial release delay by 48 hours, and verify portability and
  computational cost. Keep the current live systems unchanged.
