# First appearances among earlier tennis opponents

## Decision rule

Compare with [v15](v15.csv) using the [tennis opponent protocol](opponents.md).
Develop on 2025 ATP and WTA scores. Evaluate on 2026, separately with season
restarts and with results carried forward from 2025. Require lower
game-weighted half Brier and log loss across both tours combined in each
history. Report changes in top picks, with tied favorites sharing credit,
and inspect both tours. Repeat with three days of reporting delay and
resample weeks as diagnostics. These are reused historical games. Keep
the rule fixed after evaluation.

Use matches after at least two earlier results including a win. Withhold
the whole current UTC date from both forecasts. Preserve Quick, Adaptive,
draw probabilities, all learning, debuts, non-neutral matches and other
sports. Use only scores and dates available in the league history.

## Why this might help

A tennis player with no earlier results in the file has an initial Elo
rating of zero, the same as an average opponent. In 2025 an ATP player
making a first recorded appearance against a returning player won 97 of
262 matches. On the WTA tour the figure was 100 of 273. These players
may have played elsewhere. The data cannot distinguish actual debuts
from gaps in coverage or the start of the file.

For each returning player, count earlier matches in the last 365 days
against opponents who had **no recorded matches before that date**.
Divide by all the player's matches in that window plus two, using the
same denominator as the existing annual opponent rating. The opponent's
status at the time of the match stays fixed. For two returning players on
neutral ground, add 0.15 times the second player's fraction minus 0.15
times the first player's fraction to the existing decisive log odds for
the first player, after the confidence adjustment. The maximum shift is
0.15 in either direction.

Development compared opponent experience, rating levels and changes,
match results, lookback windows, denominator adjustments and weights.
Over 5,865 development matches the trial lowered half Brier from 0.226120
to 0.225970 and log loss from 0.643146 to 0.642807. It changed 31 picks,
gaining two correct picks on the ATP tour and losing one on the WTA tour.
These choices make the development gains optimistic.

## Evaluation

**Keep the existing tennis model.** The trial passed all four required
probability comparisons. It also lost correct picks on both tours in
both standard histories. The drop with season restarts was large enough
to warrant keeping the change in research. This is a judgment based
on the review of picks, separate from the probability decision rule.

| History | Tour | Matches | Half Brier, v15 → trial | Log loss, v15 → trial | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| Restart | ATP | 2,808 | 0.227771 → 0.227638 | 0.647119 → 0.646814 | 16 | −6 |
| Restart | WTA | 2,702 | 0.219294 → 0.219165 | 0.627212 → 0.626902 | 24 | −6 |
| Restart | Both | 5,510 | 0.223614 → 0.223483 | 0.637357 → 0.637050 | 40 | −12 |
| Continuous | ATP | 2,810 | 0.220001 → 0.219930 | 0.630262 → 0.630122 | 7 | −3 |
| Continuous | WTA | 2,705 | 0.213399 → 0.213410 | 0.613681 → 0.613688 | 9 | −1 |
| Continuous | Both | 5,515 | 0.216763 → 0.216732 | 0.622129 → 0.622061 | 16 | −4 |

With continuous history, the ATP accounted for the entire gain in
probability scores. Both losses rose slightly on the WTA tour. Restart
top-pick accuracy fell from 63.20% to 62.99%. Continuous accuracy fell
from 64.90% to 64.82%. The two samples overlap.

### When the favorite changed

After evaluating the rule, we separated matches by whether the set of
top picks changed, including ties. Under the standard reporting schedule,
all of the gain came from matches with unchanged picks. Both losses
rose where the favorite changed.

| History | Favorite | Games | Half Brier, v15 → trial | Log loss, v15 → trial |
|---|---|---:|---:|---:|
| Restart | Same | 5,470 | 0.223427 → 0.223287 | 0.636960 → 0.636636 |
| Restart | Changed | 40 | 0.249219 → 0.250259 | 0.691585 → 0.693666 |
| Continuous | Same | 5,499 | 0.216669 → 0.216634 | 0.621928 → 0.621852 |
| Continuous | Changed | 16 | 0.248962 → 0.250450 | 0.691070 → 0.694048 |

On switches, v15 received 26 correct picks against 14 for the trial
with restarts and 10 against six with continuous history. These small
groups help explain the result. We did not use them to revise the rule.

### Timing and uncertainty

Resampling 49 Monday–Sunday UTC weeks 20,000 times with both tours and
forecasts paired gave these 95% intervals for trial minus v15.

| History | Half Brier | Log loss | Accuracy, percentage points |
|---|---:|---:|---:|
| Restart | −0.000248 to −0.000015 | −0.000554 to −0.000059 | −0.398 to −0.035 |
| Continuous | −0.000093 to +0.000023 | −0.000204 to +0.000051 | −0.194 to +0.052 |

With results available three days after play, both pooled probability
losses still fell. In 5,484 restart games the net pick change was zero.
In 5,515 continuous games the trial gained two correct picks. This
sensitivity to timing, the reuse of historical matches and recurring
players across weeks limit what the differences say about future play.

## Reproduce

Use the [pinned tour inputs](sports.md#reproduce) from the project root.

```sh
python -m research.league_blend.field --development
python -m research.league_blend.field --check --workers 4
```

The [trial](field.py) runs independent fits using the [shared tennis
replay](opponents.py). The check verifies game counts, v15 controls,
unchanged input forecasts, debuts and draw probabilities, the bound on
the shift, and [all paired results](field.csv) including the counts and
scores for matches where the pick changed. A passing check reproduces
the probability results. The trial remains separate from the app.
