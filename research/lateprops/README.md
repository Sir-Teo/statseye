# W167–177 · Late NBA player forecasts and one-cent contracts

December 14, 2026 · [Decision rules](plan.md) · [Timing study](response.md) · [Threshold selection](coverage.md) · [Paper execution API](../../docs/execution.md)

**No tested strategy established an economic edge.** The W166
improvement shrank when restricted to players with contracts. Adding a
teammate revision to the midpoint lowered payout error slightly in
each timing comparison, with uncertainty spanning zero. The largest
positive simulated totals were sensitive to repeated bets on one player.

## W167–169 · Prices and payout prediction

All 84,855 T−30 records matched the original panel across both sides,
mean trade price, volume and bar presence. [Payout and conditional
results](payout.json) use a separate population at each lead.

| Minutes before tip | One-cent decisions | Midpoint payout MSE | With teammate revision |
| ---: | ---: | ---: | ---: |
| 14 | 20,839 | 0.194684 | 0.194661 |
| 12 | 21,070 | 0.195558 | 0.195543 |
| 10 | 19,963 | 0.194437 | 0.194413 |

At T−14 the paired change was −0.0000228. Simultaneous intervals were
[−0.0000604, +0.0000090] by game and [−0.0000474, +0.0000055] by week.
The leads share games and many contracts. The T−14 teammate policy
produced 13 signals. Only three met the delayed price and volume
conditions after one minute and none did after five.

On 19,902 appeared-player contracts at T−14, conditional Brier was
0.195887 for the midpoint, 0.198425 for W24, 0.198822 for W12 and
0.198789 for late W166. The market beat each standalone sports model
on both clustering checks. A sports probability conditional on playing
can differ from the unconditional value of the contract.

## W170 and W174 · Delayed settlement

[Execution results](execution.json) compare eight policies. An entry
requires one cent of estimated surplus after the ask and a modeled
debit rounded up to cents including 7% × price × (1 − price). The
primary proxy also requires at least one unit traded in the specified
minute and an observed ask no worse than the original limit. The
public API independently checked all primary decisions and delayed
matches against the batch simulator. Bars cannot establish a fill.

The extended model at T−14 illustrates why positive totals are
insufficient. It issued 168 signals in 50 games. Dollar amounts are
summed across one-unit matches at each separate delay.

| Delay | Volume matches | Games | Simulated net | Adjusted game interval | Without best game | One signal per player-game |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 min | 19 | 14 | +$2.29 | −$3.02 to +$8.73 | +$1.32 | +$1.17 |
| 3 min | 19 | 11 | +$0.50 | −$6.19 to +$6.72 | −$0.37 | −$0.83 |
| 5 min | 16 | 11 | +$3.15 | −$1.31 to +$8.80 | +$2.27 | +$1.42 |

The later midpoint valued matched entries at an average loss of
2.2¢ to 2.6¢ after entry costs. At T−12 the five-minute net fell to
−$0.49. No policy passed the joint payout and execution requirements,
including [carried quote sensitivities](response.json).

## W171–173 · When does the price move?

Of 20,839 decisions at T−14, just 12,779 had a two-sided price in
the exact T−9 minute. In the [movement test](movement.json), adding
W24, W166 and the two revisions to the ladder model reduced error
by about 0.11% on observed targets. Both adjusted intervals included
zero. None of the combined forecasts crossed the entry hurdle.
Carrying prices through missing bars provided 20,834 targets and
still left an inconclusive result.

The [timing analysis](response.json) found 811 eligible T−14
contracts in 38 games with large teammate changes. Only 478 had
an exact T−5 price. After equalizing weights across statistics,
players and games, the typical absolute model revision averaged
0.70¢. The subsequent signed price move averaged 0.078¢ in that
direction. Its adjusted game interval was −0.171¢ to +0.337¢.
Using the full revision to forecast that later midpoint increased
squared error. Earlier comparisons use groups defined by later news
and are descriptive. The report timestamp cannot identify when other
participants first knew the information.

## W175 · What changes when only market questions count?

[Coverage decomposition](coverage.json) compares W166 against W12
using equally weighted relative errors across five stats. Negative
means lower error. Full-distribution ranked probability score (RPS)
sums squared errors over integer thresholds. Strike Brier averages
only the selected thresholds per player, game and statistic.

| Population | Full RPS change | Listed threshold Brier change |
| --- | ---: | ---: |
| All positive-minute candidates in this partial season | −0.0739% | — |
| Players with listed contracts for that stat | −0.0222% | −0.0220% |
| Players with one-cent offers for that stat at T−14 | −0.0152% | −0.0174% |

