# Live NBA forecast comparison

**Three systems run side by side on each completed collector cycle.** The existing collector still owns ingestion, its baseline and the lineup experiment. A separate local worker reads one pinned set of observations, runs the challengers and writes a compressed, append-only SQLite record per game. It makes no outbound feed requests, places no orders and never replaces the baseline.

[Main protocol](plan.md) · [Spread follow-up](width-plan.md) · [Historical scorecards](experiments.json) · [Eight-game check](holdout.json) · [Previous research and source credits](../frontier/README.md)

## Watch the models

From the repository root in the configured workspace, run the following commands. The board reads the latest completed trial cycle. Closing it leaves the worker running.

```sh
source .data/arena-env/bin/activate
python -m research.race.board --watch
python -m research.race.board --event 0022600352 --stat pts
python -m research.race.service latest --event 0022600352
python -m research.race.service status
python -m research.race.service grade
python -m research.race.service audit
```

Use `--stat pts`, `reb`, `ast`, `fg3m` or `pra` for individual markets. `--event` alone shows all the representative lines for one game. Times in the game list are Eastern. The status timestamp is UTC. A price can expire between updates. The board hides expired lines. The raw `latest` command deliberately preserves the original timestamps and prices.

| Column | Meaning |
|---|---|
| Market | Normalized two-sided provider 100 odds for game markets, or Kalshi YES ask divided by the sum of YES and NO asks for player thresholds |
| Sports | Independent forecast using scores, team dynamics, role history, rest and the available injury information. No price inputs |
| Informed | Frozen correction to the market using the independent forecast. Unavailable if the price is absent or expired |
| Fallback | Forced outage forecast using a separately trained model with all current report features masked. No price inputs |
| Routed | When health is good, use the informed estimate if priced and the independent estimate otherwise. For an unhealthy team use the fallback for its players and the game |

**How to read the probabilities.** Home win includes overtime. Margin means home points minus away points. A displayed margin threshold of −4.5 is the home team covering +4.5. Total is combined points. Integer game lines condition on no push. A player threshold such as 15+ means at least 15 given a positive recorded minute count. The player entry also has independent and fallback participation, unconditional expected minutes and five conditional means. A player who never enters is excluded from prop grading and included in the candidate metrics. Whole-minute reporting can obscure very short appearances.

The sports branch uses the [D1 count model](../frontier/README.md), the reported B1 tree pair and a price-free logistic home-win model. The fallback retrains counts on masked data and uses B1 no-news trees and results-only win features. Game margin and total use ridge with rolling and opponent-adjusted scoring. Annual errors from 2025 and 2026 supply the threshold distributions. An independent forecast can use incomplete reports in an outage. Its purpose then is to quantify the effect of leaving the ordinary method running.

Report health comes from explicit per-team coverage, unresolved identities, publication age over 45 minutes or collector age over 150 seconds. Empty submitted reports are distinct from unsubmitted reports. The existing lineup trial continues independently. These three systems do not treat unconfirmed starters as official or infer the roster from the target box score. A lineup marked in play prevents another forecast.

## What is running and where

The macOS worker `local.statseye.race` runs with one numerical thread. It checks for a new collector cycle about every four seconds. The underlying feeds refresh on the [collector schedule](../../docs/live.md). Pregame game odds normally refresh once per minute and exchange thresholds about every two minutes. This is polling, with gaps possible during sleep, logout or network loss. No artificial backfill is allowed. Both local jobs are enabled at login. The E1 worker exits from July 1, 2027 UTC.

- [Active status](../../.data/race/status.json) includes the last finish, source heartbeat, model, trial ID, coverage, errors, weekly coefficients and remaining disk space. Check that the timestamp advances. The current trial started on December 13 before any of the day's evaluation deadlines. Initial smoke trials have separate IDs and cannot enter the active scorecard.
- [Rolling scores](../../.data/race/scores.json) refresh about every five minutes. The grade command refreshes a report in memory using the latest recorded labels. Revisions are rescored in place in the report. The original forecasts stay fixed.
- `.data/race/decisions.sqlite` holds each prediction, paired quotes, source watermark, model identifiers, input hashes and finish time. The source of record remains `.data/live/observations.sqlite`. Keep both ledgers, both model archives and the exact code together for replay. Audit regenerates the active trial against original watermarks. It can take longer as history accumulates.
- `.data/race/frozen/` holds copies of the model and input identities needed for the live branch. The fitted spread adjustment is [stored separately](width.json). The worker logs exceptions to `.data/race/worker.err`. The trial writer pauses under 2 GiB free. No automatic deletion is enabled. Storage is a real constraint for multi-month runs. The original collector also stores raw responses independently.
- The [manager](../../examples/race_service.py) supports `status`, `stop`, `start`, `disable-login` and `enable-login`. Use both stop and disable-login to keep the trial off after login. This does not stop the collector. Changing trial source or parameters requires restarting this worker. A changed trial identity isolates subsequent decisions.

## Live evidence rules

The main player model uses a fixed linear correction fitted on 19,891 previously matched 30-minute thresholds. It moves about 16% of the way from the normalized price toward the independent estimate, with a small intercept and market calibration adjustment. Game markets use a fixed 10% exploratory weight. That weight is deliberately frozen for comparison despite the poor historical result below. No automatic model promotion occurs.

