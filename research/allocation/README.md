# W157–166 · Forecasting who takes the available minutes and snaps

December 14, 2026 · [API and injury scenario](../../docs/allocation.md) · [Initial design](plan.md) · [Follow-up](followup.md) · [Transfer design](transfer.md) · [Snap models](snap_models.md) · [Regulars](regulars.md)

**Use a shared workload constraint with separately fitted sports models.**
NBA minutes improved most when projected regulars absorbed less of the
change. NFL snap forecasts benefited most from learning appearance and
conditional volume. The exchange comparison is inconclusive. All results
are historical. No live trial, fee setting or execution rule changed.

## NBA

Use [W9](../participation/README.md) participation, [W12](../stints/README.md)
conditional player means and [W15](../impact/README.md) team forecasts.
Keep the original candidate lists. The two complete evaluation seasons
are 2024–25 and 2025–26. The partial 2026–27 season is reported separately.
The [input audit](data.json) reproduced all 322,836 archived estimates at
three leads within 1e−12. Recomputed T−30 aggregates can flip a tree split
through rounding, so use the original T−30 features at that lead.
Earlier seasons missing T−15 and T−5 estimates use the archived
previous-season classifiers applied at the requested time.

[Minutes](minutes.json) are measured over all 73,525 candidate player-games,
including zeros. Among 2,432 games, a team contributes only if the earlier
pipeline had enough player history. A weekly ridge predicts the total
minutes attributable to those candidates. Overtime and new players make
this quantity variable. At T−30 the original expected total averaged
237.48. Setting every total to 240 by proportional scaling **increased**
individual squared error by 0.127, with simultaneous interval +0.076 to
+0.185. Learning the covered total with the original flexibility reduced
error by 0.044. Shifting release times by two days barely changed that
result. Corrupting later outcomes left all 8,416 earlier team estimates
unchanged.

### Individual minutes

Mean squared error in minutes², lower is better. The first two columns
isolate the availability update. Remaining columns use the same T−15
probabilities. The teammate slice includes players whose own status
stayed the same while predicted teammate volume changed by at least
ten minutes in aggregate.

| Sample | Players × games | T−30 frozen | T−15 chances only | W163 decreasing flexibility | W166 soft reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| Both complete seasons | 73,525 | 35.379 | 31.990 | 31.474 | **31.381** |
| 2024–25 | 36,872 | 31.745 | 31.726 | 31.588 | 31.524 |
| 2025–26 | 36,653 | 39.034 | 32.255 | 31.359 | 31.237 |
| Partial 2026–27 | 9,987 | 30.901 | 27.802 | 27.582 | 27.540 |
| Teammate changes | 3,790 | 50.727 | 45.622 | 38.866 | 38.198 |
| 25+ projected minutes if active | 26,513 | 37.674 | 31.568 | 31.679 | 31.550 |

The [W161 role experiment](roles.json) found a simple decreasing function
of expected role competitive with fitting interactions. [W163](transfer.json)
confirmed a loss for regulars against the same-time control. [W166](regulars.json)
reduced flexibility gradually around 25 minutes. This avoided the 13
infeasible team targets caused by hard locks across all seasons. Against
updating chances alone, squared error fell 1.90% overall, with an adjusted
absolute change interval of −1.082 to −0.347 minutes². For regulars alone
the interval includes zero. Mean absolute error fell from 3.821 to 3.803
minutes overall and rose by 0.001 in 2024–25.

**Timing dominates the apparent gain.** Only two games in 2024–25 had a
named status change at T−15 versus 440 in 2025–26. In the latter season,
87 team-games gained their first named candidate listing relative to
T−30 and 544 changed an existing set. These are classifications of
candidate flags, which can differ from whether a PDF was published.
The former accounted for roughly 36% of the squared error reduction
from the probability refresh that season. T−15 and T−5 had similar
results. Using the prior snapshot at either deadline provides the stale
input comparison. Historical publication times can overstate what a
live feed received.

### Player distributions and game outcomes

[W159](counts.json) applied half the implied rate change and calibrated
distributions on earlier years. Among 51,195 appearances, preserving the
initial total at T−5 narrowly cleared the original 0.1% screen. At T−15,
the W166 soft rule improved average relative ranked probability score
by 0.122% versus W12 across points, rebounds, assists, threes and PRA.
The adjusted improvement interval was 0.054% to 0.245%. Its incremental
advantage over W163 failed the separate replacement test. The numbers
describe conditional counts. They cannot establish profitable prop prices.

