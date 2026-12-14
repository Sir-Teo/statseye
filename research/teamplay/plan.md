# W199–204 · From player distributions to a complete score

Exploratory historical follow-up. Leave all live trials untouched.
Use the time-ordered W24 evaluation population, seasons ending 2026
and 2027 at T−30. Use W9 participation and W70 joint team scores.
No current price or observed duration enters a forecast.

* W199. Reconcile W24 player and W70 game identities. Retain the
  original candidates. Compute the distribution of points by players
  outside the candidate list from previously released team shortfalls.
  Use an expanding histogram over 0–127 with ten zero-point priors and
  one uniform prior. Start with earlier W9 teams. Check delayed release
  (+48 hours) and perturb future labels. Use only games with two covered
  teams in paired scoring. Report exclusions, coverage and timing.
* W200. Independently convolve appearance-weighted points and the
  residual for each team. Compare the bottom-up score grid (same legal
  support as W70), geometric half blend and W70 alone. Fit a fourth
  model that mixes the bottom-up and W70 joint laws by released exact
  score likelihood, initialized equally, with a 250-game discount
  half-life. Recompute after delaying feedback and corrupting future
  scores. Compare joint log loss, winner log loss, team RPS and total
  RPS. Use common grading across all models.
* W201. Reweight player outcomes by the target score law divided by
  the independent sum law, preserving the conditional law within every
  exact team score. Score appearance Brier, unconditional points and
  conditional points by RPS and log loss. Compare each constrained law
  to the original W24 + W9 and the team-first forecast against the
  geometric blend. Separately inspect the zero-residual control.
  Check exact conservation of expected points and consistency of
  estimated participation including active zero-point games.
* W202. Repeat the player error comparison on teams with a T−15 status
  revision and without. At the T−15 lead update participation and shift
  W24 point distributions using the W166 soft role projection relative
  to its T−30 baseline and W159 half-elasticity, with a Poisson
  increment or binomial thinning. Hold W70 fixed. Compare with T−30,
  a participation-only update and same-time unadjusted controls.
* W203. Test one-cent player points lines at T−14, T−12 and T−10,
  on the subset with game and player coverage. Compare conditional
  probabilities and payout scores. Test standalone forecasts and
  an adaptive blend of the late team-constrained forecast with the
  midpoint, using W184 feedback and W181 cost and lag checks.
* W204. Implement a reproducible game sampler including correlated
  team scores, integer points, participation, available minutes,
  reserves, rebounds, assists and made threes. Hold the W70 game
  prior fixed for a controlled absence, allowing the player side to
  change the geometric pool. Check support, conservation, agreement
  with exact marginal forecasts, and baseline vs injury on the W166
  scenario. Describe independently modeled quantities explicitly.

Report the complete season and partial season separately. Use 20,000
paired game and week draws with simultaneous bounds per metric and
sample. These archives have been used repeatedly.
