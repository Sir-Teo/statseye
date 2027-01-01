# A quick return after a tennis loss

## Decision rule

Use the [tennis schedule benchmark](returns.md) with [v30](v30.csv)
as the control. Develop on the 2025 ATP and WTA scores. Test one fixed
adjustment in 2026, restarting each season and separately carrying
history from 2025. Require lower game-weighted half Brier and log loss
across the two tours combined in **each** history. This schedule rule
can change favorites. Also require at least as many correct picks in
each pooled history, splitting credit for ties. Keep v30 if any of
these checks fails.

Use earlier dates only, withholding the entire UTC date. Score after
two earlier results including a win. Keep Quick, Adaptive, draws,
learning, first appearances, non-neutral forecasts and all other
sports unchanged. Report each tour, resample calendar weeks in pairs
and repeat with results released three dates later as diagnostics.
These are historical matches used in earlier studies. Do not change
the rule after scoring the evaluation matches.

## Fixed calculation

For each player, check for a loss in the previous four days and no
win or draw in the previous seven days. Include both boundaries.
A win and a loss on one completed date disqualify the player for the
week regardless of their order. Use dates across season boundaries
when available.

In a neutral tennis match between returning players, if exactly one
qualifies, subtract 0.40 from that player's log odds of winning given
a decisive result. This moves a 50% chance to about 40% in a match
without draws. A loss can affect more than one forecast within four
days. If both players qualify, the adjustments cancel.

## Development

The [previous study](tour_week.md) identified a small group of players
who played soon after a loss. We compared windows of three to seven
days, the timing of the last win, breaks before losses and shifts
between 0.10 and 0.50. A loss by itself gave mixed results. Excluding
players who had recently won separated many losses after a run of
wins from losses followed by another opportunity to play. The fixed
rule reduced both losses on each tour in both halves of 2025. This
selection can inflate the development gains.

Tournament information is useful for checking the pattern after
scoring. The forecast sees only completed scores, dates and the two
players. A quick return can occur in a team competition where losing
one match need not end participation. It cannot identify the format,
an injury or the reason for a loss.

Of 5,865 matches in development, 132 met the rule. The player returning
after a loss won 27 times. Blend expected 54.1 wins before the adjustment
and 42.5 after it. Half Brier fell from 0.225778 to 0.225134 and log loss
from 0.642334 to 0.640889. Eight favorites changed for a gain of two
correct picks.

## 2026 comparison

**Adopt v31 for experimental tennis Blend.** The two pooled histories
passed both probability checks and gained correct picks. The WTA
accounted for most of the improvement. With continuous history both
losses rose slightly on the ATP tour and its pick count stayed flat.
Only 69 matches changed with restarts and 78 with continuous history.
The histories overlap.

| History | Tour | Matches | Half Brier, v30 → v31 | Log loss, v30 → v31 | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| Restart | ATP | 2,808 | 0.227429 → 0.227417 | 0.646306 → 0.646280 | 3 | +1 |
| Restart | WTA | 2,702 | 0.218950 → 0.218684 | 0.626334 → 0.625723 | 2 | +2 |
| Restart | Both | 5,510 | 0.223271 → 0.223135 | 0.636512 → 0.636199 | 5 | +3 |
| Continuous | ATP | 2,810 | 0.219768 → 0.219791 | 0.629747 → 0.629790 | 4 | 0 |
| Continuous | WTA | 2,705 | 0.213313 → 0.212926 | 0.613446 → 0.612564 | 4 | +2 |
| Continuous | Both | 5,515 | 0.216602 → 0.216424 | 0.621752 → 0.621341 | 8 | +2 |

After a qualifying loss, players won 20 matches with restarts against
27.2 expected by v30 and 21.5 by v31. With continuous history they won
21 against 29.8 and 23.6 expected. With restarts v31 got four of five
changed picks right. With continuous history it got five of eight right.

Paired 95% intervals for the change in half Brier were −0.000489 to
+0.000155 with restarts and −0.000631 to +0.000166 with continuous
history. For log loss they were −0.001116 to +0.000341 and −0.001442
to +0.000374. Pick accuracy intervals spanned −0.033 to +0.157 and
−0.063 to +0.141 percentage points. All include zero. These intervals
use 20,000 resamples of 49 calendar weeks with both tours together.
The small number of affected matches and repeated use of the same
seasons limit confidence in future gains.

## Reporting delay

Releasing scores three dates after each match reduced the number of
affected forecasts to 38 with restarts and 46 with continuous history.
Both pooled losses still fell. With restarts, half Brier fell from
0.224263 to 0.224223 over 5,484 matches and correct picks rose by two.
With continuous history, half Brier fell from 0.217700 to 0.217664 over
5,515 matches. One fewer correct ATP pick offset one extra WTA pick.
Both WTA log losses rose under this delay.

## Which matches changed?

The source's level D covers team events such as the Davis Cup,
Billie Jean King Cup and United Cup. The replay used these labels
only after scoring. They explain why a player can lose and play
again within days. They also show that few events account for much
of the improvement.

| 2026 history | Group | Matches changed | Wins by the player returning after a loss | Net correct picks |
|---|---|---:|---:|---:|
| Restart | Team events | 47 | 11 | +1 |
| Restart | Other events | 22 | 9 | +2 |
| Continuous | Team events | 55 | 12 | +2 |
| Continuous | Other events | 23 | 9 | 0 |

In 28 WTA team matches with restarts and 34 with continuous history,
players returning after a loss won only four matches under either
history. These matches accounted for most of the pooled reduction in
half Brier. The ATP regression with continuous history came from the
21 team matches. Outside team events both pooled losses fell under
both standard histories.

The [pinned source](../universal/tennis.md) excludes walkovers from
feedback and scores retirements. None of the affected 2026 matches
was marked as a retirement. In the source's separate timing check,
a result becomes available after at least 12 hours or the match
duration, whichever is longer. Every loss that triggered a change was
available under that convention by 30 minutes before the next scheduled
match. This checks the qualifying losses only. The league replay still
assumes all earlier UTC dates are complete.

## Other sports and reproduction

Across the [eight sports](v31.csv), half Brier fell from 0.2494734 to
0.2494512 with restarts and from 0.2459395 to 0.2459106 with continuous
history. The [433-season archive](archive.md) excludes tennis.

Use the [local inputs](sports.md#reproduce). The [study](tour_losses.py)
checks the [paired scores](tour_losses.csv) against the [previous
tennis results](tour_field.csv) and v30. It verifies each v31 forecast
against a separate implementation of the rule to within 10⁻¹², including
under the reporting delay. A second pass reconstructs the qualifying
losses from the source dates and checks the direction of every change.

```sh
python -m research.league_blend.tour_losses --development
python -m research.league_blend.tour_losses --check --workers 4
python -m research.league_blend.sports --version v31 --check --workers 4
python -m research.league_blend.sports --version v31 --generic --check --workers 4
python -m research.league_blend.archive --version v31 --check --workers 4
```
