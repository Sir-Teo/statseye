# Tennis confidence after repeated breaks

## Decision rule

Use the [tennis confidence benchmark](tour_balance.md) against v45.
The tennis forecasts are unchanged since v43. Require lower game-weighted
half Brier and natural log loss across ATP and WTA together in 2026,
both starting fresh and with 2025 history. Preserve every favorite,
including ties, both input forecasts, draws, rating updates, first
appearances, non-neutral forecasts and other sports.

Score after two earlier results including a win. Withhold the whole UTC
match date. Report each tour, paired intervals resampling whole weeks, a
three-day delay in releasing scores and a separate comparison excluding
retirements from scoring. The [earlier trial](tour_starts.md) informed
this one. Its 2026 results were already known when we chose to test a
confidence adjustment. The evaluation is retrospective. Fix one rule
before running the comparison and do not tune on the results.

## Fixed calculation

Keep the [same return rate](tour_starts.md#fixed-calculation). A player
returns if there are no matches for that player in the four preceding
calendar days. Count debuts as returns in the historical data. Every
match on a date uses the same earlier results. For each player count
returns over the preceding 90 days, including day 90, and divide by the
number of matches in that window plus two. The gap before a match can
extend beyond the window. Count by date played even for delayed results.

For a neutral match between players with prior results, let R1 and R2
be these rates, N the shorter career match count in the available
history and z the final v45 log odds of the first player winning
conditional on a decisive outcome.

    limit = min(0.15, |z| / 2)
    change = clip(0.30 × (R1 − R2) × 40 / (40 + N), −limit, limit)

Add the change to z, keeping the draw estimate fixed. Use the same
limit near even odds as the [earlier break adjustment](tour_breaks.md).
It allows at most half the distance to even odds to be removed. Skip
draw probabilities of one third or higher and win probabilities
within 1e-15 of each other. There are no new fitted coefficients.

## Development

Applying the smooth taper from the earlier break study to the original
0.75 rule improved the pooled 2025 scores but increased both losses
on early ATP matches and ATP matches after a July restart. Before
scoring 2026, we compared that taper with directly limiting the change
to half the distance to even odds. We checked multipliers of 0.05,
0.15, 0.25, 0.30, 0.40, 0.50, 0.60 and 0.75 with each limit.
Only 0.05 passed all six views with the smooth taper. The direct
limit passed at every tested multiplier through 0.40. The largest
of those values barely improved early ATP log loss. We chose 0.30,
between 0.25 and 0.40, and kept the original dates, counts, smoothing
and history weight.

Across 5,865 matches in 2025, half Brier fell from 0.2234122 to
0.2231927 and log loss from 0.6370601 to 0.6366067. The [six
views](tour_frequency_development.csv) cover each tour before July
and from July with and without the first half of the season. They
overlap and informed the choice of rule.

## 2026 evaluation

**Adopt the fixed rule in experimental Blend v46.** Both probability
scores improved on each tour under both histories. Every favorite
stayed the same. The [paired scores](tour_frequency.csv) use the same
matches for each model. Accuracy shares credit among tied favorites.

| History | Matches | Half Brier, v45 → v46 | Log loss, v45 → v46 | Accuracy |
| --- | ---: | ---: | ---: | ---: |
| Restart | 5,510 | 0.2223920 → 0.2220311 | 0.6344073 → 0.6336356 | 63.26% |
| Carry 2025 | 5,515 | 0.2161132 → 0.2158265 | 0.6207549 → 0.6200565 | 64.93% |

The paired 95% intervals for v46 minus v45 resample 49 calendar
weeks together across both tours. Lower values favor v46.

| History | Half Brier change | Log loss change |
| --- | ---: | ---: |
| Restart | −0.000629 to −0.000095 | −0.001372 to −0.000179 |
| Carry 2025 | −0.000497 to −0.000085 | −0.001199 to −0.000224 |
| Restart, three-day delay | −0.000594 to −0.000013 | −0.001289 to +0.000006 |
| Carry 2025, three-day delay | −0.000538 to −0.000057 | −0.001246 to −0.000144 |

With a restart, the favorite's probability fell in 3,266 matches and
rose in 1,228. With 2025 history, it fell in 3,335 and rose in 1,613.
Both groups improved on both losses in each replay. Overconfidence
remains, especially with history. In the 4,948 matches that changed
with history, favorites won 64.71% against an average forecast of
67.00%, down from 67.09%.

Delaying results three days still lowered both losses on both tours.
The interval for pooled restart log loss then includes zero. Excluding
retirements from scoring alone also preserved the gains. With a restart
on 5,370 completed matches, half Brier fell from 0.2206364 to 0.2203032
and log loss from 0.6304725 to 0.6297869. With history on 5,375 matches
the figures were 0.2139023 to 0.2136374 and 0.6156043 to 0.6149769.

The [first 60 days and the rest of the season](tour_frequency_timing.csv)
use the same cutoffs as the [winner trial](tour_starts_timing.csv).
Both losses fell in each period with next-day results. With a restart,
most of the gain came later. Half Brier fell by 0.000025 in the first
60 days and 0.000452 afterward. With a restart and a three-day delay,
log loss rose from 0.666922 to 0.666934 on the first 1,147 matches.
It fell from 0.628996 to 0.628180 on the remaining 4,337 matches.

Across the [eight sports](v46.csv), only tennis changed. Half Brier
fell from 0.2492320 to 0.2491730 over 33,720 games with restarts and
from 0.2457853 to 0.2457389 over 34,043 with continuous history.
Log loss fell from 0.7601101 to 0.7599840 and from 0.7521035 to
0.7519903 respectively. The [433-season archive](archive.md) excludes
tennis.

The intervals describe these weeks. They do not account for previous
experiments on the same seasons. Missing results can look like breaks,
and a future schedule could produce different results.

## Reproduction

Use the [local tennis inputs](../universal/tennis.md) and [benchmark setup](sports.md#reproduce).
The checks compare the implementation to a separate calculation on
each fixture, then verify the saved scores. The [eight-sport scores](v46.csv)
use [v44](v44.csv) for the v45 named-sport control because v45 changed
Other only.

```sh
python -c 'from research.league_blend.tour_frequency import sensitivity; sensitivity()'
python -m research.league_blend.tour_frequency --development --check --workers 4
python -m research.league_blend.tour_frequency --check --workers 4
python -c 'from research.league_blend.tour_frequency import timing; timing()'
python -m research.league_blend.sports --version v46 --check --workers 5
python -m research.league_blend.sports --version v46 --generic --check --workers 5
```
