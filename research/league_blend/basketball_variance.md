# Basketball forecasts and variation in recent margins

## Decision rule

Follow the [basketball benchmark](basketball_agreement.md) against
[v44](v44.csv). Develop on NBA seasons ending in 1990–2004 and
2017–22. Freeze one rule before scoring the 2023–26 NBA and,
separately, pooled transfer games from the 2005–15 NBA and
2012–26 WNBA. Exclude the 2026–27 NBA. Restart each season and
also test continuous histories from 2017, 1990 and 2012 respectively.
These historical games have appeared in other studies. The
[wider archive](archive.md) overlaps development and evaluation.

Require lower game-weighted half Brier and natural log loss in the
recent NBA, pooled transfer and wider basketball archive under
both histories. Require more correct picks across recent NBA and
transfer combined under each history and no net loss of picks in
either archive history. Split credit among joint favorites. Report
the transfer leagues separately, games after a [swing in form](swing.md)
and both opening windows of the archive.

Score after two previous results including a win, or 20 in continuous
archive history. Withhold all results on a date until every forecast
for it has been made. Keep Quick, Adaptive, training updates, draws,
season debuts, neutral fixtures and other sports unchanged.

## Calculation

Measure how widely each team's earlier margins vary around its
own average. Use the last ten games and separately the last 20
this season. A day split by a cutoff contributes equally through
all its games with total weight equal to the places remaining.
Require at least two earlier games for each team this season.
Include earlier games at neutral venues.

Divide each signed margin by the league root mean square margin
before the forecast date. Let n be the window's game count and S
the weighted sum of squared deviations from that team's mean in
the window. Use (S − 0.85 × (n − 1)) / (n + 5). This centers the
variance at 0.85 in league units and gives less weight to short
records. The centering cancels for teams with equal counts.

If Quick and Adaptive both favor the same team over its opponent,
take the home value minus the away value in each window. Keep only
differences favoring the team both components rate lower. Use zero
for the others. Combine the ten-game difference at 75% and the
20-game difference at 25%. Add 0.05 times this combination to home
win log odds conditional on a decisive outcome, capped at ±0.15.
Keep draw probabilities unchanged.

## Development

We screened earlier margins, totals, records, venues, forecast errors,
blowouts and variation over windows of three to 90 games. Giving the
team with more variable margins a boost regardless of the two input
forecasts cost correct picks at several window lengths. With the
ten-game window, a boost only when both components favored the
opponent improved the probability scores in both development periods.

We compared 5, 10 and 20 games and mixtures of the last two windows.
Putting three quarters of the weight on the shorter window helped
both losses in both periods and gained correct picks overall under
both histories with multipliers 0.04, 0.05 and 0.06. We used the
middle value. This selection makes the [development gains](basketball_variance_development.csv)
optimistic. The fixed rule gained five picks with restarts and four
with continuous history across both periods. With continuous history
it lost two in 1990–2004 and gained six in 2017–22.

## Evaluation

**Keep v44.** In the recent NBA the trial gained correct picks under
both histories but increased half Brier with continuous history.
It improved both probability scores in the WNBA and worsened them
in the 2005–15 NBA. The latter outweighed the WNBA gains in
the pooled transfer sample. Across recent NBA and transfer combined
it lost two correct picks with restarts and gained two with
continuous history.

| Sample | History | Games | Half Brier, v44 → trial | Log loss, v44 → trial | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | 0.2127600 → 0.2127419 | 0.6132295 → 0.6131795 | 20 | +2 |
| NBA 2023–26 | Continuous | 4,920 | 0.2111406 → 0.2111432 | 0.6097749 → 0.6097641 | 20 | +8 |
| NBA 2005–15 | Restart | 13,253 | 0.2067681 → 0.2067988 | 0.5997326 → 0.5998050 | 33 | −5 |
| NBA 2005–15 | Continuous | 13,289 | 0.2045382 → 0.2045551 | 0.5946753 → 0.5947134 | 36 | −8 |
| WNBA 2012–26 | Restart | 3,212 | 0.2135344 → 0.2135112 | 0.6151993 → 0.6151498 | 13 | +1 |
| WNBA 2012–26 | Continuous | 3,262 | 0.2115903 → 0.2115653 | 0.6111748 → 0.6111182 | 10 | +2 |
| Pooled transfer | Restart | 16,465 | 0.2080881 → 0.2081083 | 0.6027498 → 0.6027984 | 46 | −4 |
| Pooled transfer | Continuous | 16,551 | 0.2059281 → 0.2059367 | 0.5979271 → 0.5979466 | 46 | −6 |

