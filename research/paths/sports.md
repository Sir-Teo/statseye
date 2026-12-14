# W299–300 · Home win and home scoring threshold

Retrospective extension, December 14, 2026. Use a common four-cell
question and fit separately by sport. Include draws as nonwins.
Choose the integer home threshold whose upper tail is nearest 50%,
minimum two so that home can win while missing it. One row per game.

* NBA and NFL use the pinned W66 base score grid with the expanding
  total error scale. Evaluate seasons ending 2020–26 and NFL seasons
  2021–25. Soccer uses W205 league-specific Poisson team rates with
  two-day feedback. Evaluate seasons from 2023–24. Earlier years warm
  up all fits. Preserve the same marginal forecasts throughout.
* W299 compares independence, W294 released pooled correlation, a
  single log odds ratio learned from released games and the exact
  association implied by the score grid. W300 learns a multiplier on
  the grid log odds. Average constant candidates from 0 to 5 in steps
  of .25 and multiplier candidates from 0 to 2 in steps of .1 with
  uniform initial mass and cumulative likelihood updates once a week.
  Repeat the new fits with 48 hours of additional delay, holding
  upstream forecasts fixed. Mutate pending labels and check prefixes.
* Use four-cell log loss and simultaneous paired 95% intervals by
  game and week within sport and delay. Require improvement against
  independence, pooled correlation and constant log odds for a grid
  method to pass. Report year splits. No paired market price or orders.
