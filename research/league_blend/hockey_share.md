# Goal shares and game totals in ice hockey

## Decision rule

Use the same [NHL winner benchmark](hockey_rates.md) against v52 as
the [trial of goals conceded](hockey_conceded.md). That trial failed
the pick requirement. Here we compare the two sides' season scoring
records. This is a separate historical experiment on the same data.
Freeze this rule before replaying it on the evaluation periods.

Develop on seasons starting in 1950–69, 1980–91 and 2005–09.
Require lower game-weighted half Brier and natural log loss on
1992–98 and separately on 1970–79 and 1999–2003 pooled. Require no
net loss of correct picks over both samples combined, splitting credit
among tied favorites. Apply all requirements both with season restarts
and with continuous history from 1980 for 1992–98 and the beginning of
each transfer block otherwise. Report 2010–15 with history from 2005,
1917–49 and games after [swings](swing.md) separately.

Score after at least two prior results including a win. Release a
whole date together. Preserve Quick, Adaptive, draw probability,
model updates, season debuts, neutral fixtures, explicit draw modes
and other sports.

## Calculation

Use earlier games this season with known scores. Let L be the league
mean goals per game, counting both sides. Require a positive mean and
at least one such game for each team. For a team with N games, T goals
by both sides and goal differential D, add ten games at the league
mean and split those goals evenly.

    imbalance = D / (T + 10 × L)
    relative = (T + 10 × L) / ((N + 10) × L)
    penalty = imbalance² + 0.20 × ln(relative)

Add the visitor's penalty minus the host's, limited to ±0.20, to the
home win log odds conditional on a decisive result. Squaring the
imbalance treats both extremes alike. The second term gives a bonus
to the side whose games tend to have fewer goals. This adjustment
can change the favorite.

## Development

We tried moving forecasts toward goal ratios, goal differences and
venue-adjusted scoring estimates. We examined interactions with total
scoring, including the squared departure of a team's goal share from
one half. Share alone gave inconsistent results. We paired squared
imbalance with the logarithm of relative game totals, comparing a
denominator based on the team's games with one based on league scoring.
We tried 10, 20 and 40 extra games and weights of 0.10, 0.20 and 0.30
on the log term. We looked for pick gains under both histories in the
two older development periods pooled as well as in 2005–09. These
choices favor the development scores.

The [development scores](hockey_share_development.csv) improved both
probability losses in each period with each history, including after
swings. Correct picks rose by 21 with restarts and 14 with continuous
history. In 1980–91 they fell by seven and one respectively.

## Decision

**Keep v52.** With continuous history the trial lost one correct pick
in the main sample and two in transfer. It broke even over both samples
combined with restarts. The [paired scores](hockey_share.csv) improved
both probability losses in all four required comparisons. Lower losses
are better.

| Sample | History | Games | Half Brier change | Log loss change | Changed favorites | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 1992–98 | Restart | 6,982 | −0.000144 | −0.000352 | 71 | −4 |
| 1992–98 | Continuous | 7,029 | −0.000130 | −0.000320 | 69 | −1 |
| Transfer | Restart | 12,738 | −0.000029 | −0.000023 | 130 | +4 |
| Transfer | Continuous | 12,801 | −0.000043 | −0.000058 | 127 | −2 |

In 1992–98 half Brier fell in six of seven seasons under each history.
Paired 95% intervals from 20,000 resamples of whole seasons were below
zero for both half Brier changes and for restart log loss. All four
intervals for the net change in pick accuracy included zero.

The two transfer periods moved in opposite directions. Both losses
rose in 1970–79 and fell in 1999–2003 under each history. With
restarts, 1970–79 gained five correct picks and 1999–2003 lost one.
After swings, both losses rose on the main sample and fell in transfer.

In 2010–15 the trial lowered both losses and gained 15 correct picks
with restarts and 11 with continuous history. In 1917–49 it also
lowered both losses but lost one pick with restarts and ten with
continuous history. These checks were outside the decision rule.

## Where the gains came from

In all four [comparisons by favorite](hockey_share_picks.csv), both
losses fell among unchanged favorites and rose where the favorite
changed. We checked the [fixed averages](hockey_totals.md#why-the-rule-missed)
of v52 and this trial after the decision. Of 383 open intervals
between changes in favorite, 129 avoided a net loss of correct picks
under both histories. They covered 34.21% of the weight range. Only
77 gave gains under both histories. At exact crossings, 117 avoided
a loss and 87 gained under both histories. Those comparisons use the
evaluation outcomes, so we did not select a weight from them.

## Sensitivity to individual seasons

In [annual results](hockey_share_annual.csv), continuous history lost
nine picks in 1993 and gained eight in 1995. Dropping 1993 from scoring
changes the combined loss of three picks into a gain of six. Dropping
1995 instead gives a loss of eleven. With restarts the largest single
loss was five picks in 1996.

The main probability gains and both transfer half Brier gains held when
omitting any single season from scoring. Omitting 1999 reversed the
transfer log loss gain under both histories. Omitting 1974, 2000 or 2003
also reversed it with restarts. In the separate 2010–15 sample both
losses and correct picks improved even after dropping any one season.
All omissions leave training intact. These checks do not change the
decision.

## Reproduction

Use the [local NHL inputs](sports.md#reproduce) and the
[trial](hockey_share.py). The checks include the annual scores,
benchmark decisions and sensitivity to averaging.

```sh
python -m research.league_blend.hockey_share --development --check
python -m research.league_blend.hockey_share --check
python -m research.league_blend.hockey_share --annual
python -m research.league_blend.hockey_share --picks
```
