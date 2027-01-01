# Ice hockey teams with heavy losses

## Decision rule

Use the [hockey form benchmark](hockey_form.md) against [v36](v36.csv).
Develop on NHL regular seasons starting in 1950–69, 1980–91 and
2005–09. Freeze one calculation before scoring the main 1992–98
sample and the pooled transfer sample of 1970–79 and 1999–2003.
Restart every season and also run continuous histories from 1980
for the main sample and from each transfer period's first season.

Require lower game-weighted half Brier and natural log loss on both
samples under each history. Require at least as many correct picks
across the main and transfer games combined under each history,
sharing credit among joint favorites. Inspect 2010–15 separately
(continuous history from 2005), 1917–49 as a stress test and games
[after swings in form](swing.md). These games have informed other
trials. Keep the rule fixed throughout evaluation.

Withhold the entire date, score after at least two earlier results
including a win and keep Quick, Adaptive, draws, first appearances,
training and other sports unchanged.

## Calculation

For each team, count defeats this season by **more than 1.5 times**
the league's root mean square margin. Use the scale available before
today to classify all earlier margins. Divide by the team's games
this season plus ten, counting wins and ties in the denominator.

When both teams have played this season, subtract the host's rate
from the visitor's. Add 0.20 times this difference to v36's home
win log odds given a decisive result. A team with a higher rate
receives a lower win probability even at a neutral venue. The move
is bounded by 0.20 and can change the favorite.

## Development

We examined wins, draws, close games, large margins, venue and prior
expectations over windows from three games to a full season. A high
frequency of games with large absolute margins was associated with
teams underperforming their forecasts. Treating heavy wins and losses
alike improved both probability losses over the full season but lost
ten correct picks with continuous history. Separating the two gave
a more consistent signal from defeats.

We compared weights of 0.10, 0.20 and 0.30 on the heavy loss rate.
The first lost picks with restarts. The last raised log loss in
2005–09 with restarts. At 0.20 both losses fell in all three periods
under both histories, including after swings. Across the periods the
trial gained six correct picks with restarts and 14 with continuous
history. Those gains remained positive after dropping any one
development season. The probability gains in 2005–09 with restarts
could reverse when dropping one season. Selection among alternatives
makes the development results optimistic.

## Evaluation

**Adopt the adjustment in experimental Blend v37.** Half Brier and log
loss fell in all four required comparisons. With restarts, 84 favorites
changed across 19,720 main and transfer games for one extra correct pick.
With continuous history, 64 changed across 19,830 games for nine extra
correct picks. The two transfer periods contributed opposite changes
in pick accuracy under each history.

The [paired results](hockey_losses.csv) compare v36 with v37. Lower
losses are better. The last column gives the net change in correct
picks. Pooled transfer combines the two preceding periods.

| Season starts | History | Games | Half Brier | Log loss | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 1992–98 | Restart | 6,982 | 0.2896922 → 0.2896622 | 0.9599991 → 0.9599349 | 33 | 0 |
| 1992–98 | Continuous | 7,029 | 0.2878408 → 0.2878221 | 0.9553996 → 0.9553517 | 21 | +7 |
| 1970–79 | Restart | 6,687 | 0.2742372 → 0.2742012 | 0.9308113 → 0.9306901 | 20 | −2 |
| 1970–79 | Continuous | 6,735 | 0.2697092 → 0.2696904 | 0.9174653 → 0.9174147 | 18 | +4 |
| 1999–2003 | Restart | 6,051 | 0.2897518 → 0.2897192 | 0.9594227 → 0.9593645 | 31 | +3 |
| 1999–2003 | Continuous | 6,066 | 0.2879850 → 0.2879750 | 0.9550671 → 0.9550645 | 25 | −2 |
| Pooled transfer | Restart | 12,738 | 0.2816072 → 0.2815728 | 0.9444027 → 0.9443115 | 51 | +1 |
| Pooled transfer | Continuous | 12,801 | 0.2783695 → 0.2783549 | 0.9352837 → 0.9352558 | 43 | +2 |
| 2010–15 | Restart | 6,838 | 0.2444156 → 0.2444013 | 0.6862555 → 0.6862229 | 43 | −3 |
| 2010–15 | Continuous | 6,870 | 0.2422474 → 0.2422036 | 0.6773549 → 0.6772575 | 49 | −3 |
| 1917–49 | Restart | 4,974 | 0.2845151 → 0.2845277 | 0.9489597 → 0.9489940 | 25 | +2 |
| 1917–49 | Continuous | 5,055 | 0.2826737 → 0.2827035 | 0.9453849 → 0.9454698 | 21 | +3 |

The gains are small. We resampled whole seasons 20,000 times, keeping
the two forecasts for each game paired. The counts show how many seasons
improved. The intervals cover the middle 95% of resampled differences
in game-weighted losses, v37 minus v36.

| Sample | History | Lower half Brier | Half Brier interval | Lower log loss | Log loss interval |
|---|---|---:|---:|---:|---:|
| Main | Restart | 6/7 | −0.000056 to −0.000008 | 5/7 | −0.000140 to +0.000003 |
| Main | Continuous | 4/7 | −0.000060 to +0.000016 | 4/7 | −0.000153 to +0.000047 |
| Transfer | Restart | 12/15 | −0.000053 to −0.000015 | 13/15 | −0.000144 to −0.000041 |
| Transfer | Continuous | 10/15 | −0.000037 to +0.000009 | 9/15 | −0.000084 to +0.000033 |

All four intervals for pick accuracy include zero. The later 2010–15
check improved both probability scores but lost three correct picks
with each history. In the 1917–49 stress test both scores worsened.
Even a small positive weight would initially raise log loss there,
as shown by the [slopes at zero weight](paired.py). These historical
results leave the benefit on future games uncertain.

In the 3,740 main and transfer games after a large swing in form, both
losses fell with either history. The net change was two extra correct
picks with restarts and zero with continuous history. In the 1970s
subset both losses rose, with no change in correct picks on restarts
and two fewer on continuous history.

## Cross-sport comparison

The [eight-sport replay](v37.csv) includes the main NHL sample.
Predictions in the other seven sports stayed identical. The replay
using Other for every league also left all forecasts unchanged. See
the [wider archive](archive.md) for the comparison with the release.

| History | Games | Half Brier, v36 → v37 | Log loss, v36 → v37 | Net correct |
|---|---:|---:|---:|---:|
| Restart | 33,720 | 0.2493823 → 0.2493761 | 0.7604869 → 0.7604736 | 0 |
| Continuous | 34,043 | 0.2458546 → 0.2458508 | 0.7522684 → 0.7522585 | +7 |

## Reproduce

Use the [pinned NHL inputs](sports.md#reproduce) and see the
[source licenses](../owned/plan.md#licences). The [replay](hockey_losses.py)
independently recalculates the adjustment from each team's full list
of margins and compares forecasts game by game. It checks the v36
control against the earlier hockey scores, verifies every saved row
and applies the decision rule.

```sh
python -m research.league_blend.hockey_losses --development
python -m research.league_blend.hockey_losses --check
python -m research.league_blend.sports --version v37 --check
python -m research.league_blend.sports --version v37 --generic --check
python -m research.league_blend.archive --version v37 --check
```
