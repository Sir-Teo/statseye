# Handball forecasts when teams reverse venues

## Decision rule

Use the [handball winner benchmark](handball_quality.md) against v54.
Develop on Bundesliga seasons starting in 2010–12. Freeze one rule
before scoring 2013–15. Require lower game-weighted half Brier and
natural log loss with at least as much credit for correct picks, both
with season restarts and with continuous history from 2010. Share
credit among joint favorites. Keep the rule fixed after evaluation.

Use promotion and automatic draws. Forecast each entire UTC date
before learning any results from it. Score after two earlier results
including a win. Preserve Quick, Adaptive, draw probabilities, first
meetings, neutral fixtures, rating updates and other sports. Report
each season, affected games, changed favorites and paired intervals
resampling whole seasons. Earlier studies used these games. The
comparison is retrospective.

## Calculation

A surprising first meeting already affects both teams' ratings.
Test whether reducing its influence when they next meet can improve
accuracy. Require exactly one earlier meeting this season, opposite
home and away roles and both games at non-neutral venues.

Let M be the earlier host's margin of victory, negative for a loss.
Let Z be the natural log ratio of its v54 win probability to the
visitor's before that date, or zero if scoring had not started.
Divide M by the current league root mean square margin S. Skip the
change if S is zero. Add the following to the **current** host's
log odds of winning conditional on a decisive result.

    clip(0.10 × (M / S − 0.50 × Z), −0.25, 0.25)

Half the earlier log odds approximates the expected margin in units
of S. If the earlier host exceeded expectations, the adjustment now
helps its opponent. The previous forecast stays fixed even as S
changes.

## Development

We checked earlier outcomes, margins, pregame odds, total goals and
the gap between actual and expected results. We examined time between
meetings, expected margins from 0.40 to 0.60 times earlier log odds,
and weights from 0.05 to 0.25. We chose 0.50 and 0.10 because half
Brier fell each season and no season lost picks under either history.
Selection on these games favors the chosen rule.

The [development comparison](handball_rematches_development.csv)
gained three correct picks with both histories. With restarts half
Brier fell from 0.204853 to 0.204658 and log loss from 0.723673 to
0.723440 on 902 games. With continuous history they fell from
0.197534 to 0.197253 and 0.698094 to 0.697391 on 913 games.
Log loss rose slightly in 2010. The forecasts changed in 455 games
with restarts and 456 with history.

## Evaluation

**Keep v54.** Both probability losses fell under both histories, but
the adjustment cost two correct picks with continuous history. It
changed probabilities in 460 games in each replay.

| History | Games | Half Brier, v54 → trial | Log loss, v54 → trial | Accuracy, v54 → trial | Net correct |
| --- | ---: | ---: | ---: | ---: | ---: |
| Season restarts | 904 | 0.220545 → 0.220224 | 0.770743 → 0.769900 | 67.26% → 67.59% | +3 |
| Continuous | 920 | 0.209718 → 0.209616 | 0.731845 → 0.731604 | 68.91% → 68.70% | −2 |

The [season results](handball_rematches.csv) show lower losses in
all three seasons with restarts and in 2014 and 2015 with continuous
history. In season order, the changes in correct picks were 0, +1,
+2 with restarts and −1, −2, +1 with continuous history.

We matched all 904 shared fixtures by season, time, event and teams
and checked that the outcomes agreed. The six games that switched
favorites with restarts went from one correct pick to four. Seven
different games switched with continuous history, going from four
correct to two. The extra 16 games in that replay kept their favorites.
In both replays, the games that kept their favorites improved on
both probability scores. Grouping by the direction of the adjustment,
both losses fell when the host gained probability and rose when the
visitor gained probability. These groups describe the result. We
did not use them to revise the rule.

Paired 95% intervals for trial minus v54 use 20,000 resamples of
whole seasons. With just three seasons these give limited evidence
about future performance.

| History | Half Brier | Log loss | Accuracy in percentage points |
| --- | ---: | ---: | ---: |
| Season restarts | −0.000564 to −0.000009 | −0.001121 to −0.000386 | 0.00 to +0.75 |
| Continuous | −0.000235 to +0.000113 | −0.000514 to +0.000032 | −0.58 to +0.37 |

## Reproduce

Run from the project root with the Bundesliga archive available.
The second command checks the evaluation scores, matched fixtures
and decision.

```sh
python -m research.league_blend.handball_rematches --development
python -m research.league_blend.handball_rematches --check
```
