# W383–387 · Check individual trades during the break

December 14, 2026 · [Protocol](plan.md) · [Original paper test](../intermission/README.md) · [Prior-season replication](../replication/README.md)

A one-minute candle can show an in-limit price and some trading volume
even when nobody took that side at that price. We downloaded the public
transaction pages for all tight quarter-revision signals and matched
integer microseconds, side, price, ticker and size. We keep the first
five minutes and exclude trades at or after the first reported Q3 play.
Block trades are excluded. A missing bar contributes zero expected
volume to the reconciliation. We repeat after dropping every contract
with any discrepancy in its five bars.

## Two separate paper questions

* Did the first aggressive trade on our chosen side after the delay
  occur at or below our initial ask? Limit the search to the next
  60 seconds. Require one contract in total and no worse price among
  same-side prints at that timestamp. Charge the original limit.
* Could a hypothetical resting bid have encountered enough opposing
  flow in the next 120 seconds? Subtract a queue of 0, 10 or 100
  contracts at the same price and also check strictly better priority
  than trades through the bid. Charge the original bid. Show the
  through-only case separately.

Use open intervals at both time boundaries. Charge one unit and round
the combined debit up to the cent. The fee assumption is a rate times
price times one minus price, with .07 for the first case and .0175 for
resting bids. Repeat resting bids at .07. Treat no match as zero.
Compare to choosing a direction with equal probability by averaging
the two opposing paper results per signal. Replaying the same market
in two directions does not imply both orders could have traded.

For the highest surplus per player-game, resample the signal games
and Monday weeks separately 20,000 times. Adjust the total net bounds
over 12 primary cases per season, then do the same for the difference
from random direction. The reports also show every signal, both
calendar halves and dropping the best game. Do not add outcomes over
delays or scenarios. Buying access, order priority, cancellations and
execution remain unobserved.

## Evidence from the tape

[Recent archive](recent/archive.json) · [Recent results](recent/grade.json) · [Earlier archive](earlier/archive.json) · [Earlier results](earlier/grade.json)

The first five minutes contained 3,296 trade records for 510 recent
signals and 65 records for 24 earlier signals. Summed quantities agreed
with all available minute volumes. At 483 recent and 36 older missing
volume fields there was no observed trade volume. No contract was
removed by the discrepancy filter.

Among the 367 highest-surplus recent signals, 107 saw any trade in
the first minute. Of 56 qualifying candle matches, 38 saw the chosen
aggressor, 37 saw at least one unit on that side within limit and 35
also passed the first-trade check after a one-second delay. Earlier,
only one of the two qualifying candles passed that first-trade check.

| Delay | Recent first trade, matches / net | Recent resting, 100 ahead | Earlier first trade | Earlier resting, 100 ahead |
|---|---:|---:|---:|---:|
| 1 second | 51 / +$1.71 | 31 / +$2.66 | 2 / +$0.30 | 1 / +$0.35 |
| 5 seconds | 52 / −$0.62 | 30 / +$2.13 | 2 / +$0.30 | 1 / +$0.35 |
| 15 seconds | 50 / +$1.34 | 30 / +$1.34 | 2 / +$0.30 | 1 / +$0.35 |
| 30 seconds | 57 / −$0.90 | 28 / +$1.20 | 2 / +$0.30 | 1 / +$0.35 |
| 60 seconds | 48 / +$1.48 | 27 / +$0.81 | 3 / −$0.57 | 1 / +$0.35 |
| 180 seconds | 28 / +$2.05 | 19 / +$1.79 | 2 / +$0.40 | 3 / +$1.03 |

**Neither scenario qualified.** Every primary game interval for total
net included zero. With one second of delay, recent first-trade net
had interval [−$6.39, +$10.85] by game. The resting scenario with 100
ahead had [−$3.79, +$9.54]. The resting result changed sign at 15 and
30 seconds under a zero queue. A later first trade may differ because
the 60-second observation window moves with the delay. A positive
trade trace is evidence about somebody else's transaction.

Run `sh research/replication/replay.sh prices` with the pinned sources
to reproduce the checks. See [tonight's prospective protocol](../halftime/persistence.md)
for the separate test of locally received offers after actual issue.
