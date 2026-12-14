# W245–247 · Transfer between sports

* W245. Use all NBA totals in W239 and all NFL games in the same
  metadata window, October 20 through December 10 Eastern, aligned
  to the pinned nflverse schedule. Verify finalized payouts, game
  identity and full-game over thresholds. Report exclusions.
* W246. Predict the midpoint five minutes later at T−75 to T−10 every
  five minutes using either current or one-minute delayed inputs.
  Use two-sided quotes carried at most two minutes with immediate
  clears. Score all, one-cent or tighter, and exact target subsets.
  Hold the same parameters in both sports. Use W39 incremental weekly
  ridge 500, five-cent cap, labels admitted 12 hours after scheduled
  start, two weeks initial history for both. Use own history (lead,
  price, width, age, changes at 1/5/10 minutes and missing flags) and
  linked (add W39 nearest interpolation gap, missingness, distances
  in local grid steps, ordering conflicts and average movements on
  other lines, interacted with stale and wider than one cent).
  Compare local linked, other sport only and pooled linked against
  carry and local own. No league ID, team, actual score, or raw point
  level. Include fixed 10% interpolation and pooled vs local. Use
  paired simultaneous game and week intervals within each sport,
  input delay and subset. Require upper bounds below zero against
  both controls in both sports and delays on all lines for a general
  price discovery result. Report settlement separately.
* W247. Mutate future observations across both sports and require earlier
  inputs and predictions unchanged. For each linked fit apply W39
  original-limit, earliest one per game, 1/3 minute exact and volume
  scenarios separately, with mark, exit and settlement results.
  This tests market dynamics. Any profitable rule requires fresh
  forward evaluation including actual execution.
