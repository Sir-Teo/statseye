# Draws after changes in team strength

**Use v13 for Other with automatic draws.** The combined adjustment
passed all required comparisons. It reduced probability error in the simulated
games after a strength change. The historical gains were small and
correct-pick totals stayed flat on the eight-sport benchmark. On the
larger archive, continuous forecasts gained five correct picks but
lost a little probability accuracy. Use a named sport when available.

## Question and decision rule

The [v12 change](spacing.md) lowered overall probability error but
increased it just after strength changes in simulated leagues 7200–7583.
Across 3,477 such games, 15.2% ended level. The mean draw estimates were
20.8% in v11 and 20.9% in v12. On the same dates in the same leagues,
22.8% of the other 4,203 games ended level. The change in log loss came
entirely from the draw probability. Conditional winner odds were unchanged.

Test one combined adjustment for **Other** with automatic draws after
at least one observed draw. Never provide the model with shift labels,
seeds or sport names. Use complete earlier dates only. Leave Quick,
Adaptive, conditional winner odds, training and all predictions before
the first draw unchanged.

* Use the [eight-sport draw comparison](spacing.md) with no promotion,
  checking [v12 by sport](v12-generic.csv). Require lower game-weighted
  half Brier, log loss and squared draw error with no loss in correct
  picks, sharing credit among tied favorites. Check season restarts and
  continuous history separately from two earlier results including a win.
* Use the [same simulations](../adaptive/simulation.py) from 20 earlier
  results including a win. Require both half Brier and log loss to fall
  overall, in stable leagues, and in the first five appearances after
  a known change. Require this separately on seeds 600–647 and 1200–1391
  pooled, on 7200–7583, and on 384 new seeds 8400–8783. Also require
  both overall losses to fall on each of 600–647 and 1200–1391.
* Report each part on its own as a diagnostic. Only the combined rule
  is eligible. No further tuning on these evaluations. The historical
  samples overlap earlier studies and the simulated leagues share a
  generator. Only seeds 8400–8783 are new here.

## Calculation and development

Use the smallest earlier winning margin as an estimate of the width
of a draw. Under a centered normal distribution with standard deviation
equal to Adaptive's running root mean square margin, the probability
of landing within half that width of zero is erf(width / (2√2 × scale)).
Multiply by v12's matchup balance factor, normalized by the balance of
earlier games. Cap the result at 0.99.

Let D be v12's draw estimate, d the count of earlier draws and n the
count of all earlier games. Move D toward this width estimate by
0.25 × 32 / (32 + d), clipping the gap to ±0.20 before weighting.
Also subtract 0.05 × D × min(1, |trend|), where trend is the existing
difference between the teams' accumulated margin surprises above
threshold. One game cannot trigger this from a standing start. Multiply
both adjustments by min(1, 10d/n) to limit the effect for rare ties.
Apply the remaining probability to the two teams in the same proportions.

Development on seeds 0–47 and the seasons before each competition's
[evaluation cutoff](sports.py) compared estimates based on raw margins,
forecast residuals, historical draw rates, different measures of matchup
balance and recent surprises. Reducing draw chances after repeated
surprises alone hurt stable log loss. Combining this with the width
estimate improved both losses in development, including stable and
shifted groups. The 7200–7583 diagnostic motivated the question.

## Historical results

Each row compares v12 → v13 on the same games. Lower is better for
the three error measures. The two histories overlap.

| History | Games | Half Brier | Log loss | Squared draw error | Correct in both |
|---|---:|---:|---:|---:|---:|
| Restart | 33,720 | 0.250576 → 0.250565 | 0.764512 → 0.764480 | 0.048582 → 0.048574 | 58.03% |
| Continuous | 34,043 | 0.246482 → 0.246480 | 0.753674 → 0.753666 | 0.048434 → 0.048432 | 59.26% |

Half Brier fell in three of eight sports in each comparison. With season
restarts, the largest gain came from ice hockey. Handball lost ground
on both probability measures in both histories. Baseball, basketball
and tennis had no change. See the [v12](v12-generic.csv) and
[v13](v13-generic.csv) scores by sport with the sport names hidden.

Paired 95% intervals for the half Brier change were −0.000030 to
+0.000005 with restarts and −0.000009 to +0.000005 with continuous
history. Both log loss intervals also included zero. These intervals
resample whole sports 20,000 times. The evidence for an improvement
on a new sport is limited.

## Simulated leagues

The stable sample includes all eligible games in leagues without
midseason changes. Rows labeled “First five” include games in which at least one team
was in its first five appearances after a change. The
last column gives the change in the number of correct picks.