[W160](games.json) replicated the earlier W15 forecasts exactly, including
games with fallback predictions. Across 2,460 games, updating participation
at T−15 moved home-win Brier from 0.199536 to 0.199277. The paired adjusted
change interval was −0.000507 to −0.000054. The gain concentrated in
2025–26. Brier worsened by 0.000004 in 2024–25. W160 used the original
W15 normalization and a separate flexible variant. W166 has only been
evaluated for players.

### Exchange check

[W162](market.json) used the exact W6 home winner bar ending at T−14,
with one minute allowed after the T−15 update, then repeated at T−12
and T−10. Across 1,474 eligible games the midpoint scored 0.195351
Brier. Adding the model's probability revision scored 0.195176, adjusted
change interval −0.000637 to +0.000397. That comparison reversed in the
partial season. The game model alone scored 0.200137.

The revision produced ten signals, all on spreads of one cent or less.
Simulated net after the W6 rounded fee was +$1.49 on ten one-contract
matches at one minute and +$0.88 on eight at three or five minutes.
Value relative to the T−5 midpoint averaged **−1.9¢ to −2.0¢** after fees.
The unblended model lost $37.22 on 665 simulated matches at one minute.
The regression produced no signals. Candle closes cannot prove fills,
available size or the order of events inside a bar. Ten opportunities
are insufficient to establish a repeatable edge.

## NFL transfer

The [snap count source](https://nflreadr.nflverse.com/reference/load_snap_counts.html)
is the nflverse distribution of Pro Football Reference game-level counts.
[File hashes](nfl.sha256) cover 2018–25. Use only regular-season games and
the last six released games on the same unit within the same team-season.
Require three earlier games. Missing from a released game counts as zero.
Omit players with no positive workload in the window. This covered 97.85%
of offensive snaps and 98.02% of defensive snaps. The 2022–25 evaluation
includes **895 games**, 44,676 offensive and 46,249 defensive candidate
rows. One person can contribute on both units.

| Model | Offense MSE | Defense MSE | Offense MAE | Defense MAE |
| --- | ---: | ---: | ---: | ---: |
| Last game | 324.00 | 303.10 | 10.737 | 10.804 |
| Weighted history | 313.01 | 279.86 | 11.659 | 11.372 |
| Weighted, proportional allocation | 306.86 | 273.37 | 11.508 | 11.199 |
| Direct boosted mean | 264.18 | 241.42 | 10.988 | 10.779 |
| Appearance × conditional mean | 263.99 | 241.22 | 10.951 | 10.742 |
| Same with proportional allocation | **263.64** | **240.40** | 10.937 | 10.733 |
| Boosted median | 286.85 | 262.29 | **9.827** | **9.846** |

[W164](nfl.json) used the same public allocation function as the NBA
scenario. [W165](snap_models.json) used annual histogram gradient boosting
and the equivalent batched solver. Use expected values for aggregation
and medians for absolute-error forecasts. Compared to allocated weighted
history, allocated boosted means reduced squared error by 14.1% on offense
and 12.1% on defense. Most of the improvement was already present in the
direct boosted model. The paired adjusted change intervals were −48.75 to
−37.68 and −36.59 to −29.11 snaps² versus allocated history. The median
reduced absolute error by 0.91 and 0.96 snaps versus repeating the last game.
All four seasons improved. Waiting 96 hours instead of 48 for snap tables
preserved these results. Release times are assumptions for retrospective
files, which may contain corrections. No current injury or lineup information
enters the NFL forecasts.

All paired intervals resample whole game weeks within seasons 4,000 times,
adjusting within each comparison family. They do not account for repeated
reuse of these seasons or selection across experiments. The next useful
check is a frozen comparison with real receipt timestamps and later
settlements, including missed observations.

## Reproduction

The [W15](../impact/README.md#reproduce) and [paired quote](../flow/README.md)
caches and [NFL schedule](../universal/README.md#data-and-reproduction)
must already be present. The first Python command fetches only missing
snap tables and verifies checksums. The replay runs offline on one CPU
thread and compares eleven saved outputs byte for byte. For NFL alone,
run the two modules `research.allocation.nfl` and
`research.allocation.snap_models` in order with the schedule and snap files.

```sh
source .data/arena-env/bin/activate
python -c 'from research.allocation.nfl import sources; print(list(sources()))'
research/allocation/replay.sh
python -m pytest -q research
STATSEYE_NBA_CACHE="$PWD/.data/nba" .venv/bin/python -m pytest -q tests
```
