# Ice hockey games in the previous nine days

## Decision rule

Compare with [v16](v16.csv) on the [NHL schedule benchmark](schedule.md)
using the [hockey study periods](hockey.md). Years denote regular seasons
by start year. The main comparison scores 1992–98. Continuous history
begins in 1980. Pool the two other periods with ties, 1970–79 and
1999–2003, by game after fitting them separately. Report 2010–15
(continuous from 2005) separately because the outcome mix changed.
Also show 1917–49 as a stress test.

Require lower game-weighted half Brier and log loss on the main sample
and pooled transfer sample with both season restarts and continuous
history. Review modern results and changes in picks before adoption.
Do not tune on any evaluation period. These are reused historical games.

## Development and fixed rule

The [back-to-back adjustment](schedule.md) looks at each team's most
recent game. Two teams with the same time off may have played different
numbers of games before that. Test whether counting earlier games in the
same nine-day window adds information. This is a schedule measure.
We have no direct measures of player fatigue or travel.

Use 1950–69, 1980–91 and 2005–09 for development. We examined previous
venues, gaps, rematches, close games and game counts over several windows.
Short windows gave mixed results. Counts over nine days lowered both
losses in each development period under both histories. We explored
several weights, so development gains are optimistic.

Count each team's completed games in the previous nine days of the current
season. When both teams have at least one, add 0.04 times the away count
minus 0.04 times the home count to decisive home win log odds. Cap the
shift at ±0.12. Keep the existing consecutive-day adjustment, Quick,
Adaptive, draw probabilities and training unchanged. Score games from
two earlier results including a win. Withhold every game on the current
date until all of its predictions have been made.

## Results

**Keep the existing hockey forecast.** Each probability loss fell in
five of the seven main seasons under both histories. Across the transfer
seasons, half Brier fell slightly but log loss rose and correct picks
decreased under both histories. In 2010–15 each loss rose in five
of six seasons with each history. Correct picks fell by 21 with restarts
and increased by ten with continuous history.

| NHL seasons | History | Games | Half Brier, v16 → trial | Log loss, v16 → trial | Correct picks gained |
|---|---|---:|---:|---:|---:|
| 1992–98 | Restart | 6,982 | 0.2897598 → 0.2896674 | 0.9604009 → 0.9601607 | −4 |
| 1992–98 | Continuous | 7,029 | 0.2878426 → 0.2877731 | 0.9554079 → 0.9552422 | +9 |
| 1970–79 | Restart | 6,687 | 0.2743829 → 0.2743747 | 0.9315276 → 0.9315157 | −8 |
| 1970–79 | Continuous | 6,735 | 0.2697425 → 0.2697155 | 0.9176425 → 0.9176272 | 0 |
| 1999–2003 | Restart | 6,051 | 0.2898207 → 0.2898278 | 0.9598410 → 0.9598792 | 0 |
| 1999–2003 | Continuous | 6,066 | 0.2880116 → 0.2880260 | 0.9552457 → 0.9552998 | −11 |
| 2010–15 | Restart | 6,838 | 0.2445035 → 0.2445771 | 0.6936590 → 0.6938182 | −21 |
| 2010–15 | Continuous | 6,870 | 0.2422475 → 0.2423062 | 0.6777327 → 0.6778535 | +10 |
| 1917–49 | Restart | 4,974 | 0.2847199 → 0.2847970 | 0.9502613 → 0.9504353 | −14 |
| 1917–49 | Continuous | 5,055 | 0.2827892 → 0.2828779 | 0.9465891 → 0.9467569 | +13 |
| Pooled transfer | Restart | 12,738 | 0.2817164 → 0.2817154 | 0.9449774 → 0.9449894 | −8 |
| Pooled transfer | Continuous | 12,801 | 0.2783996 → 0.2783923 | 0.9354615 → 0.9354791 | −11 |

The pooled transfer rows combine 1970–79 and 1999–2003. Correct picks
share credit among tied favorites. The [paired scores](density.csv)
include the counts of changed favorites and home probabilities. For the
main sample, paired 95% intervals for the change in half Brier span
−0.000299 to +0.000159 with restarts and −0.000263 to +0.000168 with
continuous history. Intervals resample whole seasons 20,000 times.
The histories overlap.

## Reproduction

Use the [pinned NHL inputs](sports.md#reproduce) and run the
[comparison](density.py) in the project environment.

```sh
python -m research.league_blend.density --development --workers 4
python -m research.league_blend.density --check --workers 4
```

See the [source licenses](../owned/plan.md#licences).
