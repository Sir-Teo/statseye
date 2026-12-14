# Can we beat a fresh one-cent line?

December 13, 2026 · NBA · [F1 plan](plan.md) · [F2 plan](movement-plan.md) · [Secondary checks](secondary.md)

**Keep the existing [live trial](../race/README.md) unchanged.** On 5,209 player questions across 160 games, the exchange midpoint had the lowest outcome error. A model trained to anticipate the next price improved price tracking in all four test weeks. That improvement did not carry over to the actual player results.

## What counted

We fixed the main comparison at 30 minutes before scheduled tip. A tight quote had a YES bid–ask spread of at most one cent and a minute bar ending within the preceding 120 seconds. A separate balanced subset also required a midpoint from 45% to 55%. Bar age cannot establish the age of a resting order.

We used 315 [Kalshi candle batches](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks) to reconstruct the same tickers across time. All 19,891 earlier T−30 player comparisons reconciled on midpoint, spread and age. We found 17,246 T−90 prices and 19,582 T−5 prices within ten minutes of those cutoffs. Ticker selection happened at T−30, so earlier prices are historical features only.

We retained the [original sample](../frontier/README.md) of representative near-even thresholds per game, player and statistic, conditional on positive minutes. After 21 days of initial history we evaluated 9,933 questions in four expanding weekly folds. Each Monday's model could use labels only from games with scheduled tip at least 12 hours earlier. These weeks have been examined in previous research. All results below are exploratory.

## F1 · Predicting outcomes

Lower Brier scores mean smaller squared errors against binary outcomes. Every row uses the same 5,209 questions. [Full scores, weekly splits, fits and sensitivity checks](results.json)

| Forecast at T−30 | Brier |
|---|---:|
| Midpoint | **0.239168** |
| Normalized ask prices | 0.239178 |
| Existing market-informed player model (D3) | 0.239204 |
| Width-aware adjustment | 0.239209 |
| Recalibrated midpoint | 0.239258 |
| Add price movement, activity and open interest | 0.239404 |
| Add neighboring thresholds and related statistics | 0.239665 |
| Also add player disagreement | 0.239610 |
| Shuffle player disagreement as a control | 0.239664 |
| Fit only tight examples | 0.239668 |
| Independent player model | 0.243523 |

The new models fit corrections to the midpoint using ridge regression with a fixed penalty of 25. D3 beat the midpoint in one of four weeks. Its average difference was +0.000036 with an approximate simultaneous 95% interval of −0.000676 to +0.000410. Weekly resampling has very little information with four weeks. Giving each game equal weight still favored the midpoint.

**Where the answer looked different.** On 1,814 balanced tight lines, D3 beat the midpoint 0.249012 to 0.249201. Removing the five games contributing most to the gain reversed the difference to +0.000076. This is a sensitivity check, not a proposed exclusion rule. Across all 9,933 lines, width adjustment improved 0.236705 to 0.236439. That advantage disappeared on the main tight sample.

The fixed 90% market and 10% independent blend also trailed the exchange baseline on fresh one-cent team lines. Winner Brier was 0.208162 versus 0.206806 (351 games), margin 0.249349 versus 0.248218 (291), and total 0.249536 versus 0.248886 (273). Live winner prices come from a different feed.

## F2 · Can earlier forecasts anticipate price changes?

[Research on MLB line movement](https://ideas.repec.org/a/inm/ormnsc/v70y2024i12p8583-8611.html) reported evidence of overreaction. We tested the question separately in NBA props. After examining F1, we trained on the T−5 midpoint of **previously released games**. Features still stopped at T−30 for every prediction. Training required both prices to be at most two minutes old and five cents wide. Corrections used standardized inputs, a fixed ridge penalty of 1,000 and a two-cent cap. [Fits and paired comparisons](movement.json)

| T−30 input | Mean squared error against T−5 price, 4,338 paired lines | Brier against results, all 5,209 |
|---|---:|---:|
| Carry midpoint forward | 0.00043004 | **0.239168** |
| Midpoint, age and spread | 0.00040897 | 0.239184 |
| Add player disagreement | 0.00040483 | 0.239170 |
| Add motion and other markets | **0.00040291** | 0.239182 |

The player model cut later-price error by 5.86% versus carrying forward the midpoint. Quote features alone cut it by 4.90%. The incremental gain over quote features was 1.01%. For actual outcomes the player model's difference from midpoint was +0.0000023. In eight additional December 12 games it also trailed, 0.241670 versus 0.241563 on 341 tight lines.

## What would change the decision?

The [cross-venue check](overlap.json) matched 947 of 2,270 sportsbook observations by game, player, statistic and threshold. With a fresh one-cent exchange quote and both sources within two minutes, only **eight** remained across six games. We used [minmaxxxer's Pinnacle sample](https://huggingface.co/datasets/minmaxxxer/pinnacle-player-props-results-nba-nhl) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), filtering and matching the original records.

Prioritize synchronized independent quotes and timestamped starter changes. Test their incremental value on future games against both midpoint and a quote-only model. Require gains across independent periods that survive game-level checks. Historical bars lack depth and fill evidence. Profitability needs executable prices, fees and latency measured separately.

## Reproduce in the configured workspace

Run from the repository root with the existing local research archives and environment.

```sh
source .data/arena-env/bin/activate
bash research/tight/replay.sh
python -m pytest -q research/test_tight.py
python -m research.tight.live
```

Replay defaults to offline and checks the three historical reports byte for byte. Raw responses, prior research arrays and live ledgers stay local. The final command refreshes `.data/tight/live.json` from recorded decisions without changing the trial. It separates pending events, graded outcomes and same-ticker price tracking. Running `python -m research.tight.movement` also includes a retrospective F2 section in this local file. Only forecasts recorded before the decision deadline count in the live trial.
