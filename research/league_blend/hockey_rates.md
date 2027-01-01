# Ice hockey win odds and goals per game

## Decision rule

Compare one calculation with [v47](v47.csv) using the [NHL winner
benchmark](hockey_losses.md). Develop on regular seasons starting
in 1950–69, 1980–91 and 2005–09. Freeze the rule before scoring
1992–98 and the pooled transfer periods 1970–79 and 1999–2003.
Require lower game-weighted half Brier and natural log loss on
both samples, with season restarts and with continuous history.
Require no net loss of correct picks across main and transfer
combined under each history. Split credit among joint favorites.

Report 2010–15, 1917–49 and games [after swings](swing.md) separately.
Start continuous history in 1980 for the main sample, 2005 for
2010–15 and each period's first season otherwise. Score after two
earlier results including a win. Withhold all results on the forecast
date. Keep Quick, Adaptive, draws, rating updates, season debuts,
neutral fixtures and other sports unchanged. Earlier studies have
used these historical games.

## Calculation

Count goals by **both** teams in each game this season with a usable
total. Let L be the league mean goals per game. For each team with
G goals in N games, compute (G / L − N) / (N + 20). This gives the
team 20 extra games at the league average. Skip fixtures where either
team has no usable games or the league has no goals.

Subtract the host's value from the visitor's. Multiply by 0.20,
clip to ±0.20 and add to the final log odds of a home win given
a decisive result. The adjustment favors the team whose games tend
to have fewer goals. It can change the favorite.

## Development

We compared earlier opponents' win records, margins and scoring
rates, both at the time of the earlier game and updated through
yesterday excluding games against the team being rated. We looked
at wins and losses separately, including large defeats. Opponent
scoring in some subsets improved probabilities but cost picks.
The team's own game totals worked more consistently.

We compared different weights on goals for and against, a fixed
six-goal reference and the league mean. With equal weights and
the league mean we tried 10 and 20 extra games, coefficients of
0.10, 0.20 and 0.30 and including half of the previous season.
Using just this season with 20 extra games and 0.20 reduced both
losses in all six [development comparisons](hockey_rates_development.csv).
With restarts the gains of three and 11 picks in 1950–69 and
2005–09 offset eight lost picks in 1980–91. Continuous history
gained two, five and two respectively in that same order.
Selection among alternatives makes these results optimistic.

## Evaluation

**Keep v47.** The adjustment passed all four probability checks.
With restarts it changed 138 favorites in 19,720 games for six fewer
correct picks. With continuous history it changed 141 favorites
in 19,830 games and broke even. The benchmark requires at least
as many correct picks under each history.

Changes below are trial minus v47. Lower losses and more correct
picks are better.

| Sample | History | Games | Half Brier change | Log loss change | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 1992–98 | Restart | 6,982 | −0.000077 | −0.000199 | 56 | −7 |
| 1992–98 | Continuous | 7,029 | −0.000075 | −0.000191 | 54 | 0 |
| Transfer | Restart | 12,738 | −0.000032 | −0.000067 | 82 | +1 |
| Transfer | Continuous | 12,801 | −0.000031 | −0.000064 | 87 | 0 |

The [paired scores](hockey_rates.csv) include 95% intervals from
20,000 paired resamples of whole seasons. In 1992–98, six of seven
seasons improved for each loss under each history. All four loss
intervals there were below zero. The transfer intervals and all
four pick accuracy intervals included zero. Within transfer, 1970–79
log loss rose slightly with restarts. Both losses fell in 1999–2003.

After swings in form, log loss fell in all four comparisons. Half
Brier rose slightly in 1992–98 with restarts. In 2010–15 both losses
fell with two and five more picks correct for restart and continuous
history respectively. Both losses fell in 1917–49 with six more picks
correct after restarts and two fewer with continuous history.

## Where the picks changed

With restarts, the [breakdown by favorite](hockey_rates_picks.csv)
shows lower losses where the favorite stayed the same and higher
losses where it changed, in both samples. In the 56 main games with
a change, v47 picked 27 correctly and the trial picked 20. Among
the 82 changed transfer favorites, v47 got 32 right and the trial
got 33. With continuous history both losses fell in all four groups.

After evaluation we used the [mixture diagnostic](hockey_totals.md#why-the-rule-missed)
to check how sensitive the pick totals were to averaging the two
forecasts. Since the full trial lowered both convex losses in all
four comparisons, any positive trial weight up to 100% also lowers
them. Winner accuracy varies in steps. Of 272 open intervals between
the endpoints and changes of favorite, 64 avoided losing picks under
either history. Their combined width was 22.43 percentage points.
Only 34 gained picks under both histories. At exact crossings,
57 passed with shared credit, including 37 with gains under both
histories. These counts depend on evaluation outcomes. We did not
use them to choose a weight.

## Reproduce

Use the [local NHL inputs](sports.md#reproduce) and run the
[replay](hockey_rates.py) from the repository root. The checks
compare the saved tables, the [prior hockey control](hockey_pace.csv),
the mixture counts and both decisions.

```sh
python -m research.league_blend.hockey_rates --development --check
python -m research.league_blend.hockey_rates --check
```
