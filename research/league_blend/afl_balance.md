# Australian football confidence and earlier home games

## Decision rule

Use the [AFL confidence benchmark](afl_margins.md) against v54. Develop
on 2008–17 and fix one rule before replaying 2018–24. Require lower
game-weighted half Brier and natural log loss with identical favorites,
including ties, with season restarts and separately with continuous
history from 2008. Use automatic draws without promotion. Preserve
Quick, Adaptive, rating updates, draw probabilities, neutral forecasts,
season debuts, explicit draw modes and other sports.

Predict a full UTC date before learning any of its results. Score
after two earlier results including a win. Report seasons, paired
intervals resampling whole seasons and games where the favorite
gained or lost probability. Keep the rule fixed after evaluation.
Earlier studies used these seasons. The results are retrospective.

## Calculation

Count each team's earlier home and away games this season, excluding
neutral games. Require both teams to have a record. For each team,
divide home minus away games by the number of those games plus four
to reduce the effect of small samples. Sum the two ratios.

Multiply the sum by 0.20 and add it to the magnitude of the final
log odds of a home win given a decisive result. Cap the change at
the smaller of 0.15 and half the original magnitude. Keep the sign.
Skip draw probabilities at least one third and home and away chances
within 1e-15 of each other. A surplus of home games across the two
records thus increases confidence in either favorite. The listed
roles cannot establish how much either team traveled.

## Development

We checked calibration by prior appearances, forecast strength,
agreement between Quick and Adaptive, earlier game totals, margins,
wins, variability and home and away records. We compared averages,
differences and gaps between team records. For the home and away
counts we checked both teams separately and together, weights from
0.10 to 0.30 and scaling the change by the original log odds.
We chose the joint count at 0.20 because both losses fell in each
half of development under both histories and both when raising and
when lowering confidence. The scoring totals alternative lost
ground on continuous log loss in the later half. Selection on these
games favors the chosen rule.

In the [development replay](afl_balance_development.csv), half Brier
fell from 0.202659 to 0.202478 and log loss from 0.622706 to 0.622275
with restarts. Both improved in eight of ten seasons. With continuous
history they fell from 0.195717 to 0.195589 and 0.605324 to 0.604930,
improving in seven seasons. Each replay changed 785 forecasts and
kept every favorite.

## Evaluation

**Use v55 in experimental Blend for Australian football with automatic
draws.** Both losses fell slightly under each history. All favorites
stayed the same. The continuous log loss improvement was only 0.0000025
per game. These gains may not persist.

| History | Games | Half Brier, v54 → v55 | Log loss, v54 → v55 | Accuracy in both |
| --- | ---: | ---: | ---: | ---: |
| Season restarts | 1,345 | 0.2163835 → 0.2163651 | 0.6533383 → 0.6532918 | 65.35% |
| Continuous | 1,359 | 0.2112743 → 0.2112706 | 0.6430831 → 0.6430806 | 66.59% |

The [annual scores](afl_balance.csv) show improvements on both
measures in 2018, 2019, 2022 and 2024. Both losses rose in 2020
and 2021. In 2023 they rose with restarts and fell with continuous
history. In both replays, omitting 2024 from the scores would reverse
both overall improvements.

Each replay raised confidence in 311 games and lowered it in 325.
Both probability losses improved in the first group and worsened in
the second. That split differs from development, when both groups
improved. We kept the rule fixed.

All paired 95% intervals include zero. They use 20,000 resamples of
the seven whole seasons, keeping the forecasts together. Negative
changes favor v55. The two histories overlap.

| History | Half Brier change | Log loss change |
| --- | ---: | ---: |
| Season restarts | −0.000184 to +0.000168 | −0.000422 to +0.000382 |
| Continuous | −0.000206 to +0.000233 | −0.000447 to +0.000517 |

## Earlier seasons and form

The [Australian football archive breakdown](afl_balance_archive.csv)
includes development and evaluation together, with the continuous
comparison starting at 20 previous games. All favorites and draw
probabilities stayed fixed. Both losses fell in all three restart
ranges. In the 329 games after a [large swing in form](release.md#when-did-blend-help),
half Brier rose from 0.1996405 to 0.1996471 and log loss from
0.6220793 to 0.6221446.

## Reproduce

Use the [local archive setup](sports.md#reproduce). The [replay](afl_balance.py)
compares the application with the independent calculation on every scored
game, checks the pre-change forecasts against the [last AFL revision](afl_month.csv)
in evaluation and verifies both tables. The [eight-sport snapshot](v55.csv)
and [433-season comparison](archive.md) also cover other sports.

```sh
python -m research.league_blend.afl_balance --development --check
python -m research.league_blend.afl_balance --check
python -m research.league_blend.sports --version v55 --check --workers 4
python -m research.league_blend.sports --version v55 --generic --check --workers 4
python -m research.league_blend.archive --version v55 --check --workers 6
python -c 'from research.league_blend.afl_balance import archive_scores; archive_scores().check("research/league_blend/afl_balance_archive.csv")'
```
