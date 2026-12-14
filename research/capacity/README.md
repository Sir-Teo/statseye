# W476–487 · How much size was still displayed after publication?

December 14, 2026 Eastern · [API](../../docs/depth.md) · [Fixed study plan](plan.md) · [Eleven games](slate.json) · [Offline replay](replay.sh)

**Size matters even on one-cent markets.** The first five fully observed
pregame decisions had 149 player lines. At the first check, both sides
combined gave 298 possible limit comparisons. Of these, 289 displayed
at least one contract at the original ask or better. Only 148 displayed
100 contracts. These are repeated public observations with no evidence
of queue priority, actual execution or settlement profit.

## W476–482 · After the original forecasts

[First five completed slots](five.json) · [Collector](collect.py) · [Verification](verify.py) · [Grade](grade.py)

| Target seconds | Mean seconds from forecast | Full 1 | Full 10 | Full 100 |
|---:|---:|---:|---:|---:|
| 2 | 3.29 | 289 | 269 | 148 |
| 10 | 11.39 | 290 | 270 | 149 |
| 40 | 41.35 | 291 | 271 | 149 |
| 120 | 121.46 | 290 | 268 | 150 |

All four checks used the same 298 sides. Pregame forecasts expire.
The separate five-minute observation supplies a future midpoint only.
For 289 sides with a full unit at the first check, the subsequent
midpoint averaged 2.51 cents below the simulated debit, including
the modeled single-unit fee. This compares two prices. A midpoint
is neither a cash settlement nor a guaranteed sale price.

Select at most one forecast per player with at least one cent of
estimated surplus after the rounded charge. At the first check 39 of
45 independent, 38 of 43 fallback and zero of one market-informed
signals showed a full unit within the original price. The independent
count rose to 44 under the [flexible cap](../reconcile/limits.md).
These models have different selection rates. The independent model's
mean five-minute midpoint less debit went from −2.53 to −2.64 cents
on those respective subsets. This small prefix is descriptive only.

The [public Kalshi batch endpoint](https://docs.kalshi.com/api-reference/market/get-multiple-market-orderbooks)
supplies opposite-side bids. Convert them into ascending ask ladders.
Each request reserves a journal entry before fetching. Verify the chain,
forecast parent, batch membership, response hash and times. Preserve
failed or stale checks, expired contracts and unrequested overflow.
A fresh HTTP Date constrains response timing. It cannot date the last
individual order. Halftime additionally requires a subsequent play
receipt confirming the same period end and no observed restart.

The [archive check](archive.json) verified 151 responses, 8,423 books
and 517,567 levels from one December 13 game. Of these levels 64,481
had fractional size. All 151,614 size, price and quantity comparisons
against the older floating-point walk agreed. The archive includes
the game market. The transfer test below uses player props only.

## W483–487 · Forecasting loss of available size

[Fixed transfer protocol](transfer.md) · [First rotation](diagnostic.json) · [Code](transfer.py)

Here the clock starts again at the first book. Lock its price, require
the requested quantity to be present and predict whether it will
still be visible at the second check. Release labels only after the
entire window. Include failed observations as losses of visibility in
the joint score and also show a conditional score on observed books.
The forecast uses past frequencies with increasingly specific groups.

| Ten-unit sample | Starts | Still available | Mean gap | Brier, price | Brier, add size | Always available |
|---|---:|---:|---:|---:|---:|---:|
| Dec 13, rolling | 13,524 | 13,286 | 30.19s | .022276 | .022129 | .017598 |
| Dec 14, first rotation, frozen | 626 | 623 | 37.99s | .004931 | .005388 | .004792 |

Lower Brier scores are better. Always predicting continued availability
beat both learned models in these two samples. The first rotation
covers slots 0–10, with 353 original tight contracts and 11 excluded
because the first book was wider. The initial depth sample already
removes thin offers. Only three failures remained for ten units.
Slots 11–274 are reserved for evaluation. The archive is one game
closer to tip with different spacing. Treat transfer as exploratory.

## Interim check after two rotations

[22-slot price audit](marked22.json) · [First evaluation rotation](transfer22.json)

All five observations were verified for 749 line appearances on 430
distinct contracts in the first 22 slots. There were no missing original
forecasts or missed captures. At the first check 1,474 of 1,498 sides
showed one unit at the original limit and 679 showed 100. Independent
signals had one unit displayed in 198 of 208 cases. The five-minute
midpoint averaged 2.50 cents below the modeled debit on those 198.
The flexible cap raised the count to 207 and the shortfall to 2.54
cents. This is an interim price comparison on overlapping observations.

The separate transfer comparison uses only slots 11–21 for evaluation
here. At ten units, 681 of 696 eligible sides retained the requested
quantity. Frozen Brier loss was .021116 for price alone and .021340
after adding size. The equal-game change was +.000174. These are the
first 11 of 264 scheduled evaluation slots. No rule changes follow.

## Local operation

The one-shot macOS job `local.statseye.capacity.20261214` reads the
three-way and halftime journals without editing them. It samples one
pregame fixture per minute from 11:15 through 15:49, handles outstanding
requests, then watches the actual halftime journal for published issues.
It stops by 00:15 Eastern on December 15, subject to an in-flight
request. It needs the current login session awake and online. It does
not reinstall at login. Missed checks stay missing. No credentials,
account actions or order submission are involved.

```sh
source .data/arena-env/bin/activate
python -m research.capacity.board
cat .data/capacity/20261214/status.json
python -m research.capacity.grade > .data/capacity/current.json
sh research/capacity/replay.sh
```

The audit is read-only. The full pregame transfer report becomes
available after 15:50:48 Eastern via
`python -m research.capacity.transfer --slots 275`. For capacity
including subsequent marks use `python -m research.capacity.grade --slots 275`
after 15:55:08. Omit the slot option for a current audit including
halftime. The replay script needs both the original local receipts
and the historical archive. Its fixed prefixes remain reproducible
as the journals grow. Do not change the frozen collector, slate or
plan during collection.
