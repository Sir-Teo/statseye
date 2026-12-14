# W62–65 · Correcting probability distributions across sports

December 14, 2026 · [API](../../docs/calibration.md) · [Study plan](plan.md) · [Transfer protocol](transfer.md) · [Offline replay](replay.sh)

**One ten-bin correction transferred across soccer divisions.** It improved on the expanding error benchmark in three consecutive full seasons. It failed the stronger comparison with the conditional margin model. For NBA games, NFL games and NBA player props the evidence was insufficient to change the live forecasts.

## W62 · Game margins

[Code](teams.py) · [Results](teams.json)

Take the expanding RMSE distributions from [W55–56](../uncertainty/README.md), orient each game toward the predicted favorite and learn where outcomes landed in those distributions. A discrete outcome occupies an interval of ranks. Assign one unit of feedback proportionally to all bins it overlaps. Use a prior of 200 observations in each of ten bins. Update using the original distribution once the result is available. Restore the original team order before grading. Changing later labels left earlier calibration outputs unchanged with upstream probabilities held fixed.

Lower is better. Negative differences favor the new model. Exact loss measures the assigned probability of the observed margin. Ranked probability score (RPS) measures accuracy over all cumulative thresholds. Intervals use 10,000 paired resamples of whole weeks within season, adjusted for the six primary comparisons.

| Sample | Games | Exact loss change, simultaneous 95% interval | RPS change, simultaneous 95% interval |
| --- | ---: | ---: | ---: |
| NBA | 8,289 | −.001109 [−.002844, +.000674] | −.003058 [−.010628, +.004673] |
| NFL | 1,359 | −.001263 [−.004404, +.001902] | −.001425 [−.016488, +.013048] |
| Five soccer divisions | 5,256 | −.003288 [−.004682, −.001806] | −.001723 [−.002505, −.000924] |

All five soccer divisions improved on both metrics. The pattern motivated W65. These archives have informed earlier experiments. Family adjustments cover the stated comparisons within a study.

## W63–64 · NBA player props

[Count replay](props.py) · [Results](props.json) · [Matched market replay](market.py) · [Execution report](market.json)

Issue all 46,640 candidate distributions. Recalibrate [W24](../universal/README.md) with a separate model for each stat. Wait for the result before determining whether a player appeared. Learn from appearances only. A second run delays feedback by an additional 48 hours.

For 25,775 appearances in 2025–26, RPS worsened slightly in all five stats. Changes were +.000189 points, +.000055 rebounds, +.000094 assists, +.000038 threes and +.000228 points plus rebounds plus assists. All ten simultaneous intervals across RPS and exact loss included zero. Partial 2026–27 results are separate.

On 6,418 graded one-cent prop quotes the market midpoint scored .239976 Brier. With the same price adjustment as W25 the original forecast scored .239386 and the recalibrated forecast .239371. The paired difference against midpoint had a simultaneous week interval of [−.001080, +.000184]. The W17 benchmark scored .239355.

The simulation kept all 6,466 opportunities, including contract payouts on nonappearances, with [W25 execution assumptions](../universal/lines.md). The simultaneous intervals for total net dollars in the adverse missing-entry scenario were [−8.91, +49.84], [−28.47, +23.67] and [−18.71, +24.11] at one, three and five minutes respectively, using week resampling and cent debit rounding. The promotion rule failed.

## W65 · Seventeen other soccer divisions

[Source verification](soccer.py) · [Chronological evaluation](transfer.py) · [Results](transfer.json)

Recover the full goal differences for all 41,831 W29 fixtures from the [pinned Football-Data workbooks](../trust/football.json). Verify unique division, kickoff and team pairs plus agreement with every recorded result. Use [W29 timing assumptions](../trust/README.md) and W21 per-division adaptive ratings. Results and prior market expectations enter 12 hours after kickoff. Missing historical prices trigger the score-only update. The initial and closing market probabilities of the current match are comparison targets only. The 17 divisions are separate from the original five, though earlier studies inspected these fixtures. Each division trained on its own prior records.

| Three complete seasons ending 2024–26 | Exact loss | RPS | Three-way outcome Brier |
| --- | ---: | ---: | ---: |
| Expanding RMSE | 1.881966 | .872600 | .609008 |
| Rank calibration | 1.880677 | .871964 | .608465 |
| [W46 conditional model](../margins/README.md) | 1.880884 | .871621 | .609518 |
| Initial market average | — | — | .604530 |
| Closing market average | — | — | .601866 |

Across 17,857 games, rank calibration improved exact loss in 14 of 17 divisions and RPS in 11 against expanding RMSE. The pooled changes were −.001289 [−.001799, −.000765] and −.000636 [−.000920, −.000342]. Both improved in all three seasons. Against W46 the changes were −.000207 [−.002767, +.002415] and +.000342 [−.000507, +.001172]. The four-comparison rule failed. In 2,440 partial-season matches, RPS was worse against W46 by +.002457 [+.000025, +.004715]. There is no demonstrated market advantage.

Run `research/calibration/replay.sh` from the repository root with the research environment, W55–56 inputs, W24–25 caches and W29 workbooks. The script works offline and checks five pinned reports byte for byte.
