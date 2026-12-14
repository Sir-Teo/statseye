# W388–396 · A shared model for chances and conversions

December 14, 2026. Frozen before extracting the paired targets. The
archives were used for other research. This is a development test.
Can a shared model distribute successful attempts realistically while
keeping the original forecast for the number of chances?

* NBA. W354 earlier and W342 recent calendars. All eligible first-half
  players, including nonreturns. Use the archived ESPN suffix after
  the Q2 marker for three-point shooting plays by the scorer and
  conversions on those plays. Keep source disagreements and separately
  score credited first-half makes plus the predicted remaining makes
  against the W339 official final count and W340 role model.
* NFL. Repeat W351's 2010–19 fit and 2020–26 test. Count the second
  half including overtime. Opportunities are nflverse pass_attempt
  flags (includes sacks), conversions are complete_pass flags. Check
  agreement with W351. Use W351 ordering for the reversed quarter.
* Soccer. Five W1 leagues from 2019–20 through 2025–26. Predict each
  team 30 minutes before scheduled start. Fit through 2022–23, test
  the last three seasons. Targets are shots and shots on target.
  Drop and report absent or inconsistent paired match records. No odds.
* For all panels fit W340 fixed partitions for remaining chances and
  remaining successes separately. Weekly distribution updates using
  only labels released by Monday UTC. Use 12-hour delay from scheduled
  start and repeat at 60 hours. Retain zero counts, add .001 uniform
  mass. Predeclare grids 0–31 NBA, 0–63 NFL and soccer. Abort if exceeded.
  Use W340 role inputs for NBA, W351 context plus first-half attempts
  for NFL, home flag and league for soccer. Add the most recent 15
  released records per player or team, plus opponent history in
  soccer. Include season transitions. Also track its conversion rate
  with 100 pseudo-attempts at the sport-wide released rate.
* Predict converted successes given chances with a binomial model,
  primary rate the shrunk history above. Alternatives are pooled rate,
  beta-binomial with concentration 40 and the ratio of the two direct
  forecast means clipped to [.01,.99]. Compare to separate empirical
  forecasts and W-compatible balanced_subset with reserve .001 and
  unweighted allocation, on identical chance distributions. Test an
  equal mixture of the primary and balanced model. The primary model
  uses no actual second-half workload at inference.
* Evaluate joint log loss and marginal success RPS and log loss.
  Compare all five paired constructions with independent forecasts
  and with balanced allocation. Also compare balanced to independent.
  Report impossible mass and conditional RPS given the realized number
  of chances as an information diagnostic. No selection on opportunities.
  Show test halves and delayed feedback. Alter unreleased outcomes and
  check all earlier predictions remain unchanged.
* Require improvements in both chronological halves with simultaneous
  game and week intervals below zero on each panel to recommend a joint
  model. Separately apply this test to both marginal losses for a general
  improvement in success counts. Use 20,000 paired resamples, Bonferroni
  within metric and panel. No adoption, market changes or live updates.
