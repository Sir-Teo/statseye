# W13 · How much should we trust a minutes projection?

December 13, 2026 · [Protocol](plan.md) · [Estimation](design.md) · [Minutes risk](risk.json) · [Distribution scores](evaluation.json) · [Prices](market.json) · [Earlier archive](transfer.json) · [Pooled results](pooled.json)

**The risk forecast identifies volatile roles. W13 improved the player model by 0.0495% against W12, below the 0.1% minimum.** It improved the market-adjusted forecasts against W12 on the combined archive. Our tests still allow for losses after costs. Keep existing live trials unchanged.

## Forecasting the size of a miss

We kept [W12's pregame roster, starter probabilities and projections](../stints/README.md) at 30 minutes before tip. We estimated three quantities conditional on appearing. The first is expected absolute minutes error. The other two are probabilities of finishing at least eight minutes under or over the projection. Annual boosted regressions and classifiers use earlier seasons only. Inputs include substitution patterns, appearance and starting probabilities, teammate absences, time since the last game and previously released forecast errors. The training season ending 2023 uses prior starting frequency where the classifier was unavailable.

| Prediction target | Projected minutes alone | Add role and previous errors | Relative error reduction |
| --- | ---: | ---: | ---: |
| Absolute miss, mean squared error | 13.6357 | 13.1768 | 3.37% |
| Eight or more minutes short, Brier | 0.068596 | 0.067906 | 1.01% |
| Eight or more minutes over, Brier | 0.067320 | 0.066308 | 1.50% |

The average miss was 4.44 minutes over 51,195 appearances across 2,432 games in 2024–25 and 2025–26. Among the 6,448 appearances with forecast absolute error at least 5.5 minutes, the model forecast 6.05 and observed 6.02. Direction was less reliable. In this group it predicted 13.73% would fall short by eight minutes and 14.61% would exceed the projection by eight. Observed rates were 12.56% and 15.77%. On partial 2026–27, the model overestimated average absolute error by 0.17 minutes.

## Walk-forward recalibration

The [calibrator](calibration.py) takes a discrete distribution and a vector of information available at prediction time. At each integer threshold it learns how the cumulative forecast differs from the realized indicator. It summarizes each appearance with a three-by-three matrix and three numbers per stat. This avoids retaining an expanded training table of player × threshold × feature rows. A weekly ridge regression learns from those summaries. Each correction is limited to eight probability points and the cumulative forecasts are sorted to preserve valid probabilities.

* Train the annual W12 count maps on prior seasons starting in 2017–18. Use fixed storage widths with zero mass beyond each annual support. Verify the original scores to absolute tolerance 1e−10. The annual risk models use prior pregame errors. The targets and actual starters for the game being forecast never enter its features.
* Begin the new recalibration in 2023–24. Admit historical results at tip plus 12 hours. Memory updates use the latest released errors at each decision with 20% and 4% exponential weights and a 90-day reset. Every Monday UTC, refit from released appearances after a minimum of 5,000. The [weekly report](forecasts.json) records training counts, latest result times and threshold calibration.
* The [leakage audit](audit.json) changed 21,229 unreleased results at January 12, 2026 UTC. With upstream W12 held fixed, risk forecasts and all seven adjustments across five stats were identical for 90,300 earlier candidates, including 178 pending results. The full adjustment changed for 29,522 subsequent rows per stat. The audit checks this stage and cannot establish true publication times for reconstructed archives.

Lower ranked probability score (RPS) means a better distribution. Each statistic has equal weight in the relative change. The simultaneous 95% interval against W12 resamples 4,000 paired weeks within seasons and adjusts for seven alternatives.

| Inputs to adjustment | RPS change against W12 |
| --- | ---: |
| Global only | −0.0014% |
| Role and context | −0.0133% |
| Role and predicted minutes risk | −0.0375% |
| Role and previous player errors | −0.0373% |
| Full combination | **−0.0495%** |
| Full inputs, spread term only | −0.0276% |
| Full with two extra days of delay on new updates | −0.0404% |

The full model's interval ran from −0.0824% to −0.0148%. Gains were 0.0157% and 0.0829% in the complete seasons and 0.0896% in 7,328 later appearances. Against W11 the combined improvement was 0.1368%. The incremental gain from adding minutes risk to the memory model remained uncertain. For the high-risk group the full gain reached 0.2085%, but only 70 graded recent one-cent lines came from this group.

All five statistics improved on average. Threshold calibration was mixed. For points thresholds with W12 cumulative probabilities between 40% and 60%, the observed frequency was 49.815%, W12 forecast 50.167% and W13 forecast 49.808%. For three-pointers in the same band, the observed rate was 50.444% and W13 moved farther away, from 50.293% to 50.004%.

## Market comparison

The initial test used four weeks of one-cent lines. We then ran an [exploratory extension](transfer.md) on the earlier [W3 archive](../prior/README.md). Earlier contracts use four stats and model-selected strikes. Recent ones include PRA and price-selected strikes. Each archive trains its own expanding price model using previously released outcomes. The earlier archive lacks joint and revision inputs. These samples have been used for development before.

| Brier score, lower is better | Earlier 1,209 | Recent 5,209 | Pooled 6,418 |
| --- | ---: | ---: | ---: |
| Midpoint | 0.243460 | 0.239168 | 0.239976 |
| Independent W12 | 0.243790 | 0.241848 | 0.242214 |
| Independent W13 | 0.243896 | 0.241469 | 0.241926 |
| W12 with prices | 0.242808 | 0.238743 | 0.239509 |
| Role and minutes risk with prices | 0.242648 | 0.238655 | 0.239407 |
| Full W13 with prices | **0.242798** | **0.238601** | **0.239392** |

The full price correction beat W12 in 10 of 18 prior weeks and all four recent weeks. It beat midpoint in 11 and three respectively. In 20,000 paired resamples within archives, the pooled W13 Brier difference against W12 was −0.000117. The simultaneous game interval was −0.000234 to −0.000001 and the week interval was −0.000199 to −0.000040. Against midpoint the difference was −0.000584 with simultaneous game interval −0.001547 to +0.000350 and week interval −0.001101 to +0.000302. Against the older W4 price correction, both intervals also included zero. The intervals cover 11 named comparisons and cannot account for the full research history.

### Execution and fragility

We preserved the [one-contract limit and fee scenarios](../edge/README.md), including 48 additional settled contracts for nonparticipants. The two archives contain 6,466 economic decisions across 630 games and 22 weeks. Exact delayed observations must satisfy the original same-side ask limit. A missing quote is unmatched. Each delay represents a separate scenario. Overlapping results must never be summed across scenarios.

| Full W13 simulated net | One minute | Three minutes | Five minutes |
| --- | ---: | ---: | ---: |
| Earlier, whole-cent rounding | +$4.82 | +$7.52 | −$2.31 |
| Recent, whole-cent rounding | +$8.65 | +$0.47 | +$4.20 |
| Pooled, whole-cent rounding | +$13.47 | +$7.99 | +$1.89 |
| Earlier, finer rounding | +$7.31 | +$10.03 | −$0.96 |
| Recent, finer rounding | +$3.48 | −$3.15 | +$4.57 |
| Pooled, finer rounding | +$10.79 | +$6.87 | +$3.61 |

Even the largest pooled net for full W13 had an unadjusted 95% game interval of −$9.22 to +$36.22. Every pooled W13 interval for profit included zero under both game and week sampling. The actual number of fills remains unknown. Missing bars and visible volume can materially affect this test.

The simpler minutes-risk variant produced positive net in all six recent scenarios, which motivated the [fee decomposition](stress.json). At three minutes with fine rounding it made $3.14 on the 296 matches shared with whole-cent rounding. The 98 extra matches lost $2.90, leaving $0.23. Removing its strongest game gave −$1.90. It also lost under both five-minute fee scenarios on the earlier archive. No trading promotion or live changes follow from these results.

## Reproduce

Use the W12 environment, W3 historical cache and existing W4 and W12 artifacts. The offline single-thread replay compares eight reports byte for byte. It leaves live predictions untouched.

```sh
source .data/arena-env/bin/activate
bash research/dispersion/replay.sh
python -m pytest -q research
```
