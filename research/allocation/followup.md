# Follow-up after W157–160

## W161 · Can we protect the regulars?

The 25+ conditional minute group lost accuracy under the simple team
redistribution. Reuse the same seasons and uncertainty method. Keep
T−15 as the last input, because the number of changed status flags
was identical at T−15 and T−5. Audit each period separately for
first team reports, subsequent changes, and probability drift on
teams with no changed status flags. Test keeping T−30 probabilities
on those teams as a sensitivity. Group by named candidates only.

Compare three alternatives against learned15 for expected minutes MSE.
First, give high-minute players less flexibility (0.15 + (1−z)²).
Second, apply a weekly standardized ridge (penalty 2000, minimum
5,000 played rows) to conditional minute errors of learned15. Inputs
are role, minutes, probabilities and changes, team and teammate gaps,
and their interactions with role. Truncate changes to six minutes and
reconcile to the learned total again with the first rule. Third,
apply the same correction without reconciling a second time. Require
improvement in both complete seasons, a negative simultaneous upper
bound, and no regression for regulars or in the partial season. Test
future outcome corruption and two more days of release delay.

As a separate diagnostic propagate the two ridge changes and learned15
to conditional counts exactly as W159 and compare to preserve15.
Do not choose a count model by minutes alone. All seasons have been
inspected. These are candidate screens for subsequent independent data.

## W162 · How much does the exchange already know?

Use W160's update15 and raw probabilities. On the W6 home winner
contract require the exact two-sided bar ending at T−14. Allow one
minute after report publication. Also inspect T−12 and T−10. Predict
settlement with the midpoint, the updated model alone, a 10% blend,
midpoint plus the model revision, or an expanding W6 regression on
model gap and revision. Minimum 100 released games, outcomes held
until tip + 12h. Evaluate the three midpoint adjustments as one
Brier family at T−14. Report each season, 1¢ or tighter, and games
with a named status change. Include the analogous 10% frozen blend.

Use the original home contract and modeled W6 one-contract fee
and one-cent hurdle. At each decision hold side and limit fixed for
a 1, 3 or 5 minute delay. Report missing and worse bars, matched
contracts, simulated net and value relative to the T−5 bar. For
the latter require an exact quote. No late quote needed at decision.
Check whether changing all future market bars alters earlier signals.
No evidence of achievable fills. Never use these data as fresh validation.
