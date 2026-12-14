# W90–97 · Comparing NBA forecasts with actual combination trades

December 14, 2026 · [Portable probability API](../../docs/dependence.md) · [Offline replay](replay.sh) · [Prospective protocol](pilot.md)

**The learned tree estimated transaction prices more accurately than multiplying the individual prices. The transaction price remained the best point estimate of eventual payout in our main comparison.** Keep the model as a reference for linked questions. There is no verified after-cost edge here.

## What a price means

We used the public [completed trades](https://docs.kalshi.com/api-reference/market/get-trades) and [market definitions](https://docs.kalshi.com/api-reference/market/get-markets), including each component ticker and side. The [RFQ quote interface](https://docs.kalshi.com/api-reference/communications/get-quotes) is restricted to quotes a user created or quotes on the user's own requests. We used no account credentials and made no requests for quotes. We see a price someone paid. We cannot establish a two-sided offer, queue priority, available size or a repeatable fill after fees.

All error measurements give each selected combination one vote. For YES price error we compare to the actual YES transaction price in cents. For payout error we use mean squared error against the final dollar settlement per contract. Smaller is better. A combination is identified from a later trade, so even a time-correct forecast for that exact set of questions is a retrospective comparison.

## W90–91 · Coverage comes first

[W90 design](plan.md) · [Archive hashes](archive.json) · [Selection](selection.json) · [W91 design](broad.md) · [Additional histories](extended.json) · [Results](grade.json)

The initial calendar has 355 games and 222 distinct forecast times from [W42](../bridge/README.md). At 30 minutes before scheduled tip, sample the latest 1,000 transactions across all markets in the next minute. All pages reached the cap. The first sampled trade was a median 56.40 seconds after the decision. The sample represents a few seconds of each minute, with no claim of complete coverage.

We examined 222,000 transactions and 49,569 combination definitions counted within windows. Keep standard cross-category combinations with all legs mapped to points, rebounds, assists, made threes or their PRA total. Exclude block trades, games past their decision and unsupported legs. Keep the first qualifying transaction per ticker, even when a price is missing. W90 requires equal game starts. W91 also allows later games on the same Eastern date, with 7,718 additional histories reconstructed at the **original** decision time. Samples overlap.

| Coverage at zero lag | W90 same start | W91 broader |
| --- | ---: | ---: |
| Unique qualifying combinations | 497 | 1,724 |
| Two-sided quotes for every leg | 165 | 366 |
| Multiple stats for the same player | 64 | 101 |
| Multiple stats and all spreads ≤1¢ | 8 | 12 |

Quotes can carry for two minutes through absent bars. A one-sided update clears the previous observation. The [settlement rules for partial components](https://help.kalshi.com/en/articles/13823821-market-faqs) can differ from an all-or-nothing joint hit. We used actual payouts and separately verified the conjunction of signed legs on binary components. In W91 all 1,542 binary combinations agreed with their legs and 182 had a fractional component. Of the 101 primary observations, 100 were binary. All 101 had YES takers. Contracts lacking timely component prices are underrepresented in every score.

## W92–93 · Learning the relationships

[Design](graph.md) · [Replay](graph.py) · [Results](graph.json)

The [W87 model](../linked/README.md) specified a tree connecting related statistics. We tested two replacements. The information tree uses the [Chow–Liu construction](https://cs.nyu.edu/home/people/in_memoriam/roweis/csc2515-2006/readings/chowliu.pdf) with pair probabilities inferred from released rank histories. The soft pair model targets all pairs at once and penalizes disagreement with single probabilities more heavily. Both enforce integer feasibility for each player. See the [API notes](../../docs/dependence.md) for the assumptions and a soccer example.

| Model | Full-vector log loss, 3,365 player-games | Outside the W25 selection, 1,494 |
| --- | ---: | ---: |
| Independent given feasibility | 2.05387 | 1.79638 |
| W87 hand-selected tree | 1.90759 | 1.69149 |
| Information tree | 1.90352 | 1.68987 |
| Soft pairs | 1.90736 | 1.69543 |
| Equal four-way mixture | 1.92171 | 1.70430 |
| Adaptive mixture | 1.90340 | 1.69147 |

We updated mixture weights together at each forecast time using only released results. The adaptive difference vs uniform was −.01831 with game interval [−.02297, −.01349] and week interval [−.02346, −.01109]. Against W87, the week interval [−.00774, +.00032] included zero. The information tree also had uncertain improvement over W87. An extra 48-hour feedback delay produced adaptive loss 1.90371. Changing future model scores preserved all 1,697 prior weight vectors, including 74 pending labels. The test holds base forecasts fixed.

## W94 · Price estimation versus outcome prediction

[Design](transfer.md) · [Code](transfer.py) · [Results](transfer.json)

These comparisons use the 101 W91 combinations across 42 Eastern dates with multiple stats for one or more players. Prices were reconstructed from the individual books, complementing NO legs and multiplying across distinct player-games. Teammates and opponents can be dependent. A model that ignores those links can miss correlations in the full combination.

| Method | Mean absolute transaction price error | Payout squared error |
| --- | ---: | ---: |
| Independent product | 2.603¢ | .12443 |
| W87 hand-selected tree | 1.957¢ | .12337 |
| Information tree | **1.582¢** | .12210 |
| Soft pairs | 1.584¢ | .12253 |
| Actual transaction | — | **.11642** |

The information tree reduced price error by 39.2% against independence and 19.2% against W87. Its price-error difference vs W87 was −.375¢ with adjusted 95% interval [−.619¢, −.116¢]. Its payout-error difference vs the transaction was +.00568 [−.00385, +.01669]. All six payout comparisons included zero. One-minute delayed input produced 118 eligible combinations and 1.891¢ information-tree error versus 3.022¢ for the product. The 12 tight observations at zero lag provide too little evidence to promote a strategy.

Of 100 binary observations, 80 prices exceeded the product of component asks and two fell below the product of bids. All 100 were inside [Fréchet bounds](https://galenseilis.github.io/frechet/methodology/) allowing arbitrary dependence within the marginal price intervals. Those intervals are an assumption. The observations occurred at different times and cannot establish arbitrage.

## W95–96 · Two later dates and local receipts

[Protocol](later.md) · [Sample](later.json) · [Receipt audit](receipt.py) · [Results](receipt.json)

On December 12–13, 78 additional windows around 14 games yielded 78,000 sampled transactions and 349 qualifying combinations. The last result release entering the frozen W76 dependence tables was December 11 at 15:30 UTC. We selected the trades retrospectively. We had previously used these dates for other research.

With historical bars, 64 contracts had a price for every leg and 24 had multiple stats for one player. The information tree reduced price error from 4.024¢ to 2.260¢ versus independence. Squared payout error was .14583 versus .14221 for the trade. With a minute of input delay the respective price errors were 4.383¢ and 2.448¢ on 22 contracts.

The local ledger had 6,250 eligible source records for six December 13 games and none on December 12. We used the most recent snapshot available by the decision, rejecting stale, withdrawn or incomplete books and checking identity and timestamps. No historical price replaces a missing receipt.

| December 13 only | Historical bars | Local receipts |
| --- | ---: | ---: |
| All legs available | 38 | 129 |
| Multiple stats for one player | 15 | 71 |
| Multiple stats and all spreads ≤1¢ | 4 | 12 |

Of 798 comparable component observations, 162 midpoints differed. Mean absolute difference was .217¢. Just 35 full contracts were common to both sources. On the 14 common multi-stat contracts, the information tree had 3.524¢ error with bars and 3.624¢ with receipts. The primary advantage of receipts here is wider coverage.

On all 71 multi-stat receipt cases, information-tree price error was 1.422¢ versus 2.418¢ for the product. Payout errors were .07099 and .07281 versus .06900 for transactions. The same ordering held on 55 binary cases. These overlapping samples from one date give no independent confirmation of a trading advantage.

## W97 · Prospective inputs

[Protocol](pilot.md) · [Registered identity](pilot.json) · [Worker](pilot.py)

The one-slate worker reads the original local ledger at 27 decision times from 5:30 to 9:50 p.m. Eastern on December 14. It saves eligible books available 15 seconds earlier together with their source hashes. Empty or missed windows stay visible. After the slate, the grader identifies actual combinations using the same public sampling rule and verifies the saved state against the ledger. Individual combination selections are unknown before each transaction. The worker measures prospective input coverage and retrospective pricing. It never submits a trade or RFQ.

The computer must remain awake, with the user logged in and the NBA collector operating. Public reads for grading start December 15 at 18:00 UTC. The local worker exits after grading. Check `.data/combinations/pilot/status.json` and, once available, `.data/combinations/pilot/grade.json`. Verify a completed run using `python -m research.combinations.pilot --replay`.

## Reproduction and limitations

Intervals use 20,000 paired cluster resamples and Bonferroni adjustment within the stated families. W92–93 uses games and UTC weeks separately. Trade comparisons use Eastern dates. W90–91 requires 100 observations and 20 dates for the primary repeated-player analysis. Treat all other splits as descriptive. Neither adjustments nor the later tests account for the entire model search.

Restore the original read-only receipt ledger, numerical environment, W42, W72, W76 and W86–87 caches, and the captured public responses in `.data/combinations/raw`. These are local data dependencies. The API can change or age out historical data. The offline script checks eight reports without starting a live worker or fetching missing responses.

```sh
source .data/arena-env/bin/activate
./research/combinations/replay.sh
python -m pytest -q research/test_combinations.py tests/test_dependence.py
```
