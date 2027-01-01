# Tennis confidence and opponents’ match counts before losses

## Decision rule

Use the [tennis confidence benchmark](tour_frequency.md) against
v50, whose tennis setting dates to [v48](tour_follow.md). The
[trial that included every result](tour_entries.md) had already
lost correct picks on these evaluation games. It also raised both
probability losses with prior history. This separate confidence
test therefore reuses known evaluation seasons.

Develop on 2025 ATP and WTA matches. Freeze one rule for the 2026
comparison. Require lower match-weighted half Brier and natural log
loss across both tours together with a restart and separately with
2025 history. Preserve every favorite including ties, Quick, Adaptive,
draw estimates, learning, first appearances, non-neutral fixtures
and other sports.

Withhold each complete UTC date and score after at least two earlier
results including a win. Report each tour, resample whole weeks in
pairs, check a three-day reporting delay and score separately without
retirements. Compare the first 60 days to the rest of the year.

## Fixed calculation

Use [v47's run counts](tour_runs.md#fixed-calculation) at the start
of each match date. Reset on a debut or a gap exceeding four days.
Count every match, including draws. For each loss record +1 if the
opponent had played more matches since the last break, −1 for fewer
and zero for equal numbers. Sum the values for losses in the previous
365 days including day 365. Divide by the loss count in that window
plus two. Use original match dates across seasons even with delayed
results.

Let H and A be these values in fixture order, N the smaller lifetime
match count in the available history and z the final v50 log odds of
a decisive win for the first player. Use the same multiplier as the
win-only rule and [v46's history discount and cap](tour_frequency.md).

    limit = min(0.15, |z| / 2)
    change = clip(0.25 × (H − A) × 40 / (40 + N), −limit, limit)

Add the change to z for neutral matches between returning players.
Skip draw estimates at or above one third and win probabilities
within 1e-15 of each other. This adjustment can change confidence
without reversing a favorite. Run lengths alone cannot tell us why
a player entered an event later.

## Development

The preceding study compared run lengths before wins, losses and
all results over 30, 90 and 365 days. The existing model already
uses the 365-day win comparison. Here we tested the corresponding
loss comparison, retaining the earlier multiplier and reducing its
influence when both players have long records. The choice of a
confidence adjustment drew on the preceding trial's 2026 results.
We did not search for a new multiplier in this comparison.

In the [2025 replay](tour_exits_development.csv), half Brier fell
from 0.222580 to 0.222408 and log loss from 0.635272 to 0.634880 in
5,865 matches. Both losses fell for each tour across the full season
and with fresh starts in March, May, July and September. Retaining
the first half of the season produced mixed second-half results.
Both losses fell on ATP but rose on WTA. All favorites stayed the
same. These overlapping comparisons cannot establish performance
on new matches.

## 2026 decision

**Adopt the adjustment in experimental Blend v51.** Both probability
scores fell on the pooled tours under each history. With a restart,
both tours improved. With 2025 history, the smaller pooled improvement
came from WTA and both losses rose slightly on ATP. In all comparisons
the favorite stayed the same. Accuracy across ATP and WTA remained
63.40% with a restart and 65.40% with history.

| Tour | History | Matches | Half Brier, v50 → v51 | Log loss, v50 → v51 | Adjusted |
|---|---|---:|---:|---:|---:|
| ATP | Restart | 2,808 | 0.225622 → 0.225396 | 0.642373 → 0.642026 | 2,150 |
| WTA | Restart | 2,702 | 0.217071 → 0.216789 | 0.621809 → 0.621115 | 1,991 |
| Both | Restart | 5,510 | 0.221429 → 0.221175 | 0.632289 → 0.631772 | 4,141 |
| ATP | Carry 2025 | 2,810 | 0.219249 → 0.219302 | 0.628796 → 0.629006 | 2,552 |
| WTA | Carry 2025 | 2,705 | 0.211861 → 0.211705 | 0.610266 → 0.609923 | 2,423 |
| Both | Carry 2025 | 5,515 | 0.215626 → 0.215576 | 0.619707 → 0.619646 | 4,975 |

The [paired scores](tour_exits.csv) cover overlapping matches. We
resampled 49 calendar weeks in pairs 20,000 times with both tours
together. The delayed restart covered 48 weeks. These 95% intervals
are for the change from v50 to v51. Negative values favor v51.

| History | Half Brier change | Log loss change |
|---|---:|---:|
| Restart | −0.000443 to −0.000045 | −0.000962 to −0.000024 |
| Carry 2025 | −0.000188 to +0.000086 | −0.000422 to +0.000282 |
| Restart, three-day delay | −0.000472 to −0.000092 | −0.001026 to −0.000132 |
| Carry 2025, three-day delay | −0.000195 to +0.000091 | −0.000445 to +0.000294 |

Both intervals for continuous history include zero. These intervals
describe the observed weeks. Repeated study of the same matches,
including the earlier winner trial, limits the evidence for a future
improvement.

## Additional checks

* After a three-day reporting delay, both pooled scores fell under
  each history. ATP again lost ground with 2025 history.
* The [first 60 days](tour_exits_timing.csv) improved on both scores
  in all four comparisons. Later on, log loss with 2025 history rose
  from 0.619963 to 0.619972 under next-day reporting and from
  0.622191 to 0.622216 with the longer delay.
* Excluding retirements from scoring only, half Brier fell from
  0.219690 to 0.219436 on 5,370 matches with a restart and from
  0.213420 to 0.213354 on 5,375 matches with history. Log loss also
  fell under each history, including with delayed reporting.
* In the [eight-sport replay](v51.csv), only tennis changed. Over
  33,720 games with restarts, half Brier fell from 0.2490746 to
  0.2490332 and log loss from 0.7597640 to 0.7596795. With continuous
  history over 34,043 games, half Brier fell from 0.2457064 to
  0.2456983 and log loss from 0.7519338 to 0.7519239. The
  [433-season archive](archive.md) excludes tennis.

## Reproduce

Use the [local tennis inputs](../universal/tennis.md) and
[benchmark setup](sports.md#reproduce). The [trial](tour_exits.py)
counts losses with the [separate run history](tour_runs.py).
The [implementation](../../src/statseye/league_blend.py) uses
comparisons already stored for earlier meetings. The checks compare
each forecast within 1e-12 and reconcile the control with the
[previous tennis scores](tour_follow.csv).

```sh
python -m research.league_blend.tour_exits --development --check --workers 3
python -m research.league_blend.tour_exits --check --workers 3
python -m research.league_blend.sports --version v51 --check --workers 3
python -m research.league_blend.sports --version v51 --generic --check --workers 3
python -m research.league_blend.archive --version v51 --check --workers 5
```
