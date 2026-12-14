# W98–101 · Which direction does the information flow?

Exploratory. The W90–96 trading samples have been inspected, including
transaction prices, combination payouts and some individual outcomes.
Freeze these rules before fetching delayed leg histories and fitting.

## W98 · After seeing a combination trade

Use W91 with all leg midpoints observed at the original cutoff, including
single-stat player groups. Project the information-tree probability with
W94 as-of tables. Compare the actual transaction against (a) fixed 75%
trade and 25% model, (b) a convex combination fitted by released squared
loss, with a unit ridge penalty toward zero model weight, (c) a calibrated
trade-price model and (d) that calibration with the model-minus-trade
feature. Calibration uses raw ridge with penalty 10, features .5 minus
trade price and a constant, clipped to eight percentage points. Also
compare (d) to (c). Five contrasts. Carry all arms unchanged into the
two W95 dates. Use the latest of settlement, metadata update and 12 hours
after the last scheduled tip to release feedback. Treat the actual
transaction as an observed input. No execution claims here.

## W99 · Do combinations lead the component books?

Collect public one-minute bars for each individual contract in W91 and
W95 from five minutes before through seven minutes after the original
cutoff. Reconcile prices against the original archives. Use every selected
transaction regardless of eventual payout or component quote coverage.
Group by decision and ticker, even if multiple combinations contain it.
For the main decision allow 60 seconds after the sampled minute to observe
these transactions. At cutoff +2 minutes take the latest single book
with at most two minutes of carry. Stress one extra minute of input
delay by using prices only through +1. Target an exact two-sided bar
at +7. A new invalid observation clears the book.

Control features use signed distance to .5, its cube, the distance times
age in minutes, one- and three-minute changes (zero if missing), width
times the signed distance and interactions of each with statistic.
Add mean signed direction, signed log size and mean signed transaction
price. The sign reflects the taker side and the selected leg. Third arm
adds signed trade price minus information-tree probability across
combinations with complete original prices. Average over observations
per ticker and use zero for an absent residual. Retain the same per-stat
interactions. Use raw ridge penalty 10, no intercept, correction cap .08
and [0,1] final bounds. Train on all available widths. Release movement
feedback at +8. Assess squared error against carry and the preceding arm
on the one-cent subset, five contrasts per lag. Report broad diagnostics,
missing-as-flat sensitivity and the two later dates separately.

## W100 · Does it predict leg payout?

Same forecasts and comparisons with actual leg payout as the target.
Include fractional settlements. Use no feedback before the later of
settlement, last update and 12 hours after scheduled tip. Stress an extra
48 hours. Compare fixed inputs before and after corrupting future targets.
Each delay, outcome and comparison stays separate.

## W101 · Could we execute?

Only W100 one-cent decisions. Model one unit per ticker on its first
eligible decision. Pick the side at issue with expected surplus ≥1¢ after
ask and W14 cent-rounded taker cost. Preserve limit, require a two-sided
bar and match at its ask or better than the limit one, three or five
minutes later. Hold to settlement. Also require volume as a separate
scenario and measure the worst observed ask within each bar as another.
Three models × two input lags × three execution delays × three rules.
Require payout improvement over midpoint and positive simultaneous lower
bounds for all delays and execution rules before any further market trial.

All primary comparisons use 20,000 paired resamples of Eastern game
dates with a Bonferroni correction within each numbered wave. W91 inputs
are the main panel, W95 dates are excluded from interval estimates and
kept as descriptive follow-up. Historical availability is reconstructed.
