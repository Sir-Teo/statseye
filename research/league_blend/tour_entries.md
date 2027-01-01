# Tennis match counts since a break, including losses

## Decision rule

Use the [tennis winner benchmark](tour_runs.md) against v50. The
most recent tennis change was [v48](tour_follow.md). Develop on 2025
ATP and WTA results, including fresh starts in March, May, July and
September. Test one fixed rule in 2026 with a season restart and
separately with history from 2025. Require lower match-weighted half
Brier and natural log loss and at least as many correct picks across
both tours together under each history. Share credit for tied favorites.
These seasons informed earlier studies. Keep the rule fixed after
evaluation.

Forecast the full UTC date before learning its results. Score after
at least two earlier results including a decisive outcome. Preserve
Quick, Adaptive, draw chances, learning, first appearances, non-neutral
fixtures and other sports. Report each tour, paired resampling of
whole weeks, a three-day delay in reporting results, scores excluding
retirements, the first 60 days and the rest of the year.

## Fixed rule

Use the [v47 match counts](tour_runs.md#fixed-calculation). A run starts
at zero on a debut or after a gap of more than four calendar days.
Otherwise it continues with all earlier matches since the break. Every
match on one date uses the same pre-date counts. Count all matches
on that date for later forecasts. Use original match dates even when
results arrive late.

For each match record +1 for the player whose opponent had played
more matches in their run, −1 for the other player and zero for both
on equal counts. Record both sides regardless of the result, including
a draw. For each player, sum the values over the previous 365 days
including day 365 and divide by the number of matches in that window
plus two. In a neutral match between returning players, add 0.25 times
the difference between the two values, capped at ±0.15, to the first
player's final log odds of a decisive win. Preserve the draw chance.

This adds to the existing win-only adjustment. A shorter run could
indicate that a player entered later in an event. These dates cannot
identify a bye, a qualifying round or an event boundary.

## Development

We compared matches early and late in a run, differences of one or
more appearances, the timing of breaks and the previous match result.
We looked at wins alone, losses alone and all appearances over 30, 90
and 365 days. Combining all appearances gave more consistent gains in
correct picks than counting losses alone. We compared weights from
0.10 through 0.40 and chose the same 0.25 as the win-only adjustment.

In the [2025 replay](tour_entries_development.csv), half Brier fell
from 0.222580 to 0.222368 and log loss from 0.635272 to 0.634826 over
5,865 matches. The trial got 95 of 172 changed picks right, gaining
12 correct picks on ATP and six on WTA. Pooled gains from starting
fresh in March, May, July and September were 27, 12, nine and five
picks. Both losses fell on each tour for each of these starts. With
the first half of 2025 retained, the second half lost four picks
across the tours and both losses rose on WTA. These comparisons
overlap and informed selection, so the apparent gains may be optimistic.

## 2026 decision

**Keep v50.** With a restart, both probability scores improved on
both tours, but the trial lost 15 correct picks. Carrying 2025
forward, both losses rose on each tour and the trial lost 11 picks.
With a restart the trial got 67 of 149 changed picks right. With
history it got 56 of 123 right.

| Tour | History | Games | Half Brier, v50 → trial | Log loss, v50 → trial | Net correct |
|---|---|---:|---:|---:|---:|
| ATP | Restart | 2,808 | 0.225622 → 0.225184 | 0.642373 → 0.641622 | −4 |
| WTA | Restart | 2,702 | 0.217071 → 0.216764 | 0.621809 → 0.621064 | −11 |
| Both | Restart | 5,510 | 0.221429 → 0.221055 | 0.632289 → 0.631541 | −15 |
| ATP | Carry 2025 | 2,810 | 0.219249 → 0.219269 | 0.628796 → 0.629057 | −8 |
| WTA | Carry 2025 | 2,705 | 0.211861 → 0.211868 | 0.610266 → 0.610417 | −3 |
| Both | Carry 2025 | 5,515 | 0.215626 → 0.215639 | 0.619707 → 0.619914 | −11 |

The two replays overlap. In 20,000 paired resamples of 49 weeks across
the tours, the 95% intervals for trial minus v50 half Brier were
−0.000703 to −0.000027 with a restart and −0.000223 to +0.000250
with 2025 history. For log loss they were −0.001521 to +0.000065
and −0.000395 to +0.000831. For accuracy in percentage points they
were −0.725 to +0.180 and −0.625 to +0.235. These intervals describe
the observed weeks and omit selection across trials.

The [timing comparison](tour_entries_timing.csv) shows that nine of
the 15 lost picks with restarts came in the first 60 days. With history,
ten of the 11 losses came later. On the [three-day delay](tour_entries.csv)
the trial lost four picks with restarts and broke even with history.
Continuous log loss still rose. Excluding retirements from scoring
preserved the restart gains in both losses. On the 5,375 completed
matches with history, half Brier barely moved from 0.2134198 to
0.2134195 and log loss rose from 0.614563 to 0.614709.

## Reproduce

Use the [local tennis inputs](../universal/tennis.md) and
[benchmark setup](sports.md#reproduce). The replay checks the
[paired scores](tour_entries.csv) against v48 and the previous
tennis trial.

```sh
python -m research.league_blend.tour_entries --development --check
python -m research.league_blend.tour_entries --check
```
