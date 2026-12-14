# W338–352 · Updating forecasts at halftime

December 14, 2026 · [NBA player explorer](explorer.html) · [Shared Python API](../../docs/remainder.md) · [Study plan](plan.md) · [Models and evaluation rules](method.md)

**Halftime information improved the NBA probability estimates on tight
markets in each of eight weeks.** The improvement was small. The
one-minute paper test lost money after fees and every delay's net
interval included zero. Keep the three live forecasts unchanged.

## What the sports model learned

We estimated distributions over final counts, including overtime. We
fit 48 trees per statistic and feature set on 21,370 player appearances
in 1,110 games from 2025–26. The groups defined by the trees stayed
fixed. Every Monday UTC we updated their remaining-count distributions
using only games released by then. We assumed final results arrived
12 hours after scheduled tip. Moving feedback another 48 hours later
left the main gain almost unchanged.

The 2026–27 sample covers 448 players and 6,637 appearances in 338
games through December 10. Ranked probability score (RPS) sums squared
errors across all cumulative count probabilities. Lower is better.
Half rate adds the first-half count to half the pregame rate, allowing
random variation. Role adds estimated minutes, rotations, fouls,
attempts, other counts and game context to a model of remaining production.

| Statistic | Pregame RPS | Half rate RPS | Role RPS | Half rate absolute error | Role absolute error |
|---|---:|---:|---:|---:|---:|
| Points | 3.1722 | 2.2341 | 2.1714 | 3.207 | 3.173 |
| Rebounds | 1.2999 | .8843 | .8703 | 1.301 | 1.280 |
| Assists | .9173 | .5921 | .5841 | .916 | .900 |
| Made threes | .6094 | .3808 | .3784 | .626 | .620 |
| Points + rebounds + assists | 4.1011 | 2.9177 | 2.8160 | 4.149 | 4.070 |

Averaging relative changes equally over statistics, role reduced RPS
by **1.97%** versus half rate. The simultaneous 95% intervals for the
reduction were 1.51–2.43% by game and 1.28–2.55% by week. The early
four weeks improved 2.48% and the last four improved 1.39%. Mean log
loss fell by .04954. RPS improved 5.11% over conditioning the pregame
law on half the exposure. Adding attempts and related stats to the
minutes and game model improved RPS by only .006%, an inconclusive
difference. See [all forecasts and comparisons](sports.json).

[W350](opportunity.md) separately predicted remaining minutes.
Mean absolute error fell from 3.335 minutes repeating the first half
or 3.292 using half the pregame projection to 3.125 with all inputs.
Among learned models the largest gain came from rotation information
(3.536 to 3.226), then game context (3.133). Adding foul count saved
only .008 minutes with an inconclusive game interval. The [results](opportunity.json)
include nonreturns and a low-minutes probability on a quarter-minute grid.

## Prices and execution

The [archive](archive.json) covers 84,855 player thresholds in 1,037
batches of historical one-minute candles. We matched 77,153 to 4,514
player appearances and verified pregame probabilities and final
stat indicators against the [earlier contract panel](../lateprops/README.md).
There were 50,080 simultaneous two-sided prices. The primary sample
was 13,697 lines at most one cent wide in 332 games and 3,417 player
appearances. Official payout differed from the final stat indicator
on 13 tight lines. We scored payouts and separately repeated with
stat indicators. Each line receives equal weight in the [primary test](market.json).

| Tight lines | Brier | Log loss |
|---|---:|---:|
| Midpoint | .141372 | .431889 |
| Move 25% toward role, capped at 8 cents | **.140874** | **.430177** |
| Move 100% toward role, capped at 8 cents | .141657 | .432022 |
| Independent role model | .141942 | .432712 |

For the quarter revision the paired Brier difference was −.000498,
with intervals [−.000884, −.000127] by game and [−.000787, −.000175]
by week. Log loss changed by −.001712 with both intervals below zero.
For all two-sided quotes Brier fell from .141296 to .139337. The full
revision improved that broader sample but failed on tight prices.

[Further checks](increment.md) used the same data. The quarter revision
improved Brier by .000869 on 2,299 lines with at least one contract
of volume during the decision minute and .000423 on the rest. Weighting
player appearances equally gave .000571. Selecting only the line
nearest a 50% midpoint per player and game gave .000368. Dropping
the most influential game left .000452. The role revision beat equal
shrinkage toward 50% or pregame. It could not clearly beat an equally
weighted revision toward the simple half-rate forecast or the minutes
model. [Detailed comparisons](increment.json) include later midpoints.
Both losses passed both interval checks at one minute. Evidence was
mixed at three and five minutes, conditional on surviving tight quotes.

### What could have been traded?

The paper test required at least one cent of predicted surplus after
the quoted ask and a rounded one-contract fee. We kept the highest
predicted surplus per player and game before checking later availability.
A delayed match required the same side and ticker, an ask no worse
than the original limit, at least one unit of volume that minute and
a time strictly before the first reported third-quarter play.

