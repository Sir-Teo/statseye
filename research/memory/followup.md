# W212–214 · What survives a stronger comparison?

These tests follow inspection of W207–211. They are exploratory and
retain the original thresholds. No crossing of the original screen
will be inferred retroactively.

* W212. Personalize the per-minute prior. For each earlier appearance
  retain total minutes and contributions for points, rebounds, assists,
  threes, PRA, attempts, and possessions. For the current pregame
  forecast, ask how much each historical rate would shift the stat at
  today's projected minutes. Shrink toward the current forecast by
  120 minutes. Repeat for minutes per appearance with five appearances
  of shrinkage. Use the W207 half-lives on player identities. Compare
  this signal added to W208 full, then add the analogous player-team
  history, then interact the latter design with projected minutes.
  Retain W208's data, fit, evaluation and thresholds, including the
  delayed update and future mutation checks on the richest design.
  Require the original screen against W166 and improvement with adjusted
  bounds below zero over W208 full for any recommendation.
* W213. Pass W166 and W208 minutes and the richest W212 forecasts
  through W160's player impact model. Hold out the same seasons and
  retain uncovered games. Check W160 update15 parity and compare
  winner Brier, log loss and margin MAE, with simultaneous weekly
  intervals for Brier against the same-time W160 and W166 controls.
  These are T−15 decisions even though W160 fits team effects with
  a conservative T−30 history cutoff.
* W214. On the same W210 NFL panels isolate the player-only and
  player-team-only histories. Compare both and a fixed 50/50 average
  of the original and full forecast to W165. Fit the original tree
  settings. Require simultaneous weekly upper bounds below zero over
  twelve comparisons (two units, two release times, three alternatives)
  and improvements in all four years for all four panels. Report the
  full comparisons even for unsuccessful candidates.
