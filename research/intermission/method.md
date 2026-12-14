# W340–346 · Models and grading

Frozen after counting first-half participation and examining schema
and support ranges. No player probabilities or market results graded
yet. Retain W24 support and its pregame mass. Reconstruct the first
half before inferring a distribution over the remaining count,
including overtime and possible revisions to credited stats.

* Half rate. Independently retain each event of a W24 draw at 50%
  probability and add the observed total. This uses half the prior
  mean for the remainder. Double current production as a mean only.
* Bayes. Condition a W24 full-game draw on observing the actual
  first-half count under a binomial 50% exposure approximation.
* History. Learn the distribution of remaining count using W24 mean,
  standard deviation, W12 projected minutes and the observed count.
* Role. Add first-half and quarter minutes, estimated quarter opening
  and closing presence, activity, fouls, field and free throw attempts,
  attempted threes, lead, pace proxy from combined team points and
  other counts. Include a version with role and game context but no
  attempts or other counts to isolate incremental value.
* Fit 48 ExtraTrees partitions per target and information set on
  eligible 2025–26 games, using squared error on remaining count,
  at least 80 rows per leaf, 70% features, seed 338. Hold partitions
  fixed and update leaf distributions every Monday UTC using all
  released games. Learn negative residuals rather than repairing them.
  For forests shrink 10% toward half rate. Mix every updated count
  law with 0.1% W24 and one part per million uniform for corrections.
  Collapse mass outside the fixed range into boundary counts.
* Compare full-game ranked probability score and log loss and report
  mean absolute error. Primary is role versus half rate. Also test
  versus history, Bayes and pregame, and the intermediate version
  against history and role. Average relative RPS or absolute log
  differences across the five stats. Report per stat, time splits,
  weekly and game intervals. Require both simultaneous intervals
  below zero, improvement in both halves of the sample and at least
  four of five stat point improvements before recommending a sports
  change. Repeat role with 48 additional hours of label delay.

Use the exact decision minute's two-sided prices. Freeze clock checks
before scoring. Match by event, NBA ID, statistic and integer strike.
Use official contract payout including fractions, conditional athletic
outcomes separately. For each player and stat keep all qualifying lines,
then repeat with just the midpoint nearest half and the qualifying
strike closest to the W24 median probability, breaking ties by ticker.
Primary all one-cent lines. Test midpoint against standalone W24,
half rate, Bayes, history and role, quarter and full role revisions,
and role against half rate. Require favorable Brier and fractional
log loss in both chronological halves and clear game and week intervals.
Use the first four UTC weeks versus the last four for all time splits.

Economic analysis uses W170 fees and exact 1/3/5-minute endpoints.
Never sum overlapping delay scenarios. Report all signals and select
one per player-game by highest predicted net then ticker. For promotion
require both selections and every delay to pass all price assumptions,
including positive net without the highest-net game. Require positive
lower game and week net intervals on the one-player close test.
Require at least one unit of volume and a reported third quarter strictly
later than the match. These are stress tests of archived quotes. They
cannot certify that trades would have filled.
