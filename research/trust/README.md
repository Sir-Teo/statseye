# W26–30 · When does a second forecast add information?

December 14, 2026 · [Cross-sport scores](games.json) · [Player scores](props.json) · [Quote quality](width.json) · [17-division transfer](transfer.json) · [Margin sensitivity](margins.json) · [Portable model](soccer.json)

**The most repeatable gain was in predicting later market prices.** A soccer model based on differences between providers reduced mean squared closing-probability error by 0.67% on three complete seasons and 0.46% on the partial season. This was a secondary model in the transfer test. The gain in predicting results was much smaller. The NBA tests found no basis for replacing W17 or for claiming consistent returns after costs.

## W29 · Test on competitions excluded from fitting

[Protocol](transfer.md) · [Source checksums](football.json) · [Coverage](fixtures.json) · [Fits and scores](transfer.json)

We used [Football-Data season files](https://www.football-data.co.uk/downloadm.php) and its [field definitions](https://www.football-data.co.uk/notes.txt). The first snapshot is taken after opening. The other is a closing snapshot. Their original receipt times are unavailable. Provider prices in the same record may be asynchronous. We normalized reciprocal decimal prices and assumed the first snapshot was available 30 minutes before kickoff. We used UK local kickoff times and released results and closing information 12 hours after kickoff. These are timing assumptions for archival research.

* Six workbooks covered 41,876 completed matches from 2021–22 through partial 2026–27. We excluded 45 completed matches without usable initial average prices. The training set contains only the top leagues of England, France, Germany, Italy and Spain in seasons strictly before each forecast season. The first fit used 3,651 matches and the latest used 8,907.
* We tested all 17 other divisions without using their outcomes or closing prices in any fit. Those divisions include the other covered levels of England, Scotland, France, Germany, Italy and Spain and the top divisions of Belgium, Greece, the Netherlands, Portugal and Turkey. The test has 17,857 matches in 135 calendar weeks during 2023–24 through 2025–26, and 2,440 matches across 20 weeks in partial 2026–27.
* The primary model estimates the change from the initial average to the closing average. It uses differences from individual providers and the maximum prices, favorite strength, draw probability, handicap and total-goal information. The simpler **books** model keeps only deviations for Bet365, Bwin, Pinnacle and the maximum odds. An absent provider contributes zero. A shared ridge coefficient applies to each outcome of a provider. We cap the adjustment to five points per outcome, apply a small positivity floor and normalize.
* Replacing every held-out outcome and erasing every held-out closing price preserved all 20,297 forecasts. Reversing home and away reproduced the corresponding probabilities to within 2.23 × 10⁻¹⁶. This tests the implementation. It cannot establish when the initial odds were observed.

The score is half the sum of squared probability errors across away, draw and home. The target is either the normalized closing vector or a one-hot result. Lower is better. The closing row uses later information and only supplies a result benchmark.

| Forecast | Closing error, full | Closing error, partial | Outcome Brier, full | Outcome Brier, partial |
| --- | ---: | ---: | ---: | ---: |
| Initial average | .00088035 | .00083780 | .3022649 | .2979003 |
| Primary trained on closing | .00087598 | .00083504 | .3022062 | .2979030 |
| Books only, trained on closing | .00087446 | .00083392 | .3022321 | .2978842 |
| Full inputs, trained on results | .00101517 | .00097789 | .3020596 | .2975620 |
| Closing average | — | — | .3009328 | .2964921 |

The primary rule met the planned criterion for closing error. The change on completed seasons was −.00000437 with a simultaneous 95% interval of [−.00000654, −.00000184]. Its partial-season point estimate improved, with an interval spanning zero. Its result score worsened slightly in the partial season, failing the other criterion.

The books model improved closing error in 14 of 17 divisions in the complete seasons and 12 of 17 in the partial season. Its simultaneous 95% intervals for the changes were [−.00000757, −.00000402] and [−.00000714, −.00000047]. Its outcome changes were −.00003272 and −.00001615 respectively. The newer outcome interval included zero. All intervals use 4,000 paired calendar-week resamples within seasons, keeping all divisions together and adjusting over five models and two endpoints per sample. The model was chosen for export after these comparisons. Prospective validation remains outstanding.

## W30 · Challenge the benchmark

[Follow-up plan](margins.md) · [Report](margins.json)

The books model's closing-error advantage persisted when removing any single division and when refitting without any one provider feature. Resampling four-week blocks retained negative upper bounds on closing error in both windows. Pinnacle was absent for all 2,440 partial-season test matches. Results can still depend on how the market average itself was constructed.

For match outcomes we compared an equal-weight average of four ways to remove bookmaker margin. We normalized reciprocal prices, removed excess probability equally, applied a common exponent, and applied a common log-odds offset. The average achieved .3021461 Brier on completed seasons and .2974076 on partial data. Applying the W29 books correction to it improved those scores by .0000227 and .0000108. The simultaneous intervals included zero on both Brier and log loss. The direct result model beat the average in the full seasons and lost to it in the partial season. Neither passed the incremental accuracy requirement.

We separately simulated one unit on the single highest projected return above 1.03 using only the initial Bet365 quote. The fixed average plus books adjustment earned 19 hypothetical units on 100 signals in the three seasons. Its simultaneous interval ran from −.464 to +.970 per unit. It lost all six signals in the partial period. The direct result model lost 6.75 units on 418 signals and two units on six partial-season signals. The [report](margins.json) includes a 2% reduction to winnings. Pricing observations are unsynchronized, execution is unverified, and resamples with no qualifying signals prevent some interval estimates.

## W26 · Combining prior strength with an initial price

[Plan](plan.md) · [Shared fit](pool.py) · [Report](games.json)

We took the [W21 and W22 ratings](../universal/README.md) trained with earlier results and earlier market expectations. The new layer moves the initial price toward this forecast. It estimates a weight from prior released data, using disagreement, concentration, participant track records and history coverage. The weight stays between zero and one. An additional model learns from closing prices. The forecasts share a chronological feedback loop across binary and three-way outcomes. Stress tests delay this layer by 48 hours, holding upstream forecasts fixed.

| Competition | Graded | Initial price Brier | Conditional pool | Mean weight on ratings |
| --- | ---: | ---: | ---: | ---: |
| NBA | 973 | .1997868 | .1997954 | 25.84% |
| Five soccer divisions | 5,256 | .2871734 | .2871734 | 0.00% |
| ATP | 2,804 | .2043627 | .2043722 | 0.74% |
| WTA | 2,699 | .2013552 | .2013413 | 11.31% |

The main test failed. A clipped weight of zero preserved the initial price in soccer. After a label permutation left one league on that boundary, we strengthened the leakage control by constructing future outcomes that favored the ratings. All 18,902 earlier decisions stayed unchanged, including 37 pending outcomes. Another 5,540 later decisions changed. Class reversals agreed to 1e−12.

NBA provider 100 supplied only 973 usable opening pairs out of 2,460 evaluation games. The NFL file had no separate opening field. Each tour missed six opening probabilities and 43 walkovers were withdrawn across the tours. The [W20–22 inputs, sources and assumptions](../universal/README.md#data-and-reproduction) apply here, including the [minmaxxxer ATP and WTA dataset](https://huggingface.co/datasets/minmaxxxer/atp-wta-matches-with-odds/tree/df8e02c8d56a4fbe05e025870b824d1623bc778d) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We reordered players and computed new forecasts and summary scores.

## W27–28 · NBA props and the role of quote width

[W27 data](data.json) · [Weighting](props.json) · [W28 plan](width.md) · [Width comparison](width.json)

The two archives supplied 7,718 and 20,270 quotes before filtering. We replayed them separately, refitting after each release at tip plus 12 hours. We issued all decisions before checking participation. We preserved the [W17 one-cent sample](../possessions/README.md#what-happened-at-actual-lines) and verified each sports probability, ticker, event and cutoff. In W27, changing future and pending outcomes preserved 21,069 earlier forecasts per method, including 772 pending.

| Brier at one-cent quotes | Earlier 1,209 | Recent 5,209 | Combined 6,418 |
| --- | ---: | ---: | ---: |
| Midpoint | .243460 | .239168 | .239976 |
| W17 with prices | .242825 | .238550 | .239355 |
| W27 global pool | .242412 | .239068 | .239698 |
| W27 conditional pool | .242539 | .239045 | .239703 |
| W27 richer pool | .242548 | .238962 | .239638 |
| W28 three variables, all quotes | .242825 | .238591 | .239388 |
| W28 three variables, liquid quotes only | .243705 | .239061 | .239935 |
| W28 separate disagreement slopes, liquid history | .243561 | .238970 | .239835 |

The richer W27 rule includes the other quoted stats for that player, prior signed errors and count surprises adjusted for what the price implied. It averaged 26.81% weight on the sports model in the older archive and 14.33% in the newer. Its simultaneous interval against midpoint was [−.000846, +.000150] by game and [−.000871, +.000252] by week.

The three W28 variables are the sports forecast minus price, the last released error and a moving average of previous errors. This reproduced the older W17 decisions to 1.12 × 10⁻¹⁶. Restricting training history to quotes at most five cents wide and 120 seconds old hurt both archives. Separating disagreement slopes while keeping all histories gave .239488 overall. Six separate lag coefficients on binary errors scored .239936 and using count innovations scored .240122. Neither new primary model cleared the accuracy or cost criteria.

All 6,466 settlement opportunities include 48 nonparticipants. The W17 simulation uses one contract per qualifying signal, a one-cent minimum expected surplus after the modeled fee, fixed side and limit, and a fresh quote at the selected delay. Columns represent separate scenarios.

| Whole-cent rounding | Signals | Net at 1 minute | 3 minutes | 5 minutes |
| --- | ---: | ---: | ---: | ---: |
| W27 richer pool | 195 | +$1.98 | −$1.18 | −$1.21 |
| Also require reported volume | 195 | −$0.95 | −$0.10 | −$0.88 |
| W28 separate slopes | 75 | +$3.00 | +$2.21 | −$0.07 |
| Also require reported volume | 75 | +$0.27 | +$0.92 | +$0.10 |

These are simulated totals with uncertain fills. The two reports include both rounding scenarios and 20,000 paired resamples by game and week within archive. Multiplicity adjustments cover the specified families within each study. They do not cover all experiments on these data.

## Reproduce locally

The [portable forecast example](../../docs/consensus.md) uses only Python. For the soccer replay use the research environment with NumPy and SciPy. The first command below only downloads missing files. The current-season workbook will change, so keep the original local snapshot. A different hash fails closed.

```sh
source .data/arena-env/bin/activate
python -m research.trust.football --download
bash research/trust/replay.sh --soccer
```

For the full offline replay also restore the [universal game archives](../universal/README.md#data-and-reproduction) and the [NBA W17 inputs](../possessions/README.md#local-forward-test-and-reproduction) including local snapshots. The script checks nine generated files byte for byte. Raw archives stay in the ignored data directory. Numerical library differences can affect exact agreement.

```sh
bash research/trust/replay.sh
python -m pytest -q research/test_trust.py tests/test_consensus.py
```
