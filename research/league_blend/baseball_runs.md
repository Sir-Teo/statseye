# Does the run total in earlier baseball games help predict the winner?

## Decision rule

Use the [baseball benchmark for changes of favorite](close.md) against
[v42](v42.csv), including the [additional checks after swings](baseball_weights.md).
Develop on MLB 2004–13 and 2020–22. Fix one rule before scoring 2014–19
and 2023–25 separately, with season restarts and with continuous history
from 2004 and 2020 respectively. Score after two earlier results including
a win. Withhold complete dates, including doubleheaders.

Require lower game-weighted half Brier and natural log loss in all four
comparisons. Also require both improvements on games after a [swing in
form](swing.md) pooled across the two evaluation periods under each history.
Require no net loss of correct picks across periods under either history
both overall and after swings. Split credit among tied favorites. Preserve
Quick, Adaptive, draw probabilities, debuts, training and all other sports.
Use swings only for reporting. Resample whole seasons with paired forecasts.
These games have informed earlier studies. Leave the rule fixed after scoring.

## Calculation

Use earlier results with both scores in the current season. Let L be the
league average number of runs by both teams combined. For each team,
calculate the following value twice, once across all its games and once
across just its away games. Exclude neutral appearances from the away
count. Let G be the total runs by both sides in the selected games and N
the number of those games.

```text
relative scoring = (G / L − N) / (40 + N)
```

This measures how far scoring is above the league average, adding 40
games at that average to limit the effect of short histories. Subtract
the host's two values from the visitor's two values and divide by eight.
Add that amount, capped at ±0.10, to the final home win log odds given a
decisive result. Leave the forecast alone if either team lacks a scored
game this season or the league average is zero.

The rule favors the team whose earlier games had fewer runs. It gives
extra weight to away games to reduce the influence of a team's home
park. The inputs cannot separate batting, pitching, fielding or park
effects. Away games can also reflect the opponents faced.

## Development

We examined scoring and runs conceded over the season, recent dates
and results every fifth game in each team's schedule. We also
compared scoring relative to the league at home, away and across all
venues, trying several amounts of shrinkage and different weights.
The all-venue result in 2004–13 depended on which seasons we included.
Using away games alone lost picks after swings. For the selected rule,
the overall half Brier gains in each period and history survived
dropping the scores from any single season. This search favors the
selected rule on development games.

| MLB seasons | History | Games | Half Brier, v42 → trial | Log loss, v42 → trial | Net correct |
|---|---|---:|---:|---:|---:|
| 2004–13 | Restart | 24,207 | 0.245133 → 0.245106 | 0.683795 → 0.683743 | +12 |
| 2004–13 | Continuous | 24,295 | 0.244374 → 0.244337 | 0.682301 → 0.682228 | +22 |
| 2020–22 | Restart | 5,735 | 0.241971 → 0.241895 | 0.676955 → 0.676803 | −6 |
| 2020–22 | Continuous | 5,755 | 0.241198 → 0.241128 | 0.675338 → 0.675200 | +10 |

After swings, both losses fell in 2004–13 and rose in 2020–22.
Across 9,801 development games after swings, both losses fell with
each history. Correct picks increased by five with restarts and
stayed level with continuous history.

## Evaluation

**Keep v42.** Across both evaluation periods, the trial gained 37
correct picks in 21,809 games with restarts and 32 in 21,866 games
with continuous history. Both probability losses rose in 2023–25
and after swings pooled across the two periods. The trial lost
three correct picks after swings with restarts. The two histories
overlap.

| MLB sample | History | Games | Half Brier, v42 → trial | Log loss, v42 → trial | Picks changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 2014–19 | Restart | 14,539 | 0.244472 → 0.244441 | 0.682663 → 0.682601 | 356 | +40 |
| 2014–19 | Continuous | 14,577 | 0.243577 → 0.243553 | 0.680771 → 0.680723 | 244 | +24 |
| 2023–25 | Restart | 7,270 | 0.244653 → 0.244685 | 0.682335 → 0.682400 | 127 | −3 |
| 2023–25 | Continuous | 7,289 | 0.243480 → 0.243505 | 0.679870 → 0.679922 | 128 | +8 |
| Pooled after swings | Restart | 7,107 | 0.245325 → 0.245330 | 0.685096 → 0.685107 | 157 | −3 |
| Pooled after swings | Continuous | 7,107 | 0.244653 → 0.244658 | 0.683592 → 0.683607 | 122 | +20 |

The 2023–25 probability losses fell in 2023 alone. They rose in
both 2024 and 2025 under each history. With continuous history in
2025 the model gained seven correct picks even as the scores
worsened. Both scores improved in the 2014–19 games after swings,
but that gain was too small to offset the 2023–25 losses.

The [paired scores](baseball_runs.csv) include 95% intervals from
20,000 resamples of whole seasons. All six intervals for half Brier
change and all six for log loss change in the table above include
zero. In 2014–19 with restarts the interval for the change in correct
pick rate was +0.062 to +0.508 percentage points. It included zero
in the other five comparisons.

### Can a smaller adjustment pass?

No positive fraction of this adjustment up to its tested weight can
improve 2023–25 log loss. The [lower bound](baseball_weights.py)
uses the tangent to log loss at the original odds, accounting for
the ±0.10 cap as the weight changes. Both decisive outcomes stayed
above the scoring floor and draw probabilities stayed fixed. The
lower bounds on the increase in mean log loss per unit of trial
weight were +0.0000423 with restarts and +0.0000293 with continuous
history. This conclusion applies to the tested data and direction.

## Reproduce

Use the [local inputs](sports.md#reproduce). The [trial](baseball_runs.py)
checks both component forecasts, the draw probability and the adjustment
for every scored fixture. It also verifies [v42's baseball control scores](baseball_weights.csv),
the saved comparison and the adoption decision.

```sh
python -m research.league_blend.baseball_runs --development
python -m research.league_blend.baseball_runs --check
```