In 20,000 paired resamples of whole seasons, the 95% intervals
for the change in half Brier included zero in all four comparisons.
The recent NBA intervals were −0.000074 to +0.000038 with restarts
and −0.000068 to +0.000057 with continuous history. The transfer
intervals were −0.000010 to +0.000049 and −0.000021 to +0.000035.
The samples contain four and 26 league-seasons respectively.

The [full replay](basketball_variance.csv) includes games after swings
in form. In pooled transfer games after swings both losses rose
under both histories. The trial lost four picks with restarts and
three with continuous history. After swings in the recent NBA the
trial gained two picks with restarts and one with continuous history.
Both losses fell with restarts and rose with continuous history.

## Wider basketball archive

The [full archive](basketball_variance-archive.csv) and the
[independent count of changed picks](basketball_variance-switches.csv)
matched on all 98 league-seasons. With restarts, half Brier rose
in both groups of games, those where the favorite changed and
those where it stayed the same. With continuous history, the
probability improvements in games with unchanged picks outweighed
the higher half Brier where the favorite changed.

| History | Games | Half Brier, v44 → trial | Log loss, v44 → trial | Changed picks | Net correct |
|---|---:|---:|---:|---:|---:|
| Restart | 68,029 | 0.2051931 → 0.2051982 | 0.5959905 → 0.5960044 | 175 | −13 |
| Continuous | 68,431 | 0.2029318 → 0.2029243 | 0.5907703 → 0.5907500 | 168 | −14 |

The [opening windows](basketball_variance-openings.csv) were different.
Of 1,692 games with 2–19 earlier results, only two favorites changed.
Both new picks were correct, while half Brier rose from 0.2372933 to
0.2372936. With 20–99 earlier results, the trial gained three correct
picks over 7,821 games and lowered half Brier from 0.2186724 to
0.2186542. Together those gains mean that the trial lost 18 picks
with 100 or more earlier results in the restart archive.

## What the changed picks explain

In the 2023–26 NBA with continuous history the trial got 14 of the
20 changed picks right, compared with six for v44. In pooled transfer
games it got 20 of the 46 changes right, compared with 26 for v44.
These small groups account for the change in pick accuracy. A
better choice of favorites need not imply lower probability error
across the full set of games.

The [initial slopes](basketball_mixtures.csv) toward the trial
were positive for transfer half Brier and log loss under both
histories. Log loss also had positive derivatives when scaling
the shift in decisive log odds. By convexity along the respective
paths, neither a smaller share of the trial probabilities nor
a smaller multiplier on the final log odds change can pass.

## Can a fixed probability average pass?

**No fixed average of v44 and these five alternatives improves both
required half Brier scores below.** The [mixture replay](basketball_mixtures.py)
checks matching years, outcomes and v44 probabilities on every
game. For Quick and Adaptive we use the conditional winner odds
from each input and keep the v44 draw probability.

Let R be recent NBA half Brier with continuous history and T transfer
half Brier with season restarts. Each column gives the initial slope
of a loss as the forecast moves from v44 toward that alternative.

| Alternative | R | T | R + 0.38 × T |
|---|---:|---:|---:|
| [Season openers](basketball_openers.md) | +0.000066428 | +0.000027019 | +0.000076695 |
| [Rematches](basketball_rematches.md) | +0.000042737 | −0.000106808 | +0.000002150 |
| Margin variation | −0.000005197 | +0.000014191 | +0.000000196 |
| Quick with v44 draws | +0.000574008 | +0.000042161 | +0.000590029 |
| Adaptive with v44 draws | +0.000404901 | −0.000320656 | +0.000283052 |

The multiplier 0.38 was chosen after evaluation to test feasibility.
It is above the 0.3662 needed for the variance row and below the
roughly 0.4001 limit from rematches. It has no role in predictions.
The last column is positive in every row. The slope toward a fixed
average is the same weighted sum of these slopes, with zero for v44.
Convexity of half Brier means this combined loss must rise for any
positive total weight on the alternatives. Lowering both R and T
would require it to fall. This calculation covers nonnegative weights
summing to one, held constant across games and histories. It does
not cover changing weights or unseen seasons.

## Reproduction

Use the [local data setup](README.md). The [trial](basketball_variance.py)
checks the [basketball control](basketball_agreement.csv) and the
[archive scores](archive-v44.csv). An affected forecast has a home
win probability change above 1e−12 in magnitude. All games count
at full precision in the overall scores.

```sh
python -m research.league_blend.basketball_variance --development
python -m research.league_blend.basketball_variance --check
python -m research.league_blend.basketball_variance --openings
python -m research.league_blend.basketball_mixtures --check
```
