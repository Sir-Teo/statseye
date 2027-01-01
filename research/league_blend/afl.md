# Updating the ratings of past opponents in Australian football

## Decision rule

Use the [eight-sport split](sports.md#reproduce) for the AFL. Develop on
2008–17. Score 2018–24 once against v19, keeping the rules fixed. Require
lower game-weighted half Brier and natural log loss with season restarts
and with continuous history from 2008. Review changes in correct picks
with tied credit, including results by season. Keep Quick, Adaptive, draws,
debut forecasts and other sports unchanged. Start after at least two
earlier games including a decisive result. Learn all results on a date
together after forecasting every fixture on it.

The [comparison with Adaptive](error_parts.md) motivated this trial. The
evaluation seasons have appeared in previous studies. The comparison is
retrospective and leaves future performance uncertain.

## Development

The existing margin rating uses each opponent’s strength as estimated
when the teams met. A large win against an early opponent might be less
impressive once that opponent has played several more games. Test a
second rating that revisits all earlier opponents this season.

We explored changes to confidence and model weights, recent results,
earlier meetings, team differences by venue and several choices of
carry, shrinkage, slope and weight for the second rating. We selected a
quarter weight because the gains held across most development seasons
and it gained correct picks under both histories. Selection makes these
estimates optimistic.

| History | Games | Half Brier, v19 → trial | Log loss, v19 → trial | Seasons improving both | Picks gained |
| --- | ---: | ---: | ---: | ---: | ---: |
| Restart | 1,875 | 0.203266 → 0.202485 | 0.627480 → 0.625668 | 9 of 10 | 3 |
| Continuous | 1,900 | 0.196234 → 0.195765 | 0.607175 → 0.606203 | 7 of 10 | 7 |

## Fixed calculation

Use the [football rating](football.md#fixed-calculation) with an initial
rating of zero and a fixed prior of 80% of the previous season’s rating,
weighted like two games. Cap each margin at three times the root mean
square margin available before its date, leaving it uncapped when no
scale is available. Subtract 0.15 times that scale from the home margin
at non-neutral venues. After each date, run four simultaneous updates.
Each team’s new rating is the sum of its adjusted margins, the current
ratings of its earlier opponents once per meeting, and twice its prior,
divided by its number of games this season plus two.

Skip the adjustment if either team has never played in the history.
Otherwise take twice the home minus away rating difference divided by
the current scale. Add 0.30 for a non-neutral host and clip to ±4.
Move v19’s conditional home win log odds a quarter of the way toward
this estimate. Keep the original draw probability. The adjustment does
not feed back into either input model or the calibration updates.

## Results

**Keep v19.** The trial made more correct picks in both histories.
It also lowered both probability losses with restarts. With continuous
history both losses rose and only two of seven seasons improved on
either score.

| History | Games | Half Brier, v19 → trial | Log loss, v19 → trial | Picks changed | Correct picks gained |
| --- | ---: | ---: | ---: | ---: | ---: |
| Restart | 1,345 | 0.216761 → 0.216396 | 0.657018 → 0.656119 | 22 | 6 |
| Continuous | 1,359 | 0.211550 → 0.211672 | 0.643699 → 0.643856 | 26 | 2 |

The six extra correct picks with restarts all came from 2022 on net.
In 2020 and 2021 both losses rose under both histories. The [season
scores](afl.csv) include each season’s changes in favorites and correct
picks. Across 20,000 paired season resamples the middle 95% of half Brier
changes ranged from −0.000711 to +0.000001 with restarts and −0.000309
to +0.000465 with continuous history. Both intervals include zero.

## Reproduce

Use the [local setup](sports.md#reproduce). The [paired replay](afl.py)
checks the control against the [previous AFL study](rare_draws.csv)
season by season and verifies identical input forecasts and draw
probabilities on every scored game.

```sh
python -m research.league_blend.afl --development
python -m research.league_blend.afl --check
```

See the [source licenses](../owned/plan.md#licences).
