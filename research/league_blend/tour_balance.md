# Tennis confidence and the two players’ combined record

## Decision rule

Follow the [tennis confidence benchmark](tour_activity.md) against
[v42](v42.csv). Develop on 2025 ATP and WTA matches and fix one
calculation before evaluating 2026. Require strictly lower match-weighted
half Brier and natural log loss on the tours combined, once starting
fresh in 2026 and once carrying history from 2025. Both seasons have
appeared in earlier trials. Keep the calculation fixed after evaluation.

Start scoring after two earlier results including a win. Withhold all
results on the forecast UTC date. Preserve every favorite including
ties, draw estimates, Quick, Adaptive, rating updates, first appearances,
non-neutral forecasts and other sports. Report each tour and resample
whole calendar weeks with paired forecasts. Repeat with a three-day
reporting delay. Also exclude retirements from scoring only as a
separate check.

## Calculation

For each player use the preceding 365 days, including day 365. Use
the date played even if the result arrives late. Count a draw in
matches played. A player with no matches in that window has a zero
record.

```text
record = (wins − losses) / (matches + 4)
balance = record of player one + record of player two
change = clip(0.10 × balance, −0.15, +0.15) × clip(z / 0.30, −1, +1)
```

Here z is the final v42 log odds of player one winning given a
decisive result. Add the change to z and divide the probability
remaining after draws using the revised odds. Positive combined
records increase confidence in the favorite and negative records
decrease it. The change can remove at most half the gap to even odds.

Apply only to neutral matches between players with an earlier result
in the available history. Skip draw chances at or above one third and
player win probabilities within 1e-15 of one another.

## Development

In 2025 we compared records against common opponents, repeated
matchups, earlier opponents’ results and confidence based on the
two players’ win records. We tried different weights and ways to
reduce the adjustment near even odds. Doubling the chosen weight
raised ATP log loss in the first half of the year. At 0.10 both
losses fell in [all six comparisons](tour_balance_development.csv)
covering each tour before July, from July with history and from
July with a fresh start.

Across all 5,865 matches in 2025, half Brier fell from 0.2236684
to 0.2234122 and log loss from 0.6376431 to 0.6370601. Both raising
and lowering confidence helped. Selection on these matches makes
the results optimistic.

## 2026 evaluation

**Adopt the fixed rule in experimental Blend v43.** Both probability
losses fell in the two required pooled comparisons. No favorite
changed. Accuracy stayed at 63.26% with a restart and 64.93% with
continuous history. The changes are small and all pooled weekly
intervals include zero.

The [paired scores](tour_balance.csv) show stronger results for
ATP. With a restart, WTA errors rose on both measures. With continuous
history, WTA half Brier fell but log loss rose slightly. Delaying
results by three days preserved the pooled gains. The replays cover
many of the same matches and should be interpreted separately.

| Delay | History | Tour | Matches | Changed | Half Brier, v42 → v43 | Log loss, v42 → v43 |
|---|---|---|---:|---:|---:|---:|
| 1 day | Restart | ATP | 2,808 | 2,393 | 0.2266794 → 0.2265143 | 0.6447159 → 0.6443353 |
| 1 day | Restart | WTA | 2,702 | 2,286 | 0.2179732 → 0.2181079 | 0.6237489 → 0.6240897 |
| 1 day | Restart | Both | 5,510 | 4,679 | 0.2224100 → 0.2223920 | 0.6344341 → 0.6344073 |
| 1 day | Continuous | ATP | 2,810 | 2,648 | 0.2197860 → 0.2197426 | 0.6300184 → 0.6299015 |
| 1 day | Continuous | WTA | 2,705 | 2,549 | 0.2123681 → 0.2123428 | 0.6112459 → 0.6112532 |
| 1 day | Continuous | Both | 5,515 | 5,197 | 0.2161477 → 0.2161132 | 0.6208109 → 0.6207549 |
| 3 days | Restart | ATP | 2,798 | 2,317 | 0.2271767 → 0.2270099 | 0.6458395 → 0.6454310 |
| 3 days | Restart | WTA | 2,686 | 2,179 | 0.2198119 → 0.2198831 | 0.6278690 → 0.6280712 |
| 3 days | Restart | Both | 5,484 | 4,496 | 0.2235695 → 0.2235192 | 0.6370378 → 0.6369284 |
| 3 days | Continuous | ATP | 2,810 | 2,633 | 0.2196160 → 0.2195133 | 0.6293026 → 0.6290193 |
| 3 days | Continuous | WTA | 2,705 | 2,512 | 0.2144677 → 0.2143943 | 0.6156983 → 0.6155756 |
| 3 days | Continuous | Both | 5,515 | 5,145 | 0.2170909 → 0.2170025 | 0.6226300 → 0.6224254 |

