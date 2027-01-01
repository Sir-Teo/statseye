# Soccer predictions after matches on quieter dates

## Decision rule

Compare with v54 under the [soccer winner benchmark](soccer_history.md).
Develop on the English and German top divisions in seasons starting in
2010–18. Freeze the calculation before evaluating 2019–24 starts there
and the other 20 historical divisions. These seasons have been used in
earlier comparisons. Do not tune the rule on the evaluation results.

Require lower match-weighted half Brier and natural log loss for the
two primary divisions together, the 20 transfer divisions together
and the 2–99 earlier results group across all divisions. Require at
least as many correct picks across the 22 divisions with credit split
among tied favorites. Apply each requirement with season restarts and
with continuous history. Report 2–19 and 20–99 separately and resample
whole divisions in pairs 20,000 times.

Use automatic draws and promotion. Score after two earlier results
including a win. Predict a whole date before learning from it.
Preserve Quick, Adaptive, draw probabilities and rating updates.

## Calculation

For each team, calculate the share of its matches this season played
on dates when the division recorded four or fewer results. Count
each match separately, including neutral matches. Use only earlier
completed dates in this season. The number of games scheduled for
today never enters the calculation.

Let n be the smaller of the two teams' match counts this season.
Subtract the visitor's share from the host's, multiply by
0.15 × n / (n + 4) and clip to ±0.10. Add this to the final home
win log odds conditional on a decisive result. Skip neutral fixtures,
season debuts and other sports.

## Development

Earlier matches on quieter dates may distinguish teams that often
play outside the main round of fixtures. A short calendar could also
reflect missing results, postponements or a small division. We do
not observe the reasons for the schedule.

We compared days between matches, weekdays, the number of results on
each earlier date, restrictions to home or away matches, several
thresholds for quiet dates, weights and amounts of shrinkage. Weekday
effects might depend on local scheduling conventions. We chose a rule
based on date counts that improved both probability scores in each
division and gained correct picks overall under each history.
Selection makes these development scores optimistic.

| History | Matches | Half Brier, v54 → trial | Log loss, v54 → trial | Picks changed | Net correct |
|---|---:|---:|---:|---:|---:|
| Restart | 6,047 | 0.298355 → 0.298245 | 0.999837 → 0.999545 | 39 | +3 |
| Continuous | 6,159 | 0.292712 → 0.292657 | 0.983599 → 0.983481 | 46 | +5 |

In the [development replay](soccer_dates_development.csv) both losses
fell in seven of nine seasons under each history.

## Evaluation

**Keep v54.** The rule lowered both probability losses across 22
divisions overall, but lost five correct picks with restarts and 13
with continuous history. With continuous history, both losses rose
in England and Germany individually and in the 2–99 earlier results
group. The histories overlap. See the [full results](soccer_dates.csv).

| Sample | History | Matches | Half Brier, v54 → trial | Log loss, v54 → trial | Picks changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | 0.300300 → 0.300280 | 1.004587 → 1.004530 | 30 | −2 |
| Other 20 divisions | Restart | 36,929 | 0.308146 → 0.308126 | 1.026956 → 1.026898 | 130 | −3 |
| All 22 divisions | Restart | 40,963 | 0.307373 → 0.307353 | 1.024753 → 1.024695 | 160 | −5 |
| England and Germany | Continuous | 4,116 | 0.293502 → 0.293530 | 0.985528 → 0.985614 | 26 | +5 |
| Other 20 divisions | Continuous | 37,413 | 0.304897 → 0.304886 | 1.017576 → 1.017542 | 147 | −18 |
| All 22 divisions | Continuous | 41,529 | 0.303768 → 0.303760 | 1.014399 → 1.014378 | 173 | −13 |

| Earlier results | History | Matches | Half Brier, v54 → trial | Log loss, v54 → trial | Net correct |
|---|---|---:|---:|---:|---:|
| 2–19 | Restart | 1,852 | 0.321025 → 0.320960 | 1.062831 → 1.062647 | +1 |
| 20–99 | Restart | 9,476 | 0.314627 → 0.314604 | 1.045462 → 1.045387 | −1 |
| 2–99 | Restart | 11,328 | 0.315673 → 0.315643 | 1.048302 → 1.048209 | 0 |
| 2–19 | Continuous | 315 | 0.320281 → 0.320262 | 1.061398 → 1.061340 | 0 |
| 20–99 | Continuous | 1,610 | 0.320963 → 0.321001 | 1.062762 → 1.062860 | −1 |
| 2–99 | Continuous | 1,925 | 0.320851 → 0.320880 | 1.062539 → 1.062612 | −1 |

Half Brier fell in 14 of 22 divisions with restarts and 12 with
continuous history. The paired 95% intervals for the pooled changes
across divisions all included zero.

