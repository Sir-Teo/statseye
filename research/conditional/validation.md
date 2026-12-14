# W183–186 · Which part of the improvement is real?

W180's 90% midpoint and 10% normal projection improved mean payout
error at each cutoff. The T−14 week interval crossed zero. It gave
no one-cent surplus after fees. Follow-ups reuse those outcomes.

## W183 · Transfer and alternate observation clocks

Run the 10% blend at T−30 using W42 quotes, and on the W3
prior-season data at T−30 (all tight decisions, then W3's original
post-initialization subset). Use the same W24 marginals and W72
rank surfaces. At most one W3 strike per stat, no PRA. Treat that
sample as a sparse transfer check of cross-stat inference. Report
available context coverage. Never combine or treat the multiple leads
as independent. Compare fixed 10% blends using each of W24, normal
siblings, normal cross and normal all to midpoint and normal all to
each other blend. Report payout error for finalized contracts, number
of missing settlements and conditional appearance error separately.

## W184 · Adaptive weights and opportunity size

At each W167 lead compare the four fixed blends in W183 and two
adaptive blends on all one-cent contracts. Estimate the weight of
the normal all signal using earlier released payout errors. Minimize
squared error plus 2 times squared deviation from 0.10, bounded
to [0,1]. Update either globally or separately by statistic. Repeat
with 48 hours of additional release delay and perturb future labels.
Report weights and use the W181 cost gate for all six forecasts.
Separately inspect both halves by unique issue time, one vote per
player-game and strongest disagreement per game, excluding fractional
payouts, fully fresh quotes, plus moves after one minute of input
lag (keep decision quote, use previous minute for related quotes).
No hyperparameter selection.

## W185–186 · Recover a player's whole distribution

Use W24 prior distributions and the normal projection at T−14.
Fit location and scale shifts for each statistic from all usable
quotes on this player's game, same stat only and other stats only.
Map each prior survival S through Phi((1 + scale) Phi^-1(S) +
location) using the normal kernel linearization. Clip scale to ±0.5
and location to ±2, preserve exact support boundaries, mix back
5% original mass for extreme tails. Check normalization and feasibility.
Do not include the target statistic's prices, widths or ages in the
cross-stat variant. Masking happens after the question set is fixed.

Score all five statistics on every positive-minute candidate in the
partial evaluation season. Unquoted players keep W24. Compare to W24
on equally weighted relative RPS and separately on mean exact log
loss. Include all versus same-only. Evaluate whether other markets
improve our forecast for a statistic that lacks an eligible quote,
per-stat averages and incremental coverage. Repeat the scored
comparisons when using the T−30 quotes or only quotes that updated
in the decision minute. Verify held-out statistic invariance.

Use 20,000 paired game and week resamples with simultaneous bounds
within each primary family. All inspections are historical. The
earlier season was already used in W3, W24 and W77. No live change.
