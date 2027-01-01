# Tennis confidence after expected and unexpected wins

## Decision rule

Use the [tennis confidence benchmark](tour_field.md) with [v33](v33.csv)
as the control. Develop on the 2025 ATP and WTA matches. Freeze one
rule for 2026. Require lower match-weighted half Brier and log loss
on the pooled tours both with a season restart and with history from
2025. Preserve every favorite, including ties, along with Quick,
Adaptive, draw probabilities, first appearances, non-neutral forecasts,
other sports and existing learning. Keep v33 if any requirement fails.

Score after at least two earlier results including a decisive match.
Withhold the entire UTC date. Report each tour, paired resampling by
calendar week and a three-day delay in learning scores as diagnostics.
These historical seasons have been used before. Do not retune on them.

## Fixed calculation

For each player, count all completed matches in the previous 14 days,
including day 14 and crossing seasons if history allows. For wins only,
sum the player's v33 win probability minus their opponent's probability
immediately before that date. Use zero during warmup. Divide by the
match count plus two to temper short records. Keep using the original
forecast for this calculation so the adjustment never feeds itself.

For neutral tennis matches between returning players with a draw chance
below one third, take 0.40 times the difference between the two records.
Cap it at ±0.15 and multiply by the smaller of one and the absolute
v33 log odds of a decisive win divided by 0.30. Add the result to
those log odds. The adjustment shrinks to zero at a tie and can move
the odds at most halfway toward reversing a pick.

## Development

We compared updates to former opponents' ratings, their subsequent
activity, repeat meetings and probabilities before wins and losses
over windows from two weeks to a year. Updating opponent ratings after
the meeting hurt the 2025 scores. Recent wins as a favorite and wins
as an underdog gave different signals. A win as a favorite adds to
the record and an upset subtracts from it. A win in an even matchup
contributes zero. We tried different weights and offsets. Changing
close picks gave mixed results, so we kept the existing confidence
limits. With no offset both tours improved in each half of 2025 on
half Brier. Exploring many rules can inflate development gains.

Of 5,865 development matches, 4,007 changed. Pooled half Brier fell
from 0.225134 to 0.224777 and log loss from 0.640889 to 0.640084.
The favorite won 64.89% of affected matches. Mean probability for
those favorites rose from 63.48% to 63.99%.

## 2026 decision

**Keep v33.** With continuous history, half Brier barely fell and
log loss rose. Both scores improved on the ATP tour and worsened on
the WTA tour under that history. No favorite changed in any replay.

| History | Tour | Matches | Affected | Half Brier, v33 → trial | Log loss, v33 → trial |
|---|---|---:|---:|---:|---:|
| Restart | ATP | 2,808 | 1,987 | 0.227417 → 0.227262 | 0.646280 → 0.645978 |
| Restart | WTA | 2,702 | 1,880 | 0.218684 → 0.218678 | 0.625723 → 0.625571 |
| Restart | Both | 5,510 | 3,867 | 0.223135 → 0.223053 | 0.636199 → 0.635971 |
| Continuous | ATP | 2,810 | 2,090 | 0.219791 → 0.219727 | 0.629790 → 0.629748 |
| Continuous | WTA | 2,705 | 2,002 | 0.212926 → 0.212989 | 0.612564 → 0.612644 |
| Continuous | Both | 5,515 | 4,092 | 0.216424 → 0.216423 | 0.621341 → 0.621359 |

The effect depended on how much history Blend already had. With
continuous history, the trial raised confidence in 2,929 favorites
who won 67.70% of the time. Their mean predicted chance rose from
68.29% to 69.31%. Log loss rose by 0.000168 in these matches.
Reducing confidence in the other 1,163 affected matches improved
log loss by 0.000339, too little to offset the increase across the
larger group. With restarts, both groups improved on both scores.
These groups were examined after scoring.

We sampled 49 calendar weeks with replacement 20,000 times, keeping
each pair of forecasts and both tours together. All 95% intervals
for trial minus v33 included zero. For half Brier they ran from
−0.000293 to +0.000139 with restarts and −0.000262 to +0.000264 with
continuous history. For log loss they ran from −0.000762 to +0.000321
and −0.000645 to +0.000682 respectively. The histories overlap.

Releasing results three days later raised both pooled losses under
both histories. With restarts, half Brier rose from 0.224223 to
0.224270 and log loss from 0.638685 to 0.638776 in 5,484 matches.
With continuous history, half Brier rose from 0.217664 to 0.217680
and log loss from 0.624089 to 0.624153 in 5,515 matches. The delayed
replay reconstructs the earlier odds in match-date order as results
are released.

## Reproduction

Use the [pinned tour scores](../universal/tennis.md). The
[replay](tour_wins.py) checks the control against the
[previous tennis comparison](tour_losses.csv), verifies the limits
on every forecast and reproduces the [scores and decision](tour_wins.csv).

```sh
python -m research.league_blend.tour_wins --development --workers 2
python -m research.league_blend.tour_wins --check --workers 4
```
