# W81–83 · What actually predicts price changes?

Exploratory follow-up to W80. These archives have been inspected before.
Frozen before scoring these variants. Dollar prices per contract. Start
with zero adjustment and update by decision group using only outcomes
released by that instant. Require an exact two-sided target bar and wait
another minute before training. Never choose contracts by future quotes.

## W81 · Five minutes on the W25 panel

Compare against carry at T−30. Use W79 raw ridge, penalty 10 and cap .08,
with final probability bounds [0,1]. Price features are 0.5 minus midpoint,
its cube and the first term times age in minutes. Interact each with stat,
retaining shared columns. Nest W24 minus price, then W78 tree minus W24,
then W17 minus price, all similarly interacted. Four comparisons to carry
and three incremental comparisons. For each report 20,000 paired game and
week resamples within archive, Bonferroni over seven. Diagnostics include
one and three minutes, stale vs current prices, missing-as-unchanged,
and freezing coefficients after the earlier archive. Corrupt later targets.

## W82 · Simulated round trip

For each five-minute forecast, take the side with largest projected value
after the original ask, modeled entry fee, and estimated exit spread and
fee (assume the original spread at the predicted midpoint). Require at
least a cent net. Preserve side and limit. Simulate entry at one and
three minutes, opposite ask exit at minute five. Pay both fees using W14
cent rounding. If exit is missing hold through settlement. Compare holding
all matches. Repeat requiring volume on each leg. No claim about fills.

## W83 · Different decision and broader panel

On the W42 player ladders, select every available one-cent quote at T−35
using only bars through the decision, then predict the exact T−30 midpoint.
Repeat with inputs delayed a minute. No W24 forecasts here. Use W81 price
features, then add signed one- and three-minute movements and the one- and
three-minute mean movement of other strikes on that ladder, then include
linear and logit interpolation residuals between bracketing prices. Unknown
changes and unavailable residuals contribute zero. Fit separately by input
delay, share across stats with stat interactions. Same release rules and
ridge as W81. Compare each model against carry and its immediate predecessor
where distinct, adjusting across ten contrasts, clustering by game and week.
Report missing-target sensitivity. These are overlapping games and dates.
