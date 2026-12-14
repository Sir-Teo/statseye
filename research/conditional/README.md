# W178–191 · Recovering missing player statistics and team scores

December 14, 2026 · [Reusable API](../../docs/conditioning.md) · [Offline replay](replay.sh)

**Best use so far is filling a missing combined statistic.** In 1,640
NBA appearances with no usable points + rebounds + assists (PRA)
quote, adding related player distributions reduced ranked probability
score by 2.07% versus the sports-only W24 prior. The improvement
over simpler alternatives is uncertain. No strategy passed the
delayed paper execution criteria.

## W185–186 and W189–190 · Which missing forecasts improved?

[Design](validation.md) · [Distribution results](distribution.json) ·
[Sum design](aggregate.md) · [Sum results](aggregate.json)

We started with all 9,987 candidate player-games in the partial
2026–27 sample. We estimated a distribution for each of five counts
and scored all 7,328 positive-minute appearances in 341 games.
Players with no qualifying quotes kept their original distribution.
At 14 minutes before scheduled tip, 4,516 appearances had some
market context. There were 18,834 player-stat pairs with a usable
quote and 3,746 more with only related quotes.

Ranked probability score (RPS) adds squared errors across every
cumulative threshold. Lower is better. We averaged the relative
change for each statistic with equal weight. These are changes in
loss, not percentage points of prediction accuracy.

| Sample | Change vs W24 | Game interval | Week interval |
| --- | ---: | ---: | ---: |
| All appearances, all quotes | −0.766% | [−1.031%, −0.507%] | [−0.951%, −0.570%] |
| Missing own quote, other quotes available | −0.636% | [−1.201%, −0.071%] | [−0.967%, −0.127%] |
| Missing own quote at T−30 | −0.507% | [−0.935%, −0.087%] | [−1.074%, −0.021%] |
| Missing own quote, fresh evidence only | −0.547% | [−0.936%, −0.146%] | [−0.950%, −0.150%] |
| Missing own quote excluding PRA | −0.352% | [−0.959%, +0.257%] | [−0.699%, +0.126%] |

The last row is a follow-up after seeing the result. Missing points
(113), assists (913) and PRA (1,640) improved on average. Rebounds
(307) and made threes (773) worsened. Mean exact-count log loss
improved by 0.00576 on missing statistics and by 0.00576 across all
appearances. The cohorts differ across timestamps and freshness rules.

### Can we add the components instead?

Withhold PRA price, age and width from every component update.
Map each component's prior survival curve using a location and
scale update. The mixture groups players' possible outcomes into
six points rank bins, then convolves rebounds and assists within
each bin using [released W72 dependence estimates](../joint/README.md).
The sum preserves each component's marginal and its expected total.
The comparison groups all mass at 159 or higher into the last bin.

| Missing PRA forecast | RPS | Exact log loss |
| --- | ---: | ---: |
| W24 sports only | 4.15492 | 3.38884 |
| Direct update from other stats | 4.08139 | 3.37149 |
| Independent sum | 4.07821 | 3.37864 |
| Sum with dependence | 4.06871 | 3.36815 |

The mixture's RPS change versus W24 was −0.08621 with adjusted
intervals [−0.14216, −0.03171] by game and [−0.11758, −0.03839]
by week. Against the independent sum it was −0.00950 and both
intervals included zero. Hiding PRA on all 4,516 appearances with
other context yielded RPS 4.33804 versus 4.41123 for W24. This
second sample includes the first.

## W187–188 · Does the same update transfer?

[Transfer design](sports.md) · [Results by sport and league](sports.json)

We applied the same probability update to team score distributions
using the [W20 splits and archived inputs](../universal/README.md).
Each league learns scoring rates and team attack and defense from
results released 12 hours after scheduled start. A separate scenario
adds archived spread and total information for the NBA and NFL or
normalized home-win and over-2.5 probabilities for five soccer
leagues. **The line timestamps are unverified.** These are retrospective
comparisons with no executable price or T−30 market claim.

| Team score RPS | Games | History | Margin or win only | Total only | Both | Direct conversion |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| NBA | 2,460 | 6.716 | 6.594 | 6.519 | 6.395 | 6.384 |
| NFL | 1,359 | 5.367 | 5.252 | 5.255 | 5.137 | 5.130 |
| Soccer | 5,256 | 0.6293 | 0.6181 | 0.6163 | 0.6018 | 0.5988 |

Both inputs improved on score history across all sports and both
scoring rules. Direct conversion split total and expected margin
for US sports and solved independent Poisson rates for soccer.
It had the lowest average loss everywhere. Only soccer clearly
separated it from the two-input update. Keep direct conversion
as a benchmark wherever complete information permits it.

## W178–184 · How close can we get to a hidden one-cent market?

