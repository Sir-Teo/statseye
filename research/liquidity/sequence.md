# W122–124 · Monitoring paired forecast evidence

Exploratory validation of the monitor on inspected outcomes. These
numbers cannot confer prospective validity on selected models.

* W122. Treat all W102 decisions at a common issue time as one block.
  Equal weight per block, equal weight per issued question inside. Use
  zero difference on missing quotes. Compare unchanged against sports
  and price against sports, on all and outside W88. Release at minute
  six. Four two-sided confidence sequences using normal-mixture parameter
  0.00001, family error 0.05. Record one-sided evidence against the
  stronger null of no expected advantage at every issue separately.
* W123. Consider the same comparisons on actual settlements. Select the
  first grouped issue each Eastern date after the previous selected
  issue's entire settlement release. Do not use unreleased payout values
  to choose a cohort. Use the same settings. Report retained blocks,
  exposures and results. Historical settlement release times are
  reconstructed.
* W124. Check running error and power on 10,000 simulated seasons with
  200 issue blocks each. Each contains 30 perfectly correlated outcomes.
  Forecast .5 versus .55. Under the null the true probability is .525,
  then .575 and .675 as alternatives. Check a drifting null with
  alternating means .425 and .625 against the correct running conditional
  score difference. Compare to falsely treating every row as independent.
  Use a single comparison, mixture parameter 0.1 and seed 12142026.
  This checks the implementation and operating characteristics, without
  claiming a particular statistical power for live sports data.
