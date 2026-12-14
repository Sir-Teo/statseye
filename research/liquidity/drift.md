# W125–127 · Is the W103 result explained by a missing intercept?

W116 showed that YES midpoints tended to fall even when a frozen
forecast expected them to rise. W103 omitted the intercept. Test this
after inspection, on the same data. All movements are measured in YES
orientation. Fit on exact labels at issue plus six minutes. Same ridge
10, .08 cap, same block replay and timing controls as W103.

W125. Compare W103 price and sports to a shared rolling average move
(shrink with 100 zero observations), then add intercept and per-stat
intercepts to the two W103 arms. Use four contrasts, sports vs mean,
price with intercept vs price, sports with intercept vs sports, and the
incremental effect of sports conditional on those intercepts. Test all
and outside W88. Correct across eight contrasts using 20,000 date draws.
Report direction and raw changes separately. Repeat diagnostically with
all W88 player-games removed from fitting and scoring.

W126. Add pre-issue quote and trade activity to a control with W103's
price features, the intercepts and W88 ladder features. Use the last five
known calendar minutes through issue. Use sign of turnover (trade mean
minus mid divided by spread clipped to ±.5, volume weighted), log of
one plus total volume divided by five, fraction of observed minutes,
ten times average absolute adjacent observed midpoint change and signed
distance from .5 times each. Include pooled and stat interactions.
Compare control with activity against control, W24 added to the activity
model against activity and price-plus-sports with intercepts. Eight or
fewer contrasts adjusted across all and outside W88. Diagnostics by stat,
48-hour feedback embargo, missing-as-flat and equal-game loss.

W127. Predict settlement using the issued movement models with no
additional fit. Compare the final W126 model with unchanged, the
activity-only model and W103 sports (all and outside W88, six contrasts).
Test the same three against exact marks on the chronologically later
half with the regression frozen after the median date. Separate
six-contrast family. Do not alter W121 based on these results.
