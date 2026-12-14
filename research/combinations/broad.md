# W91 · Expand to pregame combinations with staggered starts

The first 20 W90 windows contained 60 same-start and 133 other-start
distinct observations. Freeze this extension before scoring. Take the
earliest non-block W90 sampled trade per ticker across both groups,
requiring all games at least 30 minutes from tip at the forecast time and
all scheduled on that Eastern game date. A combination can appear in both
W90 and W91, so treat these as overlapping samples. Use W42 bars where
available. Retrieve missing later-start leg histories up to the decision
only. Require known component identities and opening times. Retain and
report missing observations, nonbinary settlement and conflicts.

For both W90 and W91 compare product, structural support only, W87 tree and
actual transaction. Evaluate price gap for the YES contract regardless of
trade direction. Score squared errors against the actual dollar settlement
for all complete observations. Show a binary-only sensitivity excluding
fractional components and settlement conflicts. Count each combination
once, without size weights. Separate results for repeated players, one-cent
spreads on all legs and the intersection. Report the same breakdown with
one minute of input delay and at most two more minutes of carry. Use only
dependence tables learned as of the forecast. No grading when a single
player has multiple thresholds for the same stat, and count exclusions.

Use 20,000 paired Eastern date resamples for repeated-player samples with
at least 100 combinations over 20 dates, adjusted over eight comparisons
within each study. For both input delays compare tree to product and
actual trade on payout squared error, and tree to product on absolute
price discrepancy, and report mean actual YES price minus payout.
Conclusions about trading require actual available prices, size and costs
and cannot be obtained from these transactions alone.
