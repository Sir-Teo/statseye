# W55–58 · How uncertain is this game?

Exploratory studies on previously inspected data. Written before estimating
any of these results. Never select by future volume, closeness, or outcome.
For comparisons use 10,000 paired resamples of whole UTC weeks within season,
or Eastern game dates for the short market panel, with Bonferroni intervals
within each specified family.

## W55 · Independent NBA

Use the pinned W15 T−30 forecast as the point location. Forecast all games
with this input and a recorded outcome. Learn uncertainty autoregressively
from the residual on the forecast that was actually issued. Hold location
fixed across all models. Compare expanding RMS (100 nominal scale priors),
exponentially discounted league RMS (half-life 500 outcomes), a portable
variance model using strength, season progress, rest, and released team
errors, and the same model adding pregame roster, availability, style and
team-feature information. Use expanding standardized ridge (penalty 2000)
on squared error divided by prior league variance, cap targets at nine and
clip the variance multiplier to [0.6, 1.6]. No game result enters before
the reconstructed release time. No current-game closing line or realized
playing time in the predictors. Keep the original 13-point scale as a
diagnostic. No draws in the discrete NBA support.

Primary comparisons are exact margin log loss and ranked probability score
for each learned model against expanding RMS, four intervals, seasons ending
2020–26 together. Show individual seasons and partial 2027 separately.
Report Brier for home wins, margins within 5 and margins of 20 or more,
plus central 80% interval coverage, width and interval score. Check held-out
scale quintiles and change subsequent results and their release times to
test time ordering and delay sensitivity.

## W56 · Transfer

Same portable model and penalty for W21 NFL and five soccer competitions,
with sport-specific nominal scale. No current odds. Keep draws. W21 test
seasons and separate training by competition. Use the same prior-season
absolute-margin multipliers on both arms as in W45. Two metrics times two
sports vs expanding RMS. Show per-league diagnostics separately.

## W57 · Market anchor

Use 355 games in W39 where pregame features are available, giving each game
equal weight. Replace the independent location by the one implied by the
two winner books in home terms. Set the prior scale by W44 at 13 with W44
multipliers. Apply the W55 full model's relative scale (versus expanding
RMS) to this baseline and invert again so the win probability is unchanged.
Compare Brier vs unmodified anchor and available spread midpoints on
all and one-cent-wide books at T−30. Four comparisons. Show exact log loss,
RPS and the W44 entry assumptions at 1/3/5 minutes with and without volume.
Repeat on one-minute older quotes as a sensitivity.

## W58 · What does the market know about dispersion?

Use the W44 369-game archive. Infer one scale per game from spread prices,
holding winner odds fixed. Search 9–19 in 0.25-point steps using W44 weights.
Require three contemporaneously usable quotes and revert to fixed scale
otherwise. Also try 50% shrinkage toward 13. Use no final outcomes
during inversion. Score exact log loss and RPS against W44 winner-only,
four comparisons, and examine near-even and one-cent diagnostics. This is
a distribution study, with no assumption that agreeing with the spread
price used as an input means we can trade profitably against it.
