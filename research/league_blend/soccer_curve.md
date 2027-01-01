# Soccer draws and the gap between home and away win chances

## Decision rule

Use the [soccer draw benchmark](soccer_pace.md) against [Blend v43](v43.csv).
Develop on season starts 2010–18 in the top English and German
divisions. Fix the calculation before testing 2019–24 starts in
those divisions and all available seasons of the other 20 divisions
in the same historical archive. These games have informed earlier
trials. Keep the rule fixed throughout evaluation.

Require strictly lower game-weighted half Brier, natural log loss
and squared draw error in the primary divisions, transfer divisions
and pooled 2–99 earlier results. Require every improvement both with
season restarts and with continuous history. Preserve every favorite
including ties, conditional winner odds, Quick, Adaptive, all learning
and other sports. Report 2–19 and 20–99 separately, with paired
resamples of whole divisions for the transfer and 2–99 groups.

Use automatic draws and promotion. Score after two earlier results
including a decisive outcome. Forecast every game on a date before
learning any of that date's scores.

## Fixed calculation

Start with the final v43 forecast after all adjustments to winner
odds. Let G be the home win chance minus the away win chance
conditional on a decisive result. Let R be the relative scoring
estimate from [v40](soccer_pace.md) and D the v43 draw chance.

```text
target = 0.29 × (1 − G²) × (1 + 0.05 × G) / R^0.25
shift = clip(0.15 × (target − D), −0.025, +0.025)
new draw = D + min(shift, (1/3 − D) / 2)
```

Split the remaining probability in the original proportions. Skip
neutral games, first appearances, dates through the first draw,
disabled draws, absent scoring estimates and D at or above one third.
The target falls toward zero for large gaps. At equal absolute gaps
it is slightly higher when the home team is favored. A higher relative
scoring estimate lowers the target.

## Development

Large favorites drew less often than v43 predicted in development.
Among eligible games with a conditional winner chance above 85%,
the average draw estimate was 14.6% and 12.7% ended level, pooling
both overlapping histories. Visitor favorites also drew less often
than expected overall.

We compared targets for equal teams from 27.5% to 30%, several
powers of the balance term, adjustments based on which side was
favored and different weights for scoring relative to the league.
The small home adjustment improved consistency across seasons
compared with a symmetric target. We chose 15% weight on the target
after trying 10% through 30%. Higher weights improved the full
development sample more but did worse early with continuous history.

All three scores improved in each division under both histories
in [development](soccer_curve_development.csv). Half Brier fell
from 0.298426 to 0.298377 over 6,047 matches with restarts and
from 0.292781 to 0.292706 over 6,159 with continuous history.
At 2–99 earlier results with continuous history, all three losses
rose. Those 185 matches come from the first season of each division.

## Evaluation

**Keep v43.** The rule passed all nine checks with season restarts
and failed all nine with continuous history. No favorites changed.
Changes below are trial minus v43 in millionths per match. Negative
values favor the trial. The 2–99 groups overlap the division samples.

| Sample | History | Matches | Half Brier | Log loss | Draw error |
|---|---|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | −16.2 | −42.5 | −17.2 |
| England and Germany | Continuous | 4,116 | +33.9 | +106.6 | +33.2 |
| Other 20 divisions | Restart | 36,929 | −13.8 | −30.6 | −18.8 |
| Other 20 divisions | Continuous | 37,413 | +1.4 | +19.3 | +2.6 |
| 2–99 earlier | Restart | 11,328 | −12.4 | −44.8 | −26.0 |
| 2–99 earlier | Continuous | 1,925 | +10.5 | +24.8 | +2.1 |

All three scores worsened at 2–19 earlier results in both histories.
In the [division scores](soccer_curve.csv), 12 of the 20 transfer
divisions improved half Brier with restarts and 13 with continuous
history. Resampling whole divisions in pairs 20,000 times gave 95%
intervals for transfer half Brier changes of −29.5 to +2.4 millionths
with restarts and −17.7 to +24.3 with continuous history. The
corresponding intervals at 2–99 were −41.0 to +16.5 and −41.1 to +59.5.

## Where the rule missed

The [matchup breakdown](soccer_curve_breakdown.csv) uses v43's
conditional winner probabilities. In England and Germany with
continuous history, half Brier fell by 26.4 millionths per game for
1,445 visiting favorites but rose by 66.5 for the other 2,671 games.
For favorites with at least a 90% chance given a decisive result,
the estimated draw rate fell from 11.62% to 11.04%. The observed
rate was 12.12%.

We checked smaller linear mixtures of v43 and the trial after
evaluation. In the continuous primary sample all three loss slopes
at v43 were positive. Each loss is convex along this path and the
realized probabilities stayed above the scoring floor. Any positive
weight on the trial therefore raises each loss on those matches.

## Reproduce

Use the [local soccer inputs](README.md) and run the [replay](soccer_curve.py).
The check compares the full scores and the matchup breakdown,
including the signs of all required comparisons.

```sh
python -m research.league_blend.soccer_curve --development
python -m research.league_blend.soccer_curve --check
```
