# How often a tennis player returns after a break

## Decision rule

Use the [tennis winner benchmark](tour_rank.md) against v45. The
[tennis scores](v44.csv) are unchanged since v43. Use 2025 ATP and
WTA scores for development and freeze one rule before scoring 2026.
Require lower game-weighted half Brier and natural log loss and at
least as many correct picks across both tours together with a restart
and separately with history from 2025. Share credit among tied
favorites. Do not tune on these results. Both seasons have been
studied before, so this is a retrospective comparison.

Withhold the entire UTC date and score after at least two earlier
results including a win. Preserve both input models, rating updates,
draw estimates, first appearances, non-neutral forecasts and other
sports. Report each tour, paired weekly intervals, a separate replay
delaying results for three calendar days, scores excluding retirements
and the first 60 days separately from the rest of the year.

## Fixed calculation

For each earlier match, count a return if the player had no result
in the previous four days, including day four. A debut counts in the
record. Two matches on the same date use the same earlier dates to
determine whether the player was returning.

Before a neutral fixture between two returning players, count returns
in the preceding 90 days including day 90 and divide by two plus the
number of matches in that window. A result outside the window can
still tell us whether a match inside it followed a break. Use match
dates even if results arrive late. Let R1 and R2 be these rates and
N the smaller number of prior matches for the two players over all
available history. Add the following to player one's log odds of
winning given a decisive result.

    clip(0.75 × (R1 − R2) × 40 / (40 + N), −0.15, 0.15)

Keep the draw probability fixed. The adjustment can change a favorite.
This uses only player identities, dates and prior results. A break can
reflect missing scores or scheduling. The forecast cannot tell why
a player had no recorded match.

## Development

On the 2025 matches between players with earlier results, switching
from Blend to Quick on their 262 disagreements would have lost 46
correct picks. Switching to Adaptive on their 461 disagreements would
have lost 58.
We explored records of starts, active weeks, opponent activity, days
since the last match, several history lengths, smoothing counts and
adjustment sizes. Higher return rates tended to identify underdogs
whose chances were underestimated. We chose the 90-day rate and
used the [previous study's history discount](tour_rank.md#calculation)
to moderate the change for players with long histories.

In the [development replay](tour_starts_development.csv), pooled half
Brier fell from 0.223412 to 0.223051 and log loss from 0.637060 to
0.636348 in 5,865 matches. The trial changed 229 picks and gained nine
correct, four on ATP and five on WTA. Both losses fell on each tour
before July and from July with earlier matches retained. Exploring
alternatives on these matches can inflate gains.

Restarting in March, May, July or September lowered half Brier on
each tour. ATP log loss rose on the September restart. Results for
picks were sensitive to the start date. The four restarts gained
four, lost five, lost one and gained 11 correct picks respectively
across both tours. The May restart gained 12 on ATP and lost 17 on WTA.

## 2026 decision

**Keep v45.** With a restart, the trial lost 15 correct picks.
With continuous history it gained 34. Half Brier and log loss fell
on each tour in both histories. The two histories overlap and the
decision requires the pick count to hold up in each one.

| History | Tour | Matches | Half Brier, v45 → trial | Log loss, v45 → trial | Changed favorites | Net correct |
|---|---|---:|---:|---:|---:|---:|
| Restart | ATP | 2,808 | 0.226514 → 0.225990 | 0.644335 → 0.643049 | 123 | −7 |
| Restart | WTA | 2,702 | 0.218108 → 0.217547 | 0.624090 → 0.623107 | 138 | −8 |
| Restart | Both | 5,510 | 0.222392 → 0.221850 | 0.634407 → 0.633270 | 261 | −15 |
| Continuous | ATP | 2,810 | 0.219743 → 0.219106 | 0.629901 → 0.628251 | 84 | +16 |
| Continuous | WTA | 2,705 | 0.212343 → 0.211842 | 0.611254 → 0.610189 | 80 | +18 |
| Continuous | Both | 5,515 | 0.216113 → 0.215543 | 0.620755 → 0.619392 | 164 | +34 |

### Which picks changed?

We aligned the 5,510 shared matches by tour, date, players and order
on the date and verified their outcomes. Only 43 matches changed
favorites under both histories. The five matches scored only with
continuous history kept their favorites. Each column below compares
the trial to v45 under the indicated history.

| Where the favorite changed | Matches | Net correct, restart | Net correct, continuous | Total half Brier change, restart | Total half Brier change, continuous |
|---|---:|---:|---:|---:|---:|
| Both histories | 43 | +5 | +5 | −0.070 | −0.069 |
| Only restart | 218 | −20 | 0 | +0.513 | +0.716 |
| Only continuous | 121 | 0 | +29 | −0.328 | −0.436 |
| Neither | 5,128 | 0 | 0 | −3.102 | −3.351 |

Most of the probability gain came from matches in which both histories
kept the same favorite as v45. In matches where the trial switched the
favorite only with a restart, the probabilities got worse under both
histories. These groups describe the results after evaluation. They
were never used to select the adjustment.

The [timing breakdown](tour_starts_timing.csv) shows the difference
persisted after the first 60 days of 2026. With a restart the trial
lost five correct picks in the first window and ten later. With
continuous history it gained six and 28 respectively.

### Uncertainty and reporting delays

We resampled the 49 calendar weeks 20,000 times with both tours and
both forecasts together. The paired 95% intervals for trial minus v45
were as follows.

| History | Half Brier | Log loss | Accuracy in percentage points |
|---|---:|---:|---:|
| Restart | −0.001127 to +0.000035 | −0.002433 to +0.000143 | −0.876 to +0.330 |
| Continuous | −0.000995 to −0.000164 | −0.002359 to −0.000416 | +0.148 to +1.101 |

Excluding retirements from scoring left both probability improvements
intact. With a restart, half Brier fell from 0.220636 to 0.220141 and
log loss from 0.630473 to 0.629486 in 5,370 matches. With continuous
history, half Brier fell from 0.213902 to 0.213376 and log loss from
0.615604 to 0.614394 in 5,375 matches.

With a three-day reporting delay both probability scores still fell
on each tour and the pooled trial gained nine picks with a restart
and 39 with continuous history. The [paired results](tour_starts.csv)
show why the timing assumption matters. Delaying results changes
which earlier matches and gaps the models can see. The decision uses
the original next-day convention.

## Reproduction

Use the [local tennis inputs](../universal/tennis.md) and
[benchmark setup](sports.md#reproduce). The [trial](tour_starts.py)
uses the [earlier replay](tour_dates.py). The checks cover the two
tours, pooled scores, reporting delays, time windows and both decisions.
The final two commands reproduce the development disagreements and
the comparison of favorites on shared 2026 matches. The 433-season
archive excludes tennis.

```sh
python -m research.league_blend.tour_starts --development --check --workers 6
python -m research.league_blend.tour_starts --check --workers 6
python -c 'from research.league_blend.tour_starts import disagreements; disagreements()'
python -c 'from research.league_blend.tour_starts import diagnose; diagnose()'
```
