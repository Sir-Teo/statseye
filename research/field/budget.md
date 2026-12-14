# W334–337 · Can the offense wait out the clock?

Follow-up after seeing W323–333. The final two minutes have a large
transfer effect. Test against stronger score controls, the public model
and the prior field model with identical current information. Reuse the
NFL and college primary samples, now at two game minutes in both. These
are exploratory extensions on previously evaluated games.

* Read each team's remaining timeouts from the preceding row. Compute
  a proxy for time the offense could consume before fourth down using
  40 seconds times max(4 minus down minus defense timeouts, 0). Compare
  that to the clock only inside the final 120 seconds, with hard and
  soft thresholds and interactions with holding a lead. It is a feature,
  never a guaranteed win. Compare a version with the extra features
  and an identical model with them disabled.
* Control for flexible score effects. Use signed deficit bands of 1–2,
  3, 4–6, 7, 8 and 9+ with late-clock indicators for 120, 60 and 30
  seconds. Cross possession with those bands, territory, late clock,
  conversion difficulty and a tie indicator. Fit the full model with
  rolling team strength, then with pregame spread where available
  (otherwise fall back to rolling strength). Keep archived spreads
  and published forecasts separate from sports-only arms.
* Use the W324 game weighting, clock grid and penalty. Lock NFL
  coefficients before August 2024 and apply unchanged to 2024–26 NFL
  games and all three college seasons. Use local rolling ratings in
  each sport and calendar. Separately fit annual college coefficients
  from earlier college seasons. No outcome-based selection.
* Score all and one-score games. Test budget vs no-budget, full vs
  original, full vs flexible score, spread vs full, and spread vs
  published spread-aware probability in a paired family per competition
  and training origin. Also grade no-budget vs original. Require both
  metrics to improve across seasons and pass both simultaneous intervals
  for any comparative claim. Inspect changes in calibration near
  predicted certainties and after dropping the most influential week.
  Publish a reproducible CPU-only frozen scenario model. No order test
  or deployment for this follow-up.
