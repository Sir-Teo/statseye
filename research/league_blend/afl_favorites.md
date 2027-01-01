# Recent favorites in Australian football

## Decision rule

Use the [Australian football benchmark](afl_month.md) with
[v39](v39.csv) as the reference. Develop on 2008–17 and compare one
fixed rule in 2018–24 with season restarts and with history from 2008.
These seasons have appeared in earlier studies. Require lower
game-weighted half Brier and log loss with at least as many correct
picks in each history. Share credit among tied favorites.

Use automatic draws and no promotion. Withhold every result on a date
until all its forecasts are made. Start scoring after at least two
earlier results including a decisive game. Preserve Quick, Adaptive,
draw probabilities, debuts, model updates and all other sports.
Report seasons, paired season intervals, games where the adjustment
supports the existing favorite and those where it opposes the favorite.
Keep the rule fixed after seeing the evaluation.

## Calculation

Look at each team's last three appearances this season. Give it +½
if its pregame v39 win probability exceeded its opponent's, −½ if
lower and zero for a tie or before scoring starts. Use the original
forecast, so this adjustment never feeds into later comparisons.
Use a proportional share of a whole date when the three-game window
splits that date. Missing appearances contribute zero. Require at
least one appearance this season for both teams.

Add 0.025 times the home total minus the away total to the home
win log odds conditional on a decisive result. The largest possible
shift is 0.075. Keep the draw probability unchanged.

## Development

We screened fixture dates, opponent records, recent margins,
venue, results and earlier expectations. Counts of Friday games
reduced both probability losses in several windows but frequently
cost correct picks. A comparison of earlier favorites improved
both losses across windows of two to four matches. We also tried
smoothing the distinction between favorites and underdogs, adding
the results of those games and changing the weight.

We chose the three-game count at a small weight because it gained
picks under both histories and reduced both losses more than the
two-game or four-game count at that weight. The same forecast can
become a favorite because of team strength, weaker opponents or
home advantage. These counts cannot separate those effects.
Selection on these seasons makes development results optimistic.

Across 1,875 games with restarts, half Brier fell from 0.202659
to 0.202428 and log loss from 0.622706 to 0.622146. The trial gained
four correct picks. Across 1,900 games with continuous history, half
Brier fell from 0.195717 to 0.195573 and log loss from 0.605324 to
0.604874. The trial gained one correct pick. Both losses fell on
average whether the adjustment supported or opposed the v39 favorite.

## AFL 2018–24

**Keep v39.** Both probability losses rose and fewer picks were
correct in both histories. Each history improved on both probability
scores in three of seven [seasons](afl_favorites.csv). The histories
overlap and the number of changed picks is small.

| History | Games | Forecasts changed | Half Brier, v39 → trial | Log loss, v39 → trial | Correct picks, v39 → trial |
|---|---:|---:|---:|---:|---:|
| Restart | 1,345 | 937 | 0.216384 → 0.216462 | 0.653338 → 0.653548 | 879 → 875 |
| Continuous | 1,359 | 924 | 0.211274 → 0.211317 | 0.643083 → 0.643163 | 905 → 902 |

When recent favorites agreed with the existing pick, both scores
improved slightly with continuous history but worsened with restarts.
When they disagreed, both scores worsened under both histories.
The table shows changes per game in each group. Positive values
mean greater error.

| History | Adjustment | Games | Change in half Brier | Change in log loss |
|---|---|---:|---:|---:|
| Restart | Supports favorite | 693 | +0.000138 | +0.000381 |
| Restart | Opposes favorite | 244 | +0.000042 | +0.000073 |
| Continuous | Supports favorite | 712 | −0.000073 | −0.000162 |
| Continuous | Opposes favorite | 212 | +0.000515 | +0.001055 |

We resampled whole seasons together 20,000 times. The paired 95%
intervals for the change in half Brier were −0.000383 to +0.000516
with restarts and −0.000364 to +0.000462 with continuous history.
The corresponding log loss intervals were −0.000816 to +0.001173
and −0.000875 to +0.001052. The data leave substantial uncertainty
about the sign of these effects in other seasons.

### How close were the changed picks?

The new favorites all had win probabilities below 51%. With restarts,
the trial got three of ten right against seven for v39. With continuous
history it got four of eleven right against seven for v39. Probability
error also rose on the games where the pick stayed the same.
These contributions divide each group's total change by the number
of games in the whole history, so they add to the overall change.

| History | Half Brier, changed pick | Half Brier, same pick | Log loss, changed pick | Log loss, same pick |
|---|---:|---:|---:|---:|
| Restart | +0.0000370 | +0.0000415 | +0.0000747 | +0.0001350 |
| Continuous | +0.0000268 | +0.0000154 | +0.0000542 | +0.0000254 |

### Would a smaller adjustment help?

We checked the slope of average log loss at v39, with a multiplier
of zero for v39 and one for the trial. Draws stay fixed. On decisive
games the slope is the difference between the conditional home win
probability and the actual home win indicator, multiplied by the
proposed log odds shift. Draws contribute zero.

The mean slope was +0.00010805 with restarts and −0.00002698 with
continuous history. Log loss is convex in this multiplier. Any smaller
positive weight still raises restart log loss. Reversing the sign by
the same or a smaller amount raises continuous log loss. Directly
averaging the probabilities also cannot pass both histories, since
the restart log loss slope is +0.00010664. These checks use the same
fixed earlier forecasts. They do not establish what a different
feature would do.

## Reproduce

The [replay](afl_favorites.py) uses the [local inputs](sports.md#reproduce)
and verifies the v39 control against the [last AFL change](afl_month.csv)
by season and overall. Both the benchmark and the subsequent checks use
only earlier dates for making forecasts.

```sh
python -m research.league_blend.afl_favorites --development
python -m research.league_blend.afl_favorites --check
```
