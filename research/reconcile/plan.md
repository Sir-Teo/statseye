# W444–451 · Joint forecasts with separate count models

December 14, 2026. Exploratory on the six W438–443 historical panels.
The workload model improved joint log loss but the separate success
forest gave better ranked probability scores on five panels. Try to
keep both sources of information without assigning any chance of more
successes than attempts.

* W444. Reuse the frozen W391 probability vectors and W438 weekly
  rate adjustments. Reproduce all six W443 exact joint scores and
  W399 weighted control scores. Cache only the rate curves for each
  possible number of opportunities and check each forecast hash.
* W445. Start with the workload table. Compare a column rescaling to
  the direct success forecast (keeps the conditional law of attempts
  given successes) and a correction preserving both count distributions
  subject to feasibility. For the latter cap success tails at 99.9% of
  the corresponding opportunity tails as in W399. Alternate column
  and row scaling eight times, then allocate success counts largest
  first, retaining relative conditional odds across eligible rows and
  solving for each desired column total. Preserve structural zeros.
  Test the same rule without the eight passes.
* W446–448. Compare the eight-pass model against W443 and the W399
  weighted control. Also compare column-only and zero-pass to W443.
  Joint log loss is primary. Report attempt and success ranked
  probability scores, required tail changes, and maximum error for
  the probability and feasibility invariants. Include the original
  two-delay calendar and split. Do not search over pass counts.
* W449–451. Test a convex combination of W443 and the eight-pass
  model learned separately by panel from earlier released test pairs
  through Monday UTC. Fit a single weight in [0,1] minimizing summed
  joint negative log probability with a penalty of 10 times squared
  weight, starting at W443. Require unchanged early predictions
  under altered unreleased feedback. Compare joint loss against
  W443 and success ranked probability score against direct and W443.
  During delay tests use both delayed forecasts and another 48 hours
  before feedback. For joint loss adjust over all 30 comparisons.
  Adjust across 12 marginal comparisons separately. Require both
  paired game and week intervals below zero with 20,000 draws, both
  halves, delayed mean and omission of best fixture favorable.
  Record failures. No live model change or trading decision.
