# W508–520 · Opponent opportunity forecasts

December 14, 2026. Historical development. Freeze the W444 and W496
input forecasts before fitting. No market input, order or live change.
Use one forecast per team or player, keeping all marginal distributions
unchanged. Assess whether outcomes move together even after accounting
for those forecasts.

* NFL team passing and soccer team shooting use the two teams in each
  game. ATP and WTA use the two players' break points faced and saved.
  Check both directions by identity where supplied. In the two NBA
  panels use remaining threes attempted and made. Pick one player per
  team at halftime by highest recorded first-half minutes with player
  ID tie-break. Separately test the top two teammates on each team.
  Keep all eligible pairs, including zeros. Cluster within games.
* Keep eight development panels separate. Evaluate the other 16 soccer
  divisions as a single transport panel with separate full and partial
  season reports, using the W452 schedule. Fit locally, carrying earlier
  results forward. All fixtures have been studied before.
* Baseline is independence given W443 workloads and conversion curves.
  Learn dependence with a mixture of independence and matching or
  reversed order statistics of four draws. Fit either direction each
  Monday on released exact-count likelihood with penalty ten times
  squared mixing weight. Choose higher penalized likelihood. Retain
  independence on ties with independence. Control is the six-bin W72
  rank table with prior 500, symmetrized on input with half weight each.
* Propagate coupled workloads through conditionally independent W443
  conversions. Compare that success table with independence and with a
  four-draw mixture fitted directly to the same success marginals.
  Compare exact paired log scores and the ranked probability score
  for the sum. Keep each table normalized and verify both marginals.
* Primary test is workload log loss versus independence. Also compare
  to the rank control. Test the propagated and direct success laws
  versus independence and each other on paired log loss, and each
  versus independence on total success RPS. Require the W443 checks
  on both halves, best game removal, 48h extra delay and simultaneous
  game and week intervals over all 70 comparisons. Perturb unreleased
  feedback, holding archived inputs fixed, to test time ordering.
