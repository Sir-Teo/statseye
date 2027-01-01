# Hockey forecasts and variation in goals conceded

## Decision rule

Apply the [NHL winner benchmark](hockey_rates.md) against [v52](v52.csv).
Develop on seasons starting in 1950–69, 1980–91 and 2005–09. Freeze one
rule before evaluating 1992–98 and the pooled transfer periods of 1970–79
and 1999–2003. Require lower game-weighted half Brier and natural log loss
on each sample with season restarts and with continuous history. Require
at least as many correct picks across main and transfer combined under
each history, splitting credit among joint favorites.

Report 2010–15, the 1917–49 stress test and games after [swings in
form](swing.md) separately. Start continuous history in 1980 for
1992–98 and in 2005 for 2010–15, otherwise at the start of each block.
Use automatic draws and score after two earlier results including a win.
Forecast a whole UTC date before learning any results on it. Keep
Quick, Adaptive, draw probabilities, training, season debuts, neutral
fixtures and other sports unchanged. These are retrospective comparisons
using seasons that informed previous trials.

## Fixed calculation

Use games this season with known totals and margins. Pool both teams'
scores to find the league mean M and population variance V of goals
per team per game. For each team, take every earlier opponent score
against it this season, including games at neutral sites. For N such
scores X, calculate

    R = (sum((X − M)²) / V − N) / (N + 40)

R measures how far the goals conceded were from the league mean,
with 40 extra games at the league average squared deviation. Both
unusually low and unusually high scores contribute. R captures both
variation and a difference in level from the league. It is not a direct
measure of defensive ability.

Require at least one usable game per team and positive league variance.
Skip neutral fixtures. Add 0.075 times the visitor's R minus the host's
R, capped at ±0.20, to the final log odds of a home win conditional on
a decisive game. This favors the side with the smaller value of R.

## Development

We compared goals scored and conceded, combined totals and absolute
margins. We looked at means, cutoffs, squares, absolute and squared
deviations and results by outcome. For squared deviations of goals
conceded, we tried normalizing by the league mean and by its variance.
The variance makes the result independent of the score units. We
compared 20 and 40 extra games for this version and weights of 0.025,
0.05, 0.075, 0.10 and 0.15. We chose the strongest weight that lowered
both probability losses without losing correct picks in any of the
six development comparisons. Selection makes those gains optimistic.

In [development](hockey_conceded_development.csv), both losses fell
in each period with each history, even after swings. Correct picks
increased by nine with restarts, all in 2005–09, and by 26 with
continuous history. The pooled pick gains held when omitting any
one season from scoring.

## Decision

**Reject the adjustment.** Both losses fell in all four required
comparisons. The [paired results](hockey_conceded.csv) show five
fewer correct picks with restarts and five more with continuous history.
The counts below compare the trial with v52. Lower losses are better.

| Sample | History | Games | Half Brier change | Log loss change | Changed favorites | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 1992–98 | Restart | 6,982 | −0.000032 | −0.000071 | 36 | −5 |
| 1992–98 | Continuous | 7,029 | −0.000035 | −0.000088 | 46 | −6 |
| Transfer | Restart | 12,738 | −0.000025 | −0.000059 | 62 | 0 |
| Transfer | Continuous | 12,801 | −0.000017 | −0.000029 | 69 | +11 |

The 95% paired intervals from 20,000 whole-season resamples include zero
for each score in the table. With continuous history, 1999–2003 gained
12 correct picks and 1970–79 lost one. Both probability losses fell
after swings in transfer and rose after swings in 1992–98. In 2010–15
the trial gained three and 12 picks with restarts and continuous
history respectively, while both losses rose with restarts. In 1917–49
it lost one and five picks and both losses rose with continuous history.

The [annual scores](hockey_conceded_annual.csv) show that removing
any one of the 22 benchmark seasons from scoring leaves all four
probability comparisons favorable and the restarted pick count below
v52. The largest single restart loss was three picks, in both 1970
and 1996. With continuous history six of the eleven extra correct
transfer picks came from 2002. Leaving that season out turns the
combined gain of five into a loss of one. These omissions preserve
the actual training history.

## Could a smaller weight improve winner picks?

The [breakdown by favorite](hockey_conceded_picks.csv) shows both
probability scores improved in all four samples where the favorite
held. Among the 36 changed main picks with restarts, v52 got 18 right
and the trial got 13 right. With continuous history it was 25 of 46
against 19 of 46.

We checked [all fixed averages](hockey_totals.md#why-the-rule-missed)
of the two forecasts as a diagnostic. None gained correct picks under
both histories, even at exact ties. Only four of 206 open intervals
avoided a loss of picks under both histories, covering 1.01% of the
weight range. Two exact crossings also avoided a loss. We retained
the original test and did not select a weight on these outcomes.

## Reproduction

Use the [local NHL inputs](sports.md#reproduce) with the
[trial](hockey_conceded.py). The checks compare the saved scores,
control and favorite changes.

```sh
python -m research.league_blend.hockey_conceded --development --check
python -m research.league_blend.hockey_conceded --check
python -m research.league_blend.hockey_conceded --picks
python -m research.league_blend.hockey_conceded --annual
```
