# Tennis schedules and the strength of other players on earlier dates

## Decision rule

Use [v44](v44.csv) and the [tennis winner benchmark](tour_losses.md).
Develop on 2025 ATP and WTA results. Freeze one rule before evaluating
2026, starting fresh and separately with history from 2025. Require
strictly lower match-weighted half Brier and natural log loss across
the two tours combined under each history. Also require no net loss
of correct picks in either pooled history. Split credit between tied
favorites. Keep the calculation fixed after evaluation. Both seasons
have appeared in earlier studies.

Withhold every match played on the current UTC date. Start scoring
after two prior results including a win. Preserve Quick, Adaptive,
draw chances, rating updates, first appearances, non-neutral matches
and other sports. Report each tour, resample calendar weeks in pairs
and repeat with a three-day reporting delay. Also exclude retirements
from scoring only as a separate check.

## Calculation

At the start of each earlier match date use the existing tennis Elo
ratings to count player appearances rated at least 0.60 on the
model's log odds scale. New players start at zero. For each match
exclude both of its own appearances. Divide the remaining count
above the threshold by the number of remaining appearances. Use zero
if there were no other matches. Every appearance counts, including a
second match by a player on that date.

Credit that fraction to each participant who had no match in the
previous four days, including first appearances. Record these values
only when the whole date is learned. In the preceding 60 days, sum a
player's credited fractions and divide by the number of credits plus
three. Include days four and 60 in their respective windows. Use
original match dates across seasons, even for delayed scores.

For a neutral match between returning players, add twice the difference
between their averages, clipped to ±0.15, to the first player's log
odds of winning conditional on a decisive result. The adjustment favors
players who came back on dates with more highly rated competitors in
other matches. Players competing on a date can be at different events.
The model sees no draw sheets, seeding, ranking or tournament labels.

## Development

We compared earlier dates by number of matches, player activity,
experience, win records and strength before play. We compared all
matches with the first matches after a break. We tried activity
cutoffs of two to five days, lookbacks from ten days to a year,
several rating thresholds, average ratings, different amounts of
shrinkage and changes with and without the player's own match in
the count. The selected rule uses the same four-day cutoff as
[the activity adjustment](tour_activity.md). The 60-day lookback
and 0.60 threshold helped both probability scores in all six
development comparisons. We tried several weights and caps. This
selection makes the development scores optimistic.

In the [2025 replay](tour_dates_development.csv), half Brier fell
from 0.223412 to 0.222920 and log loss fell from 0.637060 to
0.635925 across 5,865 games. The trial gained eight correct picks
on ATP and 11 on WTA. Both probability losses fell and correct
picks rose on each tour before July and from July with either
history. The July restart reuses games from the full season.

## 2026 decision

**Keep v44.** With a restart, both probability losses fell but the
trial lost six correct picks. With continuous history it gained 11
correct picks but raised both losses. The [paired scores](tour_dates.csv)
use next-day reporting unless marked delayed. Negative loss changes
and positive pick changes favor the trial.

| History | Tour | Matches | Half Brier change | Log loss change | Picks changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| Restart | ATP | 2,808 | −0.000302 | −0.000481 | 106 | +10 |
| Restart | WTA | 2,702 | −0.000292 | −0.000689 | 98 | −16 |
| Restart | Both | 5,510 | −0.000297 | −0.000583 | 204 | −6 |
| Continuous | ATP | 2,810 | +0.000264 | +0.001073 | 111 | +13 |
| Continuous | WTA | 2,705 | +0.000332 | +0.000909 | 120 | −2 |
| Continuous | Both | 5,515 | +0.000298 | +0.000993 | 231 | +11 |
| Restart, delayed | Both | 5,484 | −0.000434 | −0.000874 | 242 | +3.5 |
| Continuous, delayed | Both | 5,515 | +0.000249 | +0.000909 | 274 | +24 |

The delayed replay required three calendar days before scores were
available. Excluding retirements from scoring alone also left the
direction of both loss changes intact. With next-day results the
5,370 completed matches with restarts improved from 0.220636 to
0.220272 on half Brier. In the 5,375 completed matches with continuous
history it rose from 0.213902 to 0.214112.

We resampled 49 whole weeks 20,000 times for the next-day replays,
keeping both tours and both forecasts together. The paired 95%
intervals for the change in half Brier were −0.000902 to +0.000316
with restarts and −0.000516 to +0.001165 with continuous history.
The corresponding log loss intervals were −0.001955 to +0.000816
and −0.000915 to +0.003052. The accuracy intervals also include
zero. The two histories cover many of the same games.

## When the histories differed

In a [follow-up breakdown](tour_dates_timing.csv), both losses fell
in the first 60 calendar days under both histories. Over the next
4,337 matches, half Brier fell by 0.000361 with a restart and rose
by 0.000519 with continuous history. The six lost picks and 11 gained
picks also came from this later period.

In those later games the shift reached the 0.15 limit 928 times
with a restart and 1,736 times with continuous history. The 60-day
window no longer included any 2025 matches, but prior results could
still affect the ratings used to classify players and the original
forecast. This comparison cannot isolate which effect mattered.
A fixed threshold can split a different fraction of a tour as the
rating history grows. We did not adjust it after scoring.

## Reproduction

Use the [local inputs](sports.md#reproduce) and [tennis data](../universal/tennis.md).
The [replay](tour_dates.py) checks the previous tennis results, the
time breakdown and both expected failures. The main [433-season
archive](archive.md) excludes tennis.

```sh
python -m research.league_blend.tour_dates --development --check
python -m research.league_blend.tour_dates --check --workers 8
```
