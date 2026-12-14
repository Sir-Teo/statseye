# W438–443 · Does conversion efficiency depend on workload?

Use all six W391 test panels and the same historical decisions.
No new price or financial tests. This follows earlier attempts at
calibration on the same data. Results are exploratory.

* Hold the entire forecast of opportunities fixed. Start with W392
  personal conversion. Compare two regularized binomial logit offsets,
  both fitted only on previous test releases through Monday UTC. Use
  the standard OddsUpdate penalty 10 and shift limit 3. The first adds
  a bias, prior rate logit and the difference between expected and
  historical conversion in log odds. Use the ratio of the two original
  forecast means clipped to [.01,.99] as expected conversion.
* The second adds workload surprise. For every possible opportunity
  count n, standardize n around the forecast mean using its predicted
  standard deviation floored at one. Clip at ±3. Fit using realized
  counts only after release. Before play integrate over all possible n,
  applying a separate binomial rate for each n. No realized counts
  enter prediction. Validate constant-rate identity with W392.
* Repeat using W391 delayed predictions and another 48 hours on
  feedback. Change unreleased count pairs and check all earlier
  predictions. Retain the original zero counts, support and splits.
* Primary metric is exact joint log loss. Compare workload to W392
  and to the offset without workload. Also compare the latter to
  W392. Adjust paired game and week intervals over all 18 contrasts.
  Demand both intervals below zero, improvement in both chronological
  halves, with delay and dropping the most favorable game. Report
  marginal ranked probability score versus W392 and the separate
  direct forest, even if worse. No tuning or automatic promotion.
