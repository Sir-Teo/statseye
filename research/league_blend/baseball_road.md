# Baseball visitors after four consecutive away dates

## Decision rule

Follow the [baseball confidence benchmark](baseball_streak.md) against
[v47](v47.csv). The baseball forecasts have been unchanged since v36.
Develop on MLB 2004–13 and 2020–22. Freeze one rule before evaluating
2014–19 and 2023–25 separately. Restart every season and separately
carry earlier results from 2004 or 2020. Withhold the entire UTC date,
including doubleheaders. Start after two earlier results including a win.

Require strictly lower game-weighted half Brier and natural log loss in
all four comparisons. Also require both losses to fall after [swings in
form](swing.md), pooling the two evaluation periods under each history.
Use swing labels only for reporting. Preserve every joint favorite,
draw chance, Quick and Adaptive forecast, training update, debut,
neutral fixture and other sport. Resample whole seasons in pairs.
These historical scores have informed earlier studies. Keep the rule
fixed after evaluation.

## Calculation

Use only earlier dates in the current season. Require at least two
previous games for each team and a non-neutral fixture. Check whether
the visitor played away on each of the four immediately preceding
calendar dates. Count a doubleheader as a single date. A missing date
or any home or neutral game on those dates disqualifies the visitor.

When the visitor qualifies, let z be the final v47 log odds of a home
win given a decisive outcome. Add the smaller of 0.03 and half the
absolute value of z, keeping the draw probability fixed. Skip the
change if the set of joint favorites would change. This increases the
host's chance by at most 0.75 percentage points. The file supplies
dates and team roles. It cannot establish distance traveled, fatigue
or the actual ballpark.

## Development

We compared earlier venue roles, repeat opponents, changes in role
after days off, the share of recent fixtures at home and time spent
away. We checked both games and calendar dates, thresholds from two
to eight dates, gradual changes around those thresholds and several
weights. We selected four consecutive dates because the direction
held across both development periods and histories. A change of 0.03
without the limit near even odds cost seven correct picks with
restarts. With that limit, changes from 0.02 through 0.05 all
improved both probability scores in the six development comparisons.
We chose 0.03, which performed well on 2004–13 without depending
on one precise weight. These choices favor development scores.

On the [development games](baseball_road_development.csv), half Brier
fell in seven of ten earlier seasons and two of three later seasons
with restarts. With continuous history it fell in six and two. The
two histories cover many of the same games.

## Evaluation

**Keep v47.** The [paired replay](baseball_road.csv) improved both
losses slightly in 2023–25. Both worsened in 2014–19 and in the
pooled comparisons after swings. The losses after swings rose even
within the more recent period. Every favorite stayed the same.

| History | Sample | Games | Affected | Half Brier, v47 → trial | Log loss, v47 → trial |
| --- | --- | ---: | ---: | ---: | ---: |
| Restart | 2023–25 | 7,270 | 1,914 | 0.2446533 → 0.2446515 | 0.6823350 → 0.6823341 |
| Continuous | 2023–25 | 7,289 | 1,914 | 0.2434804 → 0.2434757 | 0.6798702 → 0.6798615 |
| Restart | 2014–19 | 14,539 | 3,999 | 0.2444721 → 0.2444846 | 0.6826629 → 0.6826915 |
| Continuous | 2014–19 | 14,577 | 3,999 | 0.2435769 → 0.2435925 | 0.6807709 → 0.6808074 |
| Restart | After swings | 7,107 | 1,990 | 0.2453250 → 0.2453569 | 0.6850961 → 0.6851659 |
| Continuous | After swings | 7,107 | 1,990 | 0.2446528 → 0.2447004 | 0.6835916 → 0.6836930 |

Removing 2023 from scoring reverses both recent improvements with
each history. The paired 95% intervals from 20,000 resamples of
whole seasons include zero for both losses in all six comparisons.
The slope of mean log loss at zero weight on the final adjustment
was positive in 2014–19 and after swings in both histories. Since
that loss is convex in a fixed log-odds change at fixed draw mass,
shrinking the final shifts by a common factor cannot make the rule pass.

## Limits of fixed averages

We extended the [earlier analysis](baseball_streak.md#could-an-average-of-these-forecasts-help)
to all six trials and both histories. This is a diagnostic using known
scores. We did not choose a model on these outcomes.

Consider a fixed average of v47 and any of the six trial forecasts.
Use nonnegative weights summing to one and keep the same weights for
all games in both histories. We checked averaging the probabilities
and averaging the final decisive log odds with the draw estimate fixed.

**A successful fixed average would have to include both the four-day
road rule and the [five-game rule](baseball_streak.md).** Even then,
at least one of three required half Brier comparisons would improve
by less than 0.0000026 or worsen. This does not establish that any
fixed average passes. It leaves open forecasts that use new information
or learn changing weights from past games.

Let A and B be mean half Brier over 2023–25 with season restarts
and continuous history respectively. Let C and L be mean half Brier
and log loss after swings across both evaluation periods with
continuous history. Every one of these scores must fall for adoption.

The [calculation](baseball_bounds.py) uses the [per-game bounds](baseball_high.md)
on changes from v47. For probability averages both losses are convex
along the segment of eligible predictions, so their slopes at v47
provide lower bounds. For averages of decisive log odds, log loss is
convex and the half Brier bound also includes a curvature allowance.
The [results](baseball_bounds.csv) reproduce all five previously
reported continuous comparisons as well as the new ones.

* Without the road rule, each trial has a positive lower bound for
  the change in B + C/8. No such blend can lower both B and C.
* Without the five-game rule, each remaining trial has a positive
  lower bound for B + L/4. No such blend can lower both B and L.

To bound the smallest improvement available across the three half
Brier scores, use the weighted mean (5A + 11B + 6C)/22. We chose these
coefficients after inspecting the bounds, solely to check the size
of the possible gain. They apply only to the benchmark scores.
The table shows lower bounds on the change in that mean, multiplied
by one million. The v47 contribution is zero.

| Trial | Probability average | Log odds average |
| --- | ---: | ---: |
| Recent high scores | −2.373 | −2.469 |
| Less weight on Quick | +22.458 | +22.192 |
| Season run totals | +9.673 | +9.500 |
| Extra weight on wins | +4.585 | +4.519 |
| Five-game record and margins | −2.479 | −2.515 |
| Four straight away dates | −2.351 | −2.487 |

Any permitted weighted average of the bounds stays above −2.6
millionths. If all three half Brier scores fell by at least 2.6
millionths, their weighted mean would also fall by at least that
much, contradicting the bound.

## Reproduction

Use the [pinned MLB inputs](records.md#reproduction). The [paired
trial](baseball_road.py) checks both snapshots and the original
baseball controls. The last command replays the six trials against
the same baseline, verifies game counts and scores and checks the
three inequalities.

```sh
python -m research.league_blend.baseball_road --development --check
python -m research.league_blend.baseball_road --check
python -m research.league_blend.baseball_bounds --check --workers 6
```

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
