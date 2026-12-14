# H1 · Depth, independent prices and joint player distributions

December 13, 2026 · [Plan](plan.md) · [Historical prices](historical.json) · [Forecast and cost tests](experiment.json) · [Frozen fit](model.json)

**Keep the original prospective trial unchanged.** A new injury-aware adjustment earned $2.60 in the one-minute simulation and lost $3.01 after five minutes. Neither new method improved overall Brier score over the midpoint. Everything here is an experimental paper comparison.

## Two price sources with different clocks

**Historical winner prices.** We matched 21,575 pregame, two-sided price observations from 16 providers to 43 NBA games. These are repeated observations on the same games. A pair requires the same provider, game and scan time. We normalized the two implied probabilities and took the median from at least three books after excluding Kalshi, Novig, ProphetX and Polymarket US. We matched home and away clubs, Eastern game date and the winner against the NBA archive. The explicit Los Angeles Clippers alias matches LA Clippers. Timing uses the original NBA scheduled tip and the sample's scan timestamp.

Neither the two-minute nor the 15-minute freshness check produced a single matched observation at our fixed leads. Relaxing to an hour gave 43 games at T−30. The midpoint scored 0.189560 versus 0.191616 for consensus. Treat these as stale-price diagnostics. At the 86 actual scans in the final two hours with matching candles, carrying forward the midpoint gave mean squared error 0.000100 versus 0.000115 for a 50/50 blend against the exchange quote roughly five minutes later. The starting candle ended before the scan. The target candle boundary is five to six minutes later, with at most a minute of bar age.

The source is [The Odds Gap, US Sports Betting Odds sample week](https://huggingface.co/datasets/theoddsgap/us-sports-betting-odds-sample-week) under [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/). This is an isolated noncommercial evaluation of filtered, normalized and aggregated records. The sample stays local and outside the fit and the live pipeline. Obtain separate rights for commercial use.

**Prospective prices.** The supplemental process requests [Kalshi books](https://docs.kalshi.com/api-reference/market/get-multiple-market-orderbooks) on current player tickers and the home winner about every 30 seconds and [Action Network scoreboard markets](https://api.actionnetwork.com/web/v2/scoreboard/nba?date=20261213&bookIds=15,30,68,69,71,75,79,123) about every 90 seconds. Seven provider IDs returned pairs for the last scheduled game. IDs sharing a provider or underlying feed may be correlated. Capture time and HTTP date establish observation timing only. The bookmaker's last change time is unavailable.

The depth report inverts opposite-side bids, orders price levels, and sums quantities up to the original limit for 1, 10 and 100 contracts. It compares the first eligible new book after 60, 180 or 300 seconds, allowing 45 seconds of sampling lag. Source time must fall after the delay and within 15 seconds of receipt. Missing, stale or malformed observations do not count as successful liquidity. Repeated snapshots of both sides are dependent. Displayed quantities cannot establish fills, cancellations, latency within a polling interval or queue position. The original E1 evaluation uses a separate size-screened quote stream.

## Player models

The model uses 2,048 deterministic Sobol draws per eligible player. A Gaussian copula links independent discrete count distributions for points, rebounds and assists. Dependence comes from older standardized player residuals, shrunk 10% toward independence. Each simulated PRA value is the exact sum. For each target we reweight the 16 joint threshold combinations using the other three component prices. The target's own quote is held out of this step. Partial coverage falls back to the independent disagreement signal.

A regularized regression estimates a correction to midpoint, capped at eight probability points. The second variant adds interactions with status revisions in the preceding hour, the last 15 minutes, and the player's own revisions. Observed availability is used in live scoring. Historical reports use archived publication times. Training expands weekly after 21 days and holds labels until 12 hours past tip. Earlier research already examined these four weeks.

| T−30 forecast | Brier on 5,209 tight lines | One-minute matches | Net at 1 minute | Net at 3 minutes | Net at 5 minutes |
|---|---:|---:|---:|---:|---:|
| Midpoint | 0.239168 | 0 | $0 | $0 | $0 |
| Independent | 0.243523 | 2,115 | −$10.25 | −$39.24 | −$51.94 |
| Discrete joint | 0.239327 | 63 | +$0.07 | +$1.17 | −$2.28 |
| Discrete joint with injury timing | 0.239269 | 87 | +$2.60 | +$2.74 | −$3.01 |

Each delay is a separate hypothetical one-contract test. The [G1 execution rules](../edge/README.md) apply with fine fee rounding and finalized payouts. This historical comparison is conditional on positive minutes and excludes DNPs. The injury variant's one-minute game-resampled 95% interval was −7.24¢ to +13.34¢ per match. Whole-cent rounding cut the one-minute total to +$0.77. Across the 341 extra December 12 questions, the discrete variant scored 0.242313 versus midpoint 0.241563. No aligned revision history was available for that check, so we did not score the injury interaction there.

## Live and replay operations

The H1 recorder uses the E1 decision hash, input watermark and source times. Only a matching forecast issued by T−30 can be scored against that deadline. Missed windows stay missed. It compares the exact ticker against first eligible observed depth after one minute, keeps the entry limit and waits for published exchange settlements. It never submits orders. Historical data, model inputs and live databases stay local.

From a configured checkout with the existing D1, F1, G1 and December 12 archives, run the following commands. The first history command obtains the pinned noncommercial sample if missing. The offline replay compares all three saved artifacts byte for byte.

```sh
source .data/arena-env/bin/activate
python -m research.next.history
bash research/next/replay.sh
python -m pytest -q research
python -m research.next.audit
python -m research.next.discovery
```

Current session workers write to `.data/next/`. Check `status.json` for depth capture, `shadow.json` for H1 decisions and outcomes, `liquidity.json` for size scenarios and `paired.jsonl` for matched book observations. The optional discovery command refreshes `discovery.json`. On December 13, capture runs through 9 p.m. Eastern. Scoring ends at 2 a.m. on December 14. Both require an awake computer and network access. No persistent login item was added. To stop early, use `launchctl bootout gui/$(id -u)/local.statseye.depth.20261213` and `launchctl bootout gui/$(id -u)/local.statseye.h1.20261213`.

For a later session, run `python -m research.next.depth --until <ISO-time-with-offset>` and `python -m research.next.shadow --until <ISO-time-with-offset>` in separate processes with explicit future end times. Keep the model frozen and the main collector and E1 worker running. Review E1 only at its [registered checkpoint](../race/plan.md). H1 is exploratory and separate.
