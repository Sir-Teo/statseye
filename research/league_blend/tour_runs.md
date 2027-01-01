# Tennis wins and matches since a break

## Decision rule

Use the [tennis winner benchmark](tour_starts.md) against
[v46](v46.csv). Develop on ATP and WTA in 2025, freeze one rule and
then evaluate on 2026 with and without earlier history. Require lower
match-weighted half Brier and natural log loss and at least as many
correct picks across both tours together in each history. Share credit
among tied favorites. Both seasons have informed earlier research.
Keep the rule fixed after scoring the evaluation season.

Withhold the entire UTC date. Score after two earlier results including
a win. Preserve Quick, Adaptive, draws, first appearances, non-neutral
forecasts, learned ratings and all other sports. Report both tours,
paired intervals resampling whole weeks across tours, a three-day
delay in reporting results, scores without retirements, and the
first 60 days separately from the remaining matches.

## Fixed calculation

On each match date, count each player's earlier matches since the
last break. Start at zero on a debut or when the previous match was
more than four calendar days ago. Otherwise count all matches back to
the most recent gap exceeding four days. Use one count before the
whole date and include every match on that date in future counts.
Use match dates even when scores are released late.

For each win give the winner +1 if the opponent had played more
matches in their current run, −1 if the opponent had played fewer
and zero if equal. Draws and losses contribute to the match counts
but earn no credits. For each player sum credits from the preceding
365 days including day 365 and divide by wins in that window plus
two. Let H and A be those averages for the first and second players.

For a neutral match between returning players add the following
to the first player's log odds of winning given a decisive outcome.

    clip(0.25 × (H − A), −0.15, 0.15)

The counts can reflect when players enter events, rest or missing
reports. They use no tournament, round or ranking information.
A four-day gap does not necessarily identify a tournament boundary.

## Development search

We compared opponents' earlier ratings, win records, experience,
inactivity and matches since a break, separating wins from losses
and checking all results together. We tried 14, 45, 90, 180 and 365
days of history, differences in counts and indicators for which
player had played more. The direction of the difference mattered
more consistently than its size. We checked several weights up to
0.50. The signed comparison on wins at 0.25 lowered both losses on
both tours before and after July and gained picks overall from each
of five starting dates. These overlapping comparisons informed the
choice, so their gains are optimistic.

The first exploratory comparison of different start dates used only
the calendar month. That retained December 2024 matches assigned to
the 2025 season even after a midseason reset. The [published
development replay](tour_runs_development.csv) compares full dates.
Before evaluating 2026 we corrected the exploratory calculation and
verified the same rule, loss changes and pick counts against the
replay. Only the full-season history includes those December matches.

With a full 2025 season, the trial improved half Brier from 0.223193
to 0.222697 and log loss from 0.636607 to 0.635560 on 5,865 matches.
It switched 221 favorites, gaining five correct picks on ATP and
breaking even on WTA. Across both tours, starting fresh in March,
May, July or September gained 25, 15, one and 17 picks respectively.
Carrying the first half into July lost seven picks in the second
half. Each of the 15 reported rows improved on both losses.

## 2026 decision

**Adopt the rule in experimental Blend v47.** Half Brier and log loss
fell on each tour with both histories. The [paired comparison](tour_runs.csv)
gained eight correct picks with a restart and 26 with 2025 history.
The two replays cover largely the same matches. Their gains cannot
be added.

| History | Matches | Half Brier, v46 → v47 | Log loss, v46 → v47 | Accuracy, v46 → v47 |
| --- | ---: | ---: | ---: | ---: |
| Restart | 5,510 | 0.222031 → 0.221523 | 0.633636 → 0.632493 | 63.26% → 63.40% |
| Carry 2025 | 5,515 | 0.215826 → 0.215691 | 0.620057 → 0.619841 | 64.93% → 65.40% |

With a restart, ATP lost two picks and WTA gained ten. The 188
changed favorites included 98 correct for v47 and 90 for v46.
With history, ATP gained 11 and WTA gained 15. Of 154 changed
favorites, v47 got 90 right and v46 got 64 right.

Among the 5,510 common fixtures, 32 changed favorites in both
histories and contributed ten extra correct picks to each replay.
The 156 that changed only on a restart cost two picks. The 122 that
changed only with history gained 16. No pick changed on the five
additional matches scored with 2025 history.

The other seven sports in the [eight-sport comparison](v47.csv)
kept identical forecasts. Over all 33,720 matches with restarts,
half Brier fell from 0.2491730 to 0.2490899 and log loss from
0.7599840 to 0.7597973. With continuous history on 34,043 matches
the figures were 0.2457389 to 0.2457169 and 0.7519903 to 0.7519554.

### Uncertainty and timing

We resampled whole Monday–Sunday weeks 20,000 times, keeping both
tours and both forecasts together. These paired 95% intervals show
v47 minus v46. The restart intervals exclude zero for both losses
but include zero for accuracy. With 2025 history the accuracy
interval excludes zero and both loss intervals include zero.

| History | Half Brier change | Log loss change | Accuracy change, percentage points |
| --- | ---: | ---: | ---: |
| Restart | −0.000879 to −0.000143 | −0.001978 to −0.000308 | −0.280 to +0.564 |
| Carry 2025 | −0.000422 to +0.000144 | −0.000889 to +0.000457 | +0.057 to +0.873 |

As an additional check after evaluation, we left out one calendar
week at a time from scoring, keeping the forecasts fixed. Both losses
still fell in every comparison. The gain in correct picks ranged from
three to 12 with a restart and 22 to 30 with history. This checks
whether any single week accounted for the gain.

The [first 60 days and the rest of the year](tour_runs_timing.csv)
tell different stories. With a restart, the rule gained 14 picks
early and lost six later. Both losses fell in both periods. With
history, the rule gained four picks early and 22 later. Both losses
fell early but rose slightly over the remaining 4,337 matches.
Half Brier rose from 0.215981 to 0.215995 and log loss from
0.619826 to 0.619928 in that later period.

Delaying results three calendar days improved both losses on both
tours relative to v46 with the same delay. The gains were eight
correct picks with a restart and 34 with history. Excluding
retirements from scoring alone, next-day half Brier fell from
0.220303 to 0.219793 on 5,370 matches with a restart and from
0.213637 to 0.213503 on 5,375 matches with history. Log loss fell
from 0.629787 to 0.628635 and from 0.614977 to 0.614740 respectively.

The intervals describe the available weeks. They do not account for
the many earlier studies on these seasons. An independent season
would give stronger evidence of future performance.

## Reproduction

Use the [local tennis inputs](../universal/tennis.md) and
[benchmark setup](sports.md#reproduce). The [study](tour_runs.py)
compares the implementation against a separate tally for every
fixture, checks the saved [v46 scores](tour_frequency.csv) and
reports each tour, timing window and delay. The [eight-sport
replay](v47.csv) checks for any changes outside tennis.

```sh
python -m research.league_blend.tour_runs --development --check --workers 6
python -m research.league_blend.tour_runs --check --workers 6
python -c 'from research.league_blend.tour_starts import diagnose; from research.league_blend.sports import VERSIONS; diagnose(VERSIONS["v47"])'
python -m research.league_blend.sports --version v47 --check --workers 4
python -m research.league_blend.sports --version v47 --generic --check --workers 4
```
