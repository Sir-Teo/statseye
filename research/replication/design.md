# W353–358 · Prior-season halftime replication

December 14, 2026. All forecasts and tests below are fixed before
requesting any historical player prices during the break. The W338
sample suggested the quarter revision. The new prices concern games
in the earlier training season. Those games have known outcomes and
pregame markets used in other studies. Treat this as retrospective
replication. Never use a later season for training.

* W353. Reuse W3's original shuffled universe of 14,212 preselected
  contracts, one per player, game and statistic. Take every W339
  eligible first-half participant on or after Monday January 5, 2026
  UTC through the end of the 2025–26 regular season. Join on game,
  player ID and identical pregame timestamp. No pregame price
  requirement. Use W338 time and clock checks, no imputation. Cache
  the public historical candles from −3 to +5 minutes and verify
  every ticker. No partial evaluation.
* W354. Fit W340 on W339 rows whose 12-hour releases plus a further
  two days preceded January 5 UTC. Keep partitions fixed and update
  histograms weekly from results available by Monday at 12 hours or,
  for the sensitivity, 60 hours from scheduled tip. Keep W24 mass
  from the corresponding historical fold. Perturb pending results.
  Report RPS and exact log loss for all five counts, on all eligible
  players. Compare role versus half, history, minutes and Bayes, and
  delayed role versus half. Primary role versus half. Require negative
  differences with simultaneous game and week intervals below zero,
  improvement on four or more stats and each chronological half.
* W355. Use payout as recorded in pinned historical metadata. Report
  stat outcomes separately. Primary test unchanged quarter revision
  toward role versus midpoint on exact simultaneous prices at most
  one cent wide. Compare also against quarter revisions toward half
  and minutes, and report full revision versus midpoint. Secondary
  all two-sided. Require improvements on Brier and log loss, in both
  halves of calendar weeks, with both game and week intervals below
  zero. No tuning. Repeat at most one strike per player-game, nearest
  to a 50% midpoint then ticker. Check sensitivity to active volume.
* W356. Same W345 one-cent minimum predicted net after fees. Require
  identical or better offers at the exact one, three or five minute
  mark with volume of at least one before reported Q3. Keep all and
  highest per player-game. Score original limit, delayed close and
  worst in-limit minute, with and without most profitable game. Use
  the original promotion gate. Do not infer fills.
* W357. Compare to development on the same four statistics with a
  single contract per player and statistic nearest its W24 pregame
  mean minus the half-unit line. Select before looking at prices.
  Separate change in universe from change in season. No pooling to
  rescue a failed result.
* W358. Publish all results, coverage, gaps and failures. Require a
  separate prospective confirmation before adoption. Twenty thousand
  resamples by game and separately by Monday UTC week, simultaneous
  within loss and comparison family. No orders or service changes.
