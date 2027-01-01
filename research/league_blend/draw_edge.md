# Home advantage in the starting soccer draw estimate

## Decision rule

Compare [v14 Soccer](balance.md) with one change to its draw calculation.
Keep the same two English and German first divisions, with seasons starting
in 2010–18 for development and 2019–24 for evaluation. Check transfer
separately in the 20 other divisions on all available seasons. Use the
[existing soccer decision rule](draws.md) and also require lower game-weighted
half Brier, log loss and draw Brier in games with 2–99 earlier results pooled
across divisions, separately with restarts and continuous histories. Report
2–19 and 20–99 separately and review changes in top picks. Keep v14 if any
required comparison fails. These historical games have been studied before.
Do not tune on the evaluation scores.

## Calculation

Blend estimates how often to expect a draw by comparing the current matchup
with earlier matchups. The denominator includes 32 prior games with perfectly
even win odds. But the Soccer setting gives the host an advantage even if
the teams have identical ratings.

For a non-neutral fixture after the first draw, give each of those 32 prior
games the usual home advantage. In the denominator replace 32 with
32 × (1 − 0.65 × (2p − 1)²), where p is the logistic function of the soccer
home advantage of 0.45 in log odds. Keep all real matchups, the numerator,
the winner odds given a decisive game and both component forecasts unchanged.
This raises draw probabilities most at the start of a history. Use automatic
draws and promotion enabled. Forecast every game on a date before learning
that date’s results. Start after at least two games including a win.

## Development

In matches with 2–99 earlier results and season restarts, v14 forecast draws
at 24.4% in England and 23.4% in Germany. The observed rates were 26.7% and
23.9%. We also examined team margins, win records, home and away appearances,
the two component forecasts and different sizes of correction. This trial
uses the existing soccer home advantage. On the 1,697 short-history restart
games, half Brier fell from 0.309813 to 0.309708. All three losses fell on
each pooled history, including the short-history comparisons. The German
continuous sample had higher losses, as did the 30 continuous games with
2–19 earlier results across the two leagues.

## Results

**Adopt v15 for Soccer with automatic or allowed draws.** The adjustment
lowered all three losses in the four required comparisons and in both
short-history comparisons. No top pick changed in these samples. With
continuous history, the change in the two main leagues was very small.

| Divisions | History | Games | Half Brier, v14 → v15 | Log loss, v14 → v15 | Draw Brier, v14 → v15 |
|---|---|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | 0.3005603 → 0.3005253 | 1.0054257 → 1.0052885 | 0.1817529 → 0.1817080 |
| England and Germany | Continuous | 4,116 | 0.29359095 → 0.29359087 | 0.98585408 → 0.98585387 | 0.18015585 → 0.18015578 |
| Other 20 divisions | Restart | 36,929 | 0.3083530 → 0.3083066 | 1.0275899 → 1.0274332 | 0.1926324 → 0.1925774 |
| Other 20 divisions | Continuous | 37,413 | 0.3050286 → 0.3050189 | 1.0179764 → 1.0179443 | 0.1921010 → 0.1920900 |

Half Brier fell in both primary divisions. Of the 20 transfer divisions,
16 improved with restarts and 17 with continuous history. England's third
division had higher losses on all three measures in both histories.
Resampling those 20 divisions together with all games and both forecasts
20,000 times gave paired 95% intervals for the half Brier change of
−0.000066 to −0.000030 with restarts and −0.000015 to −0.000005 with
continuous history. These describe the divisions studied. They do not
establish an advantage in future matches.

### Earlier results

| History | Earlier games | Matches | Half Brier, v14 → v15 | Log loss, v14 → v15 | Draw Brier, v14 → v15 |
|---|---|---:|---:|---:|---:|
| Restart | 2–19 | 1,852 | 0.321133 → 0.321118 | 1.063001 → 1.062961 | 0.187314 → 0.187305 |
| Restart | 20–99 | 9,476 | 0.315010 → 0.314878 | 1.046768 → 1.046320 | 0.195611 → 0.195456 |
| Restart | **2–99** | **11,328** | **0.316011 → 0.315898** | **1.049422 → 1.049040** | **0.194255 → 0.194123** |
| Continuous | 2–19 | 315 | 0.320329 → 0.320495 | 1.061130 → 1.061846 | 0.178604 → 0.178883 |
| Continuous | 20–99 | 1,610 | 0.321347 → 0.321160 | 1.064110 → 1.063487 | 0.203347 → 0.203131 |
| Continuous | **2–99** | **1,925** | **0.321180 → 0.321052** | **1.063622 → 1.063218** | **0.199298 → 0.199163** |

With 2–99 earlier results, half Brier fell in 18 of 22 divisions with
restarts and 15 of 20 with continuous history. The paired 95% intervals
for the change, resampling whole divisions, were −0.000163 to −0.000062
and −0.000228 to −0.000035 respectively.

The 20–99 range accounted for most of the short-history gain. All three
losses rose in the smallest group with continuous history. Only transfer
divisions contributed to that group because the primary sample carries
earlier seasons into evaluation. These histories overlap. Across the 22
divisions at all history lengths, half Brier fell from 0.307586 to 0.307540
with restarts and from 0.303895 to 0.303886 with continuous history.

Across the [eight named sports](v15.csv), restart half Brier fell from
0.2496541 to 0.2496499. The continuous result was unchanged at seven
decimal places. The other seven sports and [Other](v13-generic.csv)
retained their earlier scores.

## Reproduce

Use the [pinned historical inputs](../entrants/README.md#reproduce) and
the [two primary leagues](sports.py) in the project environment.

```sh
python -m research.league_blend.draw_edge --development
python -m research.league_blend.draw_edge --check
python -m research.league_blend.sports --version v15 --check
python -m research.league_blend.sports --version v15 --generic --check
```

The [replay](draw_edge.py) fits both versions independently and checks
Quick, Adaptive, conditional winner odds, neutral matches and all forecasts
through the first draw. It verifies the [v14 control](balance.csv) and the
[paired scores](draw_edge.csv) for each division and history range. The
[broader archive](archive.md) includes development games and starts
continuous scoring at 20 earlier results.

See the [source registry](../owned/plan.md#licences) and
[additional soccer sources](../entrants/README.md).
