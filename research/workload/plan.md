# W364–371 · What if the player has fewer minutes left?

Freeze after W354 and before any joint scores. Use first the earlier
W354 forecasts for development and separately W342 for replication.
Both historical seasons have been studied. Test one general method
for linking workload and production without changing the two original
forecasts. No new market rule. No training on future minutes.

* W364. Repeat W350's complete forecast for remaining minutes on the
  two respective calendars. Group its quarter-minute masses into the
  nearest minute, folding ties up and 36 or more into the last bin.
  Use the same grouping for releases and observed time, with 0.1%
  uniform prior over bins to cover unseen values. Verify the W350
  means before grouping. Keep signed count corrections.
* W365. Link the original W340 role mass and the workload distribution.
  The working association is that likelihood for k additional events
  scales like exposure to power k divided by effective scoring unit.
  Use .5 minute padding and effective units 2 for points and PRA, 1
  for the rest. Center log exposure at its expected minutes and count
  at expected remaining production. Bound to ±3 and ±10 respectively.
  Fit both marginals by iterative proportional fitting. Mix in 2%
  independence for exposure and count anomalies. Compare to unchanged
  independence, a half-strength association and a .35 mixture of
  perfect positive rank matching with .65 independence.
* W366. Score the joint log loss of rounded exposure and observed count.
  Also score conditional RPS after exposing the recorded workload bin.
  This is a conditional information test. Future minutes are never an
  input to an ordinary halftime forecast. Count all participants, even
  if they never return. Report effects at <=2 minutes and for three or
  more fouls. Compute loss differences per appearance averaged across
  five stats, absolute log and relative RPS. Test each alternative
  against independence and full against the other two. Require both
  simultaneous game and week upper bounds below zero, improvement in
  both chronological halves and at least four stats in both seasons.
* W367. Select one anchor per team, highest expected remaining time
  then player ID, before disclosing any results. Inspect how well
  reassigning the difference between that expectation and the actual
  rounded workload across teammates predicts teammate minutes and
  counts. Use exponential tilting to keep original expected team
  exposure, with a common slope for all remaining players. Cap player
  exposure support at 36 minutes. Compare full redistribution and
  half redistribution to no adjustment. Record impossibilities and
  leave any such teams unchanged. Evaluate MAE of teammate minutes,
  log and RPS for teammate counts, and describe anchors at least six
  minutes below expectation. Selection and injury are distinct.
* W368–371. Require the same uncertainty and chronological checks
  before recommending teammate changes. Use 20,000 paired draws by game
  and separately Monday UTC week with Bonferroni correction over each
  loss family. Check numerical support, preservation of marginals and
  team budgets, and measure CPU cost. Present player-level scenarios as
  conditional distributions. A cap, fixed workload and learning that
  a player actually played a certain duration are different questions.
  Never interpret these as treatment effects.
