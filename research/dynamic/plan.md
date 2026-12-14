# W2 · Dynamic state and nested selection

December 13, 2026. Development experiments only. The earlier experiments used these data. Keep E1, G4 and H1 unchanged. No live orders or promotion. Use W1 decision times, simultaneous forecasts and result embargoes. No prediction may use its own label, closing price or post-decision metadata.

## Sports forecasts

Estimate minutes using a Gaussian random walk with a noisy minutes observation. Estimate stat rates from discounted Gamma-Poisson updates with minutes exposure. Compare a fixed rate of change with a model that increases uncertainty for a change of team, a long absence, a changed injury environment or an abrupt role shift. Compare multi-horizon player errors (short, medium and long) and their combination with the dynamic model. Learn how to use these features via incremental ridge. Compare separately against W1, a prequential opportunity-only control, and the annual D1 count distributions. Fit the CDF mapping only on previous out-of-sample means from earlier seasons. Evaluate on the exact D1 rows. Choose a nested entrant by the average of per-stat relative mean squared errors on prior seasons only. Report all entrants. Estimate paired uncertainty using season-stratified whole-week resampling.

For game margins and totals add short and long moving team errors and team-level changes in available player minutes. Compare to W1 and to a separate variant that also uses the historical price rating. Current closing prices are diagnostics only.

## Exchange forecasts

Use the same four expanding test weeks and tight T−30 population as W1. Compare its forecast against market residual regressions using dynamic sports probabilities, multi-horizon midpoint errors, a discounted player-stat bias estimate, and status or role interactions. Keep midpoint, W1 and injury-only controls. Compute inner forecasts after seven days. Choose by prior tight-line Brier at each outer Monday. Separately select an execution rule by worst prior aggregate return across 1, 3 and 5 minutes and both rounding scenarios. Compare the fixed one-cent hurdle and a three-cent hurdle. Include abstention. Only use released inner outcomes with a 36-hour delay after tip as a box-score proxy for the inner return. Final economic testing includes all projectable nonparticipants and exchange payouts. Report coverage, all outer choices and results. Count each delay separately. Estimate uncertainty clustered by game. Use independent days or a later prospective trial for confirmation.
