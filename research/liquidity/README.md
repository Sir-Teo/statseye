# What can we predict before the game?

The strongest finding is about **recorded quote availability**. Recent
activity helps predict whether a historical minute bar shows a matching
ask. The [local receipt audit](../retention/README.md) found many matches
without a candle. The spread advantage weakened when conditioning on
visible books or continuing quotes through absent bars.
The evidence for improved settlement predictions or profitable execution
is much weaker. All studies here reuse historical information. The
[separate forward pilot](../price_trial/README.md) preserves its original
model and grading rule.

## Five-minute prices and final outcomes

[W125–127 plan](drift.md) · [Results](drift.json) · [W128 decomposition](books.json) · [W139–140 protocol](tight.md) · [Results](tight.json)

Start with 21,116 one-cent NBA player markets at T−30 over 49 Eastern
dates. Release exact five-minute outcomes at minute six. Fit on earlier
releases only. In W126 we added intercepts, information from neighboring
thresholds, the last five minutes of activity and a smoothed W24 player
projection. Changing later labels left earlier forecasts identical.
Positive numbers below indicate lower mean squared error relative to
carrying forward the current midpoint.

| Evaluation | Questions | Reduction |
|---|---:|---:|
| Exact fifth-minute price | 12,772 | 8.28% |
| Missing as unchanged | 21,116 | 1.87% |
| Later half by date, frozen fit, exact | 8,393 | 7.69% |
| Exact, book still tight | 8,047 | −23.28% |
| Exact, book widened | 4,725 | 13.47% |
| Final payout | 21,116 | 0.016% |

The activity feature uses the trade mean relative to the midpoint
divided by the **full** spread, clipped at half a spread. A unit test
caught a factor of two from the shared half-spread helper. Results here
use the corrected scale. The shift-only baseline already reduced price
error 6.07%. Adding player information to all other features reduced it
a further 0.64% relative to that activity model. Outside the W88 tickers
the incremental 0.35% interval included zero. The final payout comparison
also included zero and changed sign under equal-game weighting.

Future width is unavailable at issue. On the 4,725 wider books the
average YES ask rose 0.34¢ and NO ask rose 1.90¢. The YES midpoint
fell 0.78¢ while **both asks rose on average**. That explains why
a better midpoint forecast may fail to help either buyer.

W139 trained a separate regression only on previously released tight
horizons, issuing it everywhere. Against unchanged it improved error
on the 8,047 tight observations by 0.32% with an adjusted difference
interval spanning zero. The availability classifier used all 21,116
questions, including missing books as failures. Brier fell from .23636
global and .22599 static to .22241 with recent activity. Both adjusted
intervals excluded zero. Altering all future books after the median
cutoff preserved all 10,606 earlier predictions.

## Forecasting whether the limit survives

[W128–131 plan](availability.md) · [Categorical forecasts](availability.json) · [One selection per game](choose.json)

The [hierarchical baseline](../../docs/sequence.md) forecasts absent,
cheaper, same and more expensive. Cheaper or same counts as available.
Static inputs are stat and original ask band. Recent activity adds
quote age, observed minutes, volume and movement. Fit separate streams
for each side and delay. A quote at the limit does not prove a fill.

| Entry delay | YES reduction in match Brier vs static | NO reduction |
|---:|---:|---:|
| 1 minute | 1.25% | 1.67% |
| 3 minutes | 1.35% | 1.72% |
| 5 minutes | 0.69% | 1.26% |

All six adjusted intervals excluded zero. Adding the direction of the
sports forecast worsened all six point estimates. On the older 1,213
preselected props only age was available as an activity feature.
Its advantage over static remained inconclusive. Among 63 games with
a W104 signal, prioritizing the most available quote over initial edge
gave 35 vs 31 one-minute matches, with simulated net −$2.71 vs −$0.19.
All six incremental intervals included zero.

## Handling simultaneous games

[W122–124 plan](sequence.md) · [Scores](sequence.json) · [Simulation](calibration.json) · [W137–138 plan](overlap.md) · [Concurrent scores](overlap.json)

We compared W103 to unchanged and price-only forecasts. W122 grouped
21,116 issues into 222 timestamps and gave missing marks zero gain.
W123's single-stream settlement restriction retained 3,995 questions in
42 blocks. W137 recovered **all 222 blocks** in eight concurrent streams.
None of the running comparisons established a positive average under
these conservative bounds. In a stress test with 30 identical labels
per issue, a false positive lower bound occurred at least once in 46
of 10,000 null seasons with grouping and 8,709 with the independent-row
calculation. This is an extreme dependence example.

W138 reproduced the W108 model's mean losses before computing time-weighted
comparisons on 973 NBA, 5,256 soccer, 2,825 ATP and 2,721 WTA questions.
The 43 missing labels got zero advantage. All eight final intervals
for price and result included zero. These sequential checks on inspected
data exercise the software. They cannot validate retrospective choices.

## Tracking the full cost of a posted bid

[W116–120 plan](plan.md) · [Hurdles](hurdle.json) · [Tape checks](tape.json) · [Entry results](resting.json) · [W136 protocol](exit.md) · [Exit results](exit.json)

Even if every forecast midpoint materialized with the same spread,
none of the four W103 models projected a profitable immediate two-sided
purchase after the assumed taker costs. W126 and W139 also failed.
We therefore tested passive bids separately using public transactions.
The tape covered 67,136 records over 25 minutes. Of 14,019 tickers with
at least one qualifying entry book, 3,300 had reported activity in
minutes two through five. We checked those plus 128 deterministic
inactive controls. All checked minute volumes reconciled, including
18,029 trades strictly after minute one and before minute five. The
10,591 unqueried tickers with no reported activity remain in the
accounting with zero matches. Missing volume cannot prove inactivity.

