# W215–216 · Validate the simplest W212 alternative

We have inspected the NBA score reports and earlier market comparisons.
Pick personal on grounds of simplicity and its performance in the partial
season. The W212 history is keyed by player for the new contribution
rates. Its inherited W208 forecast error histories use player and team.

* W215. Apply the W209 evaluation to all three W212 designs, using
  personal minus W166 as the extra revision to test. Compare the
  standalone probability to midpoint conditional on participation,
  and the W184 adaptive forecast and the standalone revision to actual
  settlement under the original fee, volume and delay requirements.
  Use the same W209 bars and eligibility. Check baseline parity at
  each lead. No price cutoff or model weights are chosen by final P&L.
* W216. Test sensitivity of personal to delayed or incomplete new player
  history with upstream inputs fixed. Refit and recalibrate the same
  design under an extra two-day delay, withholding 25% of game boxes
  from the new histories using a stable hash of game ID, or both. For
  missing boxes also exclude those labels from the new weekly fit.
  Retain every evaluation row and the original prior-season calibration
  sample. Compare each setting against W166 by week. Check that changing
  future box results and masking history cannot alter earlier predictions.
  Report the dependence on information timing, separately from W212.
  These tests remain exploratory.
