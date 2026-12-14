# Frozen implementation choices

The data preview included missing wall times in earlier seasons and
20 fourth-quarter down rows with timeouts in 2025. Use only the ordered
stream of states with down 1–4 and positive Q4 time, including those
timeouts. Do not use same-row timeout counts. Add the last available
home minus away timeout count from the preceding row in file order,
zero on missing or first. Never filter on what the play became. Preserve
fractional time stamps and ordinary down stream order. Allow 75–300
minutes from scheduled kickoff. Stop that stream at its first missing
timestamp for wall-time replay only. Use a known subsequent valid Q4
down as an ex-post veto on late order matches, never for choosing
decisions. No substitution for missing contracts, date discrepancies
or unpriced games. Use identical play features for game-time and
wall-time predictions. Score ties with a target of 0.5 and fractional
cross-entropy. In execution drop tied games and report coverage.

Time normalization maps 900 football seconds to 120 basketball
seconds and divides NFL point differentials by two. Use W313 signed
features and flip possession to the previous-offense convention.
Fit local score-only and context with this same transform. For context
use a rolling strength rating derived only from released scores, halved
between seasons, with two points at home, a 6% update based on residual
margin clipped to ±28 for each participant, and no home effect on neutral
sites. Anchor preseason transfers to the W313 NBA fit on released NBA
games as of September 1, 2024 UTC. Only compare those predictions on
NFL fixtures after that cutoff. Compare local context with the same
fourth-quarter NFL model extended by the following features.

* Relative territory centered at midfield and interactions with time,
  goal-line and field-goal range, down, log distance and late critical
  score differences. Flag three, seven, eight and larger leads and
  possession while leading. Add previous timeout difference, interactions
  with the final two minutes, and receding home and strength terms.
  Features change sign on reflection.
* For the spread sensitivity substitute home spread for prior rating.
  This archive cannot certify spread availability. No archived spread
  inputs enter primary signals. Compare archived nflfastR models only as
  diagnostics. For a nonparametric reference, use a second model with
  mirrored inputs, 100 iterations of histogram boosting, learning rate
  .06, 15 leaves, 40 minimum rows and L2 of 2, refitted each season.
  No within-season training on this reference.
* Logistic fits pool first states for 900/600/450/300/180/120/60/30
  seconds, collapse repeated rows and give each game weight one.
  Ridge penalty 2. Refit each Monday UTC using feedback available
  12 hours after kickoff. Repeat with 60 hours. Verify no use of future
  outcomes or same-play outcomes. Compare against the principal local
  score/clock control, context, football extensions and published
  benchmarks. Independently score one-score games (absolute lead ≤8)
  as a diagnostic. For the market test use the extended independent fit.
