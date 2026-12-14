# W404–407 · Does the joint improvement transfer to threshold questions?

Frozen after the joint count comparisons, before scoring any binary
combination here. These are model-derived thresholds, never market
prices. Use all six test sets, including entities with no chances.
No filtering by realized performance, liquidity or final outcomes.

* Pick separate positive-integer thresholds for the two counts using
  the two direct forests' marginal tails nearest .5, breaking ties
  toward smaller thresholds. Use them unchanged for every arm and
  for the delayed training sensitivity. Report threshold ranges.
* Predict all four cells above or below each threshold and score
  the complete four-outcome distribution by log and multiclass Brier.
  The primary binary question is both counts at or above their
  thresholds. Secondary is high opportunities and low successes.
  Evaluate binary Brier and log loss. Arithmetic impossibilities get
  zero mass. Clip likelihoods only for scoring at 1e-12.
* Compare the primary W392 history model against W399 weighted and
  unconstrained independent using the same chance law. Also compare
  to a control that multiplies the primary model's own marginals.
  This last contrast isolates the association within the model.
  Include event frequency and mean forecast, and compare all
  individual predictions with the original count score references.
* Recompute using delayed forecasts, preserving the original thresholds.
  Use 20,000 paired game and week resamples with adjustment over
  three contrasts per metric. Require improved early and late halves,
  delayed sensitivity and both confidence intervals below zero. Test
  each panel separately. These historical checks cannot validate a
  combination price or a tradable edge.
