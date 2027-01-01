# Earlier tennis dates ranked by the players who were active

## Decision rule

Use [v44](v44.csv) and the [tennis winner benchmark](tour_losses.md).
Develop on 2025 ATP and WTA scores. Freeze one rule before the 2026
replay, then leave it unchanged. Require lower match-weighted half
Brier and natural log loss across ATP and WTA combined with a season
restart and separately with history from 2025. Require no loss of
correct picks in either pooled history. Share credit among tied
favorites. The [previous trial](tour_dates.md) informed this study.
These historical games have been used repeatedly.

Withhold the entire UTC date and start scoring after at least two
results including a win. Preserve Quick, Adaptive, draw chances,
rating updates, first appearances, non-neutral matches and all other
sports. Report each tour, paired weekly intervals, a three-day delay
in reporting and a separate check excluding retirements from scoring.
Compare the first 60 calendar days with the rest of 2026.

## Calculation

At the start of each completed match date, find the players who
played in the preceding 60 days and whose existing tennis Elo is
positive. Use the 32 highest ratings, omitting any tied group that
would cross the limit. This uses the model's own results and dates.
It has no access to published rankings, tournament or seeding data.

For each match, count the fraction of appearances in the date's
other matches by players in this group. A date with just one match
contributes zero. As in the earlier trial, credit that fraction to
each participant who did not play in the preceding four days,
including first appearances. Count each appearance separately.
Only learn these values after all matches on the date are forecast.

For each returning player sum credits from the previous 60 days and
divide by three plus the number of credits. Include days four and 60
in the corresponding windows. Use the date played, even when scores
are reported later. Let R1 and R2 be these rates and N the smaller
number of previous results for the two players across the available
history. For a neutral match between returning players, add the
following to player one's v44 log odds of winning given a decisive
result.

    clip(1.5 × (R1 − R2) × 40 / (40 + N), −0.15, 0.15)

The schedule receives half its initial weight when both players have
at least 40 results and the less experienced has exactly 40.

## Development

The [earlier trial](tour_dates.md) used a fixed Elo threshold. As
ratings spread, more players can reach the threshold. We compared
percentiles and groups of 16, 32 and 64 players, several activity
windows, smooth weights by rank, and smaller changes as the shorter
player history grows. The group of 32 and the 40-match discount
gave similar mean absolute changes in the second half of 2025 with
or without the first half as history. We chose the multiplier of 1.5
because it also improved picks over the full season on both tours.
These choices favor the development scores.

In the [2025 replay](tour_rank_development.csv), half Brier fell from
0.223412 to 0.222768 and log loss from 0.637060 to 0.635638 across
5,865 games. The trial gained 17 correct picks on ATP and 13 on WTA.
Both probability scores also improved on each tour before July and
from July with and without earlier history.

We checked five overlapping start dates. Both losses fell on each
tour for each start. Changes in pick accuracy depended more on the
tour and start date. The full season includes its opening matches
played in December 2024.

| 2025 history | Matches | ATP net correct | WTA net correct | Combined |
|---|---:|---:|---:|---:|
| Full season | 5,865 | +17 | +13 | +30 |
| From March | 4,640 | +3 | +28 | +31 |
| From May | 3,588 | +14 | −12 | +2 |
| From July | 2,279 | −3 | +3 | 0 |
| From September | 1,122 | +7.5 | −0.5 | +7 |

## 2026 decision

**Keep v44.** With a restart the trial lost three correct picks
despite improving both probability scores. With continuous history
it gained nine correct picks but raised both losses. The [paired
scores](tour_rank.csv) use next-day reporting unless marked delayed.
Negative loss changes and positive pick changes favor the trial.

| History | Tour | Matches | Half Brier change | Log loss change | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| Restart | ATP | 2,808 | −0.000419 | −0.000690 | 93 | +12.5 |
| Restart | WTA | 2,702 | −0.000202 | −0.000483 | 95 | −15.5 |
| Restart | Both | 5,510 | −0.000313 | −0.000589 | 188 | −3 |
| Continuous | ATP | 2,810 | +0.000025 | +0.000360 | 57 | +9 |
| Continuous | WTA | 2,705 | +0.000208 | +0.000591 | 52 | 0 |
| Continuous | Both | 5,515 | +0.000115 | +0.000473 | 109 | +9 |
| Restart, delayed | Both | 5,484 | −0.000393 | −0.000757 | 209 | +6 |
| Continuous, delayed | Both | 5,515 | +0.000016 | +0.000276 | 115 | +29 |

The delayed replay required three calendar days before learning a
score. With next-day reports, excluding retirements from scoring alone
preserved the direction of the loss changes. In 5,370 completed games
with a restart, half Brier fell from 0.220636 to 0.220238. In 5,375
with continuous history it rose from 0.213902 to 0.213950.

We resampled 49 calendar weeks 20,000 times with both tours and both
forecasts together. The next-day 95% intervals for half Brier changes
were −0.000792 to +0.000202 with restarts and −0.000320 to +0.000575
with continuous history. The corresponding log loss intervals were
−0.001695 to +0.000598 and −0.000557 to +0.001569. All next-day
accuracy intervals for the pooled comparisons included zero.

## Sensitivity to history

In the [first 60 days](tour_rank_timing.csv) both losses fell under
both histories. In the remaining 4,337 games, log loss fell by
0.000361 with a restart and rose by 0.000789 with continuous history.
The larger shifts under continuous history in the [previous
study](tour_dates_timing.csv) disappeared. The following figures
use the same later games and next-day reporting.

| Calculation | Mean absolute shift, restart | Continuous | At cap, restart | Continuous |
|---|---:|---:|---:|---:|
| Fixed Elo threshold | 0.0755 | 0.0972 | 928 | 1,736 |
| Relative ranking and discount | 0.0548 | 0.0473 | 342 | 209 |

The changed scale did not resolve the reversal in probability quality.
For continuous history, the initial slope of log loss was positive
both for averaging probabilities (+0.0000815) and for scaling the
final shift (+0.0001004). Log loss is convex along either path on
these games, so a smaller positive fraction of the final adjustment
would still raise that loss. This argument applies after clipping.

## Reproduction

Use the [pinned scores](sports.md#reproduce) and [tennis inputs](../universal/tennis.md).
The [trial](tour_rank.py) uses the [same replay](tour_dates.py) as the
fixed threshold. The checks verify saved results, including both
expected failed comparisons. The 433-season archive excludes tennis.

```sh
python -m research.league_blend.tour_rank --development --check --workers 8
python -m research.league_blend.tour_rank --check --workers 8
```
