# W139–140 · Tight at the next observation

W128 found better midpoint predictions on books that widened and worse
predictions on books that stayed narrow. Both use future information.
Keep every W102 issue and use only W126 features at prediction time.
Fit the same ridge to exact tight future prices only. Release the label
at minute six. Compare against initial price and W126's all-width fit
for tight observations, reporting exact count and unconditioned loss
where a missing or wide book contributes zero gain. This estimates
prediction accuracy conditional on a usable book at the horizon.
Never use that condition to decide whether to bid.

W139. Separately predict whether the book will be tight and observed at
minute five from W129's YES path excluding the sports split. Count missing
as false. Compare the recent model to static and global. Score the two
price and two availability comparisons with simultaneous date intervals
over four tests. Test for leakage by altering all late future books.

W140. Use directions from W103 sports, W126 full and W139 tight for
all nonzero shifts. Require no future eligibility at entry. Use the W118
100-contract queue with fixed one- and three-minute delays, and the W136
passive exit at minute 25 as a secondary diagnostic. Compare W139 held
net with zero and each of the two other held policies at both delays
(six contrasts). Also report W116 projected round-trip hurdles. Same
20,000 date resamples as W118. No tuning or promotion on this sample.
