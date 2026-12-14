# W218–223 · Can team and teammate evidence improve the W212 player forecast?

Exploratory historical experiments on archives already inspected. No
changes to live forecasts. Only assume historical injury flags available
at their published times. A final box score cannot establish a pregame
lineup confirmation.

* W218. At T−15, retain W50 calibrated starter logits but replace play
  probabilities with W9 T−15 and redistribute five expected positions.
  Learn how unexpected starts relate to W212 personal forecast errors
  among earlier appearances, using rolling weekly, regularized fits.
  Apply only the expected change in starter chance to the pregame
  forecast. Show a separate hindsight diagnostic using observed starts.
  Score all five conditional distributions on W212's 2025 and 2026
  appearances. Compare W50 at T−30, changing participation alone and
  refreshing expected slots. Check release timing by changing future
  starter labels and delaying responses by two days.
* W219. On W199's paired teams, calibrate W166, W212 personal and
  W218 projected lineup conditional points using the existing W12
  prior-season calibration. Mix 1% W24 into each conditional law for
  support. Compare each forecast with and without the W70 joint
  score constraint. Keep W199's unlisted-point estimate. Reproduce
  W202's late forecast. Grade unconditional and active-player point
  RPS and exact log loss, plus appearance Brier. Use W212 constrained
  as the main alternative against W212 unconstrained and W202 late.
  Report the two seasons separately. Require improved unconditional RPS
  with simultaneous game and week upper bounds below zero against both
  references in both seasons before recommending replacement.
* W220. At T−14, T−12 and T−10, derive each player's conditional scoring
  distribution from W212 plus their own points prices within five cents
  of spread via W185's ordered probit adjustment. Fit each target from
  the other players' distributions and its original W212 distribution,
  using the W70 team law. Hide the target's entire price ladder and all
  its freshness and precision inputs. Include a second comparison on
  all players with teammate coverage but no own quote. Test hiding via
  independent reconstruction and price perturbation. Assess opponent
  and game effects only through the fixed score prior.
* W221. Compare T−14, T−12 and T−10 one-cent point lines. Hold all
  own market inputs out of the independent forecasts. Compare W202,
  W212 with and without constraint, constrained W218 and teammate
  inference to midpoint. For settlement use W184 adaptive corrections
  and fixed revisions (teammate minus constrained W212, capped at eight
  cents). Repeat the adaptive estimation with 48 hours of additional
  lag and with changed future settlements. Apply W170 delayed quotes,
  observed volume, rounded fees and concentration checks to the same
  decisions. Require its full gate at every lead.
* W222. Test whether teammate revisions anticipate the five-minute
  midpoint move at each deadline. Use no-change, full revision, and
  incremental ridge with a fixed penalty, based on previously observed
  movements. Hold decisions fixed, count unavailable targets and
  compare to using the last observed midpoint for missing outcomes.
  Check leakage by changing future labels. Price moves alone cannot
  establish settlement returns.
* W223. Within the same W199 team sets test relaxing the W70 score
  constraint by retaining a 50% player-sum prior in the team marginal
  or fitting that weight from prior released player RPS. Only use
  game outcomes after the release time. Include unlisted players in
  allocations. Check the learned rule after a 48-hour delay and future
  outcome mutation. Grade against both endpoints.

For W218 use W212's 4,000 paired within-season weekly draws. For the
other tests use 20,000 paired game and week bootstrap samples with
simultaneous 95% intervals within each comparison family. Each lead
overlaps the others. Report limitations from data reuse, missingness
and unavailable live inputs explicitly.
