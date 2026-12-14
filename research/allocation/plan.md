# W157–160 · Who absorbs a late change in expected playing time?

Historical diagnostics on inspected seasons. W12 provides conditional
means, W9 gives probabilities, W15 supplies the lagged team benchmark
and player value model. Use pregame candidates, never the final roster.
W9 already checked that box histories do not change within the lead
window. Reuse T−30 inputs and vary only explicitly released reports.
Reproduce participation using the frozen previous-season classifiers
where W9 lacks earlier lead archives. Score seasons ending 2025 and
2026 separately and together. Report partial 2027 separately. Historical
reports are available on publication, with no network lag.

## W157 · Expected team minutes at T−30

Hold appearance chances fixed. Compare W12 with proportional, equal
and flexible corrections toward 240 expected minutes. For the last
rule each conditional minute change is proportional to flexibility
0.25 + 4 z (1−z), z = predicted minutes / 48. Cap each conditional
duration at 48. Test a fourth rule targeting predicted minutes covered
by the named players. Regress total observed minutes on pregame team
size, opportunities, role history, probability and exposure aggregates.
Use an expanding standardized ridge with penalty 200, minimum 500
teams and weekly UTC freeze. Clip predicted covered minutes to 180–245
and available capacity. Repeat with 48 additional hours of release lag.
Unknown players and overtime both affect the target. The cap is a
model assumption. Never learn roster completeness from a current box.

Primary is squared error on all players including zeros, four paired
comparisons against W12. Show total squared error by team, conditional
minutes error, absolute errors, high-minute roles (at least 25 projected
conditional minutes) and W11 teammate news separately.

## W158 · Updating after the initial projection

At T−15 and T−5 compare frozen T−30 expectations, W9 participation
updates alone, updates plus redistribution preserving the original
projected total, and updates plus the learned covered total. Include
the unchanged W157 learned projection with the old participation
as control. Six primary tests on individual squared error. Compare
updating chances to frozen, preserving total to updating chances,
and updated learned to unchanged learned for each horizon. Show
conditional playing-time error, teammate changes (same reported
status and at least ten changed expected teammate minutes), own
status changes and no changes separately. Repeat with a publication
lag proxy at T−15 using T−30, and at T−5 using T−15. Distinguish
published news from input refreshes. Perturb unreleased outcomes.

## W159 · Count distributions

Propagate conditional minute changes to W12 points, assists, rebounds,
made threes and PRA by retaining half of the estimated per-minute
effect, using a floor of eight baseline minutes. Lower and upper
bounds 0.5 and 1.5 on the resulting multiplier. Use W12's annual
distribution calibration and keep the same players. Compare three
adjustments to the unchanged W12 score, covered minutes at T−30,
preserving initial minutes at T−15 and T−5. Primary equal-stat relative
ranked probability score among players with positive minutes. Require
at least 0.1% lower error with adjusted upper bound negative and both
seasons improved for a new count model candidate. Also show points
and attempts including nonparticipants.

## W160 · Game forecasts

Reuse W15's weekly plus-minus and prior spread fits. Reproduce W15 full
and compare at T−15 and T−5 using later probabilities with proportional
normalization, then with the flexible rule preserving the original total.
Normalize weights to five per team for game ratings. Keep W15's T−30
release cutoff across arms for player ratings, histories and game
labels. Only availability probabilities update. Primary win Brier
compared to W15 full (four tests), same 13-point scale. Report log
loss, spread and margin MAE, and changed games. No contemporary price
inputs or profit claims. Use paired W12 resampling of game weeks
within seasons, 4,000 draws and simultaneous intervals per primary family.
