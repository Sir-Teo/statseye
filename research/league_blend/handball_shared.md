# Handball results against shared opponents

## Decision rule

Use the [handball benchmark](handball_expectations.md) against
[v47](v47.csv). Develop on Bundesliga seasons starting in 2010–12.
Freeze one rule before scoring 2013–15. Require strictly lower
game-weighted half Brier and natural log loss and at least as many
correct picks with season restarts and separately with continuous
history from 2010. Split credit among joint favorites. Report the
affected games, each season and paired intervals resampling seasons.

Use automatic draws and promotion. Forecast a whole date before
learning any of its results. Score after two earlier results
including a win. Preserve Quick, Adaptive, draws, neutral fixtures,
season debuts, rating updates and other sports. The seasons have
appeared in earlier studies. Keep the rule fixed after evaluation.

## Calculation

Compare the two teams' games against each shared opponent this
season. Pair each of the host's earlier games against that opponent
with each of the visitor's. Give each pair weight one divided by
the number of pairs for that opponent. Then discard pairs unless
the teams both hosted, both visited or both played at neutral venues.

Score a win as +1, a draw as zero and a loss as −1. Sum the weighted
differences in results, host minus visitor. Divide by four plus the
sum of retained weights. Add 0.50 times this value, capped at ±0.25,
to the home win log odds given a decisive result. The four extra
comparisons at zero limit the influence of a few opponents.

## Development

We compared venue roles as in the [AFL study](afl_shared.md),
including matching and opposite roles, and tried margins, goals,
results and outcomes relative to expectations. We compared weights
of 0.10, 0.25 and 0.50. Comparing results in matching roles at 0.50
gave the largest reduction in the worse of the two histories' total
half Brier changes among choices improving both losses every season
without losing picks overall in either history. Selection on three
seasons makes these development gains optimistic.

In [development](handball_shared_development.csv), the adjustment
gained three picks under each history. Half Brier fell from 0.204853
to 0.203916 with restarts and from 0.197534 to 0.196854 with continuous
history. Log loss fell in all six comparisons.

## Evaluation

**Keep v47.** The [paired results](handball_shared.csv) show more
correct picks but higher half Brier in both histories. Log loss
fell with restarts and rose with continuous history. The change
affected 671 games under each history.

| History | Games | Half Brier, v47 → trial | Log loss, v47 → trial | Picks changed | Net correct |
|---|---:|---:|---:|---:|---:|
| Restart | 904 | 0.220545 → 0.220752 | 0.770743 → 0.769949 | 14 | +4 |
| Continuous | 920 | 0.209718 → 0.210127 | 0.731845 → 0.732673 | 13 | +3 |

Half Brier fell in 2013 and rose in 2014 and 2015 under both
histories. No season lost picks. In 20,000 paired resamples of
whole seasons, the 95% intervals for the change in half Brier were
−0.000946 to +0.001087 with restarts and −0.000139 to +0.000950
with continuous history. The log loss intervals were −0.002640
to +0.000587 and −0.001302 to +0.002843 respectively. Accuracy
intervals in percentage points were +0.30 to +0.75 and 0 to +0.65.
With only three seasons, these intervals mostly reflect the range
of the individual years.

## Could averaging preserve the extra correct picks?

**Any fixed probability average of these 14 forecasts that changes
even one favorite raises continuous half Brier.** This holds even
if we set aside all other requirements, including the restart scores.
Use v47, this trial and the [12 earlier alternatives](handball_mixtures.csv),
including both draw trials and the decisive odds from Quick and
Adaptive with v47's draw probabilities. The [calculation](handball_bounds.py)
checks the same 920 outcomes and control probabilities.

Give the forecasts nonnegative weights summing to one, fixed across
games. Draw chances are below one third, so only the home and away
teams can be favorites. No v47 favorite is tied. In 878 games,
every forecast agrees on the favorite. For each of the remaining
42 games we consider all weights that tie or reverse the v47 pick.
The vertices of that region are individual forecasts that tie or
reverse the pick and the places where an average of two opposing
forecasts ties it.

Let each column of D contain one forecast's probabilities minus
v47's, stacked across all games and outcomes. Let r contain v47's
probabilities minus the observed outcome indicators. The change in
summed half Brier for weights w is

```text
F(w) = rᵀDw + ½ ‖Dw‖²
```

At any point x the tangent to F is a lower bound because the
remainder is ½ ‖D(w − x)‖². Its minimum in each region occurs at a
vertex. The program searches for a tangent positive at every vertex,
using a Frank–Wolfe step if needed. It checks that bound directly
for each game. The smallest bound on the increase in mean half
Brier exceeded 0.00000034. This rules out a pick gain with lower
half Brier from these fixed averages on these games. It leaves
open adjustments that vary by matchup or use new information.

## Reproduce

Use the [local inputs](sports.md#reproduce). The [trial](handball_shared.py)
checks the evaluation table and decision. The final command checks
the bound on any change of favorite.

```sh
python -m research.league_blend.handball_shared --development
python -m research.league_blend.handball_shared --check
python -m research.league_blend.handball_bounds
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0.
