# W178–182 · Recover one missing price from related forecasts

Exploratory follow-up to W77–89 and W167–177. Historical markets
and results have been inspected repeatedly. Freeze this design
before running these new comparisons. No real orders or live changes.

## W178 · Other information at the same time

Use W167 contract identities at T−14, T−12 and T−10. Score the identical
one-cent targets with an appearance and a W24 distribution in W169.
Use every valid quote for that player-game of width at most 5 cents and
age at most two minutes as possible context. A one-sided bar clears
earlier prices. Fix the decision set before any perturbation. Never
use later price or settlement availability to qualify a target.

Model differences from W24 through a positive semidefinite matrix K.
For target t and retained references S, the projected probability is

    p[t] + K[t,S] (K[S,S] + diag(noise[S]))^(-1) (price[S] - p[S])

Clip to [0,1]. Use a rank-bin dependence surface learned at T−30
using previously released results via W72–73. Treat pairwise rank
tables as a working correlation model, eigenvalue clip negative
directions before projecting. Two kernels

* Binary outcome covariance using nested thresholds within each
  statistic and rank copula joint tail probabilities across stats.
  Diagonal observation variance .02 at 1¢.
* Location and scale perturbations on the normal quantile scale.
  Location covariance equals the correlation of six equal-mass
  rank bin centers. Independent scale perturbations per statistic
  have variance 0.25 relative to the location. Variance .01 at 1¢.

Multiply both noise variances by max(1, width in cents)² and by
1 + age in minutes. Forecast from other statistics alone, sibling
strikes alone and all except the target. A target's midpoint, age,
and width are excluded from the projection. Exclude its entire
statistic for the first arm. Fall back to W24 without references.
Verify all estimates against withholding the target, including
group omission and changed observation precision.

## W179 · What have we learned?

Compare six recovered forecasts against W24 and against the current
midpoint on conditional strike Brier. Separately compare each joint
arm against siblings only. Report log loss, midpoint reconstruction
error, fresh and carried subsets, results per stat, related-market
coverage and change when a contract lacks siblings. Give one vote per
contract for primary tests. Repeat giving equal weight to games,
then player, statistic and strike within game as a diagnostic.
Check earliest and latest halves separately.

## W180 · Payout tests

Use all W169 eligible contracts and actual payouts, including fractional
settlements. Use W169 midpoint regression with W24 discrepancy as the
control. Add pooled and stat-specific gaps between projected values
and W24 for each kernel and information set individually. Also test
one design with all six and a second with W88 ladder features, W24
and all six. Compare to a W24 plus ladder control and to midpoint.
Mask sports discrepancies to zero on unmodeled contracts. Test the
additional fixed 10% blend of the location model using all references
with midpoint. Do not train on results until max(tip + 12h, settlement,
metadata update). Perturb future outcomes, remove later bars and stress
with 48 hours of additional feedback delay.

## W181 · Execution

Apply the W170 test to every W180 arm. Require one cent after modeled
fees, original limit and exact bar with volume at least one after
1, 3 and 5 minutes. Keep one-unit and one-per-game reports separate.
Require positive game and week adjusted lower bounds at each lag,
positive totals excluding the single best game and negative upper
bounds on payout MSE change versus midpoint. Require the same at each
lead. Report direction costs and T−5 markouts.

## W182 · Future midpoint

Use the earlier W171 expanding feedback model, fitting separately for
each issue time. Observe a five-minute target one minute after its
bar, with no updates for absent targets. Compare ladder, ladder plus
W24, ladder plus W24 with sibling signals and the same with all six.
Repeat scoring after carrying the last quote through missing bars.
Compare to unchanged midpoint and the nested controls. Include signed
moves after an entry fee, and the number of predicted moves large
enough to cover the entry cost and hurdle.

Primary lead T−14. T−12 and T−10 are receipt sensitivities on
overlapping games. Use 20,000 paired draws resampling games and UTC
weeks separately, simultaneous within each test family. No inference
adjustment for previous use of these data.
