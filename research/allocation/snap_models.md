# W165 · NFL workload distributions after the transfer test

W164 improved squared error, but last-game forecasts won on absolute
error. Reuse the same clock and candidate sets. Fit annual histogram
gradient boosting with 64 iterations, 12 leaves and minimum leaf
size 100. Inputs are six lagged counts (missing prior games padded
with −1), last count, exponentially weighted participation, workload
and conditional volume, prior appearances, simple mean, variation,
unit-level expected volume, headcount and participation. Separate
offense and defense. Fit only on earlier seasons with released
outcomes. Forecast expected snaps directly, or use a two-stage
appearance and conditional workload model. Test the second model
with and without proportional allocation to the W164 learned total.
Independently fit a median for absolute error. No position labels
or extra data. Do not reconcile medians as expectations.

Compare the three means with W164 proportional in a six-test family,
and the two medians against last game in a separate two-test family.
Require negative simultaneous upper bounds and improvement every
season. Report Brier and log loss of appearances versus W164
frequency and stress at 96-hour label latency. Descriptive comparisons
on already used seasons only. Reuse W164's future-perturbation check
for the shared feature pipeline and additionally rerun a held season
after modifying its labels in the fitted panel.
