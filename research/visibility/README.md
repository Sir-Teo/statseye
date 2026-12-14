# W14 · What would have been available at the forecast price?

December 13, 2026 · [Analysis plan](plan.md) · [Historical scenarios](archive.json) · [Paper protocol](pilot.md) · [Model checks](export.json) · [Integration replay](check.json)

**The positive totals in [W13](../dispersion/README.md) depend on which contracts have observable prices.** Under whole-cent rounding the one-minute estimate fell from +$13.47 to +$0.45 when we required reported volume. It was −$4.42 among contracts that qualified at all three delays. The comparisons use different populations. Neither volume nor a minute close tells us how many contracts we could actually buy.

## Fixed forecasts, different observations

We replayed 6,466 economic opportunities across 630 NBA games in 22 weeks. We kept the original tickers, chronological predictions, one-cent minimum estimated margin after modeled fees, side, limit and settlement. Nonparticipants retain their actual payouts. The exact delayed prices reproduce the [W13 results](../dispersion/pooled.json). The full report also covers the W4, W12 and W13 risk controls.

Each figure is simulated net across all eligible matches for one contract per signal. The delays overlap. Read each column separately.

| Full W13 with whole-cent rounding | 1 minute | 3 minutes | 5 minutes |
| --- | ---: | ---: | ---: |
| Earlier archive, exact close | +$4.82 | +$7.52 | −$2.31 |
| Recent archive, exact close | +$8.65 | +$0.47 | +$4.20 |
| Combined, exact close | +$13.47 | +$7.99 | +$1.89 |
| Least favorable price during the minute | +$16.24 | +$3.28 | −$0.78 |
| Exact close with at least one unit traded | +$0.45 | +$0.57 | +$1.24 |
| Last valid observation up to 120 seconds old | +$13.41 | +$22.02 | +$14.20 |
| Same 218 contracts meeting the limit at all three delays | −$4.42 | −$4.36 | −$4.17 |

| Full W13 with finer rounding | 1 minute | 3 minutes | 5 minutes |
| --- | ---: | ---: | ---: |
| Earlier archive, exact close | +$7.31 | +$10.03 | −$0.96 |
| Recent archive, exact close | +$3.48 | −$3.15 | +$4.57 |
| Combined, exact close | +$10.79 | +$6.87 | +$3.61 |
| Least favorable price during the minute | +$13.75 | +$2.49 | −$0.25 |
| Exact close with at least one unit traded | +$3.68 | −$0.75 | +$3.13 |
| Last valid observation up to 120 seconds old | +$8.30 | +$19.78 | +$14.34 |
| Same 271 contracts meeting the limit at all three delays | −$4.92 | −$4.84 | −$4.63 |

The whole-cent rule produced 868 signals. We observed 525, 448 and 426 matching prices. The volume requirement left just 78, 83 and 84. Missing and invalid observations are unmatched. Reusing a recent quote assumes liquidity persists and invalid observations clear the last quote. Adverse prices can raise aggregate net when they eliminate losing matches. The common-contract and volume groups require later information and serve only as diagnostics. The combined report contains 20,000 paired game and week resamples within archives. None of the 30 simultaneous 95% lower bounds was positive under either method. These estimates condition on the historical choices and exclude actual queue position, cancellations and execution uncertainty.

## Why did the total fall at five minutes?

Comparing the one- and five-minute closes under whole-cent rounding, 303 contracts qualified at both times. Their price and fee changes added $0.30. The remaining change came from which contracts matched.

| Change | Contracts | Contribution |
| --- | ---: | ---: |
| Matched at both times | 303 | +$0.30 |
| Later observation missing or invalid | 158 | −$14.76 |
| Later quote above limit | 64 | −$1.70 |
| Early observation missing or invalid | 114 | +$5.13 |
| Early quote above limit | 9 | −$0.55 |
| Total change | | −$11.58 |

At five minutes 295 of the original signals lacked a usable price. Three of the potential losing matches at the original limit would have erased the $1.89 gain. In a hypothetical model where each missing quote has a 25% chance of qualifying at that limit, expected total net is +$4.12. If losing contracts qualify with 50% probability and others with 25%, it falls to −$12.05. These assumptions illustrate the sensitivity. We cannot identify actual fill probabilities from the bars.

## Prospective check

The temporary worker consumes existing local decisions on December 14 Eastern. Each horizon needs the same E1 source, exact parent hash, clock, snapshot, game, teams, players and quotes. It records decisions before the deadline and leaves missed windows empty.

* **T−30** compares W4, W12 pregame, W13 risk and W13 full. It requires the matching W11 and W4 decisions. It reuses W5's order-book requests, verifying the W4 prices and independent probabilities. W13's annual trees use prior seasons and its weekly correction freezes at December 14 00:00 UTC. Player error memories omit games outside the W12 archive. The frozen W4 price history can lag the current slate.
* **T−15** compares W12 pregame with its actual recorded confirmation update on the same contracts. Both receive the same price correction trained for T−30. Transfer to a later horizon is exploratory. Each unconfirmed team keeps identical probabilities. This worker captures public depth separately for these later decisions.
* At both leads, use the first scheduled request after 15, 30, 60, 180 and 300 seconds, allowing up to 20 seconds of sampling lag. Record stale or absent observations, empty books, quantity below one contract, prices above limit and matches. The 10- and 100-contract quantities are diagnostics. A second comparison uses the original size-screened price stream at one, three and five minutes. Displayed quantity cannot establish an actual fill.
* Score Brier on positive-minute outcomes once results are available and at least 12 hours have passed since tip. Economic totals use finalized settlement values. A missing matched payout suppresses that total. The one-slate trial checks deployment and observation coverage. No orders are sent.

The CPU export reproduced 9,987 risk projections and 99,870 per-stat distribution checks across the two W13 variants. We checked W4 price parity and sampled the first and last price forecast cutoffs in every available week. The December 13 retrospective replay rebuilt 354 lines at T−30 and 349 at T−15 in six games, with 298 and 285 fresh one-cent lines. Of the latter, 248 had team confirmations. Only one game had detailed recorded books. At T−30 five full-model signals had at least one visible contract at the limit after 60 seconds and three after 300 seconds. At T−15 six of seven confirmation-based signals had that quantity after 60 seconds and five after 300 seconds. The historical recorder allowed up to 45 seconds of sampling lag. No retrospective record enters the trial.

## Operations and reproduction

The current macOS session must remain awake with the upstream jobs running. The temporary worker ends December 15 at 2 p.m. Eastern or on logout. Inspect `.data/visibility/status.json`, `grade30.json`, `grade15.json`, `pilot.err` and `dec14.sqlite`. Measurements use `.data/execution/dec14/` and `.data/visibility/depth15/`. Inspect with `launchctl print gui/$(id -u)/local.statseye.visibility.20261214`. To stop early use `launchctl bootout gui/$(id -u)/local.statseye.visibility.20261214`.

From the configured W13 checkout, use the existing historical archives, frozen upstream models, local December 13 decisions and captured depth. The offline replay regenerates and compares the three reports. It never writes prospective decisions.

```sh
source .data/arena-env/bin/activate
bash research/visibility/replay.sh
python -m pytest -q research
```
