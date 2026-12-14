# W359–363 · Can we issue real halftime forecasts on time?

December 14, 2026. Eleven scheduled games. Read the existing pregame
trials and W352 receipts only. Keep historical simulations separate.
No orders, no changes to any other trial and no replacement feeds.

* Export W340 partitions (2025–26 only) and their updated distributions
  through Monday December 14 at 00:00 UTC. Verify all out-of-time
  2026–27 historical role and minutes probabilities against the frozen
  records with each week's own released outcomes. Verify the same
  export on the W351 NFL model. Freeze W24 smoothing using all W19
  feedback released by the cutoff. Pregame inputs may be stale.
* Use only exact W19, W17, W11 and E1 chains selected at scheduled
  tip minus 30 minutes. Verify issue windows, roster, teams, model
  and original watermark. Reconstruct W12 expected minutes from the
  same snapshot. Require identical game ID, teams, ESPN ID and tip
  to the schedule. Do not look up participation in the final box.
* Use the first local receipt containing the Q2 end marker while
  still at halftime. Add five seconds then use the next strict whole
  minute plus two minutes, as in W352. Freeze the first-half stats
  from that first receipt. At decision use the latest play and price
  receipts strictly before decision, at most 45 seconds old. Require
  play still paused and the same period end. Missing, erroneous or
  stale price data leaves the sports forecast intact. Exclude prices
  whose server dates are missing, after receipt, or over 45 seconds
  old. Require active, open contracts, unambiguous IDs, valid strikes
  and both displayed sizes at least one. No carry over failed reads.
* Append at most one forecast per game to a separate ledger. Finish
  within 15 seconds of the decision, retaining issue and input times.
  No backfill. Store all five distributions for every eligible
  first-half player, including nonreturns. Check the inputs again
  during audit. Revisions do not overwrite the first predictions.
* Compare role with half rate and minutes on RPS and exact log loss
  after result receipt and tip plus 12 hours. Compare quarter role,
  quarter half rate and midpoint on points using athletic outcomes.
  Report one-cent lines separately. The W352 receipt check measures
  offer persistence. Do not equate athletic outcomes with settlement,
  or offer persistence with fills. One slate measures operational
  readiness and cannot establish a long-run edge. End at December 15
  2 p.m. Eastern. No persistent login registration.
