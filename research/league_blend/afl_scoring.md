# Australian football scoring at home and away

## Decision rule

Compare with [Blend v43](v43.csv) on the [AFL benchmark](afl_month.md).
Use 2008–17 to develop the rule. Freeze it before scoring 2018–24
with season restarts and with history from 2008. Each history must
lower both game-weighted half Brier and natural log loss, with at
least as many correct picks, splitting credit for ties. These seasons
have appeared in earlier trials. Keep the rule fixed after evaluation.

Use automatic draws and no promotion. Score after two earlier league
results including a win. Predict every game on a date before learning
any of the results. Keep Quick, Adaptive, draw chances, debuts, rating
updates and other sports unchanged. Report each season, paired season
intervals, both possible orders of venues and each direction of change.

## Calculation

Use non-neutral games where both teams have played this season.
Look at the **visitor's** last two appearances this season. Require one
at home and one away with known scores. Skip neutral appearances and
ambiguous ordering if either date includes multiple games for the team.

Let H and A be the points that the visitor itself scored in those
home and away games respectively. Let S be Adaptive's root mean
square margin available before the current date. Without a positive
scale, keep the existing forecast. Otherwise add the following to
the current host's log odds of winning given a decisive result.

```text
clip(0.10 × (A − H) / S, −0.15, +0.15)
```

A visitor that recently scored more at home gets a higher win
probability. This tests whether its last road score receives too
much weight when forecasting another away game. It cannot establish
a cause or account for the physical grounds where games took place.

## Development

We compared scoring, margins, results, volatility and earlier
expectations, including how they varied by venue. We screened for
consistent directions in 2008–12 and 2013–17 with restarts and with
continuous history. The comparison of points scored by venue was
strongest over two games and came mainly from the visitor. It was
weaker over three or more games.

We tried centering each score on the league average, dividing the
difference by the sum of the team's two scores, comparing margins
and comparing total points. Requiring a home and away game allowed
a direct comparison without estimating an average. We tried weights
from 0.03 to 0.15 and caps from 0.075 to 0.15. With a cap of 0.15,
0.10 gave more correct picks under both histories than 0.15, with
lower losses than 0.075. Selection on these seasons is optimistic.

| Development | Games | Half Brier, v43 → trial | Log loss, v43 → trial | Net correct |
|---|---:|---:|---:|---:|
| Restart | 1,875 | 0.202659 → 0.202275 | 0.622706 → 0.621751 | +8 |
| Continuous | 1,900 | 0.195717 → 0.195336 | 0.605324 → 0.604317 | +6 |

## AFL 2018–24

**Keep v43.** The trial improved the probability scores but lost
correct picks with both histories. Of 881 eligible games, ten had
equal scores in the two earlier appearances, leaving 871 adjustments
in each history.

| History | Games | Half Brier, v43 → trial | Log loss, v43 → trial | Favorites changed | Correct, v43 → trial |
|---|---:|---:|---:|---:|---:|
| Restart | 1,345 | 0.216384 → 0.216105 | 0.653338 → 0.653040 | 31 | 879 → 876 |
| Continuous | 1,359 | 0.211274 → 0.211099 | 0.643083 → 0.642927 | 24 | 905 → 903 |

The [season and group scores](afl_scoring.csv) show how the gains
varied. When the visitor had played at home most recently, both
losses fell under both histories but correct picks fell by five and
one respectively. When it had played away most recently, both
losses rose. The initial log loss slope in that group was positive
under each history for both probability and log odds mixtures.
By convexity, smaller positive weights would still raise log loss
in that group.

Across the 508 games where the visitor gained probability, both
losses fell but correct picks declined by three and two. Across the
363 games where the host gained probability, log loss rose and net
correct picks were unchanged.

### Season sensitivity

Half Brier and log loss each fell in four of seven seasons with
restarts and three with continuous history. Leaving 2019 out of
scoring reversed both pooled gains in each history. Leaving 2021
out reversed both log loss gains. Earlier games stayed in training
in each calculation.

Paired 95% intervals from 20,000 whole-season resamples for the
change in half Brier were −0.001035 to +0.000457 with restarts and
−0.000824 to +0.000452 with continuous history. For log loss they
were −0.002009 to +0.001443 and −0.001696 to +0.001344. The small
sample leaves the direction of future changes uncertain.

## Reproduce

Use the [local AFL inputs](sports.md#reproduce). The [replay](afl_scoring.py)
checks the control against the [earlier trial](afl_favorites.csv).
The [study tests](../test_league_blend_study.py) verify the results
when omitting seasons.

```sh
python -m research.league_blend.afl_scoring --development
python -m research.league_blend.afl_scoring --check
```
