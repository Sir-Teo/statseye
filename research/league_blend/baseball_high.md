# Baseball winner odds after high-scoring games

## Decision rule

Use [v44](v44.csv) and the [baseball benchmark](baseball_runs.md).
Develop on 2004–13 and 2020–22. Freeze one calculation before
evaluating MLB 2014–19 and 2023–25 separately. Restart each season
and also retain history from 2004 or 2020 respectively. Score after
two or more results including a win. Forecast an entire date before
learning any result from it, including doubleheaders.

Require lower game-weighted half Brier and natural log loss in all
four comparisons. Also require both scores to improve after
[swings in form](swing.md), pooling the two evaluation periods under
each history. Require no net loss of correct picks across periods
under each history, both overall and after swings. Split credit among
joint favorites. Preserve draws, first appearances, neutral forecasts,
Quick, Adaptive, training and all other sports. Use swing labels only
for reporting. Resample whole seasons in pairs. These historical
games have informed earlier studies. Do not retune after evaluation.

## Calculation

Use the league mean total runs per game from all earlier dates this
season. For each team, find the fraction of its games in the previous
28 days of the season in which total runs by both sides reached at
least 1.25 times that mean. Apply today's threshold to both teams'
histories. Count every completed game with a valid pair of scores,
including each game of a doubleheader. Skip neutral fixtures, zero
league scoring and teams with fewer than 15 such games in the window.

Add 0.10 times the visitor's fraction minus 0.10 times the host's
fraction to home win log odds conditional on a decisive result.
This can move log odds by at most 0.10. A team with fewer high-scoring
games gets a small boost. This measure cannot distinguish pitching,
batting, park effects or schedule strength.

## Development

We examined past venues, rematches, winning margins, low and high
scores, shutouts and close games across several windows. For the
frequency of high-scoring games we compared fixed and league-relative
thresholds, windows in games and days, and multipliers from 0.08 to
0.25. Four weeks at 1.25 times league scoring improved both losses
in every season at small multipliers. We chose 0.10 because it also
helped picks in both periods under each history. Searching so many
alternatives makes the development scores optimistic.

The [development replay](baseball_high_development.csv) gained 13
correct picks with season restarts and 21 with continuous history.
On the 9,801 games after swings it gained nine and seven respectively.
The 2020–22 restart sample alone lost four picks after swings.

## Evaluation

**Keep v44.** The [paired scores](baseball_high.csv) show 11 more
correct picks in 21,809 games with restarts and five fewer in 21,866
with continuous history. The histories overlap. Over 7,107 games
after swings the trial lost 15 and six correct picks respectively.
It also raised both losses on those games under both histories.

Changes below are trial minus v44. Negative loss changes and positive
pick changes favor the trial.

| History | MLB sample | Games | Half Brier | Log loss | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| Restart | 2014–19 | 14,539 | −0.000009 | −0.000018 | 282 | +16 |
| Restart | 2023–25 | 7,270 | −0.000003 | −0.000012 | 119 | −5 |
| Restart | After swings, both periods | 7,107 | +0.000003 | +0.000006 | 137 | −15 |
| Continuous | 2014–19 | 14,577 | −0.000010 | −0.000020 | 210 | +4 |
| Continuous | 2023–25 | 7,289 | +0.000013 | +0.000021 | 119 | −9 |
| Continuous | After swings, both periods | 7,107 | +0.000008 | +0.000019 | 118 | −6 |

Both losses improved in only three of nine seasons under either
history. All six half Brier intervals from 20,000 paired whole-season
resamples included zero. In the 2,365 games after swings in 2023–25,
both losses rose in all three seasons. The trial lost 12 picks there
with restarts and seven with continuous history.

The initial log loss slope for 2023–25 continuous history was small
but positive (+0.000000156 per unit of the trial). With fixed draws
and the scoring floor inactive, log loss is convex in the decisive
log odds. Even a smaller positive multiplier fails that comparison.

## Can a fixed average recover the losses?

This is a diagnostic using the evaluation results. We tested the
scope for averaging v44 with four forecasts that keep the v44 draw
probability. The four are this trial, [less weight on Quick](baseball_quick.md),
[season run totals](baseball_runs.md) and [extra weight on wins](baseball_weights.md).
Use nonnegative weights summing to one, fixed across games.
Only two required comparisons are needed here. Let R be mean half
Brier on 2023–25 games with continuous history and S the same score
after swings across both periods with continuous history. Improving
both requires lowering R + S/4. Overlap between these samples does
not affect that implication. The quarter is a diagnostic weight.
The adoption criteria stay unchanged.

For averages of probabilities, half Brier is convex. Its derivative
at v44 toward each trial gives a lower bound on the change. Weight
the four derivatives by the proposed trial weights and add them to
bound the change for the average.

For averages of final log odds, half Brier can be locally concave.
Use the [curvature calculation](nfl_points.md) with a common range
for every trial. The replay checks each log odds change is within
±0.201. The extra 0.001 allows for rounding at the 0.20 cap.
Let p be conditional home win probability, m the probability of a
decisive result and y equal to 1, 0 or −1 for a home win, draw or
visitor win. Set g = 2p − 1. The first and second derivatives in
log odds are

    D = m p(1−p) (m g − y)
    H = m p(1−p) [2m p(1−p) − g(m g − y)]

The bracket is concave in p. Evaluate it at both ends of the common
range, take the minimum of those values and zero, and multiply by
m/4 to give a nonpositive lower bound C on H. For a shift x, the
loss change is at least D x + C x²/2. This quadratic is concave,
so at a weighted average of shifts its value is at least the
weighted average of its values. Include v44 as a zero shift. These
bounds apply separately to each game before taking sample means.

The [replay](baseball_mixtures.py) reproduces every trial's continuous
scores against v44 before computing the [bounds](baseball_mixtures.csv).
Each entry below is a lower bound on the change in R + S/4 per unit
weight, multiplied by one million for readability.

| Trial | Probability average | Log odds average |
|---|---:|---:|
| Recent high scores | +2.287 | +2.146 |
| Less weight on Quick | +19.292 | +18.911 |
| Season run totals | +11.960 | +11.716 |
| Extra weight on wins | +3.095 | +2.995 |

Every entry is positive. Any such average with positive weight on
at least one trial must raise R + S/4, so it cannot lower both
required half Brier scores. This rules out fixed averages of these
forecasts on these games. It leaves open other features or weights
learned from earlier dates that vary by matchup.

## Reproduction

Use the [pinned MLB files](records.md#reproduction). The [trial](baseball_high.py)
checks the saved results, including the expected failed comparisons.
The final command checks the four original continuous replays and
their bounds along with the [later five-game trial](baseball_streak.md).

```sh
python -m research.league_blend.baseball_high --development --check
python -m research.league_blend.baseball_high --check
python -m research.league_blend.baseball_mixtures --check
```

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
