# W77–80 · Does a player's other contract help price this one?

Exploratory, using the inspected W25 panel. Fixed before fitting the new
models. All prices are archived snapshots. Execution is simulated.

## W77 · Exact support and same-player vectors

Group the 6,466 W25 one-cent quotes by game and player at T−30. At most one
threshold per stat. Starting with W24 individual count forecasts, enumerate
all binary threshold outcomes for points, rebounds, assists, made threes and
PRA, retaining only those consistent with integer counts, points ≥3×threes
and PRA exactly the sum. Absent thresholds impose no restrictions. Compare
independence, independence conditioned on feasible outcomes, and a tree
of W72–73 pair probabilities on points–threes and the three component–PRA
edges, also conditioned on feasibility. The tree uses only available
edges. Equally weight player-games with at least two graded stats.
Compare joint log loss of tree and feasible product to independence and
tree to feasible product. Check marginal drift, mass removed and empty
outcomes. No use of the current prices except to define eligible thresholds.

## W78 · Hold out a price

For each target of a player, reweight W77 feasible and tree probabilities
using only other observed single-stat midpoints. Solve a soft exponential
tilt with quadratic penalty 0.01 on dual parameters. Singletons keep W24.
Compare both against unmodified W24 at all graded quotes and on the paired
subset. Four Brier comparisons. Change target prices directly and require
forecast invariance. Check calibration separately by stat and archive.

## W79 · Autoregressive residual correction

Fit a ridge update (penalty 10, raw probability units, no intercept) to
the error of midpoint at released appearances. Predict after each group
of simultaneous releases. Input control is W24 minus midpoint, plus
interactions with statistic. Challenger adds the tree implied change from
W24 and its interactions with statistic. Cap shifts at eight percentage
points and keep predictions within [.01,.99]. Train chronologically across
the two archives. Compare the challenger with midpoint, the matched control
and W17. Also test an incremental update on W17 using only the extra tree
features with the same penalty and cap. Compare against W17 and midpoint.
Five simultaneous Brier comparisons. Check 48-hour added feedback lag and
change later labels with all upstream forecasts fixed.

## W80 · Movement and execution

Use the same new features to predict changes in a two-sided midpoint at
one, three and five minutes. Model each horizon separately via the same
ridge update on released observations (release an additional minute after
the target bar). Compare the linked model against zero change and the
control at each horizon. Six simultaneous squared-error comparisons. No
filling missing targets.

For both W79 challengers retain all opportunities including nonappearances,
use the W14 fee and execution code, original limits and one contract per
signal. Report both fee precisions, every delay and all five measurement
rules. Require positive simultaneous lower bounds for worst observed
execution at every delay for cent rounding and improvement versus midpoint
on outcome Brier before any further market test. Also report how many
signals survive the positive volume check. No assertion of real fills.

For all studies use 20,000 paired game and week resamples separately
within the two archives and Bonferroni intervals per named family. Treat
W80 execution as one family of 60. No pooling across trading delays.
