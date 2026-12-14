# W172–174 · Did prices move before the published report?

The original W8 event study used a different workload model. W145–156
found that a missing minute bar can coexist with a usable live quote.
W168 identified 3,428 teammate-change contracts in 38 games before
selecting on price. Each had a publication recorded at T−15, with no
other publication between T−30 and T−15. The primary family below
uses those large teammate changes. No late price results have been
examined. This is an observational timing analysis without a causal
interpretation.

## W172 · Report-time attribution

Use W166's full conditional probability revision from T−30 to T−15.
For each issue time T−25, −20, −16, −15, −14, −12 and −10, keep
independently eligible one-cent decisions with quotes no older than
two minutes. Compare the exact T−5 midpoint against each issue midpoint.
Later information used for stratification makes the pre-release lead
comparisons descriptive only. No signals before T−14. Report signed
changes in the model direction and squared-error changes if one had
added the clipped ±8¢ revision. Give each game equal weight after
averaging strikes for one statistic, then statistics per player, then
players per game. Repeat on the common-price cohort as a sensitivity
with explicit lookahead in cohort selection. Compare large teammate
changes, own changes, and other known participants separately. Use
the paired game and week intervals across seven times for the teammate
group. Condition on availability of a valid target only for scoring.

## W173 · Observation sensitivity

Replace exact T−5 bars with the last valid quote through missing
minutes. One-sided observations invalidate earlier quotes. Start each
carry from the decision quote, with no quote age cap thereafter in
this sensitivity. Compute the same seven tests. Also check whether
the W171 ladder versus ladder plus W24 and W166 gap holds when the
target is the T−9 carried quote, holding predictions fixed.

## W174 · Delayed settlement stress

At the original T−14 decisions compare every W170 policy after 1, 3
and 5 minutes under uncapped carry through absent bars. In one
sensitivity hold the original limit, in another charge the original
limit even when a better price is available. Report these as upper
coverage scenarios with unknown actual size. Reuse game and week
resampling, adjust across eight policies, three delays and two debit
rules. Require all lower bounds positive, original W170 screen passed
and a positive result in each half by game start time before treating
a policy as an economic candidate. Keep the main historical test intact.
