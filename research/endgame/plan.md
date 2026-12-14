# W301–305 · Does a score-aware finish fix overtime?

December 14, 2026. Exploratory offline research on previously used games.
No live changes. Keep all interventions separate from the original W290.

1. W301. Check pinned W17 possessions against recorded NBA finals and
   duration. Derive home and away points left in regulation at 120, 60
   and 30 seconds from completed possessions. Include events ending
   exactly at the boundary in the remaining segment. Ignore the supplied
   running scoreboard. Exclude inconsistent histories from updates and
   in-game diagnostics. Score all W289 games in pregame tests.
2. W302. Estimate the distribution of regulation margin change and total
   points scored from those boundaries. Compare ignoring the score,
   conditioning on the exact signed lead capped at 12 with 20 prior games
   and a direct historical tie estimate. Pool both orientations. Leave
   time for results to arrive, update Monday UTC using only earlier
   released observations and repeat with another 48 hours of delay.
   Warm up on 2021–22 through 2023–24, score 2024–25, 2025–26 and
   partial 2026–27 separately. Compare log loss for final regulation
   state (home ahead, tied, away ahead), overtime Brier and ranked
   probability score for margin and total changes. Change unreleased
   endings and check prediction prefixes.
3. W303. Propagate the full score-aware two-minute transition into
   pregame forecasts by integrating over a predicted two-minute lead.
   Use a discrete normal with variance learned from released residuals
   and W70 margin expectation scaled to elapsed time. Resolve ties with
   the observed extra-time margin distribution from released games.
   Compare to the same model without conditioning, W290 pooled linked
   paths and W70 for overtime, winner and margin. Monitor calibration
   and compare exact margin log loss as well as RPS.
4. W304. Hold W70 final margin probabilities fixed. Use the propagated
   overtime risk given final margin to mix W70's two total laws. Compare
   W70 and an unconditional transition control on paired exact score
   loss and total RPS. No known late score enters the pregame models.
5. W305. On the W289 sample replace W290's final two minutes with
   earlier joint scoring sequences conditional on the simulated lead.
   Check box and game accounting. Use the same game seeds and rotations,
   compare overtime, winner, total, margin and player point scores against
   W290 and analytic benchmarks. Re-run the W295 one-cent price and
   cost test with the new simulation.

Use paired game and week simultaneous 95% intervals per family, year
and horizon. Require both upper bounds below zero against all named
references in both W289 periods for a pregame promotion on a metric.
Report ablations and failures. Paper execution only.