For each event, the scoring path picks the last decision finished in the three minutes through each deadline of 90, 30 and 5 minutes before scheduled tip. **30 minutes is primary.** Only quotes still valid at the deadline enter market comparisons. We never search backward for a better or fresher quote. Missing windows, unmatched prices, expired lines, changed schedules, cancellations, pending finals, pushes and nonparticipants are reported or excluded separately. Every graded event also contributes to the independent and fallback score errors regardless of price coverage. The player comparison selects one near-even threshold per game, player and stat. Different thresholds for the same player are correlated.

Each Monday UTC a secondary challenger updates the correction using the original sufficient statistics plus eligible live 30-minute examples. The latest recorded outcome must have been visible by Monday, and 12 hours must have passed since tip. The update is rebuilt from history and is deterministic across restarts. The original primary correction never adapts. Other diagnostics include midpoint, recalibration without player information, spread-aware models with and without sports data, and a forecast bounded by the quoted bid and ask.

Lower Brier and log loss are better. Look at equal-game weighting, game count, weekly consistency, coverage and the paired differences from the market. The first formal review uses at least 16 complete weeks starting December 14 and at least 400 matched games on **each** of winners and props, with one additional week for late labels. Earliest review is April 12, 2027 UTC if coverage suffices. A broad advantage requires both upper paired 97.5% interval limits below zero and improvements in at least 60% of weeks for each endpoint. The review uses the first eligible historical boundary. Interim results are descriptive. A stronger probability score cannot establish after-cost profitability.

## New experiments

We repeated a weekly expanding evaluation on the previous partial-season sample. Initialization uses at least 21 days. Only outcomes released by Monday enter a fit. The four subsequent test weeks have 9,933 matched lines from 160 games. We had seen these outcomes in earlier research. They cannot serve as a new prospective test.

| Player probability method | Brier | Weeks better than normalized market |
|---|---:|---:|
| Normalized exchange | 0.236766 | — |
| Midpoint | 0.236705 | 3 |
| Sports alone | 0.239924 | 0 |
| Recalibrated quote | 0.236787 | 2 |
| Main market-informed | 0.236618 | 2 |
| Midpoint with model correction | 0.236587 | 3 |
| Stat-specific adjustments | 0.236647 | 2 |
| Nonlinear correction | 0.236617 | 2 |
| Equal game weights for fitting | 0.236626 | 2 |
| Spread interaction | **0.236439** | **3** |

The spread interaction partly discounts wide or uncertain prices by allowing the independent model's contribution to vary with bid–ask width. Its Brier difference from market was −0.000328, with a simultaneous interval of [−0.000538, +0.000011]. About 91% of the total improvement came from just 284 thresholds wider than five cents. On the remaining 9,649 it was only −0.000031. With four weeks, the interval itself is unstable. This prompted the secondary spread checks below. These later comparisons were chosen after seeing the first screen.

| Player method | Previous four weeks | Additional December 12 games |
|---|---:|---:|
| Normalized exchange | 0.236766 | 0.239708 |
| Midpoint | 0.236705 | 0.239753 |
| Main market-informed | 0.236618 | 0.240424 |
| Spread features using prices alone | 0.236908 | 0.239529 |
| Spread plus independent forecast | 0.236439 | 0.239790 |
| Same estimate bounded by bid and ask | 0.236425 | 0.239622 |

The additional eight games were absent from the earlier training and grading labels. We reconstructed 30-minute prices via [public historical minute candles](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks) and verified the pregame inputs against the frozen matrices. The 513 central lines yielded 508 positive-minute cases. Final box scores from ESPN were already recorded when this analysis began. This is a retrospective check. The main adjustment and spread model lost to the exchange that day. Even the bounded version lost on the 505 lines at most five cents wide. Three wider lines reversed the overall result. There is no evidence here of a durable advantage.

| Game Brier, 355 games | Exchange | Independent | Market-informed | Fallback |
|---|---:|---:|---:|---:|
| Home win | 0.206852 | 0.226266 | 0.208191 | 0.223430 |
| Margin | 0.248408 | 0.266964 | 0.249558 | 0.262730 |
| Total | 0.248462 | 0.260949 | 0.249077 | 0.261085 |

The 90/10 blend weakened all three historical game forecasts. Historical game quotes are from Kalshi. Live game comparisons use provider 100 via ESPN, so this is a transfer test. Archive selection, amended data, incomplete quote histories and unknown depth remain limitations. All historical and live comparisons are about probability quality.

## Reproduce and verify

Use the [previous frozen inputs and environment](../frontier/README.md#5-live-boundary-and-reproducibility) and the local recorded feed archive for the eight extra labels. Development reruns write under `.data/race` and compare against the reference reports. No training or archive download occurs in the ongoing worker. The retained December 12 responses are under `.data/race/dec12-raw`. The historical data and live ledgers are not in version control.

```sh
source .data/arena-env/bin/activate
export OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
python -m research.race.models
python -m research.race.width
python -m research.race.experiments
STATSEYE_OFFLINE=1 python -m research.race.holdout
python -m pytest -q research
python examples/race_service.py status
python -m research.race.service audit
```

The model build checks its identities and refuses to replace a different frozen bundle. The first December 12 data retrieval requires the online public archive, whose exact vintage can change. The normal live loop is already running. For foreground operation on a different machine with the prerequisites, use `python -m research.race.service run` and a single writer.
