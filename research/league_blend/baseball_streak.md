# How much weight should recent baseball wins carry?

## Decision rule

Use the [baseball benchmark](baseball_high.md) against [v44](v44.csv).
Develop on MLB 2004–13 and 2020–22. Fix one rule before scoring 2014–19
and 2023–25 separately. Use both season restarts and continuous history
from 2004 or 2020 respectively. Forecast a whole date before learning
any result on it. Score after at least two results including a win.

Require lower game-weighted half Brier and natural log loss in all four
comparisons. Require both improvements after [swings in form](swing.md)
pooled across the two evaluation periods under each history. Preserve
all favorites including ties, hence also correct picks overall and
after swings. Preserve draw chances, Quick, Adaptive, training, first
appearances, neutral fixtures and all other sports. Use swings only for
reporting. Resample whole seasons in pairs. These historical games have
informed earlier research. Do not retune the rule after evaluation.

## Calculation

Use scores from earlier dates this season. Let L be the league mean
absolute margin. For each team's five latest games, take W as wins
minus losses divided by five and A as mean absolute margin. Average
each quantity within a date and count that average once per appearance.
This keeps the result independent of row order when a doubleheader
spans the window boundary.

    F = W × clip(A / L − 1, −1, 1)
    shift = 0.025 × (F_home − F_away)

Add the shift to v44 home win log odds conditional on a decisive game,
limiting it to half the absolute original log odds in either direction.
Keep the original forecast if the fixture is neutral, either team has
fewer than five games, L is zero or any joint favorite would change.
A winning record in games with wide margins strengthens a team. The
same record in narrow games weakens it. A losing record reverses the
effect. The adjustment does not distinguish a team's own wide wins
from wide losses when calculating A.

## Development

We examined changes in results, margins and score ratios, and whether
results were more informative in games with large absolute or squared
margins. We checked recent windows of three to 60 games, with and
without accounting for venue or pregame expectations. Five games and
absolute margins gave consistent gains across seasons. This search
makes the development results optimistic.

An unrestricted shift with multiplier 0.04 lost ten correct picks with
season restarts and 15 with continuous history. We chose the smaller
0.025 and capped the change near even odds. In the [development
replay](baseball_streak_development.csv), both losses fell in 12 of
13 seasons under each history, and in both pooled samples of games
after swings. No favorite changed.

## Evaluation

**Keep v44.** The [paired replay](baseball_streak.csv) improved
probabilities after swings in both periods but raised both losses in
the full 2023–25 period under both histories. Every pick stayed the
same. Changes below are trial minus v44. Negative values favor the
trial. The two histories overlap.

| History | MLB sample | Games | Half Brier | Log loss | Seasons improving both |
|---|---|---:|---:|---:|---:|
| Restart | 2014–19 | 14,539 | −0.000017 | −0.000036 | 3 of 6 |
| Restart | 2023–25 | 7,270 | +0.000010 | +0.000020 | 0 of 3 |
| Restart | After swings, both periods | 7,107 | −0.000020 | −0.000037 | 6 of 9 |
| Continuous | 2014–19 | 14,577 | −0.000018 | −0.000038 | 3 of 6 |
| Continuous | 2023–25 | 7,289 | +0.000008 | +0.000016 | 1 of 3 |
| Continuous | After swings, both periods | 7,107 | −0.000024 | −0.000046 | 7 of 9 |

In the 2,365 recent games after swings, half Brier fell by 0.000019
with restarts and 0.000025 with continuous history. In the remaining
4,905 and 4,924 games respectively, it rose by about 0.000024 with
each history. Subtracting the swing totals from the full totals shows
that both losses rose in this remaining group in each of 2023, 2024
and 2025. These observations are diagnostic. The swing label played
no role in forecasting.

We resampled whole seasons in pairs 20,000 times. The middle 95% of
half Brier changes in 2023–25 ranged from +0.000002 to +0.000020
with restarts and −0.000004 to +0.000019 with continuous history.
Only three seasons contribute. In the pooled swing sample, both
intervals include zero.

Log loss is convex in the final log odds change here. The v44 tangent
for the recent sample was positive under both histories (+0.0000164
and +0.0000121). Multiplying the final shift by a smaller positive
fraction would still raise recent log loss. This check applies after
the cap on close calls.

## Could an average of these forecasts help?

We extended the [previous check of fixed averages](baseball_high.md)
to include the five-game forecast. This diagnostic uses the evaluation
outcomes. It cannot justify choosing a new model on those outcomes.

Again let R be mean half Brier on the 7,289 recent games with continuous
history, and S the same score on 7,107 games after swings across both
periods with continuous history. Lowering both requires lowering every
positive weighted sum of the two scores. The earlier check used R + S/4,
which gives an inconclusive bound for the five-game trial. R + S/8 gives
strictly positive lower bounds for all five. Choosing this sum for the
proof leaves the original adoption requirements in place.

The [calculation](baseball_mixtures.py) verifies scores on the same
games and uses the [same convexity and curvature bounds](baseball_high.md).
Here are the [bounds](baseball_mixtures.csv) on the increase in R + S/8
per unit of weight, multiplied by one million.

| Trial | Probability average | Log odds average |
|---|---:|---:|
| Recent high scores | +2.619 | +2.493 |
| Less weight on Quick | +10.728 | +10.366 |
| Season run totals | +12.819 | +12.590 |
| Extra weight on wins | +0.660 | +0.570 |
| Five-game record and margins | +2.785 | +2.738 |

Thus no fixed average of v44 and these five forecasts can lower both
scores on these games. This applies to nonnegative weights summing to
one and to both averaging methods. It does not rule out other inputs
or a rule that learns different weights from earlier dates.

## Reproduction

Use the [pinned MLB scores](records.md#reproduction). The [paired
trial](baseball_streak.py) checks the development scores and the
evaluation scores including the expected failed comparisons. The
last command checks all five trials with continuous history.

```sh
python -m research.league_blend.baseball_streak --development --check
python -m research.league_blend.baseball_streak --check
python -m research.league_blend.baseball_mixtures --check
```

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