The reduction in estimated improvement appears largely when restricting
which player-stat pairs are eligible. The two score definitions produce
similar relative results within each quoted population. All weekly
intervals include zero.

## W176–177 · Repeated contracts

[Attribution design](balance.md) · [Results](balance.json)

The 168 extended signals spanned 71 player-games. Fifteen involved
nonparticipants and none of those met the primary delayed conditions.
Selecting one original highest-edge contract per player-game left 9,
7 and 6 matches. Training with equal weight per player within a game,
then per stat and threshold, produced +$1.88, −$0.01 and +$2.55.
Removing the appearance revision produced +$0.37, −$0.02 and $0.
Neither approach passed. This follow-up was designed after inspecting
W170 and must be treated as exploratory.

## Data and clocks

The [archive](archive.json) extends the [W42 player panel](../bridge/players.json)
across 355 games in the partial 2026–27 season. It includes 84,855
mapped player contracts open by T−30. It excludes contracts first
opened later and unresolved players. Each contract is one statistic
and one threshold for a player. This is a retrospective selection
from archived market identifiers. Each one-minute bar comes from
the public [batch candle endpoint](https://docs.kalshi.com/api-reference/market/batch-get-market-candlesticks).
The market's quote time can precede actual system receipt.

The [identity audit](sports.json) matched 81,478 contracts to the
pregame player panel. The other 3,377 keep the midpoint when a sports
input is absent. Among the matched contracts, 77,679 belonged to a
player who recorded positive minutes. Only those appearances are
graded against the player's box score. All 3,799 known DNP contracts
had fractional payouts. Among positive-minute players, 75 strike
outcomes differed from payouts. We retain both fields. All economic
tests use actual archived settlement values, including fractions.

The [pricing audit](sports.json) matched all 20,270 W12 control
probabilities to 1e−12. The [T−30 check](parity.json) reproduced the earlier W86 selection,
outcomes and all three tested prediction vectors on 21,116 one-cent
contracts. For model feedback, wait for the latest of scheduled tip
plus 12 hours, settlement, and metadata update. This deferred 132
contracts beyond the 12-hour rule. Payout regressions start with zero
adjustment and update on released earlier games. A simultaneous
decision block never learns from itself. The movement regression
admits an exact five-minute price one minute after that bar ends.

T−14 allows one minute after the scheduled T−15 injury report. The
[local receipt experiment](../receipt/README.md) found a median delay
of 88.9 seconds for reports visible at T−15 across one slate. T−14
is optimistic. We also rerun the models and reselect quotes at T−12
and T−10. Missing bars can retain a recent offer for two minutes at
decision. A one-sided market invalidates it immediately. No later bar
is required to enter a decision cohort.

## How to read the models

* W12 and W24 are previous conditional stat models. W163 gives
  high-minute players less of the adjustment. W166 reduces their
  flexibility further around 25 conditional minutes. Early and late
  use W166 with T−30 and T−15 participation inputs respectively.
* Sports-only scores are conditional on playing. For payout forecasts
  each learned arm fits a ridge correction to the current midpoint
  from per-stat and shared model gaps. Extended adds revisions to
  the late arm. Combined adds revisions to W24. Revisions include
  both appearance and conditional strike probability changes.
* The two fixed arms add the clipped W166 revision to the midpoint
  either everywhere or only on large teammate changes. These require
  unchanged individual status and ten or more minutes of net change
  in teammates' expected workload. A separate diagnostic values a
  missed appearance at the decision midpoint.
* Lower error is better. Simultaneous intervals use 20,000 paired
  resamples of games and separately of UTC weeks within each family.
  Only eight weeks are available. Adjustments do not cover earlier
  experiments on the same games, selection of W166, or all subgroup
  comparisons. Each delay is a separate simulation.

## Reproduction

Run from the repository root with the configured CPU research
environment and the W42, W86 and W166 archives. The replay reads
the cached market responses, recomputes each report, and compares
all nine JSON outputs byte for byte. It never writes the live
ledger. If the new candle cache is missing, the separate command
`STATSEYE_OFFLINE=0 python -m research.lateprops.archive` requests
public histories and caches the responses. Newly served data can
differ from the original hashes. No raw price data is committed.

```sh
source .data/arena-env/bin/activate
research/lateprops/replay.sh
python -m pytest -q research
STATSEYE_NBA_CACHE="$PWD/.data/nba" .venv/bin/python -m pytest -q tests
```