| Delay | Quarter signals | Matches | Gross | Fees | Net | Game interval for net | Full revision net |
|---|---:|---:|---:|---:|---:|---:|---:|
| 1 minute | 367 | 56 | $0.49 | $1.04 | −$0.55 | [−$9.33, $8.72] | −$10.30 |
| 3 minutes | 367 | 36 | $4.99 | $0.66 | $4.33 | [−$2.32, $12.22] | −$9.94 |
| 5 minutes | 367 | 38 | $2.12 | $0.71 | $1.41 | [−$5.60, $8.80] | −$1.53 |

These are overlapping alternatives. Never sum rows. We simulated the
W170 fee of 7% of price times one minus price, rounding total cost up
to the cent. The [execution report](execution.json) also checks every
signal, original limits, adverse prices, removing the best game and
week intervals. Aggregate candle volume cannot establish order size,
queue position or a fill at the close. Neither revision cleared the
economic criteria.

## What transferred to the NFL?

[W351 protocol](football.md) · [Season scores and intervals](football.json) · [Source archive](../field/README.md)

We reused the same count replay and tree settings with separate NFL
fits. We learned partitions on 2010–2019 and tested 1,887 games from
2020 through December 10, 2026. Each team contributed one forecast
per statistic. The control includes both teams' first-half counts
and home indicator. Context adds lead, absolute margin and total points.

| Team count | Control RPS | Context RPS | Reduction | Control log loss | Context log loss |
|---|---:|---:|---:|---:|---:|
| Rushing attempts | 2.9763 | 2.8145 | 5.44% | 3.0788 | 3.0293 |
| Completed passes | 2.3937 | 2.2127 | 7.56% | 2.8544 | 2.7823 |
| Sacks taken | .6353 | .6222 | 2.05% | 1.4646 | 1.4484 |

All three improved both scores in 2020–22 and 2023–26 and passed both
interval checks. The labels count nflverse play flags for the team
with possession, including overtime. Official box score conventions
may differ. In one training game, 2011_13_DET_NO, second-quarter
flags reappeared after the third quarter began. We kept the archive
order and assigned every play from the first third-quarter row on to
the remainder. The test verifies this exception is confined to that game.

## Timing, uncertainty and known limitations

* The [NBA source archive](../realtime/README.md) contains 1,584 games.
  We used the first whole minute strictly after the latest source time
  through the second-quarter end plus five seconds, then waited two
  more minutes. We required a visible break and a cutoff 30–150 minutes
  after scheduled tip. Three of 355 current games failed the clock check
  and 14 others lacked pregame coverage. See [cutoffs](cuts.json).
* The [clock audit](clockcheck.json) flagged 23 implausible times across
  seasons. Two entered the earlier W312 primary sample. Excluding them
  erased its sole positive one-minute quarter-revision match. The
  [correction](../realtime/README.md#w338-correction-to-the-fourth-quarter-comparison)
  leaves 162 priced decisions and 130 tight ones.
* We used [first-half plays](identity.md) to establish participation and
  infer minutes, including players who never returned. Static name
  lookups use retrospective directories. No final minutes filter or
  score repair. Ten current games had team scoring discrepancies,
  29 player rows had substitution flags, and three rebound and three
  assist counts exceeded final credits. See [coverage](plays.json).
* We changed unreleased labels and confirmed all 3,324 earlier NBA
  forecasts per statistic and 1,888 NFL team rows were unchanged.
  Later predictions moved. We verified the NBA prefix with later
  plays removed. Archived feeds may include revisions with unknown
  receipt times. These historical comparisons remain exploratory.
* We resampled whole games and separately Monday UTC weeks 20,000
  times. Intervals use Bonferroni adjustment within a loss and planned
  family (seven NBA sports, eight price, six execution, nine NFL).
  Eight NBA weeks provide limited evidence. The adjustments do not
  cover all studies performed on these archives.

## Reproduce and inspect

From the repository root with the existing research environment and
local caches for W12, W24, W168, W310, W316, W323 and W338, run

```sh
source .data/arena-env/bin/activate
sh research/intermission/replay.sh
python -m pytest -q tests/test_remainder.py research/test_intermission.py
```

The script disables network access in the fetchers and compares
generated reports, source hashes and the standalone explorer against
their saved copies. It needs the ignored raw archives and the pinned
numerical environment to reproduce byte hashes. The explorer works
without Python or network access in a browser supporting DecompressionStream.
It rounds probabilities for display and includes final results locally.
The reveal button is for practice, with no blinding guarantee.

The separate [W352 recorder](receipts.md) uses the [11-game schedule](../realtime/trial.json).
It requests play summaries and points markets from 45 to 100 minutes
after each scheduled tip, December 14 from 7:45 to 11:40 p.m. Eastern
overall. It requires this Mac to be awake and online. A local process
writes under `.data/intermission/20261214` and audits after the last
window. Run `python -m research.intermission.receipts audit` to check
recorded coverage. It only measures receipt delays, revisions and
quote availability. It never places orders.


Run the full suites separately because some files share module names.

```sh
STATSEYE_NBA_CACHE="$PWD/.data/nba" python -m pytest -q tests
python -m pytest -q research
```
