# Tennis losses against shared opponents

## Decision rule

Compare with v50 using the [tennis winner benchmark](tour_runs.md).
The latest tennis change was [v48](tour_follow.md). Develop on ATP
and WTA matches from the 2025 season, freeze one rule and score 2026.
Require lower match-weighted half Brier and natural log loss and at
least as many correct picks across both tours combined, with a season
restart and separately with 2025 history. Split credit among tied
favorites. These historical games have appeared in earlier studies.
Keep the rule fixed after evaluation.

Score after at least two earlier results including a win. Forecast
the whole UTC date before using any results from that date. Preserve
Quick, Adaptive, draws, first appearances, non-neutral forecasts,
training and other sports. Report both tours, paired intervals
resampling whole weeks, a three-day delay in learning results,
scores excluding retirements and the first 60 days separately
from later dates.

## Calculation

For each of the two players, collect all reported matches from the
previous 60 days, including day 60. Use the original match date.
Split each player's matches by whether the other player also faced
that opponent in the same window. A previous match between today's
two players goes in the unshared group. Count repeated meetings
separately. Compute each group's loss count divided by its match
count plus four. Draws enter the match count only.

For each player subtract the rate against shared opponents from
the rate against unshared opponents. Call these differences H and A
in fixture order. For neutral matches between returning players,
add 0.20 × (H − A), capped at ±0.15, to the first player's log odds
of winning given a decisive outcome. Leave the draw probability
unchanged. The correction gives losses against shared opponents
more influence and offsets some of the existing penalty for other
losses. A player without recent results gets zero for each rate.

## Development

We checked opponent overlap, repeated opponents, previous meetings,
and earlier opponents' activity and records over 60, 180 and 365
days. We compared wins, losses, net results and counts. For the
contrast between shared and unshared opponents we tested weights
of 0.05, 0.10 and 0.20. Only the 60-day loss contrast at 0.20
improved both losses and gained correct picks in the pooled full
season and all four pooled resets among those three weights over
60 days. These starts overlap and helped select the rule.

In the [2025 replay](tour_shared_development.csv), the rule changed
99 favorites and gained nine correct picks across 5,865 matches.
Half Brier fell from 0.222580 to 0.222481 and log loss from 0.635272
to 0.635080. Both losses rose slightly on ATP alone. Starting fresh
in March, May, July and September gained 15, three, seven and three
correct picks across the two tours respectively.

## Decision

**Keep v50.** Both probability losses rose and the number of correct
picks fell in each required [2026 comparison](tour_shared.csv). The
trial got 47 of the 109 changed picks right with a restart, compared
with 62 for v50. With 2025 history it got 43 of 95 right against 52.
The histories overlap.

| Tour | History | Matches | Half Brier, v50 → trial | Log loss, v50 → trial | Net correct |
|---|---|---:|---:|---:|---:|
| ATP | Restart | 2,808 | 0.225622 → 0.225758 | 0.642373 → 0.642681 | −1 |
| WTA | Restart | 2,702 | 0.217071 → 0.216963 | 0.621809 → 0.621563 | −14 |
| Both | Restart | 5,510 | 0.221429 → 0.221445 | 0.632289 → 0.632325 | −15 |
| ATP | Carry 2025 | 2,810 | 0.219249 → 0.219420 | 0.628796 → 0.629249 | −6 |
| WTA | Carry 2025 | 2,705 | 0.211861 → 0.211903 | 0.610266 → 0.610342 | −3 |
| Both | Carry 2025 | 5,515 | 0.215626 → 0.215733 | 0.619707 → 0.619975 | −9 |

Paired 95% intervals for trial minus v50 use 20,000 resamples of 49
calendar weeks, keeping both tours and forecasts together. All include
zero.

| History | Half Brier | Log loss | Accuracy in percentage points |
|---|---:|---:|---:|
| Restart | −0.000179 to +0.000218 | −0.000389 to +0.000479 | −0.664 to +0.123 |
| Carry 2025 | −0.000086 to +0.000312 | −0.000192 to +0.000753 | −0.541 to +0.206 |

### Timing and smaller adjustments

The [timing comparison](tour_shared_timing.csv) shows that with a
restart the trial lost nine correct picks in the first 60 days and
six later. With 2025 history it gained two in the first 60 days and
lost 11 later. Excluding retirements from scoring left 5,370 restart
matches and 5,375 continuous matches. Both probability losses still
rose in both histories.

When results were held back for three days, the restart comparison
lost seven correct picks despite slightly better probability scores.
With 2025 history the trial gained seven picks but raised both losses.

In continuous history, reducing the weight cannot rescue the rule.
At zero weight the [slopes](paired.py) of mean half Brier and log
loss toward the trial probabilities were +0.00004993 and +0.00012366.
Both losses are convex along that line, and observed probabilities
exceeded the log loss floor. Applying a fraction of the final
log odds adjustment also gives a convex log loss, with initial slope
+0.00013291. Any fixed positive fraction up to the full adjustment
therefore raises continuous log loss on this sample.

## Reproduction

Use the [local tennis inputs](../universal/tennis.md). The
[trial](tour_shared.py) checks the controls against the
[previous tennis replay](tour_follow.csv), both input forecasts,
the decision, the development and evaluation scores and the timing
split.

```sh
python -m research.league_blend.tour_shared --development --check --workers 4
python -m research.league_blend.tour_shared --check --workers 4
```
