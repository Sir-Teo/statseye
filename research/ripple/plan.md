# W270–274 · Does availability evidence transfer?

Fixed before scoring these downstream models on December 14, 2026.
Exploratory reuse of two previously inspected NBA seasons. Never treat
this as an untouched holdout or change any live observer.

* W270. Replay W262 at T−30, separately with normal reports and the
  simulated missing report. Keep its four arms, including corrections
  on games with no listings. Exclude its warmup from scoring. Estimate
  other teammates' workloads from their last ten appearances, probability
  of playing and recent per-team-game roles. Exclude the target's own
  listing from its conditional forecast. Use a common basketball-only
  individual control with W9 probability. Check perturbations.
* W271. Fit weekly expanding standardized ridge regressions (penalty
  2,000) on released positive-minute games for minutes, points, rebounds,
  assists, threes and PRA, predicting corrections to ten-appearance means.
  Include a no-peer control. Estimate absolute error on appearances
  and squared error including zeros. Attribute the latter to changing
  own participation versus changing the peer model by averaging both
  orders of intervention. Primary targets are minutes and points.
* W272. Use the unadjusted W1 Kalman history of scores and prior prices
  with rest, then learn residuals to released home lines with weekly
  ridge (penalty 200, at least 100 games). Compare no roster and four
  projected roster changes against that anchor. Report line MAE as a
  diagnostic only. Primary game metric is actual winner log loss with
  fixed 13.5 point normal scale. Also measure margin MAE and Brier.
* W273. On the partial season, take positive spreads up to one cent
  at T−30, last two minutes of carry with explicit clears. Match known
  candidates only. Move midpoint by the combined minus W9 conditional
  count forecast in probit units, scaled by fixed SDs 7/3/2.5/1.5/10
  for points/rebounds/assists/threes/PRA, capped at eight cents. Include
  a sports-only correction. Score actual fractional payout MSE. Replay
  W170 paper costs at 1/3/5 minutes, including the volume screen and
  one per game. Require improvement over midpoint and positive lower
  bounds across delays with and without the best game profitable.
* W274. Delay the weekly availability corrections and downstream fits
  by 48 extra hours, keeping upstream histories and W9 unchanged.
  Check that mutating unreleased responses cannot affect earlier fits.
  Keep seasons separate and include only games with candidate histories.
  Compare combined against W9 and sports in each season with paired
  game and week resampling and 95% simultaneous intervals within each
  endpoint family. Demand both upper bounds below zero against both
  controls in both seasons for replication. No pooled rescue.
