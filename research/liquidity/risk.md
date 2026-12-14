# W141–143 · Which bids are exposed to adverse selection?

After W118 observed negative midpoint moves among fills, positive among
unfilled bids. Exploratory only. Use W118 all, primary 100 ahead,
independently at 1 and 3 minutes. Keep its chosen side and eligibility.
Make the risk forecast at the delayed book before any matched trade.
Observe the result only at minute six. No paid outcomes as features.
Four mutually exclusive states are no fill, filled without exact mark,
filled at a negative net mark after maker cost and filled at a
nonnegative net mark. No mark cannot be presumed a win or loss.

W141. Apply the W129 categorical baseline to this four-way label.
Separate by delay. Compare global against static (side, stat and
delayed bid quintile), then add W129 recent activity measured through
the original issue, then add the sign of the oriented price move
between issue and bid and whether the bid minute saw volume. Use
paired Brier for simulated fill, observed negative fill and adverse
mark conditional on filled and marked. The last uses normalized
probabilities on the two observed states. 18 contrasts per family.
Flip later labels to check no effect on earlier forecasts.

W142. At each issue rank the same eligible set by the final model's
conditional risk, break ties by ticker and split in half, extra item
to the high half. Describe fills, coverage, mark, unfilled moves and
settlement net separately for both groups. Test the lower-risk half
against the high half on net per attempted order and negative mark
frequency given a marked fill at both delays. Four paired date tests.

W143. Stress grouping under five extra seconds of latency and the
through-only queue, keeping the W141 predictions unchanged. Compare
the same diagnostics. Do not treat a profitable subgroup as a
validated policy. Resample 20,000 times by date as in W118.