The primary simulation joins the delayed bid for one contract with 100
ahead. Count opposing trades at the limit after that queue and trades
through it. Exclude both endpoints. Charge 0.0175 times price times
its complement and round total debit up to $0.0001. The taker scenario
uses 0.07 instead. These are assumed costs. There is no direct observation
of queue position, cancellations, order acceptance or our actual fills.

| Rule | Delay | Eligible bids | Simulated fills | Settlement net | Adjusted interval | Whole-cent debit |
|---|---:|---:|---:|---:|---:|---:|
| W103 direction | 1 min | 11,501 | 598 | −$2.85 | [−$39.16, +$33.66] | −$6.48 |
| W103 direction | 3 min | 8,394 | 278 | +$0.44 | [−$24.05, +$24.11] | −$1.22 |
| Move at least 0.1¢ | 1 min | 3,442 | 149 | −$8.34 | [−$26.29, +$7.47] | −$9.27 |
| Move at least 0.1¢ | 3 min | 2,363 | 63 | −$7.02 | [−$19.55, +$4.27] | −$7.41 |
| W24 payout | 1 min | 1,997 | 126 | −$4.06 | [−$17.64, +$8.66] | −$4.82 |
| W24 payout | 3 min | 1,563 | 70 | −$3.72 | [−$13.18, +$5.25] | −$4.14 |

For one-minute W103 bids the mean oriented midpoint change to minute
five was −0.52¢ among 508 fills with a mark and +0.13¢ among eligible
misses with a mark. Choosing the predicted direction improved aggregate
marked value by $3.71 over the opposite direction, yet its own mark was
−$2.14. All four direction-vs-opposite marked comparisons favored the
forecast after adjustment. None of the settlement rules passed.

A second passive order at minute five closed just 113 of those 598
entries by minute 25. Closed pairs lost $0.28 and residual positions
lost $2.17. Across 18 two-leg variants no adjusted lower bound was
positive for net or the gain over holding. W140 repeated the held test
without filtering on future width. At one and three minutes the W126
directions lost $11.90 and $7.28. W139 lost $9.16 and $7.40. These
policies overlap and the simulated dollar totals cannot be added.

## Predicting which entries are risky

[W141–143 protocol](risk.md) · [Results](risk.json)

At each delayed entry, estimate four probabilities from released
observations only. The possibilities are miss, missing fifth-minute
mark after a fill, negative net mark and nonnegative net mark. For each
issue split bids into halves by predicted loss risk conditional on a
marked fill. No future book is used to decide group membership.

| Delay | Lower-risk marked losses | Higher-risk marked losses | Adjusted difference in percentage points |
|---|---:|---:|---:|
| 1 minute | 107/319 (33.5%) | 97/189 (51.3%) | [−27.0, −7.6] |
| 3 minutes | 68/158 (43.0%) | 51/100 (51.0%) | [−23.5, +8.1] |

The one-minute separation persisted with an extra five seconds, but
fell to 75.0% vs 78.9% losses when requiring trades through the limit.
The conditional probability model's Brier score was worse than the
global baseline at both delays. Both one-minute groups lost on marks.
The settlement difference reversed sign between delays and both
intervals spanned zero. The ranking is worth a new test. It is unsafe
to use these probabilities as calibrated risk estimates.

## Moving an availability model between seasons

[W132–135 protocol](transfer.md) · [Earlier](prior.json) · [Recent](current.json) · [W144 protocol](warm.md) · [Season transfer](warm.json)

On the [spread archive](../uncertainty/README.md), start fresh in each
season. Compare recent activity against a model using original price
bands only. For each of the six side and horizon pairs, the adjusted
interval for the change in match Brier excluded zero in each season.

| Sample | One-cent books | Reduction vs static across six comparisons |
|---|---:|---:|
| 2025–26 | 3,291 | 3.59–4.16% |
| 2026–27 partial | 4,829 | 2.01–3.14% |

Starting with the 2025–26 history and updating on each new release
reduced error relative to starting fresh by 1.65–2.43% over the
later sample. Only one of those six adjusted intervals excluded zero.
The descriptive reduction over the first seven dates (834 books)
was 7.42–10.14%. Holding both models fixed at the earlier season
boundary, activity beat static by 2.87–4.01% with all six adjusted
intervals excluding zero. Both samples contributed to earlier experiments.

Choosing the delay with highest predicted availability for the W57
signals had little economic value. The earlier replay matched 215 of
388 vs 229 at one minute and earned +$7.63 vs +$7.56. The later replay
matched 91 of 157 vs 93 at one minute and earned +$5.11 vs +$6.65.
Intervals for both net differences included zero. Every miss receives zero return.

## Reproduce

Run from the repository root with [W103 and W108](../signals/README.md),
[W16](../passive/README.md) and [W59–60](../uncertainty/README.md)
source caches and derived inputs available. The initial public W117
trade retrieval used `STATSEYE_OFFLINE=0 python -m research.liquidity.source`.
Subsequent checks stay offline. Raw responses and per-question
arrays remain local under `.data/liquidity/`.

```sh
source .data/arena-env/bin/activate
research/liquidity/replay.sh
research/price_trial/replay.sh
python -m pytest -q research/test_liquidity.py research/test_price_trial.py tests/test_backoff.py tests/test_sequence.py
```

The liquidity script reproduces and byte-compares 17 reports. The pilot
script validates the historical handoff without starting a live writer.
Intervals use 20,000 paired Eastern date resamples and family adjustments
within each specified experiment, except for the separate sequential
checks and simulations. They do not correct for research across the full
project. Historical clocks approximate availability. The one-slate
receipt trial uses a different timing rule.
