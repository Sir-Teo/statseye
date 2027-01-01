# Ice hockey draws and games decided by one goal

## Decision rule

Use the [NHL draw benchmark](hockey_pace.md) against [v44](v44.csv).
Develop on regular seasons starting in 1950–69, 1980–91 and 2005–09.
Freeze one calculation before evaluating 1992–98 and the pooled
transfer seasons 1970–79 and 1999–2003. Require strictly lower
game-weighted half Brier, natural log loss and squared draw error
in both samples with season restarts and continuous history.
Require identical forecasts in 2010–15 and report 1917–49 separately
as a stress test. Start continuous history in 1980 for the primary
sample, 2005 for 2010–15 and the first year of each other block.

Use earlier dates only. Score after two previous games including
a win. Keep Quick, Adaptive, conditional win odds, rating updates,
every favorite including ties, debuts, other sports, explicit draw
modes and forecasts through the first tie date unchanged. These
historical games have appeared in earlier studies.

## Calculation

Use games with both scores available. Give this season full weight
and the previous observed season half weight. Let N count all games,
W decisive games, O games decided by one goal and S goals by both
sides in all games. Define a scoring adjustment R and the excess E
in one-goal decisions relative to 28% at six goals per match.

    R = sqrt(6 × (N + 20) / (S + 120))
    E = (O − 0.28 × R × W) / (W + 200)

For each team calculate its excess one-goal games relative to the
league across all games, adding 20 matches at the league rate.
With team counts n and o this is (o − n × O/N) / (n + 20).
Call these differences H and A for home and away. Let G be the
home minus away win probability conditional on a decisive game
and D the v44 draw probability.

    target = 0.16 × R × (1 − 0.30 × G²) − 0.75 × E
    change = 0.15 × (target − D) + 0.05 × ((1 − G) × H + (1 + G) × A)

Limit the change to 2.5 percentage points and half the distance
to zero or one third in the direction of the change. Scale both
wins in proportion. Use automatic draws only after the first draw,
with a previous appearance for each team, positive scoring history,
D below one third and win probabilities differing by more than 1e−15.

## Development

With v44 the eligible forecasts underestimated draws by 1.61 percentage
points with restarts and 0.53 with continuous history in 1950–69.
They overestimated draws by 0.38 and 0.36 points in 1980–91.
We examined margins, goals, close results and draw rates at team
and league level. In a league where many decisive games finish a
goal apart, some tight games may have been settled instead of
ending level. Within a league, a team often involved in one-goal
games may be more likely to play another close game. These are
hypotheses based on final scores. We have no overtime labels.

We compared the draw share of close games, the one-goal share
of decisive games, different weights and powers for the scoring
rate, team shrinkage of 5–40 games and weighting each team
equally or giving more weight to the underdog. With the square
root from v42, penalties of 0.25, 0.50 and 0.75 all reduced
the three losses in both periods with draws under both histories
when combined with the team estimate. We selected 0.75 for its
larger gains in 1980–91. Only the combination is eligible.

The [development replay](hockey_close_development.csv) confirmed the
gains in 1950–69 and 1980–91. No forecast changed in 2005–09.
Choosing among several calculations makes those gains optimistic.

## Decision and results

**Keep v44.** All three losses rose in 1992–98 with continuous
history. The restart gains were small. Both transfer periods and
the 1917–49 stress test improved on all three scores with both
histories. Every favorite stayed the same, including joint favorites.
The 6,838 restart and 6,870 continuous forecasts in 2010–15 stayed
identical. The [full results](hockey_close.csv) include the two
transfer periods separately.

| NHL seasons | History | Games | Half Brier, v44 → trial | Log loss, v44 → trial | Draw error, v44 → trial |
|---|---|---:|---:|---:|---:|
| 1992–98 | Restart | 6,982 | 0.289648 → 0.289643 | 0.9598891 → 0.9598885 | 0.113544 → 0.113542 |
| 1992–98 | Continuous | 7,029 | 0.287795 → 0.287805 | 0.9552154 → 0.9552914 | 0.113889 → 0.113908 |
| Transfer | Restart | 12,738 | 0.281544 → 0.281476 | 0.9441414 → 0.9437217 | 0.124371 → 0.124271 |
| Transfer | Continuous | 12,801 | 0.278322 → 0.278281 | 0.9350791 → 0.9348544 | 0.124382 → 0.124328 |
| 1917–49 | Restart | 4,974 | 0.284455 → 0.284396 | 0.9484783 → 0.9482469 | 0.120892 → 0.120822 |
| 1917–49 | Continuous | 5,055 | 0.282344 → 0.282247 | 0.9425573 → 0.9420528 | 0.121168 → 0.121047 |

### Why a closer draw count did not suffice

In 1992–98 with continuous history, the trial predicted 925.7 draws
against 923 observed, compared with 938.0 for v44. The squared mean
error fell by 0.00000443. The variance of the individual draw errors
rose by 0.00002305, more than offsetting that gain. On the 922 draws
whose forecasts changed, the average draw probability fell from
13.51% to 13.32%. With restarts, expected draws fell from 962.6 to
954.2 against 913 observed.

With continuous history the [initial slope](paired.py) of half Brier
toward the trial was slightly negative (−0.00000045), while log loss
and draw error had positive slopes (+0.00001888 and +0.00000563).
Those two losses are convex along this path. A smaller fixed share
of the trial probabilities cannot meet all three requirements.

### Uncertainty

The 95% intervals below use 20,000 paired resamples of whole seasons.
They describe these historical periods only. The main and transfer
comparisons remain separate. Both histories use many of the same games.

| Sample | History | Seasons with lower half Brier | Half Brier change | Log loss change |
|---|---|---:|---:|---:|
| Primary | Restart | 4 of 7 | −0.000041 to +0.000027 | −0.000218 to +0.000186 |
| Primary | Continuous | 2 of 7 | −0.000030 to +0.000040 | −0.000116 to +0.000235 |
| Transfer | Restart | 13 of 15 | −0.000096 to −0.000032 | −0.000585 to −0.000222 |
| Transfer | Continuous | 14 of 15 | −0.000066 to −0.000015 | −0.000393 to −0.000051 |

## Reproduction

Use the [pinned inputs](sports.md#reproduce). The [trial](hockey_close.py)
uses the [paired replay](hockey_split.py). The check verifies both
input forecasts, conditional win odds, favorites, the [previous NHL
scores](hockey_pace.csv), the full evaluation table and the single
failed comparison.

```sh
python -m research.league_blend.hockey_close --development --workers 4
python -m research.league_blend.hockey_close --check --workers 4
```
