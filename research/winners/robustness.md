# Follow-up on historical spread training

Added after inspecting the ten-season scores and before inspecting any W6 exchange price comparisons. Keep all W6 predictions unchanged. The expanding spread ridge was the best of the new methods in the internal comparison. Quantify its improvement relative to W2 prices and test stability on a fixed set of alternatives.

* Compare against the same regression and features trained on released margins. Drop the previous-price rating separately. Use no closing spread in the target or features of a current forecast.
* Add signed team innovations from previous spread forecasts, with the W1 90-day expiration and smoothing. Test a weekly refresh, an additional 48-hour delay to spread **training labels** and a one-season rolling sample of the most recent 1,230 released games. Pregame features remain frozen with their usual availability for all tests.
* Check Brier and log loss by archive, compare the same games, and report paired week intervals. This is a sensitivity check on reused seasons. No model selected from it enters the market replay.