### Where the improvement came from

Lowering confidence accounted for the pooled gains on the next-day
schedule. Raising confidence made both losses worse. In particular,
the 3,181 favorites given higher probabilities with continuous
history won less often than v42 already expected. Retain both parts
of the fixed rule. Choosing only the decreases after seeing these
results would require a fresh evaluation.

| History | Change | Matches | Favorite chance, v42 → v43 | Favorites won | Half Brier change | Log loss change |
|---|---|---:|---:|---:|---:|---:|
| Restart | Higher | 2,897 | 65.98% → 66.65% | 65.27% | +0.000033 | +0.000091 |
| Restart | Lower | 1,782 | 61.14% → 60.71% | 61.17% | −0.000109 | −0.000231 |
| Continuous | Higher | 3,181 | 68.81% → 69.40% | 67.71% | +0.000087 | +0.000249 |
| Continuous | Lower | 2,016 | 63.17% → 62.77% | 59.72% | −0.000232 | −0.000545 |

Excluding the 140 retirements from scoring in each replay left the
pooled gains intact. The model still learned from these results.

| Delay | History | Matches | Half Brier, v42 → v43 | Log loss, v42 → v43 |
|---|---|---:|---:|---:|
| 1 day | Restart | 5,370 | 0.2206720 → 0.2206364 | 0.6305482 → 0.6304725 |
| 1 day | Continuous | 5,375 | 0.2139546 → 0.2139023 | 0.6157124 → 0.6156043 |
| 3 days | Restart | 5,344 | 0.2219105 → 0.2218497 | 0.6333527 → 0.6332154 |
| 3 days | Continuous | 5,375 | 0.2148675 → 0.2147672 | 0.6174481 → 0.6172098 |

### Uncertainty

We resampled Monday–Sunday weeks 20,000 times, keeping both tours
and both models together. These paired 95% intervals describe v43
minus v42. Negative changes favor v43. Repeated use of these
seasons limits what we can infer about future tournaments.

| Delay | History | Weeks | Half Brier difference | Log loss difference |
|---|---|---:|---:|---:|
| 1 day | Restart | 49 | −0.000207 to +0.000176 | −0.000459 to +0.000425 |
| 1 day | Continuous | 49 | −0.000228 to +0.000168 | −0.000537 to +0.000447 |
| 3 days | Restart | 48 | −0.000228 to +0.000141 | −0.000516 to +0.000332 |
| 3 days | Continuous | 49 | −0.000272 to +0.000107 | −0.000663 to +0.000284 |

## Wider checks and reproduction

Only tennis changed in the [eight-sport replay](v43.csv). Every
favorite stayed the same across all eight sports. These totals
include the same tennis matches as the next-day comparison.

| History | Games | Half Brier, v42 → v43 | Log loss, v42 → v43 |
|---|---:|---:|---:|
| Restart | 33,720 | 0.2492435 → 0.2492406 | 0.7601414 → 0.7601370 |
| Continuous | 34,043 | 0.2457959 → 0.2457903 | 0.7521307 → 0.7521216 |

Use the [local inputs](sports.md#reproduce) and [tennis data](../universal/tennis.md).
The [independent trial](tour_balance.py) saves dated outcomes for
each player and checks the implementation on each forecast within
1e-12. The control must reproduce the [previous tennis scores](tour_activity.csv).
The [433-season archive](archive.md) excludes tennis.

```sh
python -m research.league_blend.tour_balance --development --check
python -m research.league_blend.tour_balance --check
python -m research.league_blend.sports --version v43 --check --workers 4
python -m research.league_blend.archive --version v43 --check --workers 4
```
