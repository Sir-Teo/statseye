# Baseball runs allowed at five-game intervals

## Decision rule

Compare with v55 using the [baseball winner benchmark](baseball_one_run.md).
Develop on MLB 2004–13 and 2020–22. Fix one rule before evaluating
2014–19 and 2023–25 separately. Use automatic draws without promotion.
Restart each season and separately carry history from 2004 or 2020.
Score after at least two earlier games including a win. Predict the
entire UTC date before using any of its results.

Require lower game-weighted half Brier and natural log loss for each
period under both histories. Also require both scores to improve after
[swings in form](swing.md) pooled across periods under each history.
Require at least as much correct-pick credit across periods overall and
after swings under each history. Split credit among joint favorites.
Keep swing labels out of forecasts. Preserve draws, Quick, Adaptive,
rating updates, season debuts, neutral fixtures and other sports.
Report paired intervals from resampling whole seasons 20,000 times.
The evaluation games have appeared in earlier studies. Keep the rule
fixed once evaluation starts.

## Calculation

The [earlier five-game study](baseball_cycle.md) used one large
margin. Here we test whether runs allowed recur over several such
intervals. Scores and dates cannot identify pitchers or how long they
played. A suspended game's completion date may differ from its start.

For each team use the fifth, tenth and fifteenth most recent game
this season. Require a gap of 5–7 days for the first, 10–14 for the
second and 15–21 for the third. Count each game of a doubleheader
when locating those games, but never use a score from a date on
which that team played more than once.

Let L be total runs divided by twice the number of completed games
with valid scores this season. Each qualifying game contributes
one minus the runs allowed divided by L, with a minimum of −3.
Use zero for any missing or disqualified game. Divide the sum by
three. This shrinks short records toward the league average.

Add 0.04 times the home team's value minus 0.04 times the visitor's
value to the final home win log odds given a decisive result. Cap
the change at ±0.10. Skip the adjustment for neutral games, season
debuts or when the league has no runs recorded. The favorite can
change.

## Development

We checked runs scored, runs allowed, margins, wins and low opponent
scores. We compared individual lags, calendar gaps, recent averages,
one to seven five-game intervals and deviations from a team's own
recent average. We varied the cap on runs allowed and tried weights
from 0.01 to 0.10. Three intervals passed the development checks
at 0.03, 0.04 and 0.05. We chose the middle weight. Five intervals
often gave larger probability gains, but picks after swings with
continuous history were less consistent. These choices favor the
development scores.

In the [development replay](baseball_prevention_development.csv)
both probability losses fell in all six required comparisons. With
restarts, the trial gained 23 correct picks across 29,942 games and
28 after swings. With continuous history it gained 44 across 30,050
games and five after swings. Most of those gains came from 2004–13.
In 2020–22 alone it lost three correct picks after swings with
restarts and one with continuous history.

## Evaluation

**Keep v55.** Both probability scores improved in all six comparisons.
The trial gained 22 correct picks overall with restarts and 15 with
continuous history. After swings it gained six with continuous history
but lost seven with restarts. That loss fails the winner benchmark.

| MLB sample | History | Games | Half Brier, v55 → trial | Log loss, v55 → trial | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 2014–19 | Restart | 14,539 | 0.244472 → 0.244391 | 0.682663 → 0.682496 | 419 | +27 |
| 2023–25 | Restart | 7,270 | 0.244653 → 0.244591 | 0.682335 → 0.682206 | 169 | −5 |
| After swings, both periods | Restart | 7,107 | 0.245325 → 0.245240 | 0.685096 → 0.684929 | 193 | −7 |
| 2014–19 | Continuous | 14,577 | 0.243577 → 0.243502 | 0.680771 → 0.680616 | 331 | +11 |
| 2023–25 | Continuous | 7,289 | 0.243480 → 0.243434 | 0.679870 → 0.679775 | 162 | +4 |
| After swings, both periods | Continuous | 7,107 | 0.244653 → 0.244573 | 0.683592 → 0.683438 | 156 | +6 |

In each history both losses fell in three of six earlier seasons and
two of three recent seasons. The [paired results](baseball_prevention.csv)
include 95% intervals for the changes. All six comparisons include
zero for each metric. The two histories overlap.

## Why the swing results diverged

We [matched the 7,107 games](baseball_prevention_picks.csv) after
swings by season, time, event and teams. We verified identical outcomes
and identical adjustments before the cap. The underlying v55 odds
differed enough that only 32 games changed favorites under both
histories.

| Games that changed favorite | Games | Correct with v55 | Correct with trial | Net correct |
|---|---:|---:|---:|---:|
| Both histories | 32 | 18 | 14 | −4 |
| Only with restarts | 161 | 82 | 79 | −3 |
| Only with continuous history | 124 | 57 | 67 | +10 |

In 2023 alone the trial lost ten correct picks after swings with
restarts, seven of them on games that switched only in that replay.
In 2017 it gained twelve, nine on games switching only with restarts.

In each history the entire pooled improvement in both probability
scores after swings came from games that kept their favorites.
Games that changed favorites raised both losses slightly even in the
continuous replay, where more picks were correct. The last two
columns in the matched table give each group's contribution to the
mean loss change across all swing games in its period. We kept the
rule fixed after this diagnosis.

## Reproduce

Use the [local archive setup](sports.md#reproduce). The [trial](baseball_prevention.py)
checks the scores and decision. The [matched replay](baseball_prevention_picks.py)
reproduces the swing totals before comparing favorites.

```sh
python -m research.league_blend.baseball_prevention --development --check
python -m research.league_blend.baseball_prevention --check
python -m research.league_blend.baseball_prevention_picks --check
```
