# Ice hockey win odds and recent goal totals

## Decision rule

Use the [NHL winner benchmark](hockey_losses.md) against [v43](v43.csv).
Develop on regular seasons starting in 1950–69, 1980–91 and 2005–09.
Fix the adjustment before scoring 1992–98 and separately the pooled
1970–79 and 1999–2003 transfer seasons. Compare season restarts and
continuous history from 1980 for the main sample and the start of
each transfer block. Report 2010–15 with history from 2005, the
1917–49 stress test and games after [swings in form](swing.md).

Require lower game-weighted half Brier and natural log loss on both
main and transfer samples under each history. Require at least as many
correct picks across main and transfer combined under each history.
Share credit among tied favorites. Score after two earlier results
including a win and withhold all results on the forecast date.
Keep Quick, Adaptive, draws, rating updates, season debuts, neutral
fixtures and other sports unchanged. These historical seasons have
appeared in earlier trials. Keep the rule fixed through evaluation.

## Calculation

For each team, add up goals by both sides in its games during the
previous 21 days this season. Give games in the last seven days
double weight. Include day 7 and day 21 in the respective windows.
Require both teams to have played in the last seven days and all
games in both windows to have usable totals. A scoreless tie counts
as a game. Skip neutral fixtures.

Subtract the host's weighted total from the visitor's, multiply by
0.002 and clip to ±0.12. Add this to the final home win log odds
conditional on a decisive outcome. Leave the draw probability fixed.
The team with the higher total gets a smaller win probability. The
statistic reflects both how often a team played and how many goals
those games produced. Scores alone cannot establish fatigue.

## Development

The [nine-day game count](density.md) lost picks. We explored gaps
between games, venues, repeat opponents, results, margins, game counts
and goals over windows up to 28 days. We compared seven and 21 days
alone and together, including extra weight for the last week and a
requirement for both teams to have played that week.

With the last week counted twice and both teams active, we compared
0.001, 0.0015 and 0.002 per weighted goal. The largest gave the
biggest reduction in both losses in all six development comparisons
among these three choices. The gain in correct picks depended on one
period. With restarts and continuous history respectively, 2005–09
gained 26 and 21, 1980–91 lost three and four, and 1950–69 gained two
and zero. We fixed this rule before scoring the other periods.

## Results

**Keep v43.** The adjustment raised transfer log loss with both
histories. Across main and transfer it cost 30 correct picks in
19,720 games with restarts and seven in 19,830 with continuous history.

Changes below are trial minus v43. Lower losses and more correct
picks are better. Years denote season starts.

| Sample | History | Games | Half Brier change | Log loss change | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 1992–98 | Restart | 6,982 | −0.000065 | −0.000140 | 126 | −10 |
| 1992–98 | Continuous | 7,029 | −0.000050 | −0.000089 | 129 | +1 |
| Transfer | Restart | 12,738 | +0.000007 | +0.000066 | 194 | −20 |
| Transfer | Continuous | 12,801 | −0.000002 | +0.000054 | 177 | −8 |

Both losses rose in 1970–79 and fell in 1999–2003. Each period lost
picks under both histories. The [paired scores](hockey_totals.csv)
include 95% intervals from 20,000 resamples of whole seasons, keeping
each pair of forecasts together. All four rows above have intervals
spanning zero for each loss and for accuracy. For example, the
transfer log loss interval was −0.000200 to +0.000384 with restarts
and −0.000232 to +0.000371 with continuous history.

In 2010–15 both losses rose despite gains of six and 15 correct picks.
In 1917–49 both losses fell, with five fewer correct picks after
restarts and five more with continuous history. After swings in form,
both losses rose in all four main and transfer comparisons. Each loss
also had a positive initial slope there, so convexity rules out an
improvement on those subsets by mixing in any positive fraction of
the trial probabilities.

## Why the rule missed

In the [breakdown by favorite](hockey_totals_picks.csv), transfer log
loss rose even on games where both models picked the same side.
On the 194 transfer games that switched favorites with restarts,
v43 got 89 right and the trial got 69. With continuous history the
corresponding counts were 76 and 68 out of 177.

After evaluation we checked mixtures that put weight *w* on the
trial probabilities and the rest on v43. Half Brier changes
quadratically with *w*. We used its positive root and bisection on
log loss to find the common range of improvements. The tightest
constraint was transfer log loss with restarts, which returned to
the baseline at approximately 50.48% trial weight.

Below that limit the two histories together had 317 distinct weights
where the favorite changed. Draw chances stayed below one third, so
only the home and away sides could tie for first. Of the 318 open
intervals, 49 preserved or improved combined pick counts under both
histories. Together these covered 7.53 percentage points of the
weight scale. Only 17 intervals gained picks under both histories.
At exact crossings, sharing pick credit gave 42 passes including
21 gains under both histories. These results use the evaluation
outcomes to identify weights. They cannot validate a replacement rule.

## Reproduce

Use the [local NHL inputs](sports.md#reproduce) and run the
[replay](hockey_totals.py) from the repository root. The check compares
v43 with the [previous hockey scores](hockey_pace.csv), verifies both
tables and checks the mixture counts.

```sh
python -m research.league_blend.hockey_totals --development
python -m research.league_blend.hockey_totals --check
```