| Seeds and sample | Games | Half Brier, v12 → v13 | Log loss, v12 → v13 | Picks |
|---|---:|---:|---:|---:|
| 600–647 | 16,128 | 0.278954 → 0.278831 | 0.945405 → 0.944893 | +1 |
| 1200–1391 | 64,512 | 0.280121 → 0.280035 | 0.947918 → 0.947613 | −5 |
| Both sets pooled | 80,640 | 0.279887 → 0.279794 | 0.947416 → 0.947069 | −4 |
| Stable | 40,320 | 0.283883 → 0.283807 | 0.958894 → 0.958613 | −4 |
| First five | 2,157 | 0.273725 → 0.273393 | 0.930221 → 0.929097 | 0 |
| 7200–7583 | 129,024 | 0.279681 → 0.279591 | 0.946844 → 0.946513 | −1 |
| Stable | 64,512 | 0.285589 → 0.285516 | 0.963776 → 0.963491 | 0 |
| First five | 3,477 | 0.268445 → 0.268144 | 0.916159 → 0.915190 | 0 |
| 8400–8783 | 129,024 | 0.279120 → 0.279033 | 0.945329 → 0.945020 | 0 |
| Stable | 64,512 | 0.284255 → 0.284171 | 0.960151 → 0.959851 | +1 |
| First five | 3,447 | 0.263771 → 0.263557 | 0.901885 → 0.901277 | +1 |

In the 384 new leagues, half Brier fell in 318 and log loss in 301.
Resampling whole leagues 20,000 times gave a paired 95% interval of
−0.000320 to −0.000113 for the half Brier change in the first five
games after a shift. Half Brier fell from 0.291206 to 0.291025 in the
688 games on the first date, and from 0.256930 to 0.256707 in the
2,759 games on the following four dates.

**Too many draws are still predicted after a change.** Only 533 of
3,447 games ended level (15.46%). The average estimate moved from
20.66% to 20.49%. The trend adjustment applied in 759 of these games.
The generator rounds normally distributed margins, which favors the
assumptions behind the width estimate.

## Which part helped?

| Sample | v12 half Brier | Width only | Trend only | Both |
|---|---:|---:|---:|---:|
| Restart | 0.250576 | 0.250568 | 0.250574 | 0.250565 |
| Continuous | 0.246482 | 0.246483 | 0.246479 | 0.246480 |
| New simulations, stable | 0.284255 | 0.284166 | 0.284259 | 0.284171 |
| New simulations, first five | 0.263771 | 0.263686 | 0.263640 | 0.263557 |

Width alone hurt both losses with continuous history. Trend alone
hurt both losses in stable simulations. Combining them gave the
lowest error in the first five games after a change.

## Additional check on 213 seasons

Replay [the original archive](README.md#reproduce-the-comparison) with
sport names hidden. These samples overlap each other and the eight-sport
comparison. Only the opening windows restart every season. Two-season
blocks and continuous histories start scoring after 20 earlier games.

| History | Games | Half Brier, v12 → v13 | Log loss, v12 → v13 | Squared draw error, v12 → v13 | Picks |
|---|---:|---:|---:|---:|---:|
| 2–19 earlier games | 3,562 | 0.273937 → 0.273824 | 0.858198 → 0.857647 | 0.071624 → 0.071489 | 0 |
| 20–99 earlier games | 16,822 | 0.265610 → 0.265606 | 0.830869 → 0.830821 | 0.081431 → 0.081438 | +5 |
| Two seasons | 150,712 | 0.248330 → 0.248327 | 0.755785 → 0.755778 | 0.051552 → 0.051551 | +5 |
| Continuous | 153,053 | 0.247056 → 0.247059 | 0.752488 → 0.752497 | 0.051695 → 0.051698 | +5 |

The continuous comparison changed seven picks. Half Brier improved in
six of 13 competitions but rose overall. The paired 95% interval for
the change was −0.000003 to +0.000017, resampling whole competitions.
The main loss came early in each continuous history. Among the 1,282
games with 20–99 earlier results, half Brier rose from 0.276819 to
0.277029. All forecasts before the first draw stayed unchanged.

## Reproduce

Use the [eight-sport setup](sports.md#reproduce), the original archive
above and the compiled filters. The [paired replay](width.py) fits
v12 and v13 independently. It checks the implementation against the
trial probabilities game by game, checks the inputs and conditional
winner odds, and tests the decision rule. The [sport check](sports.py)
compares named sports with their v9 scores. The
[archive replay](unknown.py) checks coverage across 13 competitions.

```sh
python -m research.league_blend.width --check --workers 4
python -m research.league_blend.sports --version v13 --generic --check --workers 4
python -m research.league_blend.sports --version v13 --check --workers 4
python -m research.league_blend.unknown --archive --version v13 --workers 4
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
