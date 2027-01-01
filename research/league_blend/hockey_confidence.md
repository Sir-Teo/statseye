# Hockey confidence from goals per game

## Decision rule

Test one fixed rule against [v52](v52.csv) with the existing
[NHL benchmark](hockey_rates.md). The [goal share](hockey_share.md)
and [goals conceded](hockey_conceded.md) trials lowered both probability
losses overall but each lost correct picks under one history. Those
results motivated a separate confidence test. The seasons have been
used repeatedly and cannot establish prospective performance.

Require lower game-weighted half Brier and natural log loss on 1992–98
and on 1970–79 and 1999–2003 pooled. Require both gains with annual
restarts and with continuous history. Preserve every favorite including
ties, draw probabilities, Quick and Adaptive forecasts, model updates,
season debuts, neutral fixtures, explicit draw modes and other sports.
Use automatic draws. Forecast a whole UTC date before learning the
results. Start scoring after two earlier results including a win.

Report [swings in form](swing.md), 2010–15 and the 1917–49 stress test
separately. Use continuous history from 1980 for 1992–98, from 2005
for 2010–15 and from the beginning of each other period.

## Calculation

Use completed games this season with both scores available. Let L be
the league average goals per game, counting goals by both sides.
Require a positive average and at least one such game for each team.
For a team with N games and T goals by both sides, calculate its rate
as (T + 5 × L) / (N + 5). This adds five games at the league average.

Let z be the final log odds of a home win conditional on a decisive
result. Add 0.20 times the natural logarithm of the visitor's rate
divided by the host's. Limit the magnitude to the smaller of 0.10 and
half the absolute value of z. Skip matches with draw probability at
least one third or win probabilities within 1e-15. This moves the odds
toward the team whose games have fewer goals and protects the favorite.

## Development

Develop on seasons starting in 1950–69, 1980–91 and 2005–09. We
compared differences in scoring rates, log ratios and a log ratio
combined with squared scoring imbalance. We also estimated the
coefficient from earlier outcomes by a regularized logistic regression
step around the baseline odds, using only earlier decisive games. We
tried centering the coefficient on zero or 0.20. Learning from zero was
unreliable with restarts. A fixed coefficient was more consistent.

For the log ratio we examined 5, 10, 20 and 40 extra games and weights
from 0.10 through 0.40 in steps of 0.10, capping the log ratio at ±0.50
before weighting. We chose five games and 0.20 because that combination
had the largest improvement in the weakest comparison after omitting
any one season from scoring. This search favors development results.
Freeze the calculation before the evaluation replay.

Both losses fell in all six [development comparisons](hockey_confidence_development.csv)
and in all six after swings. In the [annual breakdown](hockey_confidence_development_annual.csv),
half Brier fell in 25 of 37 seasons under each history. Log loss fell
in 25 with restarts and 26 with continuous history. The gains in each
period held after omitting any single season from scoring.

## Decision

**Use the adjustment in experimental Blend v53 with automatic draws.**
Both losses fell in all four required comparisons. Every favorite stayed
the same. The two histories overlap and do not count as independent
replications. The [paired replay](hockey_confidence.csv) uses the same
games and control scores as the earlier NHL winner trials.

| Sample | History | Games | Affected | Half Brier, v52 → v53 | Log loss, v52 → v53 |
|---|---|---:|---:|---:|---:|
| 1992–98 | Restart | 6,982 | 6,873 | 0.2896477 → 0.2895403 | 0.9598891 → 0.9596201 |
| 1992–98 | Continuous | 7,029 | 6,873 | 0.2877953 → 0.2877077 | 0.9552154 → 0.9549953 |
| Transfer | Restart | 12,738 | 12,546 | 0.2815436 → 0.2815044 | 0.9441414 → 0.9440612 |
| Transfer | Continuous | 12,801 | 12,546 | 0.2783216 → 0.2782844 | 0.9350791 → 0.9350039 |

In [annual scores](hockey_confidence_annual.csv), the four comparisons
still passed after removing any one season from scoring while keeping
the training history intact. We estimated paired 95% intervals for v53
minus v52 by resampling whole seasons 20,000 times. Only the 1992–98
restart intervals exclude zero.

| Sample | History | Seasons with lower half Brier / log loss | Half Brier interval | Log loss interval |
|---|---|---:|---:|---:|
| 1992–98 | Restart | 6 / 6 of 7 | −0.000148 to −0.000059 | −0.000370 to −0.000150 |
| 1992–98 | Continuous | 6 / 6 of 7 | −0.000201 to +0.000027 | −0.000501 to +0.000057 |
| Transfer | Restart | 9 / 10 of 15 | −0.000083 to +0.000011 | −0.000197 to +0.000055 |
| Transfer | Continuous | 8 / 9 of 15 | −0.000086 to +0.000036 | −0.000207 to +0.000062 |

## Where performance varied

With restarts the transfer improvement came from 1999–2003. Both
losses rose slightly in 1970–79. With continuous history both losses
fell in each transfer period.

| Other checks | History | Games | Half Brier change | Log loss change |
|---|---|---:|---:|---:|
| 1970–79 | Restart | 6,687 | +0.0000016 | +0.0000198 |
| 1970–79 | Continuous | 6,735 | −0.0000208 | −0.0000270 |
| 1999–2003 | Restart | 6,051 | −0.0000844 | −0.0001908 |
| 1999–2003 | Continuous | 6,066 | −0.0000554 | −0.0001287 |
| 1992–98 after swings | Restart | 1,425 | −0.0000032 | −0.0000262 |
| 1992–98 after swings | Continuous | 1,425 | +0.0000061 | +0.0000070 |
| Transfer after swings | Restart | 2,315 | −0.0000864 | −0.0002022 |
| Transfer after swings | Continuous | 2,315 | −0.0000584 | −0.0001477 |
| 2010–15 | Restart | 6,838 | −0.0000274 | −0.0000553 |
| 2010–15 | Continuous | 6,870 | −0.0000224 | −0.0000454 |
| 1917–49 | Restart | 4,974 | −0.0001543 | −0.0003227 |
| 1917–49 | Continuous | 5,055 | −0.0001423 | −0.0002691 |

The 2010–15 continuous gains reversed when omitting 2015 from scoring.
Neither 2010–15 nor 1917–49 entered the decision. Low totals can reflect
the schedule, offense or defense. Scores alone cannot distinguish them.

## Reproduction

Use the [local NHL data](sports.md#reproduce). The [replay](hockey_confidence.py)
compares each scored forecast with an independent calculation. It checks
that every favorite stays unchanged and that the annual and aggregate
scores match. The [eight-sport comparison](v53.csv) checks other sports.
The [archive](archive.md) includes both development and evaluation games.

```sh
python -m research.league_blend.hockey_confidence --development --check
python -m research.league_blend.hockey_confidence --check
python -m research.league_blend.hockey_confidence --annual
python -m research.league_blend.sports --version v53 --check
python -m research.league_blend.sports --version v53 --generic --check
python -m research.league_blend.archive --version v53 --check
```
