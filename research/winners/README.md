# W6 · NBA game winners, earlier spreads and same-time prices

December 13, 2026 · [Design](plan.md) · [Model definitions](models.md) · [Game results](strength.json) · [Follow-up design](robustness.md) · [Sensitivity](robustness.json) · [Quote coverage](archive.json) · [Market results](evaluation.json)

## What earlier markets teach us

Use the regular-season [W1 clock](../walkforward/README.md) with 2016–17 as warm-up. The two archives reset the underlying team feature histories at the start of 2021–22. The regression carries across. The replay issues simultaneous predictions together at 30 minutes before scheduled tip, then updates as outcomes become available. For modeling past spreads we also require the archived close to have been released. The tip plus 12 hours convention is a historical availability assumption. Archives cannot establish when a particular operator actually received a correction.

We evaluated 11,104 games across nine full seasons and part of 2026–27. All models translate predicted margin to probability with the same 13-point normal scale. Lower Brier and margin error are better.

| Forecast | Win Brier | Margin MAE |
| --- | ---: | ---: |
| W1 autoregressive sports model | 0.214487 | 10.623 |
| W2 sports and roster model | 0.214407 | 10.621 |
| W2 with historical price ratings | 0.210721 | 10.479 |
| Team and player filter trained on game results | 0.219434 | 10.819 |
| Team and player filter trained on past spreads | 0.211785 | 10.526 |
| Average of three historical-price forecasts | 0.210089 | 10.455 |
| Expanding ridge trained on past spreads | **0.209793** | **10.447** |

The ridge predicted home wins correctly 66.78% of the time. It improved Brier over W1 in all ten seasons and over W2 prices in all nine complete seasons. In the partial season it trailed W2 prices by 0.00030. Against W2 prices the pooled difference was −0.000929 with a simultaneous 95% interval of −0.001501 to −0.000357 across three new comparisons. This secondary comparison was added after inspecting the internal results. We resampled 233 whole weeks within seasons, with 4,000 draws. The current game's closing spread converted to probability scored 0.205441 across 11,102 games as a hindsight diagnostic. No forecast uses that input.

The follow-up keeps features fixed and changes one modeling decision at a time. Training the same ridge on game margins scored 0.210717. Removing the earlier price rating scored 0.213642. Waiting another 48 hours for the spread training labels scored 0.209797. Weekly updates scored 0.209790 and a window of 1,230 released games scored 0.210042. Adding each team's last signed spread prediction error and its smoothed history scored **0.209558**, slightly better in both archives. The paired 95% interval for this last change spans zero (−0.000551 to +0.000064). This follow-up uses previously inspected seasons and is excluded from the exchange experiment.

## Winner market comparison

Match Kalshi KXNBAGAME contracts by Eastern tip date, away team, home team and home payout. Exclude unmatched dates and never substitute the away contract. The historical catalog in this cache starts April 14, 2025, after the 2024–25 regular season in the sample. The only unmatched 2025–26 game was Golden State at Minnesota on January 25. All 355 games with released outcomes in the partial season had a contract. This coverage is specific to the retrieved series and cutoff.

Use the latest two-sided closing bid and ask within 120 seconds of T−30. If the last observation is invalid, discard the quote. Decisions use no future volume, price path or eventual liquidity. The model can use changes from T−90 and T−60, with missing changes set to zero. Grade against final scores and verify known payouts. Begin all paired comparisons together after 100 prior priced games with released results. The historical sample was used in other research, so these are exploratory comparisons.

Every one of the 1,584 matched contracts had a usable quote and a payout that agreed with the winner. The warm-up excludes 103 observations because multiple games precede the hundredth release. The main comparison covers 1,481 games over 32 weeks. On those same games the stand-alone spread ridge scored 0.201807 Brier. All five adjustments to the midpoint scored worse than the midpoint overall.

| Brier score | All | Width ≤ 1¢ | 2025–26 | Partial 2026–27 |
| --- | ---: | ---: | ---: | ---: |
| Games | 1,481 | 1,393 | 1,126 | 355 |
| Midpoint | 0.195903 | 0.192534 | 0.192454 | 0.206845 |
| Fixed 10% sports | 0.196231 | 0.192848 | 0.192517 | 0.208010 |
| Fixed 10% ensemble | 0.196104 | 0.192689 | 0.192535 | 0.207426 |
| Expanding sports | 0.196065 | 0.192712 | 0.192757 | 0.206560 |
| Expanding with earlier spreads, primary | 0.196197 | 0.192828 | 0.192907 | 0.206633 |
| Also calibration and quote movement | 0.196370 | 0.193036 | 0.193085 | 0.206791 |

The main adjustment increased Brier by 0.000294 (paired 95% interval −0.000546 to +0.001184) and log loss from 0.573084 to 0.573791. In the partial season the Brier difference was −0.000212 (−0.000709 to +0.000167). Even the sign is uncertain. Among the 660 midpoints that changed by five minutes before tip, the adjustment indicated the right direction 48.94% of the time. The fixed ensemble got 54.24% of directions right, yet its mean squared error against the later price was 0.000134 versus 0.000099 for carrying forward the midpoint.

## Simulated orders

Keep the initial side and limit. Simulate one contract only if estimated value at the ask exceeds the modeled taker fee by at least one cent. Compute total debit as price plus 0.07 × price × (1 − price), rounded up to the chosen precision. The fee and precision are research assumptions. Quote matches do not verify size or fills.

| Principal adjustment | Signals | Minute 1 | Minute 3 | Minute 5 |
| --- | ---: | ---: | ---: | ---: |
| Cent debit rounding | 79 | −$0.14 | −$0.90 | −$0.09 |
| $0.0001 debit rounding | 109 | +$0.66 | −$0.09 | +$0.49 |

All primary signals came from 2025–26. The later 355 games generated zero primary signals under either setting. The exact-minute and two-minute continuity simulations agreed for this sample. Among tight lines the sports-only correction stayed positive across all six scenarios. At five minutes with cent rounding it made $0.57 on 67 matches, falling to −$0.29 without the best game. This model also had zero signals in the partial season. Selecting that subset after checking alternatives compounds the uncertainty. **Keep the midpoint as the price benchmark. No method here qualifies for deployment as a trading strategy.**

## Reproduce

Run from the repository root using the W1 and W2 archives, the original winner metadata and candle caches under the ignored directory `.data/winners`, and the CPU research environment. The offline script reconstructs all four reports and compares them byte for byte. The reports contain hashes of inputs and predictions. The raw responses stay local. A fresh online fetch via `python -m research.winners.archive` can return changed catalogs and is not guaranteed to reproduce this vintage.

```sh
source .data/arena-env/bin/activate
bash research/winners/replay.sh
python -m pytest -q research
```
