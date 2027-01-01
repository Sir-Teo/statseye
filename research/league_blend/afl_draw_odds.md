# Draws and the final win probabilities in Australian football

## Decision rule

Use the [rare draw benchmark](rare_draws.md) against v25. Develop on AFL
2008–17. Score 2018–24 with season restarts and separately with history
from 2008. Start after at least two earlier games including a win.
Predict every game on a date before using its scores. Use automatic
draws and no promotion. The seasons overlap previous trials, including
the earlier failed draw comparison. Keep this rule fixed on evaluation.

Require strictly lower game-weighted half Brier, natural log loss and
squared draw error in both histories. Keep the conditional winner odds,
every favorite including ties, Quick, Adaptive, rating updates, first
appearances, explicit draw settings and other sports unchanged. Report
each season and the games with and without a prior draw separately.

## Calculation and development

The earlier trial increased the weight of the league's 1% starting draw
rate from 32 to 400 games. It improved draw estimates but slightly raised
continuous half Brier. The [soccer comparison](draw_odds.md) suggested
also using the final win probabilities. Blend's original draw calculation
uses an earlier estimate of team strength, before the margin adjustment.

Keep the earlier trial's 400-game prior and the blend with the draw
estimates from Quick and Adaptive. Call that draw estimate D. Let p be
the final home win probability given a decisive game. Set

```text
target = 0.012 × 4p × (1 − p)
new draw = 0.75 × D + 0.25 × target
```

Use p and 1 − p to divide the remaining probability. Apply only to
returning teams with automatic draws. Keep the original forecast if
either the original or revised draw probability reaches one third.

The factor 4p(1 − p) averaged 0.81 with restarts and 0.77 with continuous
history in development. A peak of 1.2% puts the average target near the
1% prior. We compared constant rates, estimates based on the smallest
winning margin and the league margin scale, and different ways to use
the final odds. The development sample has only 17 draws per history.
Selecting the rule on these games can overstate the gains.

In development, half Brier fell from 0.203266 to 0.203213 across
1,875 games with restarts. With continuous history it fell from
0.196234 to 0.196221 across 1,900 games. Both log loss and draw error
also fell under each history.

## Evaluation

**Adopt v26 in experimental Australian football Blend with automatic
draws.** All six losses fell. The clearest improvement came with season
restarts. Conditional winner odds and every favorite stayed the same.
The two histories overlap.

| AFL 2018–24 | Games | Draws | Half Brier, v25 → v26 | Log loss, v25 → v26 | Squared draw error, v25 → v26 |
|---|---:|---:|---:|---:|---:|
| Restart | 1,345 | 11 | 0.216760544 → 0.216730639 | 0.657018 → 0.654031 | 0.008183615 → 0.008126398 |
| Continuous | 1,359 | 12 | 0.211549828 → 0.211549780 | 0.643699 → 0.643611 | 0.008750525 → 0.008749148 |

With restarts, half Brier improved in five seasons and log loss in
six. Both losses rose in 2019 when there were no draws. Before the
first draw, the expected number of draws moved closer to the observed
count. The forecast still overestimated draws after the first one.
Across all restart games, expected draws rose from 12.60 to 13.13
despite the lower game-level losses.

| History at prediction time | Games | Expected draws, v25 → v26 | Observed draws |
|---|---:|---:|---:|
| Restart, no earlier draw | 559 | 2.21 → 4.83 | 5 |
| Restart, at least one earlier draw | 786 | 10.39 → 8.30 | 6 |
| Continuous, at least one earlier draw | 1,359 | 11.87 → 12.44 | 12 |

With continuous history, half Brier fell in three seasons and log
loss in four. The [draw part of half Brier](error_parts.md#how-the-split-works)
fell by 0.000001033. The part due to the difference between unconditional
win probabilities rose by 0.000000985. The net improvement was about
0.000000048. In this sample
[Adaptive](error_parts.csv) still had lower half Brier (0.211336),
lower log loss (0.643063) and four more correct picks.

### Sensitivity to the seasons

Resampling seven whole seasons 20,000 times with forecasts paired gave
middle 95% intervals for the change in half Brier of −0.00005136 to
−0.00000556 with restarts and −0.00000431 to +0.00000351 with continuous
history. The continuous intervals for both other losses also included
zero. Repeated evaluation on the same archive limits what can be said
about future performance.

As a diagnostic after evaluation, we removed one season at a time from
scoring, leaving the forecasts and their training histories intact.
All three restart losses still fell in every case. Continuous half
Brier rose when excluding 2021, 2023 or 2024. Continuous log loss
improved in all seven cases. These checks show how little evidence
there is for a continuous half Brier advantage.

## Reproduce

Use the [local AFL setup](sports.md#reproduce). The [replay](afl_draw_odds.py)
compares the implementation with an independent adjustment to v25 to
within 10⁻¹² on every outcome. The [paired scores](afl_draw_odds.csv)
include each season, and the earlier [rare draw trial](rare_draws.md)
still runs separately. The [eight-sport results](v26.csv) show continuous
half Brier unchanged at seven decimal places. The decision uses unrounded
scores. The [wider archive](archive.md#what-changed-in-v26) also includes
the development games.

```sh
python -m research.league_blend.afl_draw_odds --development
python -m research.league_blend.afl_draw_odds --check
python -m research.league_blend.sports --version v26 --check --workers 4
python -m research.league_blend.sports --version v26 --generic --check --workers 4
```

See the [source licenses](../owned/plan.md#licences).
