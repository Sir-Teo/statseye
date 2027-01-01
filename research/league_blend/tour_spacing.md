# Tennis forecasts and time between earlier matches

## Decision rule

Compare one rule against [v47](v47.csv) using the [tennis winner
benchmark](tour_runs.md). Develop on 2025 ATP and WTA results,
then keep the rule fixed for 2026. Require strictly lower match-weighted
half Brier and natural log loss and at least as many correct picks
across both tours together with a restart and separately with 2025
history. Split credit among joint favorites. Both seasons have been
used for earlier research. Do not retune after evaluation.

Score after at least two earlier results including a win. Withhold
each UTC date until all forecasts for that date are made. Preserve
Quick, Adaptive, draws, first appearances, non-neutral forecasts,
training and all other sports. Report each tour, paired intervals
resampling whole weeks, a three-day delay in learning results,
scores excluding retirements and the first 60 days separately from
the rest of the year.

## Fixed calculation

For each earlier match, record the days since the player's previous
match date, capped at 30. Record zero on a debut. If a player appears
several times on one date, use the same previous date for each match.
Use match dates even with delayed reporting.

For each player sum these gaps for matches in the previous 365 days,
including day 365. Divide by the match count in that window plus two.
An earlier date outside the window can determine a gap inside it.
The current wait before today's match does not enter this calculation.

For neutral matches between returning players, subtract the second
player's value from the first player's. Multiply by 0.025, clip to
±0.15 and add to the first player's log odds of winning a decisive
match. The calculation favors a player with more widely spaced earlier
matches and can change the pick. The dates alone do not explain why
someone played less often.

## Development

We compared earlier match dates, appearances since a break,
opponents' activity, results after previous matches and gaps before
wins and losses. For the player's own earlier gaps we compared
windows from 14 days to a year, caps from two weeks to a year
and weights from 0.015 to 0.030. Using all appearances with a
30-day cap and a 365-day window reduced both losses in both
halves of 2025 on both tours. The weight of 0.025 gained correct
picks on both tours across the full season.

The [development replay](tour_spacing_development.csv) gained 11
correct picks across 5,865 games. With fresh starts in March, May,
July and September, the changes were +18, +10, +8 and −2. Both
losses fell in all 15 reported rows. These overlapping comparisons
informed the choice and make the gains optimistic.

## Evaluation

**Keep v47.** The [2026 replay](tour_spacing.csv) lost correct
picks on each tour under both histories. Log loss rose with a
restart. With 2025 history both probability losses fell, but
the trial got just 77 of 186 changed picks right against 109
for v47. With a restart it got 64 of 149 right against 85.

| Tour | History | Matches | Half Brier, v47 → trial | Log loss, v47 → trial | Net correct |
|---|---|---:|---:|---:|---:|
| ATP | Restart | 2,808 | 0.225667 → 0.225537 | 0.642480 → 0.642202 | −2 |
| WTA | Restart | 2,702 | 0.217216 → 0.217254 | 0.622115 → 0.622508 | −19 |
| Both | Restart | 5,510 | 0.221523 → 0.221475 | 0.632493 → 0.632544 | −21 |
| ATP | Carry 2025 | 2,810 | 0.219219 → 0.219036 | 0.628736 → 0.628156 | −20 |
| WTA | Carry 2025 | 2,705 | 0.212026 → 0.211641 | 0.610600 → 0.609811 | −12 |
| Both | Carry 2025 | 5,515 | 0.215691 → 0.215409 | 0.619841 → 0.619158 | −32 |

In 20,000 paired resamples of 49 whole weeks, the 95% intervals
for trial minus v47 included zero for both losses under both
histories. The accuracy intervals were −0.828 to +0.036 percentage
points with a restart and −1.103 to −0.079 with 2025 history.
Omitting any one week from scoring left losses of 15–24 picks
with restarts and 24–35 with continuous history.

Of 5,510 fixtures shared between histories, 25 changed favorites
under both histories. Those cost three correct picks each way.
The other 124 switches with restarts cost 18 picks and the other
161 with continuous history cost 29. Five additional carryover
games kept their picks.

The [timing split](tour_spacing_timing.csv) shows fewer correct
picks both in the first 60 days and later. Excluding retirements
from scoring raised both losses in the 5,370 restart matches and
lowered both in the 5,375 continuous matches. With a three-day
reporting delay, both losses fell but the trial still lost three
picks with a restart and 14 with 2025 history.

## Reproduce

Use the [local inputs](../universal/tennis.md) and run the
[study](tour_spacing.py) from the repository root.

```sh
python -m research.league_blend.tour_spacing --development --check --workers 6
python -m research.league_blend.tour_spacing --check --workers 6
python -c 'from research.league_blend.tour_starts import diagnose; from research.league_blend.tour_spacing import Baseline, Trial; diagnose((Baseline, Trial))'
```
