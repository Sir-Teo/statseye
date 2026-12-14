# W37–43 · What neighboring prices tell us about an NBA spread

December 14, 2026 · [Portable API](../../docs/ladder.md) · [Price study](curve.json) · [Later dates](later.json) · [Paper protocol](pilot.md) · [Player transfer](transfer.json) · [Adaptive weights](adapt.json)

**The strongest result is a small, repeatable improvement in predicting five-minute spread midpoints.** On 213 evaluation games, using neighboring thresholds reduced squared error by 5.04% against the current price. Including a one-minute input lag raised the reduction to 5.61%. The model beat both benchmarks in all five evaluation weeks at both latencies. We found no repeatable trading profit or improvement in predicting final scores.

## W39 · Compare the full spread ladder

[Plan](ladder.md) · [Archive](collection.json) · [Features](ladder.py) · [Replay](curve.py)

Each game supplied 33 markets at different point margins. Convert an away win by more than 3.5 points to its complement, a home margin above −3.5. All probabilities then run in the same direction. Insert the average of the two winner prices at zero, expressing the away market in home terms. For each spread, interpolate between its nearest visible neighbors. Measure disagreement with that interpolation, inconsistent threshold ordering, price movement elsewhere on the ladder and the winner market. Missing quotes have explicit flags.

We verified all 11,715 spread payouts against the game margins and exactly reproduced the overlapping 710 small-spread histories from separate requests. The calendar spans October 20 through December 10, 2026. Issue every five minutes from 75 to 10 minutes before tip. On each Monday UTC after at least two weeks, fit standardized ridge regressions with penalty 500. Training targets wait until 12 hours after scheduled tip. The own model uses the same contract's price history, age, width, threshold and lead time. The linked model adds the surrounding markets and interactions with age and width. Both cap changes at five cents.

Each number below is mean squared error in cents squared. Smaller is better. Comparisons use the same future observations for every model in a row.

| Inputs and target | Paired observations | Carry midpoint | Own history | With neighbors |
| --- | ---: | ---: | ---: | ---: |
| Current, all spread widths | 60,352 | .26535 | .26565 | **.25197** |
| Current, at most one cent | 32,434 | .30153 | .30209 | **.28609** |
| One minute old, all widths | 59,925 | .30688 | .30700 | **.28966** |
| One minute old, at most one cent | 32,538 | .34994 | .35066 | **.32822** |
| Current, winner average | 2,970 | **.29503** | .29721 | .29745 |
| One minute old, winner average | 2,970 | **.34179** | .34301 | .34204 |

With current inputs the spread difference against carry was −.01338 cents² with simultaneous 95% bounds [−.03147, −.00241]. With delayed inputs it was −.01722 [−.03359, −.00469]. Both remained negative when omitting any one game date. Restricting to exact five-minute target observations retained reductions of 5.41% and 5.65%. Perturbing all later prices preserved 36,424 earlier forecasts at zero delay, including 147 with pending targets, and changed 36,258 later forecasts.

We permit a price up to two minutes old through missing bars. A new one-sided observation clears it. Among 72,682 zero-delay spread forecasts, 12,330 lacked a usable future mark. Assigning unchanged prices to those missing observations as a sensitivity test reduced the advantage to about 4.1%. Missing marks might be systematically different.

The 10,000 paired resamples keep all observations from a game date together. The main W39 bounds adjust for two endpoints, two delays and two references. There are only 31 evaluation dates. The intervals do not account for every experiment ever run on these games.

## Could we execute?

