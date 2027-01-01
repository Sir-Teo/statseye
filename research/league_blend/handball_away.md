# Do recent away fixtures improve handball forecasts?

## Decision rule

Use the [handball schedule benchmark](handball_schedule.md) against
[v37](v37.csv). Develop on Bundesliga seasons starting in 2010–12.
Fix one rule before evaluating 2013–15. These historical matches have
been used in other trials. Do not change the rule after evaluation.

Require strictly lower game-weighted half Brier and natural log loss
and at least as many correct picks under each history. Split credit
among joint favorites. Restart each season and separately carry history
forward from 2010. Use promotion and automatic draws. Score after
two earlier results including a win and withhold the entire forecast
date. Preserve Quick, Adaptive, draw probabilities, neutral fixtures,
debuts, rating updates and other sports. Report the affected games,
each season and uncertainty from paired resampling of whole seasons.

## Calculation

For a non-neutral fixture where both teams have played this season,
count each team's away games on the preceding 14 days, including
day 14. Exclude neutral games and games in earlier seasons. Add
0.10 times the host's count minus 0.10 times the visitor's count
to the home win log odds conditional on a decisive result. Cap the
change at ±0.20. Divide the probability left after draws using
these odds.

## Development

We compared rest days, previous venues, differences in games played,
recent fixture counts and counts weighted toward recent days. A team
with more away games in the preceding two weeks tended to outperform
its forecast. In 421 of the 482 affected games it was the home side.
It won 55.3% of those 421 games against a mean 54.0% forecast with
restarts and 54.1% with continuous history. This could reflect the
order of the fixtures or the opponents faced.

We varied the window, weight and cap. With a 14-day window, a weight
of 0.10 and a cap of two extra games, both losses fell in all three
development seasons with each history. Capping the difference at one
game raised both losses in 2011 with restarts. The choice among many
alternatives makes the development gains optimistic.

## Evaluation

**Keep v37.** The trial raised both probability losses under each
history. Among the 449 games where it moved the odds, it changed
16 favorites with restarts and seven with continuous history.

| Season starts | History | Games | Half Brier, v37 → trial | Log loss, v37 → trial | Net correct |
|---|---|---:|---:|---:|---:|
| 2010–12 development | Restart | 902 | 0.204853 → 0.204574 | 0.723673 → 0.722886 | +2 |
| 2010–12 development | Continuous | 913 | 0.197534 → 0.197258 | 0.698094 → 0.697361 | +2 |
| 2013–15 evaluation | Restart | 904 | 0.220545 → 0.220650 | 0.770743 → 0.771166 | −3 |
| 2013–15 evaluation | Continuous | 920 | 0.209718 → 0.209936 | 0.731845 → 0.732721 | +2 |

With restarts, both losses fell on the 372 games where the home
team had more recent away fixtures. The other 77 affected games
erased those gains. With continuous history both groups had higher
losses. The [paired scores](handball_away.csv) include each season
and the affected games. Negative loss changes below favor the trial.

| Season | History | Games | Half Brier change | Log loss change | Net correct |
|---|---|---:|---:|---:|---:|
| 2013 | Restart | 301 | +0.000194 | −0.000246 | 0 |
| 2014 | Restart | 336 | −0.000049 | +0.000654 | −3 |
| 2015 | Restart | 267 | +0.000196 | +0.000886 | 0 |
| 2013 | Continuous | 306 | +0.000496 | +0.000316 | 0 |
| 2014 | Continuous | 342 | −0.000060 | +0.001121 | +1 |
| 2015 | Continuous | 272 | +0.000255 | +0.001199 | +1 |

Resampling whole seasons 20,000 times with paired forecasts gave
95% intervals for the change in half Brier of −0.000049 to +0.000196
with restarts and −0.000060 to +0.000496 with continuous history.
For log loss the corresponding intervals were −0.000246 to +0.000886
and +0.000316 to +0.001199. These intervals describe only three
seasons from one competition.

With continuous history the [log loss slope](paired.py) at zero
weight was +0.000457 for scaling this adjustment. Holding draw
probabilities fixed makes log loss convex along that path and no
observed probability reached the scoring floor. Reducing the weight
alone cannot pass the continuous log loss requirement.

## Where Quick and Blend disagreed

In the [433-season archive](archive-v37.csv), handball was the only
sport in which Blend had fewer correct picks than Quick under both
histories. For this diagnostic we matched the archive's scoring
threshold of 20 prior results with continuous history. This removes
18 early development games. Restarts still require two prior results.
The table counts correct picks only when Quick and v37 had different
favorites. The trial used the same rule regardless of disagreement.

| Seasons | History | Disagreements | Quick correct | v37 correct | Trial correct |
|---|---|---:|---:|---:|---:|
| 2010–12 | Restart | 33 | 15 | 16 | 17 |
| 2013–15 | Restart | 35 | 19 | 14 | 15 |
| 2010–12 | Continuous | 16 | 10 | 5 | 6 |
| 2013–15 | Continuous | 9 | 3 | 3 | 2 |

With restarts in 2013–15, the trial gained one pick where the
forecasts disagreed but lost four where they agreed. With continuous
history the entire five-pick deficit against Quick arose in 2010–12.
In 2013–15 both methods correctly picked three of the nine disputed
games. The sample gives little evidence for a general rule to prefer
Quick in close decisions.

## Reproduce

Use the [local inputs](sports.md#reproduce). The [replay](handball_away.py)
checks Quick, Adaptive and the draw probability game by game. It also
checks the [control](handball.csv), saved scores and both decisions.

```sh
python -m research.league_blend.handball_away --development
python -m research.league_blend.handball_away --check
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0.
