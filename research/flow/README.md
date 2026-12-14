# W7 · Can we anticipate the next quote?

December 13, 2026 · [Plan](plan.md) · [Model details](models.md) · [Archive](archive.json) · [Forecast comparison](results.json) · [Trading simulation](value.json) · [Player depth](depth.json) · [Forward protocol](forward.md)

## Visible player quantities

The December 13 book tape contains 151 snapshots of one game. We examine both sides of each fresh player market no wider than one cent with at least one contract displayed on each side. The weighted price moves toward the ask when there are more contracts on the bid than on the ask. The actual shift is half the spread times the difference in displayed sizes divided by their sum.

| Delay | Matched observations | Changed | Correct direction among changes | Average signed move | Mark after spread and fee |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 minute | 7,005 | 439 | 77.2% | +0.039¢ | −2.461¢ |
| 3 minutes | 6,817 | 789 | 72.8% | +0.068¢ | −2.432¢ |
| 5 minutes | 6,625 | 1,038 | 68.8% | +0.085¢ | −2.415¢ |

Direction excludes unchanged targets and zero signals. The signed move and mark include unchanged targets. We use the initial ask in the predicted direction, round the debit up to one cent under the W6 taker assumption and mark to the later midpoint. No exit cost is included. The first new response covering that ticker must have a source and receipt within 45 seconds after the target. An absent book in that response stays missing. The counts missing at the three horizons were 17, 32 and 39.

Restricting to the first observation per ticker per five-minute bucket gave 49 correct directions on 63 one-minute changes in 831 observations. Only 6.3% of the main one-minute observations changed. Moving the forecast all the way to the weighted price nearly doubled one-minute squared error (0.256 versus 0.147 cents squared). Moving halfway was also worse at one minute. This is a single game with closely related and repeated observations. We cannot generalize the directional accuracy to future games.

## Forward measurement

A separate, temporary public recorder for December 14 takes a smaller step, 10% of the shift. The coefficient was chosen after observing the single-game pilot. It also records the three original controls, raw order books, server dates, receipt times and forecast times. It polls roughly every 30 seconds during the last 90 minutes before tip. All player tickers come from the current E1 snapshot. The two game contracts are recorded separately. Neither E1 nor W4 is modified.

The worker requires an awake, logged-in machine with network access and the existing collector and E1 worker. It has no persistent login item. Records stay under the ignored folder `.data/flow/dec14/`. Check `.data/flow/status.json` for the heartbeat. The process ends after grading at 4 a.m. Eastern on December 15 and writes `.data/flow/forward.json`. A missing forecast cannot be reconstructed. To stop it early use `launchctl bootout gui/$(id -u)/local.statseye.flow.20261214`.

## Paired market replay

For each [W6](../winners/README.md) home-win contract, match the away contract by event identity. Invert its prices into home-win terms. Buying the home outcome through that market costs one minus the away bid. The reverse applies to selling it. Confirm both realized payouts. Outcomes could diverge for disrupted games, so a price discrepancy alone is insufficient evidence of a guaranteed payoff.

The current-price analysis assumes a bar is published when it ends. A sensitivity test delays all inputs by one minute. Require two valid prices at decision, use at most two minutes of carry at the information cutoff and discard quotes after an intervening one-sided observation. Forecast the next five-minute home price, inverted away price and their average at 14 leads from T−75 through T−10. Fit each Monday on previously released games only. Report common pairs at the target. For winner evaluation, score one decision at T−30 independently of the future quote path.

The pressure features use volume and the mean traded price within the closing bid and ask. This can approximate buying or selling interest. Within-minute changes prevent direct identification of buyer-initiated trades. Historical minute bars have no size information at the quote. The model details are in [models.md](models.md). The [value test](value.md) separately checks the first signal in each game, preserving the original route and limit through a delayed entry. The two assumed debit precisions match W6. In both cases we require at least 1¢ expected surplus after the fee.

## Five-minute price forecasts

Of 22,176 scheduled observations from 1,584 games, 22,162 had paired quotes. All realized payouts were complementary. After warm-up, 20,137 forecasts were issued in replay. Fourteen lacked a valid target, leaving 20,123 pairs in 1,440 games and 31 evaluation weeks. Home prices changed on 3,309 of those observations. The two starting prices disagreed 6,891 times.

| Home price forecast | Mean squared error in cents² | Earlier season | Partial season | Both widths ≤ 1¢ |
| --- | ---: | ---: | ---: | ---: |
| Unchanged home | 0.20470 | 0.19050 | 0.24804 | 0.19812 |
| Average of both prices | 0.23623 | 0.22602 | 0.26737 | 0.23044 |
| Movement regression | 0.19700 | 0.18204 | 0.24265 | 0.19110 |
| With pressure proxy, primary | 0.19727 | 0.18240 | 0.24265 | 0.19142 |
| With interactions | 0.19742 | 0.18257 | 0.24273 | 0.19147 |
| Boosted trees | **0.19634** | **0.18106** | 0.24294 | **0.19038** |

The primary forecast reduced error relative to unchanged home quotes by 3.6%, with a simultaneous 95% interval for the difference from −0.01016 to −0.00458 cents². It failed to improve on movement alone. With a one-minute input lag the primary model scored 0.23151 versus 0.24079 for carrying the available home price. That delayed comparison was inconclusive in the more recent season. We used 4,000 paired week resamples within seasons, with all decisions for a game grouped together. These intervals address the specified comparisons in each panel only.

### Why did this work?

A [follow-up](convergence.md) separates the two quotes into their mean and half their difference. Average squared error across the pair equals the sum of the two component errors. Of the boosted trees' reduction in paired error, **89.4% came from the difference**. Directly predicting the mean with trees gave 0.16211 versus 0.16260 for the unchanged mean. The simultaneous interval crossed zero. That smaller apparent improvement reversed in the recent season.

The [one-parameter autoregression](convergence.json) holds the mean fixed and shrinks only the gap. Re-estimated each Monday, it beat unchanged paired prices in **31 of 31 weeks**, including all eight in the partial season. It reduced paired error from 0.20398 to 0.19825 cents². With one-minute-old inputs it improved the paired error from 0.23970 to 0.23258 in 31 of 31 weeks. The rule was proposed after inspecting the results, and the weeks share training history. The [frozen coefficient](freeze.json) of 0.72768 is for a [new check](paired.md) using December 14 synchronized books. The observed quantity is relative price convergence. It does not establish superior prediction of final scores.

### Economic check

None of the forecasts of the future mean generated even one qualifying signal after fees and the 1¢ hurdle across either precision or latency. Separately, the T−30 outcome model with pressure scored 0.198448 Brier against 0.196647 for the home midpoint and 0.196615 for the paired average. All three fitted settlement adjustments lost money over the full panel at every tested rounding and delay. The pressure model lost $23.59 on 505 simulated matches at one minute under whole-cent rounding. In the more recent 355 games the same setting gained $1.37 on 56 matches, after losing $24.96 on 449 matches in the earlier season. No T−30 pair could lock in a discount after modeled fees. Avoid trading on these results.

## Reproduce

Use the CPU environment with the W6, W7 and December 13 depth caches. This compares the six pinned reports byte for byte without network access or writes to the live trials. The two raw winner markets, forecast arrays and depth records stay local.

```sh
source .data/arena-env/bin/activate
bash research/flow/replay.sh
python -m pytest -q research
```

The separate command `python -m research.flow.holdout --grade` requires completion of the December 14 recorder. It compares the frozen rule with later public books on the predeclared grid. This check uses prospectively collected prices and a fixed rule, without claiming live winner forecasts were issued.
