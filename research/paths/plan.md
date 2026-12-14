# W289–295 · Are full-game paths useful?

Exploratory NBA replay, December 14, 2026. Fixed before running the
simulation. No live model or order changes.

* W289. Align W199 paired teams, W70 game forecasts, W9 participation
  at T−15, W218 starter estimates, W212 and W280 player projections
  and W284–287 opening estimates refit by season. Reconstruct earlier
  rotation state through the cutoff only. Use the same teams and
  identities for every comparison. Keep 2025–26 and the partial
  2026–27 season separate.
* W290. Simulate independent appearances with explicit unlisted players,
  bounded minute noise and integer budgets, five-player lineups, shared
  pace, two-sided possession scoring, assists, missed shots, rebounds,
  and extra periods until a winner. Weight scorers by their projected
  production per minute. Couple team efficiency to sampled rotation
  strength relative to the pregame projection. Hold the W70 scoring
  environment fixed for a control. Compare W212 with history-only
  opening choices, W280 directed and balanced pair choices, and W280
  without the efficiency adjustment. Score at least 256 paths per game
  with common game seeds and a second independent W280 sample.
* W291. Check clock, roster, score, stat and appearance identities
  throughout. Ensure identical prefixes under extra draws and identical
  games when reordered. Report minutes, points, overtime, possessions,
  win probability and score distributions. Compare with analytic W70
  game winner log loss, margin and total RPS, W202 and W219 unconditional
  player point RPS and W280 minute MSE. Quantify Monte Carlo noise.
* W292. On each Monday UTC learn a bounded blend of analytic and
  simulated probabilities using earlier released residuals on exactly
  matched questions. No fitting on current or pending games. Repeat
  with another 48 hours of delay and mutate unreleased labels.
* W293–294. Use simulations to measure dependence. Combine the W70
  team win and W202 player threshold marginals, preserving both, with
  simulated log odds ratios. Use the threshold closest to the W202
  unconditional median (at least one), for players with W9 appearance
  probability at least .70. Compare independence, raw dependence and
  half log odds on four-cell log loss. Test against a simpler pooled
  correlation learned on released games. Require lower paired 95%
  simultaneous upper bounds by game and week in both seasons against
  both references. No inference of a price for a combination.
* W295. On matched T−14 one-cent point contracts, use the difference
  between simulated conditional tails and W202 at quarter strength
  capped at eight cents, and a full-strength control with the same cap.
  Require improvement over midpoint on payout MSE and positive
  volume-screened paper returns after W170 cost and delay tests at
  1/3/5 minutes, including after removing the best game. Keep separate
  from forecasting accuracy. No execution claim from bars.
