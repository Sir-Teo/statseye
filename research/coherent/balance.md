# W196 · Preserve the made-threes marginal

W193 improved four-count log loss but degraded the threes marginal.
Compare the original W72 conditional restricted to legal values
with a maximum-entropy table on the same support retaining both
marginals where possible. Cap each subset survival by 99.9% of
available total survival. This leaves room for every legal outcome
where the original masses are positive. Record any change to
the threes marginal. For three made threes the minimum score is nine.
Allocate the highest required counts first in proportion to remaining
point mass in eligible rows. As an alternative, prefer larger point
values for each assignment using weights (1 + points), clipping row
allocations at remaining capacity. Use a smooth fractional allocation
with odds proportional to these weights, solving for each column sum.
Compare both to W193 constrained, to each other and the original
standalone marginal. Report pair log loss, threes RPS and exact loss.
Retain both seasons with no market context and the recent T−14
component information. For each metric use 20,000 paired draws by
game and week, simultaneous across the comparisons. No tuning on the
results. These are follow-ups on the same sample.
