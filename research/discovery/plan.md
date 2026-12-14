# W410–419 · What does the next price learn at halftime?

December 14, 2026. W347 observed that some surviving one-cent quotes
move toward our model. W355 found improved payout probabilities on
wider quotes but only 97 one-cent earlier contracts. Those calendars
and scores are known. Freeze this historical follow-up before new fits.
The question is incremental predictability beyond public prices.
No orders, new data requests, service changes or strategy promotion.

* W410. Keep all exact simultaneous two-sided halftime lines in W353
  and W343. Use separate seasons in temporal order. Earlier season
  starts cold. Recent starts with the earlier released history.
  Also check recent cold and the original W357 comparable subset
  without refitting. Report records, player-games and games. Do not
  preselect players by their final box or use future visibility to
  pick a threshold. Freeze features on the exact decision minute.
* W411. Compare the exact one, three and five minute midpoint with
  the current one. The primary target is the observed change when
  a two-sided quote is present before the first reported Q3 play
  and zero otherwise. This scores useful observable movement including
  missing markets. Also report conditional on available targets,
  tight again, any volume at endpoint and unresolved lines between
  25 and 75 cents at origin. Assess initial one-cent and all widths
  separately. Five minutes and recent one-cent lines are primary.
* W412. Include two signed conservative targets. First, only movement
  beyond both spreads, equivalent to buying at the first ask and
  selling at the subsequent bid with perfect access. Second, also
  deduct both modeled single-unit W345 fees. If neither direction
  clears costs or later prices are missing set the target to zero.
  No interpretation of these hindsight measures as trades. Predict
  each separately and report the frequency of nonzero events.
* W413. Predict using fixed ridge corrections with penalty 1000 on
  standardized features, intercept, variance floor 1e-6, cap 8 cents.
  Refit at every distinct cutoff using complete feedback released
  one minute after its endpoint, including zeros. A single global fit
  per target and feature set with separate tight and wide interactions.
  Check robustness to delaying all feedback 48 hours. Previous prices
  at exact lags 1–3, width, recent volume, movement, gaps, price
  curvature, statistic and missing flags form the own-price model.
  Ladder adds neighboring strikes and other simultaneous changes for
  the same athlete, plus relative activity. Use the same inputs to
  augment with the half-rate or role discrepancy, signed, clipped to
  .25, with statistic, direction, activity and price interactions.
  No fitted sports labels used in this stage. Compare to a zero change.
* W414. For each target compare own versus zero, ladder versus own,
  role versus zero, ladder and half rate. Compute paired squared
  losses and simultaneous 95% intervals by game and Monday UTC week,
  20,000 draws with correction over five contrasts and three horizons
  within each target and origin pool. Require both intervals below
  zero, both chronological halves, delayed feedback and removal of the
  most influential game for the main claim. Require same sign in cold
  recent fit. Report breadth, directional hits excluding flat outcomes,
  no-change and prior comparisons including earlier panel. Perturb
  future bars and feedback. Do not infer a second-season confirmation
  from a small earlier tight sample.
* W415–416. On the primary five-minute forecasts separately compare
  payout Brier and log loss against midpoint and against W345 quarter.
  To isolate near-term movement from payout information, evaluate the
  Brier gain of a quarter correction as a sum of a next-move term,
  an outcome-after-move term and the negative squared correction.
  Keep unobserved movements zero. Show descriptive breakdowns for
  active prices, quiet, central, all tight and one near-even line
  per player. This is an identity, not a causal decomposition.
* W417–419. Capture price direction, paper entry costs, fees and
  adverse selection under delays. For the five-minute midpoint
  forecasts, require projected two-sided round trip after both
  rounded fees at least one cent using initial width for projected
  exit. Also check locked W345 quarter signals for holding to payout.
  No side switch. Keep all signals and largest predicted surplus per
  player. Entry at exact one or three minutes requires same or better
  ask with volume before Q3. Exit at five minutes only if both sides
  and volume are present before Q3. Hold unclosed contracts to official
  payout. Show delayed and limit prices, removing best game and
  matched entry to payout alone. No matched order is proof of access.
