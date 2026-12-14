# W207–211 · Does an evolving player role add information?

Exploratory follow-up on reused historical panels. Keep existing live trials
frozen. Use a common, multi-horizon decayed history of numerator and
exposure. Age by event time. Admit updates by outcome release time only.

* W207. Reconstruct W166 conditional mean forecasts at T−15 from the
  existing candidate set. Join five annual player logs only to build
  historical signals after their assumed release. Use 8, 60 and 365 day
  half-lives, keeping identities across seasons. Separate forecast errors
  per appearance from production per minute. Use regularized per-minute
  rates to distinguish shooting opportunities from conversion. Include
  team identity in the short-term role history, allow career history to
  cross teams. Verify earlier forecasts survive later outcome replacement,
  test an additional 48 hours of delay, and match original W166 scores.
* W208. Predict conditional errors of W166 from earlier appearances via
  multi-output ridge updated weekly (penalty 2,000, minimum 5,000).
  Compare current context only, adding personal performance errors, then
  also shot mix, fouls, possession and defensive statistics. Preserve
  W166's covered team expected minutes by redistribution after correction.
  Retain W9 appearance estimates. Compare unconditional minutes MSE and
  conditional five-stat RPS against W166 on W12's 2025 and 2026 seasons.
  Retain W12's prior-season calibration and equal relative weighting.
  Report partial 2027 separately, regulars, bench and news. Use 4,000
  within-season weekly resamples and simultaneous 95% intervals over
  challengers. Require at least 0.1% relative five-stat improvement, an
  upper bound below zero, and improvement in both full seasons to advance.
  Compare the richest model against context and errors alone as well.
* W209. Compare all W208 models against actual one-cent NBA player
  lines available at T−14, T−12 and T−10. Use W167 quotes, W184
  release-only weights toward standalone sports forecasts from midpoint,
  and a separate revision rule that adds the rich minus W166 probability
  change to midpoint, capped at eight cents. Include midpoint and W166
  controls. Stress settlement delay and mutate future settlements. Apply
  W170 one-contract costs and 1/3/5-minute execution, including per-game
  concentration and 20,000 paired game and weekly resamples. Report every
  arm. Require W170's full gate, including a better payout score and
  positive simultaneous lower net bounds at all delays, at every lead.
* W210. Reuse the memory engine for historical NFL snaps on offense and
  defense. Compare the W165 boosted, allocated conditional mean to the
  same models with 14/90/365-day appearance, volume, error and share
  histories. Use both player and player-team keys. Score 2022–25 and
  repeat with 96-hour releases instead of 48 hours. Require a reduction
  in MSE with simultaneous weekly intervals below zero for both units
  and favorable changes each year.
* W211. For a mechanistic check, keep W166 context and error features,
  and separate historical attempt volume from shooting conversion in
  the NBA model. Compare both restricted alternatives with the complete
  model and W166. Report attempts and made threes as well as aggregate
  scores. This is a diagnostic experiment, excluded from promotion.

Precomputed upstream forecasts stay fixed in the release perturbations.
Archive publication times can be optimistic versus actual receipt times.
