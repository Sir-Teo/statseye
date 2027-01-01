# Do total goals in earlier wins improve handball forecasts?

## Decision rule

Follow the [handball benchmark](handball_away.md) against [v41](v41.csv).
Develop on Bundesliga seasons starting in 2010–12 and evaluate one fixed
rule on 2013–15. Require lower game-weighted half Brier and natural log
loss and at least as many correct picks under **each** history. Split
credit among tied favorites. Restart each season and separately carry
history from 2010. Use promotion and automatic draws, learn complete dates
together and score after two earlier results including a win. Keep Quick,
Adaptive, draw probabilities, neutral forecasts, season debuts, rating
updates and other sports unchanged. Report affected games, each season
and paired intervals from resampling seasons. These evaluation games have
appeared in earlier studies. Leave the rule fixed after evaluation.

## Calculation

Use earlier games this season with both scores available. For each team,
sum the difference between the league mean match total and the match total
in each of its wins. Divide by its number of games including draws and
losses plus four. The four extra games shrink short records toward zero.
Use today's pregame league mean for all earlier wins. If either team lacks
a scored game this season, leave the forecast alone.

Subtract the visitor's value from the host's. Divide by Adaptive's root
mean square margin over the available history and multiply by 0.30.
Cap this change to the decisive home win log odds at ±0.25 and preserve
the draw forecast. Skip neutral fixtures and games without a usable scale.
At a fixed winning margin, a lower total means fewer goals conceded.
Opponent strength and playing style could also explain the difference.

## Development

We explored goal shares, scoring averages and variability, and totals
split by match result and venue. Low totals in wins stood out because
both losses fell in all three development seasons under both histories.
Those results reflect selection on the development games.

| History | Games | Half Brier, v41 → trial | Log loss, v41 → trial | Net correct picks |
|---|---:|---:|---:|---:|
| Restart | 902 | 0.204853 → 0.204477 | 0.723673 → 0.723007 | +3 |
| Continuous | 913 | 0.197534 → 0.197232 | 0.698094 → 0.697516 | 0 |

## Evaluation

**Keep v41.** Both losses increased under each history. With continuous
history the trial gained five correct picks across eight changes of
favorite. With restarts it lost five across 19 changes. Eight of the
nine changes in 2014 with restarts turned correct picks into misses.
That was the only season where both probability scores improved.

| History | Games | Half Brier, v41 → trial | Log loss, v41 → trial | Net correct picks |
|---|---:|---:|---:|---:|
| Restart | 904 | 0.220545 → 0.220756 | 0.770743 → 0.771602 | −5 |
| Continuous | 920 | 0.209718 → 0.209822 | 0.731845 → 0.732335 | +5 |

The [paired scores](handball_goals.csv) include the 883 affected games
in each history and the season breakdown. The histories overlap.
The 427 adjustments favoring the host reduced both losses in aggregate.
The other 456 increased both losses by more. These groups were examined
after evaluation.

| Season | History | Games | Half Brier change | Log loss change | Net correct picks |
|---|---|---:|---:|---:|---:|
| 2013 | Restart | 301 | +0.001138 | +0.003613 | +3 |
| 2014 | Restart | 336 | −0.000702 | −0.001745 | −8 |
| 2015 | Restart | 267 | +0.000315 | +0.001031 | 0 |
| 2013 | Continuous | 306 | +0.000903 | +0.002864 | +3 |
| 2014 | Continuous | 342 | −0.000556 | −0.001480 | +1 |
| 2015 | Continuous | 272 | +0.000037 | +0.000295 | +1 |

Paired resampling of whole seasons over 20,000 draws gave 95% intervals
for half Brier changes of −0.000702 to +0.001138 with restarts and
−0.000556 to +0.000903 with continuous history. Log loss intervals
were −0.001745 to +0.003613 and −0.001480 to +0.002864 respectively.
Only three seasons from one competition contribute to each interval.

The [log loss slopes](paired.py) at zero weight for scaling the final
log odds shifts were +0.000496 and +0.000196 respectively. Draw chances
were fixed and no observed outcome reached the scoring floor. Log loss
is convex along this path, so reducing the shifts proportionally cannot
meet the log loss requirement.

## Reproduce

Use the [local inputs](sports.md#reproduce). The [replay](handball_goals.py)
checks Quick, Adaptive and draw probabilities on every scored game.
It verifies the shift limit, [control scores](handball.csv), saved
comparison and both decisions.

```sh
python -m research.league_blend.handball_goals --development
python -m research.league_blend.handball_goals --check
```
