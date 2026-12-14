# W92–93 · Remove the hand-selected edges

These are exploratory tests on the previously inspected W87 player-games.
Freeze before fitting and separately from the W90–91 transaction comparison.

## W92

Build a complete graph of the available statistics for one player.
Use the same marginal prices and as-of W72 rank estimates for all pairs.
Compare W87 against each of two alternatives on the same feasible states.

* Use the Chow–Liu maximum mutual information spanning tree with a stable
  index tie break. Then condition on physical feasibility.
* Start at the legal product and fit a soft pairwise exponential family
  targeting the prices and all centered pair moments. Penalize the dual
  squared coefficients by half times .001 (single questions) and .01
  (pairs). Conflicting inputs are allowed, impossible states stay zero.

Measure probability drift and full-vector log loss. Also report results on
the W87 subgroup outside W25. The latter is a diagnostic only.

## W93

Combine the product conditioned on feasibility, W87 tree, learned tree
and moment model with equal initial weight and cumulative exponential
weights on previously released vector log losses. Use a fixed learning
rate of .05 per player-game. Issue all equal-time vectors together before
adding any of their labels. Test with 48 hours of extra lag and corrupt
unreleased labels without changing the base forecasts. Compare the
mixture to W87 and the fixed uniform mixture. Use 20,000 paired game and
week resamples for the four W92–93 contrasts together. No deployment
based solely on these scores.
