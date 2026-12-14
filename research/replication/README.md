# W353–358 and W379–382 · Replaying a second halftime calendar

December 14, 2026 · [Design](design.md) · [Attribution protocol](attribution.md) · [Recent study](../intermission/README.md) · [Trade replay](../halftape/README.md)

## Athletic outcomes

We retrained the NBA model on 8,365 first-half participants in 429
games whose results were available at least 48 hours before January
5, 2026 at 00:00 UTC. The historical release assumption is 12 hours
from scheduled start. The trees then stayed fixed. Every Monday the
leaf distributions incorporated all outcomes released through that
instant. We repeated with a total 60-hour delay. Pregame probabilities
come from each row's original fold. Corrupting unreleased results
left 6,339 earlier predictions unchanged, including 58 pending rows.

The [fit](model.json) and [sports results](sports.json) cover 12,652
out-of-time participants in 663 games across 15 weeks. Relative to
adding half the pregame rate to the current count, the role model
reduced ranked probability score **1.85%** averaged equally across
five stats. All five improved. Early weeks improved 1.88% and later
weeks 1.83%. Simultaneous 95% intervals for the reduction were
1.54–2.17% by game and 1.50–2.31% by week. Mean exact log loss fell
by .04939, or .04924 with delayed feedback. We could not distinguish
the role model from the simpler minutes and game context model.
This replicates the direction of the 1.97% reduction on the newer
calendar. Both historical calendars have informed earlier research.

## Market replication design

[Archive](archive.json) · [Earlier results](historical.json) · [Comparable recent selection](development.json)

The earlier sample uses one preselected strike per player, game
and statistic from W3. The recent comparison uses the line nearest
the pregame mean before examining prices. Both cover points, assists,
rebounds and made threes. The full recent W343 panel also includes
combined counts and multiple strikes. Keep all three separate.

Use simultaneous two-sided prices at the original halftime cutoff.
A tight line has width at most one cent. Move the midpoint one quarter
of the way toward the role forecast, capped at eight cents. Score
official payouts and independently compare athletic labels. The paper
test fixes a side and limit after a one-cent minimum predicted surplus
over ask and rounded fee. Keep the strongest signal per player-game.
Require at least one contract of volume and a price within the limit at
the specified delayed minute before the first reported Q3 action.

Intervals use 20,000 paired bootstrap samples by game and separately
by Monday UTC week, adjusted within each loss and comparison family.
Require both calendar halves and both interval checks to improve for
each probability metric. Economic checks include the original limit,
delayed close, worst eligible price and dropping the best game. A
retrospective price match cannot establish access to that price.

## Earlier price replication

**The broader probability improvement repeated. There is too little
evidence on the earlier one-cent lines to confirm the tight-market
result.** Neither season passed the economic checks. Both dates and
the number of strikes offered per participant changed substantially.

| Panel | Lines | Brier midpoint → revision | Log loss midpoint → revision | Probability checks |
|---|---:|---:|---:|---|
| Earlier all two-sided | 3,094 | .203142 → .198965 | .591273 → .581392 | Passed |
| Earlier tight | 97 | .212112 → .207961 | .609579 → .598702 | Inconclusive |
| Recent comparable tight | 3,978 | .178217 → .177622 | .532567 → .531106 | Passed |
| Recent all strikes tight | 13,697 | .141372 → .140874 | .431889 → .430177 | Passed |

The earlier [source manifest](sources.json) covers 10,173 contracts
in 647 games. The median two-sided width was 16 cents. The 97 tight
lines came from 82 games in 11 weeks. Three athletic outcomes differed
from payouts in the complete cohort, one among all two-sided lines
and none among tight lines. The comparable recent selection covered
16,423 contracts with 12,132 simultaneous two-sided prices.

Earlier tight Brier changed by −.004150 with adjusted intervals
[−.011979, +.003362] by game and [−.011264, +.003185] by week.
Both intervals for log loss included zero. Among all earlier two-sided
lines, the Brier intervals were [−.005486, −.002902] by game and
[−.005504, −.003044] by week. This broader sample includes many
wide spreads. An improved estimate of fair probability has limited
use when the price to buy is far from the midpoint.

| Tight, one signal per player | Signals | One minute matches and net | Three minutes | Five minutes |
|---|---:|---:|---:|---:|
| Earlier | 24 | 2 / −$0.18 | 2 / −$0.56 | 3 / +$1.00 |
| Recent comparable selection | 149 | 28 / +$0.45 | 15 / +$3.31 | 18 / +$0.32 |
| Recent all strikes | 367 | 56 / −$0.55 | 36 / +$4.33 | 38 / +$1.41 |

## Where the improvement disappeared

[Earlier attribution](earlier-attribution.json) · [Recent attribution](recent-attribution.json)

The recent revision improved Brier by .000891 and log loss by .001976
on 5,588 unresolved strikes with midpoints from 25% to 75%. Both
tests passed. The 2,387 unresolved strikes priced from 40% to 60% and
2,278 with positive decision-minute volume were inconclusive. None
of the four subsets passed in the earlier panel. Its 29 active
unresolved lines had a Brier change of +.000795.

On the 367 recent signals, assuming immediate access to every initial
ask produced a hypothetical net of +$21.09. At one minute, losing
181 signals with insufficient volume cost $13.41 and losing 69 with
worse prices cost $8.64. Losing 61 missing quotes added $0.01 and
price improvements added $0.40, leaving −$0.55. For the 24 earlier
signals, +$5.40 under immediate access fell to −$0.18 after eight
missing quotes, five worse prices and nine volume rejections. These
figures explain the simulation. Only the [individual trades](../halftape/README.md)
can establish whether anyone transacted on the chosen side.

## Reproduction

Use the research Python environment and Node from the repository root
with the W3, W338–352, W353 and W383 caches present. Run
`sh research/replication/replay.sh` to check the full offline chain,
or pass `sports` or `prices` to rerun one part. The sports path includes
the [live model export](../halftime/README.md) in a scratch directory
and the [Minutes lab](../workload/README.md). The price path checks
original raw-response hashes and compares both seasons' reports.
The [source acquisition](archive.py) uses the historical market
endpoint. The offline script never fetches missing data or issues a
forecast into the live journal.
