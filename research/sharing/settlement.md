# W258–260 · Can total-price movement forecast actual scores?

Exploratory, same historical dates, including December 11–13.
One independent run per T−30 and T−10. Select active two-sided
thresholds at most five cents wide at that deadline, W246 carry
rules. Use each game's mean signed midpoint changes versus T−75,
T−15 minutes relative to issue and T−5 minutes relative to issue.
Only compare identical contracts, with missing changes set to zero.
Include an over bias. One target per game, the least squares slope
of actual payout minus midpoint on 4q(1−q), bounded to ±1. This
gives a common shift for the family that is strongest near 50%.

Fit with domain-specific standardized features and symmetric training
pairs to regularize the bias. Penalize slopes at 500 and deviations
at 1500, doubled for mirroring. Compare local, pooled, shared with
constant-feature protection, a fixed continuation of one quarter
of the long change, and unchanged midpoint. Clip the shift to ±8
cents, project onto decreasing survival probabilities. Include
projected midpoint alone. Forecast every deadline from strictly
earlier scheduled results with a 24 hour embargo. Repeat with 72
hours. Use W246 evaluation dates for the main chronological replay
and freeze separately on December 11 at 18 UTC for the later dates.

Report equal-game Brier on all eligible lines and one-cent lines,
paired game and week comparisons to midpoint and per-sport
uncertainty. Perturb hidden labels. W247 paper orders at 1, 3 and
5 minutes, one per game per method and horizon. Require superiority
over midpoint and positive volume-qualified net lower bounds across
delays, plus positive net excluding the best game. Keep horizons
separate. Results on the last 49 games are descriptive only.
