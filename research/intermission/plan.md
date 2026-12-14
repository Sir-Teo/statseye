# W338–346 · A halftime market test for NBA player forecasts

December 14, 2026. Freeze before downloading any in-game player prices.
One game inspected for play schema. Use W310 and W316 summaries for
1,584 games and all 84,855 W168 current-season player thresholds.
No live changes or orders. Sports forecasts use no current prices.

* W338. A separate decision for every game, fixed at two minutes after
  the first whole UTC minute strictly beyond the running maximum of
  source timestamps through End Period Q2 plus five seconds. Require
  this to be a break at decision. Use only the original ordered
  prefix through that marker. No retry based on quote quality.
  Pin public candles from three minutes before decision through five
  after. A missing mark remains missing. Check participant IDs, clock
  regressions, market identities and quote and decision coverage.
* W339. Recover cumulative points, assists, rebounds, made threes,
  combined PRA, fouls, shooting attempts, playing time and role from
  the first half. Allow missing information. Verify totals against
  independent sources without fixing individual forecasts or deciding
  inclusion using later results. Compare suffix perturbations.
* W340–342. Predict full-game distributions for W24 candidates with
  evidence of having played in the first half, including those who
  never return. Grade full counts, regulation plus overtime. Compare
  the original pregame distribution, doubling the first half as a
  mean, a prior rate for the remaining half, an update using current
  production, and estimated remaining opportunity using minutes,
  fouls, usage, pace and score. Train on 2025–26 followed by weekly
  release-only updates in 2026–27. Freeze details before grading.
  Perturb pending outcomes and add 48 hours to the feedback delay.
* W343–345. Compare payout forecasts at all simultaneous two-sided
  quotes and at most one cent wide, primary one-cent. Include every
  applicable strike, one prechosen representative per player/stat
  and pregame-near thresholds. Quarter and full corrections capped
  at eight cents toward independent sports forecasts. Compare against
  unmodified midpoint. Report contrasts by game and week. W170
  one-contract fee and one-cent hurdle. At one, three and five
  minutes require at least one unit of volume, same or better offer,
  same contract, still before the reported third quarter and show
  sensitivity to original limit and worst price. No inferred fills.
* W346. Require game and week uncertainty intervals to favor the
  challenger on both probability losses, positive net at every
  delay after removing the best game under all pricing assumptions,
  and stability over time before considering a price model. Assess
  sports forecasts separately. Reused archives and unknown source
  revision times make all results exploratory.