| History | Half Brier | Log loss | Accuracy in percentage points |
|---|---:|---:|---:|
| Restart | −0.000047 to +0.000005 | −0.000135 to +0.000014 | −0.061 to +0.033 |
| Continuous | −0.000022 to +0.000007 | −0.000065 to +0.000022 | −0.084 to +0.019 |

### Could a smaller adjustment help?

In the two primary divisions with continuous history, most of the
log loss increase came from matches where the rule raised the home
probability. Among the 1,313 decisive results in that group, hosts
won 59.94%. The mean conditional forecast increased from 61.80% to
62.18%. This moved the forecasts further from the observed rate.

We checked the slope of mean loss at v54 when moving toward this
rule and the [earlier opponents trial](soccer_follow.md). Both use
the same soccer baseline. The last column scales the final capped
log odds adjustment. The other columns interpolate probabilities.

| Continuous sample | Rule | Half Brier slope | Log loss slope | Log loss slope using odds |
|---|---|---:|---:|---:|
| England and Germany | Quieter dates | +0.0000161 | +0.0000475 | +0.0000496 |
| 2–99 earlier results | Quieter dates | +0.0000228 | +0.0000566 | +0.0000569 |
| 2–99 earlier results | Opponents' later results | +0.0000531 | +0.0002566 | +0.0002559 |

The first row rules out rescuing the primary comparison by reducing
the fixed weight. The last two rows also rule out any fixed weighted
average of v54 and these two trials that puts positive weight on
either trial. The starting slope of the average is the weighted sum
of the slopes. Half Brier and log loss are convex in probabilities.
With draws fixed, log loss is also convex in decisive log odds.
So the 1,925-match comparison still fails even if we combine the
two final log odds shifts. This argument applies to nonnegative
weights summing to one. It makes no claim about other adjustments
or future results.

## Development checks in other sports

After the soccer evaluation, we tried the same formula unchanged in
the development seasons of the six other non-tennis sports in the
[eight-sport comparison](sports.md). Only baseball improved both
probability scores without losing correct picks in either history.
These checks used no evaluation games from those sports.

| Development league | Seasons | Seasons improving both losses, restart / continuous | Net correct, restart / continuous |
|---|---|---:|---:|
| NHL | 1980–91 | 6 / 6 of 12 | −4 / +3 |
| NBA | 2017–22 | 6 / 5 of 6 | −4 / +5 |
| MLB | 2020–22 | 2 / 2 of 3 | +4 / 0 |
| NFL | 1999–2014 | 11 / 7 of 16 | −4 / −10 |
| AFL | 2008–17 | 5 / 2 of 10 | −3 / +1 |
| Handball Bundesliga | 2010–12 | 1 / 1 of 3 | +1 / +1 |

We then checked both [baseball development periods](baseball_runs.md).
With continuous history the rule gained nine correct picks in 2004–13
but half Brier rose from 0.2443742 to 0.2443768 and log loss rose
from 0.6823012 to 0.6823064. With restarts it lost four picks in
those seasons and increased both losses. Both losses also rose
on the 9,801 games after swings in form across the two development
periods under each history. We stopped before evaluating the rule on
2014–19 or 2023–25.

## Reproduce

Use the [local soccer files](soccer_spread.md) and the
[eight-sport setup](sports.md#reproduce). The [replay](soccer_dates.py)
checks the controls, all 58 evaluation rows and the failed comparisons.
The [opponents replay](soccer_follow.py) supplies the second set of
slopes on the same 1,925 matches.

```sh
python -m research.league_blend.soccer_dates --development --check
python -m research.league_blend.soccer_dates --check
python -m research.league_blend.soccer_follow --check
```

Save the following as a Python script to reproduce the development
checks from the project root. The baseball harness receives the
already capped shift.

```python
from collections import defaultdict

import numpy as np

from research.league_blend.baseball_runs import run
from research.league_blend.report import scores
from research.league_blend.soccer_dates import Baseline, Trial
from research.league_blend.sports import SEASONS, inputs, paired_models


class Screen(Trial):
    def __init__(self, *, shifts=None, **options):
        super().__init__(**options)
        self.dates = defaultdict(list)
        self.shifts = shifts

    def offset(self, game):
        change = super().offset(game)
        if self.shifts is not None:
            self.shifts.append(change)
        return change


if __name__ == "__main__":
    for league in ("nhl", "nba_recent", "mlb", "nfl", "afl", "hbl"):
        first, cutoff, _ = SEASONS[league]
        sport, seasons = inputs(league, first, cutoff - 1)
        for restart in (True, False):
            p, y, years = paired_models(
                sport, seasons, first, restart, Baseline, Screen, check_inputs=True
            )
            values = scores(p, y)
            change = values[:, 1] - values[:, 0]
            yearly = np.array([change[years == t].sum(0) for t in np.unique(years)])
            print(league, restart, (yearly[:, :2] < 0).all(1).sum(), change.sum(0))
    run(4, True, models=(Baseline, Screen))
```
