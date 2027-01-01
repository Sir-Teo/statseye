# Handball wins over opponents with positive goal margins

## Decision rule

Use the [handball benchmark](handball_shared.md) against v49. Develop
on Bundesliga seasons starting in 2010–12 and freeze one rule before
replaying 2013–15. Require strictly lower game-weighted half Brier
and natural log loss with at least as many correct picks, sharing credit
among joint favorites. Require all three results separately with season
restarts and with continuous history from 2010. Report affected games,
individual seasons and paired uncertainty by season. These historical
games have appeared in earlier studies. Do not tune on the evaluation.

Use promotion and automatic draws. Forecast each date before adding
any of its results. Score after two earlier results including a win.
Preserve Quick, Adaptive, draw probabilities, neutral fixtures, season
debuts, rating updates and other sports.

## Calculation

For every win this season, look up the defeated opponent's results
against everyone else this season through yesterday. Exclude **all**
meetings with the team being rated. Give the win credit equal to the
opponent's total goal margin above zero divided by its number of
remaining games plus four. Repeated wins each receive that credit.
Divide the sum of credits by the team's total games this season plus
four, including draws and defeats. Both additions of four shrink
short records toward zero.

Subtract the visitor's value from the host's, divide by the current
league margin scale and multiply by two. Cap at ±0.25 and add to
the conditional home win log odds. Skip missing scales and require
both teams to have played this season.

## Development

We compared opponent records by result, using margins or win counts,
with and without venue allowances. We considered all opponents' games,
games against other teams and later games against other teams. We tried
signed, absolute, positive and negative records with weights of ±0.25,
±0.5, ±1 and ±2, varying which games entered the denominator. We chose
wins over teams with positive margins because the gains held up using
win counts and across all four positive weights. Penalizing losses to
opponents with large absolute later records gave larger gains but
treated opponents that kept losing like opponents that kept winning.

At weight two, both losses fell and correct picks rose each season.
Across 902 games with restarts we gained three correct picks and half
Brier fell from 0.204853 to 0.204091. Across 913 games with continuous
history we gained five and half Brier fell from 0.197534 to 0.196941.

## Evaluation

**Keep v49.** Half Brier rose every season in both histories. With
restarts we lost six correct picks, all of the net loss coming from
2014. With continuous history we gained two in 2013 and lost two in
2014. Both probability losses rose in each continuous season. The
[full replay](handball_quality.csv) includes the 812 affected games
per history and the results by season.

| History | Games | Half Brier, v49 → trial | Log loss, v49 → trial | Picks changed | Net correct |
|---|---:|---:|---:|---:|---:|
| Restart | 904 | 0.220545 → 0.220890 | 0.770743 → 0.770641 | 17 | −6 |
| Continuous | 920 | 0.209718 → 0.210202 | 0.731845 → 0.732845 | 8 | 0 |

Paired 95% intervals for trial minus v49 from 20,000 resamples of
whole seasons follow. With only three seasons, these intervals describe
a small historical sample.

| History | Half Brier | Log loss | Accuracy in percentage points |
|---|---:|---:|---:|
| Restart | +0.000032 to +0.000849 | −0.000722 to +0.000505 | −1.79 to +0.37 |
| Continuous | +0.000256 to +0.000763 | +0.000179 to +0.002192 | −0.58 to +0.65 |

Adding this trial to the [earlier averaging check](handball_shared.md#could-averaging-preserve-the-extra-correct-picks)
increased the number of games where a favorite could change from
42 to 44 in continuous history. Every fixed nonnegative weighted
average of the 15 forecasts with weights summing to one that changes
even one favorite raises mean half Brier by more than 0.00000034.
This result applies only to the 920 games and these fixed averages.

## Does the rule travel to other leagues?

After the handball replay, we screened the same calculation on the
development seasons of the seven other non-tennis leagues in the
[eight-sport replay](sports.py). No league improved both probability
scores while keeping at least as many correct picks in both histories.
We stopped before scoring those leagues' evaluation seasons. These
are development screens only. Some sports also use additional archives
in their full benchmarks.

Changes below are sums over games, with trial minus v49 for all
columns. Lower losses and more correct picks favor the trial.

| League | Restart half Brier | Log loss | Picks | Continuous half Brier | Log loss | Picks |
|---|---:|---:|---:|---:|---:|---:|
| AFL | −0.309 | −0.564 | −6 | +0.299 | +0.828 | −1 |
| English top division | −0.480 | −1.293 | −4 | −0.458 | −0.821 | +2 |
| German top division | −0.074 | −0.097 | +5 | +0.022 | +0.005 | −5 |
| MLB | −0.504 | −0.969 | −6 | −0.508 | −0.986 | −1 |
| NBA | +1.131 | +3.564 | −11 | +1.077 | +3.719 | −7 |
| NFL | −0.289 | −1.109 | −13 | +0.367 | +0.310 | −16 |
| NHL | +0.561 | +1.472 | −1 | +0.599 | +1.901 | −8 |

## Reproduce

Use the [local inputs](sports.md#reproduce) with the [trial](handball_quality.py)
and the [averaging check](handball_bounds.py).

```sh
python -m research.league_blend.handball_quality --development
python -m research.league_blend.handball_quality --check
python -m research.league_blend.handball_bounds
```

To reproduce the separate development screen, enable the same
calculation for the other named leagues in a research subclass.

```python
from collections import defaultdict

from research.league_blend.handball_quality import Baseline, Trial
from research.league_blend.report import scores
from research.league_blend.sports import SEASONS, inputs, paired_models


class Screen(Trial):
    def __init__(self, **options):
        super().__init__(**options)
        self.records = defaultdict(list)


for league in ("afl", "en.1", "de.1", "mlb", "nba_recent", "nfl", "nhl"):
    first, cutoff, _ = SEASONS[league]
    sport, seasons = inputs(league, first, cutoff - 1)
    for restart in (True, False):
        p, y, _ = paired_models(sport, seasons, first, restart, Baseline, Screen, check_inputs=True)
        values = scores(p, y)
        print(league, restart, (values[:, 1] - values[:, 0]).sum(0).round(3))
```

Handball data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0.
See the [other sources](sports.md#reproduce) for the development screen.
