# Other wins by recent tennis opponents

## Decision rule

Use the [tennis winner benchmark](tour_runs.md) against v54, whose
tennis forecasts match [v51](tour_exits.md). Use ATP and WTA in 2025
for development. Freeze the calculation before scoring 2026. Require
lower match-weighted half Brier and natural log loss and at least
as many correct picks across the two tours together, separately for
a season restart and for continuous history from 2025. Divide credit
among joint favorites. Keep the rule fixed after evaluation.

Withhold the entire UTC date. Score once two earlier results including
a win are available. Preserve Quick, Adaptive, ratings, draw probabilities,
first appearances, non-neutral games and other sports. Report the first
60 days separately, a three-day reporting delay, scores excluding
retirements and paired intervals resampling weeks. These seasons have
informed earlier decisions, so this is retrospective evidence.

## Fixed calculation

A recent opponent might have faced an unusually strong field or
been playing particularly well. Check whether that opponent also
won on a different date around the meeting. As in the [run length
study](tour_runs.md), link consecutive appearances with gaps of four
days or less. The resulting runs can span tournaments.

For each player, take every match in the preceding 60 calendar days,
including day 60. Give each meeting one credit if the opponent won on
any other date in the same run as that meeting. A win can precede the
60-day window or follow the meeting. Only use results already reported
before the forecast date. Never count a win on the meeting date itself.
Count rematches separately. All results count toward appearances and
the denominator.

Divide total credits by two plus the number of recent matches. Let H
and A be these rates for the first and second players. Let N be the
smaller of their two match counts over all available history. In a
neutral match between returning players add the following to the first
player's log odds of winning given a decisive result.

    0.15 × (H − A) × 20 / (20 + N)

## Development

We compared players' own best runs with opponents' wins before,
after and on either side of a meeting. We tried counts and indicators,
losses alone and all matches, windows of 60, 90, 180 and 365 days,
and different weights with and without a discount for experience.
We chose the rule above for consistency across starts and season
halves. These overlapping comparisons favor the selected rule.

In the [2025 replay](tour_advancement_development.csv) half Brier fell
from 0.222408 to 0.222213 and log loss from 0.634880 to 0.634469 on
5,865 matches. Of 68 changed picks, 37 were correct. The gain was five
on ATP and one on WTA. Starting fresh in March, May, July or September
gained 18, eight, 13 and two picks respectively across the tours.
With history through June the second half gained five picks but the
two losses barely improved overall and rose slightly on WTA.

## 2026 decision

**Keep v54.** The [fixed trial](tour_advancement.csv) lost correct
picks on each tour in both histories. Both probability losses fell on
each tour with a restart and rose on each tour with continuous history.
The two replays overlap and their results must be read separately.

| History | Matches | Half Brier, v54 → trial | Log loss, v54 → trial | Accuracy, v54 → trial | Net correct |
| --- | ---: | ---: | ---: | ---: | ---: |
| Restart | 5,510 | 0.221175 → 0.221084 | 0.631772 → 0.631616 | 63.40% → 63.31% | −5 |
| Carry 2025 | 5,515 | 0.215576 → 0.215640 | 0.619646 → 0.619880 | 65.40% → 65.22% | −10 |

With a restart the trial got 34 of 73 changed picks right, losing
one pick on ATP and four on WTA. With history it got 23 of 56 right,
losing seven on ATP and three on WTA.

A smaller positive weight cannot pass the continuous-history log loss
test on these matches. At weight zero the derivative of mean log loss
was +0.00018068 for scaling the log odds adjustment and +0.00017848
for mixing the two forecasts directly. With fixed draw probabilities
log loss is convex along each path, so it increases for every positive
weight up to the tested value. The restart derivatives were negative.
This rules out a simple change of weight without further fitting.

### Timing and uncertainty

The [timing comparison](tour_advancement_timing.csv) shows that the
restart lost seven picks in the first 60 days and recovered two later.
With history the trial lost three early and seven later. Both losses
rose in the later period with history, even though by then all meetings
in the 60-day window came from 2026. The underlying forecasts and
experience counts still reflect 2025.

With a three-day reporting delay the restart lost six picks. With
history the trial gained nine, but both probability losses still rose.
Excluding retirements only from next-day scoring preserved the direction
of both losses. On 5,370 restart matches half Brier fell from 0.219436
to 0.219290 and log loss from 0.627889 to 0.627583. On 5,375 matches
with history they rose from 0.213354 to 0.213381 and 0.614448 to 0.614571.

Resampling 49 Monday–Sunday weeks 20,000 times, keeping both tours and
forecasts together, gave the following paired 95% intervals for trial
minus v54. All include zero. The data do not establish a reliable
difference in future performance.

| History | Half Brier change | Log loss change | Accuracy change, percentage points |
| --- | ---: | ---: | ---: |
| Restart | −0.000256 to +0.000082 | −0.000556 to +0.000267 | −0.413 to +0.239 |
| Carry 2025 | −0.000065 to +0.000197 | −0.000091 to +0.000568 | −0.381 to +0.040 |

## Reproduction

Use the [local tennis inputs](../universal/tennis.md) and
[benchmark setup](sports.md#reproduce). The [study](tour_advancement.py)
checks the [earlier control scores](tour_exits.csv), reports paired
intervals and slopes and verifies the saved comparisons.

```sh
python -m research.league_blend.tour_advancement --development --check
python -m research.league_blend.tour_advancement --check
```
