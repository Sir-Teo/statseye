# Handball draw estimates after the first tie

## Decision rule

Use the existing [handball seasons](handball.md) and the
[draw forecast requirements](afl_draw_odds.md). Develop on Bundesliga
seasons starting in 2010–12 and evaluate the fixed rule on 2013–15
against v32. Use automatic draws and promotion. Score each date after
at least two earlier results including a win. Hold back every result
from the forecast date. Restart each season and separately use continuous
history from 2010. The evaluation games have appeared in previous studies.

Require strictly lower game-weighted half Brier, natural log loss and
mean squared draw error under both histories. Preserve every favorite
including ties, conditional winner odds, Quick, Adaptive, rating updates,
first appearances, explicit draw settings, forecasts through the first
draw date and other sports. Report by season, before and after the first
tie, and for all changed fixtures. Do not tune on the evaluation seasons.

## Calculation and development

In 902 development games with season restarts, 78 ended level and v32
expected 58.5. With continuous history it expected 67.6 in 913 games
with 79 draws. We explored estimating draws from the final win odds,
the typical margin and the league draw rate. We tried several starting
rates and weights, with and without a draw already recorded.

For two returning teams with at least one prior draw in the league,
replace the starting rate of 7% over 32 games with 8% over 200 games.
If there have been t draws in n games, the rate changes from
(t + 2.24)/(n + 32) to (t + 16)/(n + 200). Keep the matchup adjustment
and the blend with Quick and Adaptive fixed. The league estimate has
weight 32/(32 + t) in that blend. Skip if either the old or new draw
forecast reaches one third. Use this change only for automatic draws.

This combination reduced all three errors in each development season
under both histories. Selection among several rules makes those gains
optimistic. The aggregate draw count alone cannot measure whether the
probabilities were better for individual fixtures.

## Evaluation

**Keep v32.** All three scores improved with season restarts and
worsened with continuous history. Every favorite was unchanged. The
same 97 draws appeared in both evaluation samples. With restarts,
41 games through the first draw dates retained their original forecasts.
With continuous history, a draw was already on record before evaluation.

| History | Games | Changed | Half Brier, v32 → trial | Log loss, v32 → trial | Draw error, v32 → trial |
|---|---:|---:|---:|---:|---:|
| Restart | 904 | 860 | 0.220545 → 0.220395 | 0.770743 → 0.769243 | 0.095468 → 0.095330 |
| Continuous | 920 | 914 | 0.209718 → 0.209723 | 0.731845 → 0.731863 | 0.092088 → 0.092095 |

With restarts the trial expected 72.3 draws against v32's 74.5. It
underestimated the total by more, yet improved the average squared
draw error, particularly in 2014 and 2015. Half Brier and log loss
fell in all three seasons. In 2013 half Brier improved despite worse
draw estimates because the difference between the two win probabilities
was closer to the result. See the [score breakdown](handball_draws.csv).

With continuous history the trial cut the expected count from 85.93 to
85.73. Half Brier rose in all three seasons. Only in 2014 did draw
error and log loss fall. A smaller fixed share of the trial probabilities
cannot fix the failure on these games. All three losses are convex along
that mixture and their [initial derivatives](paired.py) at v32 were
positive (+0.00000526, +0.00001783 and +0.00000610 in table order).

In 20,000 paired resamples of whole seasons the 95% interval for half
Brier change was −0.000215 to −0.000073 with restarts and +0.000002
to +0.000011 with continuous history. These three seasons from a
single league give limited information about future performance.

## Reproduction

Use the [local inputs](sports.md#reproduce). The [trial](handball_draws.py)
uses the [draw replay](rare_draws.py) and checks the existing handball
baseline for every evaluation season.

```sh
python -m research.league_blend.handball_draws --development
python -m research.league_blend.handball_draws --check
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0.
