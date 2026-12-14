# W250–254 · Partial pooling and small leagues

December 14, 2026. Exploratory on W246–249 data. Freeze this design
before acquiring December 11–13 total candles. NBA and NFL scores on
the 13th and earlier studies on nearby markets have already been seen.

- W250. Incremental hierarchical ridge on the W246 linked features.
  Separate means and scales per league. Minimize total squared error,
  plus 500 times squared local slopes, plus 1500 times squared
  deviations from a common vector and 500 times squared common slopes.
  Compare sharing all slopes and just six signed movement terms
  (own and neighbor changes at 1/5/10 min). Include controls with
  identical extra penalties but no information from other sports.
  Validate against direct refits. Use all three sports at once.
- W251. Replay against W246 local, own, carry and complete pooling.
  Keep the same weekly clock, 12 hour embargo and five-cent cap.
  Repeat with the target sport limited to one in ten training games
  by SHA-256 of league and event ID, using all other sports. Never
  thin the test set. Report counts, exact and one-cent subsets and
  game-balanced scores. Change unreleased labels and check earlier
  forecasts. Compare with 20,000 paired game and week resamples,
  simultaneous within sport, subset, history budget and delay.
  Require improvement over local, corresponding penalty control and
  carry for each league and delay before preferring sharing.
- W252. Freeze a single full and limited-history fit per target at
  December 11 18:00 UTC. No later labels, standardization or tuning.
  Verify every forecast from the exported coefficients against replay.
- W253. Acquire December 11–13 Eastern NBA, NFL and NHL total lines,
  verify identities and all payouts against separate scores. Apply
  the W252 models at both lags. Report every method and game-level
  uncertainty. These are additional historical dates, too few weeks
  for a second weekly test. Compare exact prefix and batch features.
- W254. Measure settlement Brier separately and apply W247 execution
  to both sharing variants. Include movement, observed decisions,
  missing outcomes and simulated costs. No trading or live changes.