We modeled a one-contract taker debit using the [published general fee formula](https://kalshi.com/docs/kalshi-fee-schedule.pdf), rate 0.07, assumed multiplier one and upward rounding of the total debit to a whole cent. Each game allows one signal at the first point when the forecast exceeds the best available ask and fee by at least one cent. We hold the original route, side and limit. Entry requires an exact two-sided bar at one or three minutes. Exit requires crossing the opposite quote on the same route five minutes after the decision, paying another fee. Historical bars do not identify executable quantities. Rounding, fees and fill timing are assumptions.

* With current inputs, five games qualified. After one minute, four still met their limits and three had observable exits. Those three lost **$0.07 total**. The fourth had no exit quote. Holding all four to settlement instead lost $0.15. Requiring reported volume at entry left zero matches.
* With one-minute-old inputs, two games qualified. The single one-minute match lost $0.03 after exit. Neither matched at three minutes. No qualifying winner signal appeared.
* We checked 903,635 simultaneous comparisons between easier and harder spread thresholds in the zero-delay replay. None offered a combined ask below one dollar for the easier YES and harder NO, even before fees.

## W40 · Two later dates

[Protocol](later.md) · [Frozen coefficients](frozen.json) · [Additional archive](extra.json) · [Results](later.json)

The model was frozen on the initial 355 games before retrieving December 12–13 spread histories. These 14 games were previously seen in other studies. This is retrospective. We checked all 490 pregame contracts against results and excluded markets opening after the last decision. Replaying one game and cutoff at a time without future prices or outcomes reproduced 5,133 current and 4,977 delayed forecasts exactly.

| Date | Current price error reduction | One-minute-old price error reduction |
| --- | ---: | ---: |
| December 12 | 7.18% | 4.55% |
| December 13 | 12.87% | 30.17% |
| Combined | 11.95% | 26.40% |

Both references lost on both dates. The larger delayed gain mainly came from December 13. Current inputs yielded no cost-qualified opportunity and the one delayed opportunity missed its limit. At T−30 the outcome Brier score across 398 current-input spreads was .152975 versus .152957 for the midpoint. Each game has many related thresholds. Two dates provide little information about repeatability.

## W41 · Prospective test on December 14

[Protocol](pilot.md) · [Source and code pins](pilot.json) · [Worker](paper.py)

The local macOS job covers 11 games with 33 spreads and two winner contracts each. It uses separate storage and public reads only. The first scheduled observation is at 5:35 p.m. Eastern, first prediction at 5:45 p.m. A preflight outside the test window observed 35 books and exercised all 33 spread forecasts in a temporary directory. This contributes no evidence to the trial.

There are 1,045 scheduled requests, including 154 potential decision slots. The frozen current-input model sees actual order books at one-minute intervals. At least one unit must be displayed at each best price. Inputs with a missing book are cleared. Dedicated target observations come 330 seconds after the scheduled decision and must meet the 300–350 second window after actual issuance. This timing differs slightly from the historical five-minute comparison. Orders are never submitted. Forecasts must reproduce from the raw book history and the recorded schedule. The [protocol](pilot.md) covers simulated entry and exit.

The worker needs the computer awake, the user logged in, connectivity and the existing NBA ledger. It has no login item. It finishes after the last scheduled observations, before midnight Eastern. No missed forecasts are recreated. The following reads current status and verifies any saved forecasts.

```sh
source .data/arena-env/bin/activate
launchctl print gui/$(id -u)/local.statseye.bridge.20261214
cat .data/bridge/paper/status.json
python -m research.bridge.paper
```

## W37–38 · How the idea started

[Design](plan.md) · [Coverage and ticker conventions](coverage.md) · [Earlier season](results2026.json) · [Recent season](results2027.json)

A team can win by one, so the price for winning by two or more can differ from its winner quote. We tested paired averages and direct comparisons within a team. The [historical market archive](https://docs.kalshi.com/getting_started/historical_data) used a different ticker suffix for 1.5-point markets. We checked literal terms, team tags, strikes, game dates and final scores. Of 1,229 earlier games, 833 had at least one relevant pregame spread and 68 had both. All 355 recent games had both. The earlier paired sample had only 12 scored games after warm-up.

The single-side linked model improved spread error against its own history in 19 of 23 earlier weeks and three of five recent weeks. Neither study cleared both comparisons at both latencies. One early winner signal met the hurdle at current prices, lost $0.04 after crossing back out and would have gained $0.16 at settlement. No comparable signal appeared on the newer games.

## W42–43 · What generalizes to props?

[Transfer design](props.md) · [Player archive](players.json) · [Results](transfer.json) · [Delayed combination](adapt.md) · [Weights and tests](adapt.json)

We reconstructed 84,855 player contracts across 21,823 ladders from the original [D1](../frontier/README.md) archive, including contracts without a valid later quote. All 72,192 usable D1 prices reconciled. Predict T−30 from T−35, also delaying inputs a minute. Use only shared features across player and game ladders. The standard-library implementation agreed with the array implementation across 212,179 forecasts to within 4.45 × 10⁻¹⁶.

| Player quote comparison, current inputs | Error, all widths | Error, ≤1¢ |
| --- | ---: | ---: |
| Current midpoint | 1.38872 | .51167 |
| Game-trained linked forecast | 1.63907 | .71646 |
| Player-trained linked forecast | 1.31987 | .51759 |
| Delayed adaptive combination | 1.31890 | .51006 |

The current-input score uses 25,078 paired quotes from 212 games. Another 8,356 lacked a usable target. Transferring the spread fit directly **increased** error by 18%. The reverse transfer also lost to the midpoint. The within-player fit improved overall point error by 4.96%, with bounds spanning zero against carry. It also worsened on one-cent lines. The game fit produced 46 signals, 20 simulated one-minute matches and 13 observable exits totaling −$0.65. None completed both legs when requiring positive volume at both times.

W43 combined carry, local and transferred fits using only previously issued forecasts and released labels. Weights were nonnegative and summed to one. Local fits by statistic and width shrank toward global weights. At zero input delay, player forecasts averaged 64.9% local, 7.2% transferred and 27.8% carry. The combination slightly improved on tight player quotes, but no slice cleared all comparisons. A 48-hour feedback stress and future-label corruption checks are in the report. The model remains experimental.

## Reproduction

The public [batch candles](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks) provide historical snapshots without original local receipt times. Restore the pinned [W7](../flow/README.md) and [D1](../frontier/README.md) caches, W37–42 raw snapshots under `.data/bridge`, and the recorded calendar snapshot. The offline script verifies 13 reports byte for byte in the original numerical environment. It does not touch the live paper folder. Keep local raw files, since API retention and published records can change.

```sh
source .data/arena-env/bin/activate
bash research/bridge/replay.sh
python -m pytest -q research/test_bridge.py tests/test_ladder.py
```