[Design](plan.md) · [Reconstruction](forecast.json) · [Conditional scores](score.json) ·
[Payout](market.json) · [Execution](execution.json) · [Movement](movement.json) ·
[Earlier quotes](transfer.json) · [Adaptive weights](adaptive.json)

The [W167 panel](../lateprops/README.md) has 84,855 NBA contracts.
Each snapshot retains context up to five cents wide and two minutes
old. A one-sided update clears an earlier quote. The comparison uses
one-cent targets. Target selection is fixed before hiding evidence,
so it still reveals that the target was quoted tightly.

At T−14, 19,902 targets were for modeled players who appeared.
The sports-only Brier score was 0.198425. With other thresholds of
the same statistic it fell to 0.196345. Using all other thresholds
and statistics gave 0.196019, versus 0.195887 for the actual midpoint.
The mean absolute difference from the hidden midpoint fell from
4.35¢ to 1.86¢. We checked 119,766 estimates by recomputing each
from retained inputs alone. The full distribution experiment separately
changed excluded observations and precision in 20,096 player-stat groups.

At T−30 on 1,225 prior-season decisions, the fixed 10% blend scored
0.242309 payout MSE versus 0.242615 midpoint and 0.242296 for the
same blend with W24 alone. That sample has only one strike per stat
and no PRA. On 21,116 recent T−30 decisions, the respective scores
were 0.187543, 0.187583 and 0.187474.

For the adaptive blend we update the weight only after the latest
of tip plus 12 hours, settlement and metadata update. Predictions
sharing a cutoff use identical released history. We repeated with
48 hours extra delay and changed later outcomes to verify that earlier
forecasts were unaffected. W184 adaptive results include fractional
payouts and fall back to midpoint without a sports prior.

| Minutes before tip | Decisions | Midpoint MSE | Adaptive MSE | Extra 48h delay |
| ---: | ---: | ---: | ---: | ---: |
| 14 | 20,839 | 0.194684 | 0.194602 | 0.194602 |
| 12 | 21,070 | 0.195558 | 0.195423 | 0.195417 |
| 10 | 19,963 | 0.194437 | 0.194352 | 0.194364 |

The intervals for the adaptive improvement included zero at each
lead. Of 157 adaptive signals at T−14, just 10 met the price and volume
conditions after one minute. Net simulated totals were +$0.39,
−$1.24 and −$1.34 at one, three and five minutes. In the separate
five-minute midpoint forecast, the full T−14 model produced zero
signals meeting the fee and one-cent hurdle.

## W191 · Could we act on the combined-stat forecast?

[Follow-up design](payout.md) · [Settlement and delay results](payout.json)

The mixture scored 0.220909 Brier versus 0.221947 midpoint on
1,629 T−14 tight PRA lines conditional on participation. The following
payout comparison retains nonparticipants. Each signal assumes one
unit, a one-cent hurdle after modeled entry fees, an ask at or below
the original limit and at least one unit traded in the delayed minute.
Each delay is a separate simulation. Bars cannot establish actual fills.

| Lead | Decisions | Midpoint MSE | Mixture MSE | Signals | Net 1 min | Net 3 min | Net 5 min |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 14 | 1,634 | 0.221203 | 0.220184 | 219 | +$0.92 | +$3.61 | −$0.43 |
| 12 | 1,680 | 0.222320 | 0.222151 | 239 | −$0.17 | −$1.97 | +$0.17 |
| 10 | 1,562 | 0.215445 | 0.215644 | 234 | −$1.23 | −$1.91 | −$0.30 |

The T−14 payout MSE change was −0.001019, with intervals
[−0.002755, +0.000645] by game and [−0.003354, +0.000263] by week.
Only 13, 16 and 11 signals met the respective delayed checks.
Keep these forecasts in research.

## Limits and reproduction

All improvements are historical development results. We reused the
same games across experiments. Intervals use 20,000 paired resamples
of games and UTC weeks separately, with Bonferroni adjustment within
the declared comparison family. Neither accounts for the full research
history. The recent NBA sample has only eight weeks. What is missing
from a market can depend on the player and the game. The next test
should freeze the three component forecasts, independent sum, mixture
and a direct update before collecting new receipt-timed games. Grade
naturally absent and intentionally hidden PRA separately.

From the repository root, restore the [W167–177 panel and upstream
artifacts](../lateprops/README.md), [W72 ranks](../joint/README.md),
[W3 archive](../prior/README.md) and [W20–24 data](../universal/README.md).
The configured research environment includes SciPy and DuckDB.
The script runs offline on CPU and compares each JSON report with
its saved copy. It writes under `.data/conditional` and leaves the live
ledgers alone.

```sh
source .data/arena-env/bin/activate
bash research/conditional/replay.sh
python -m pytest -q research/test_conditional.py
.venv/bin/python -m pytest -q tests/test_conditioning.py
```
