# W145–156 · What did the feed actually show?

**A missing candle often coexisted with a visible matching ask.**
The earlier [liquidity tests](../liquidity/README.md) measured the
joint event of a usable minute bar and a matching price. Recent
activity helped predict the first part. Evidence that it improved
price prediction conditional on visibility is weak. No decision
rule has been promoted.

## W145–148 · Local prices and the historical proxy

[Protocol](plan.md) · [Receipt coverage](local.json) · [Agreement](archive.json) · [Model transfer](transport.json)

For six December 13 games we took the latest size-screened input
available 15 seconds before each scheduled checkpoint. We searched
for a timely refresh five minutes later, using the first series
response with a new enough publication time and at most 90 seconds
of additional delay. Checkpoints were 90, 75, 60, 45, 30 and 15
minutes before tip. These are repeated observations. Some games had
empty inputs at some checkpoints.

Of 4,477 one-cent initial quotes, 1,408 lacked a target series
refresh. Another 13 were absent from a refreshed series. A price
match requires an ask at or below the original limit. Both sides
were compared, giving 6,138 comparisons when a series refreshed.
The [batch candle endpoint](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks)
supplied histories for 1,269 distinct contracts in 25 requests.

| Archive rule on refreshed series | Both match | Archive only | Local only | Neither |
|---|---:|---:|---:|---:|
| Require exact fifth-minute bar | 2,174 | 28 | 2,995 | 941 |
| Continue last book until an update | 5,090 | 74 | 79 | 895 |

Of 5,169 local matches, 2,935 had no bar at all in the target minute.
Continuing the last book through a missing minute, with explicit
one-sided updates invalidating it, recovered 98.5% of the local
matches vs 42.1% for exact bars. It also created additional false
matches. Clocks differ and the local feed screens for quantity.
Neither rule establishes that a trade could have been executed.

The frozen historical models were also tested on 2,928 initial quotes
whose local prices agreed with recent historical inputs. Of these,
2,014 had refreshed targets across five games. The actual per-side
match rate on those was 86.7%. The model using exact bars estimated
44.0%, the one trained with carry estimated 78.5%, and the simple
carried global rate estimated 79.2%. Respective Brier scores were
.30672, .13075 and .12571. Across all 2,928 including feed failures,
carry with activity scored .28786 vs .27402 for exact with activity.
The initial alignment itself uses historical bars that were unavailable
at the live cutoff. This is a diagnostic on already inspected games.

## W149–150 · Consequences for simulated settlement

[Protocol](limits.md) · [All lags, debit conventions and intervals](limits.json)

Reproduce the original [spread](../uncertainty/README.md) and
[prop](../signals/README.md) decisions before changing the assumptions
about persistence. Here are the one-minute results with current inputs.
Each cell gives simulated matches and net for one unit per signal.

| Sample | Signals | Exact | Two-minute age cap | Full carry |
|---|---:|---:|---:|---:|
| 2025–26 spreads | 388 | 229 / +$7.56 | 346 / +$3.44 | 373 / +$6.46 |
| Recent spreads | 157 | 93 / +$6.65 | 135 / +$6.03 | 146 / +$6.99 |
| W24 props | 169 | 89 / −$0.51 | 128 / +$0.79 | 141 / −$1.38 |
| One W24 prop per game | 63 | 31 / −$0.19 | 45 / −$2.40 | 53 / −$2.34 |

Spreads debit the original limit plus fee. Props debit the observed or
carried ask up to that limit plus fee. Both round total debit up to a
cent. Every adjusted interval for the change in net included zero.
Assumed fills at stale prices remain particularly uncertain.

## W153–155 · What generalized across seasons?

[Protocol](transfer.md) · [Results](transfer.json)

For the 3,291 earlier and 4,829 later one-cent spreads compare activity
against price bands, separately for each season, side and lag. Counts
below are favorable simultaneous intervals out of six tests per season.

| Target | 2025–26 | Recent |
|---|---:|---:|
| Bar visible with two usable prices | 6/6 | 6/6 |
| Ask matches given that a book is visible | 0/6 | 0/6 |
| Original exact-bar match | 6/6 | 6/6 |
| Match with full carry | 0/6 | 0/6 |

With earlier weights frozen, activity beat static in all six later
exact comparisons and one of six carried comparisons. The original
cross-season result depends strongly on how missing bars are handled.
Intervals use 20,000 paired Eastern date resamples with correction
within each planned family. The reanalyses reuse both seasons.

## W151–152 · Forecast system coverage and price separately

[Forward protocol](pilot.md) · [Initialization](seed.json) · [Worker replay](check.json) · [Reusable API](../../docs/observation.md)

The first stage predicts whether a qualifying series update arrives.
Count it once for all questions in that series at that event and time.
The second stage predicts matching conditional on an update. A missing
ticker within a received series fails the conditional test. An absent
series supplies no conditional observation. Multiply the two forecasts
to get an end-to-end probability.

During the six-game chronological warm-up the joint model scored
.23968 vs .26035 for the direct model, a 7.94% reduction. The conditional
component scored .13513 vs .13518 with static features. The gain appears
mostly related to refresh timing. This single date informed the design.
It is excluded from prospective results. A separate disposable journal
reproduced all 36 decisions, 8,954 side forecasts and all grades,
including recovery midway through the run.

The live worker covers December 14 through January 10 Eastern. Inputs
freeze 15 seconds before each deadline. The writer reserves the last
second for serialization. Empty checkpoints, missed issues and void
games remain visible. Grade after the complete observation window and
only then update the models. Compare on a common sample against three
benchmarks. A positive finding needs at least 20 game dates, 100 games,
90% nonempty checkpoint coverage and all three adjusted upper bounds
below zero for the change in loss. These are tests of observation
quality. They confer no permission to place orders.

## W156 · Displayed spread check

[Measurement plan](depth.md) · [Pinned inputs](depth.json)

A separate one-shot audit uses the [W41](../bridge/pilot.md) recorded
books for 11 games covering 363 scheduled spread tickers. It waits
until 03:15 UTC December 15, then retrieves candle histories for games
with verified W41 decisions. It compares exact, short and full carry
against displayed one-unit prices on both sides. It never creates
missing decisions. This is a label audit. Results are pending.

## Reproduction and local operations

Use the existing research environment, recorded December 13 fact
store, W102, W129, W144 and W59–60 inputs. Initial W146 acquisition
used `STATSEYE_OFFLINE=0 python -m research.retention.archive`.
Raw responses, receipt histories and the worker journal stay local.

```sh
source .data/arena-env/bin/activate
research/retention/replay.sh
python -m pytest -q research/test_retention.py tests/test_observation.py tests/test_journal.py
```

The script byte-compares seven reports, reconstructs the live journal
read-only when present, and checks the W156 report offline once available.
It does not launch a listener. The existing current-session launchers
are `research.retention.launch` and `research.retention.depth_launch`.
Under `.data/retention/`, inspect `status.json`, `grade.json`,
`trial.sqlite`, `depth-status.json` and eventually `depth-results.json`.
The macOS login session must remain active and awake. No login item
or automatic restart is installed. Missed slots stay missing.
