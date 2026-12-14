# W167–171 · Late report effects at contemporaneous player prices

Exploratory follow-up to W166. The W42 population and earlier W86
market results have been inspected. W166 was chosen using performance
on several seasons including this partial season. The new later bars
are being collected separately from the live system. Freeze this plan
before examining later-price results. All decisions are paper only.

## W167 · Extend the market history

Take every W42 mapped KXNBA player contract open by T−30. Keep all
strikes with no filter on later quotes or outcomes. Request one-minute
bars through T−5. Reconcile the overlapping T−30 quotes against W42.
Use the W42 copy at T−30. Check contract identity, duplicate times,
source digests, final settlements and reported metadata update times.
Missing bars remain missing. Incomplete coverage is an outcome of
interest. Exclude no player by subsequent appearance.

## W168 · Convert workloads to prices

Apply frozen conditional distribution fits to W12, W163 and W166
means. Apply W166 both with T−30 probabilities and T−15 probabilities,
recomputing the covered target at each lead. Use W12's historical
features and annual calibration through prior seasons only. Retain
W24 as a strong control. Measure conditional strike Brier on positive
minutes and separately report payout error on all eligible contracts.
Absent players can have fractional payouts. A neutral-value sensitivity
uses the midpoint if absent. Do not grade DNP as an automatic under.
Check W12 probabilities against archived T−30 forecast values on the
common set. At T−15 explicitly separate own report changes, unchanged
players with 10+ minutes of changed expected teammate workload, and
other players. Historical report publication is the earliest assumed
availability. It gives no receipt guarantee.

## W169 · Payout model

At T−14 allow a minute for the T−15 report. Use the W86 one-cent
quote rule with at most two minutes of carry through missing bars.
A one-sided bar clears the quote. Require a valid quote at decision
only. Recompute at T−12 and T−10 for lag sensitivity. Chronologically
predict the payout including any fractional settlement. Model updates
wait for the latest of tip + 12h, settlement and metadata update.
Forecast all simultaneous questions before admitting their results.
Apply W86's expanding no-intercept ridge (penalty 10, 8¢ change cap)
to stat-specific and pooled gaps to midpoint. Compare W24, W12,
W166 T−30 and W166 T−15, W166 T−15 plus the model revision and
appearance revision, and a combined W24 + revision model against
the midpoint. Add two fixed alternatives, midpoint plus the clipped
W166 revision, and the same only for teammate changes. Set missing
sports gaps and revisions to zero. Compare the two W166 single
model gaps head to head and the three new learned alternatives to
W24. Add a fixed W166 T−15 conditional forecast with nonparticipation
mass at the current midpoint as a diagnostic. No fitted intercept.
Stress with 48h extra feedback delay, corrupt future labels, remove
future bars and verify decisions do not change.

## W170 · Economic test

One contract, modeled fee 7% × price × (1−price) with debit rounded
up to cents. Require one extra cent after fees. Freeze side and limit,
observe exact delayed minute close after 1, 3 and 5 minutes. No
replacements. Require a positive volume bar for the primary proxy.
Report the price-only proxy separately, with costs, missed and worse
prices, separate YES/NO, leave-best-game-out and value vs T−5 midpoint.
Also limit to one largest predicted edge per game before looking ahead.
No claims about actual tradable size, fills or profit.

## W171 · Movement and safeguards

Predict exact T−9 price from T−14. Update using only observed later
quotes, one minute after the target. Use W88 ladder features and
compare to adding W24, W166 and the two revisions, with and without
W24. Report mean squared error on observed targets and the stress
that missing quotes repeat the decision midpoint. Inspect the result
after one entry fee and half spread. No threshold tuning.

Use 20,000 paired resamples by game and by UTC week, simultaneous
within each primary family. Report each week and largest game
influence. To pass the economic screen require both adjusted upper
bounds on payout MSE change below zero, positive lower bounds on
net after volume and cost at every delay and positive profit after
removing the best game. Test the entire W169 model family except
the neutral-value diagnostic. No replacement of a live trial.
