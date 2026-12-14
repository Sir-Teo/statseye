# W483–487 · Can we forecast the loss of displayed quantity?

Exploratory walk-forward and a frozen transfer check. December 14, 11:17 ET.
The first two pregame issues were inspected for aggregate depth.
Use the first 11 clock slots as diagnostics. Keep slots 11–274 separate
for later evaluation. Fixed rules before fitting. No model selection or
live action. The existing W476 schedule is unchanged.

* For each side of each two-sided player instrument no wider than one
  cent at the **first book**, lock the current best ask. Count only
  sizes already fully displayed at that ask. Predict whether the same
  size will still be displayed at or below that price at the next check.
  Test 1, 10 and 100 units separately. This is a new prediction made
  after the first book. The original forecasts are never revised.
* Training archive is W479, December 13. Use every fresh pregame response
  with source age at most 8s and 50s remaining to tip. Use the first
  subsequent request for the event starting strictly after receipt +20s
  and received before receipt +50s, with source strictly after +20s and
  no later than receipt. Release at +50s. Typical spacing is 30s.
* December 14 pregame study uses confirmed +2s inputs. The target is
  confirmed +40s under W476. Release at forecast finish +48s. Require
  original expiration past the release time at input. Count missing or
  invalid evidence as a failure in the joint task. Also give losses
  conditional on observed books. No replacements. Report actual gaps.
* Fit a global Beta(1,1) baseline, then condition on ask quintile,
  then displayed size divided by requested size (cutoffs 1.25, 2,
  5, 10, 50), then on own best size / opposite best size (cutoffs
  0.5 and 2). Each child shrinks to its parent with weight 50.
  W483–486 use only released feedback. W487 freezes all models at
  the end of December 13 for December 14. Show both rolling and frozen
  performance on December 14. Reference also predicts certain survival.
* Primary comparison is frozen size versus frozen price Brier loss for
  10 units on slots 11–274. Other sizes, stratifications and log loss
  are diagnostics. Show event-balanced paired changes. No independence
  claim across sides, sizes, times or players. One training game, one
  evaluation date and a horizon mismatch limit interpretation.
