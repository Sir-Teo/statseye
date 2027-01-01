# Baseball confidence by season stage

## Decision rule

Compare one fixed adjustment with [v31](v31.csv) using the [baseball
benchmark](close.md). Develop on MLB 2004–13 and 2020–22. Evaluate on
2014–19 and 2023–25 separately. Restart each season and also carry
history from 2004 and 2020 respectively. Score after two earlier results
including a win. Withhold complete dates, including doubleheaders.

Require lower mean half Brier and natural log loss in all four comparisons,
weighting each game equally. Preserve every favorite, including joint
favorites. This also preserves correct picks overall and after [swings
in form](swing.md). Keep Quick, Adaptive, draws, debuts and all rating
updates fixed. Report the two stages separately as diagnostics. Neither
stage may be selected on its own based on the evaluation scores. These
historical games overlap other studies.

## Development

We explored margins, wins, venues, earlier opponent probabilities and
results at different game and calendar lags. We also compared adjustments
to the influence of Quick and the [season record](baseball_records.md).
The early forecasts looked overconfident. In 2020–22 with restarts,
home teams won 49.7% of the 897 games where the less experienced team
had played one through 19 games that season. Blend gave them 53.5%
on average. In 2004–13 the corresponding figures were 52.5% and 53.6%.
Later in the season, moving toward season records improved both probability
scores. Allowing changes in favorites lost six correct picks with continuous
history in 2020–22. The development results reflect selection among
several weights and windows.

## Fixed calculation

Let n be the smaller number of completed games for the two teams this
season. Start with final v31 decisive home win log odds z, including
the existing season record adjustment. Let t be that record's target
log odds. When both teams have played this season, add the following
shift to z.

```text
1–19 games      −0.25 × (1 − n/20) × z
20–80 games     0
81+ games       0.25 × min(1, (n − 80)/80) × (t − z)
```

Limit the shift to ±0.20 and half the magnitude of z. Skip the change
if it would alter the set of favorites. Count each game on a completed
date. Start the count again every season, even with continuous history.

## Results

**Keep v31.** The trial reduced both probability losses in three of
four comparisons. In 2023–25 with continuous history, both losses rose.
Every favorite stayed the same. The histories overlap and should be
read separately.

| MLB seasons | History | Games | Half Brier, v31 → trial | Log loss, v31 → trial |
|---|---|---:|---:|---:|
| 2023–25 | Restart | 7,270 | 0.2446706 → 0.2446669 | 0.6823715 → 0.6823644 |
| 2023–25 | Continuous | 7,289 | 0.2434991 → 0.2435242 | 0.6799077 → 0.6799608 |
| 2014–19 | Restart | 14,539 | 0.2444886 → 0.2444351 | 0.6826951 → 0.6825878 |
| 2014–19 | Continuous | 14,577 | 0.2435793 → 0.2435415 | 0.6807742 → 0.6806970 |

The 95% intervals from 20,000 paired whole-season resamples included
zero for both losses in each comparison. In the [games after swings](baseball_stage.csv),
half Brier fell in all four comparisons. Log loss rose slightly with
restarts in 2014–19 and fell in the other three comparisons.

### Why continuous history missed the benchmark

In 2023–25 the 878 early games accounted for 85% of the total increase
in half Brier with continuous history. Both losses fell early in 2023
and 2024, but the 2025 increase more than offset those gains. The
remaining increase came from the 3,614 late games.

| Early games, continuous history | Games | Mean v31 home forecast | Home win rate | Total half Brier change |
|---|---:|---:|---:|---:|
| 2023 | 291 | 53.4% | 47.4% | −0.0242 |
| 2024 | 295 | 53.4% | 47.8% | −0.1260 |
| 2025 | 292 | 53.3% | 61.6% | +0.3051 |

The mean home forecast was stable across these seasons while the
observed win rate varied sharply. These rates describe small samples.
They do not establish a change in home advantage.

Using less of the same correction cannot pass all four comparisons.
Across the 7,289 games, the [derivatives at v31](paired.py) for a
probability mixture are positive for half Brier (+0.00000472) and
log loss (+0.00001039). Scaling the final log-odds shift also gives
a positive log loss derivative (+0.00001045). These losses are convex
along the respective paths, and no realized probability reaches the
scoring floor.

## Reproduction

With the [pinned inputs](sports.py), run the [trial](baseball_stage.py)
from the project root. The check compares the control against the
[previous baseball scores](baseball_records.csv), reproduces the
[aggregate scores](baseball_stage.csv) and verifies the decision.

```sh
python -m research.league_blend.baseball_stage --development
python -m research.league_blend.baseball_stage --check
```
