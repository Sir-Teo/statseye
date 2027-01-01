# Baseball winner forecasts using earlier opponents' home margins

## Decision rule

Use the [baseball benchmark for changes of favorite](baseball_runs.md)
against [Blend v48](v48.csv). Develop on MLB 2004–13 and 2020–22.
Freeze one calculation before evaluating 2014–19 and 2023–25
separately. Restart each season and separately retain history from
the beginning of the corresponding development period. Score after
at least two results including a win. Forecast the entire date before
learning any result from that date, including doubleheaders.

Require strictly lower game-weighted half Brier and natural log loss
in all four comparisons. Require both improvements after [swings in
form](swing.md) pooled across the two periods under each history.
Also require no net loss of correct picks across periods either
overall or after swings under either history. Share credit among tied
favorites. Keep swing labels out of the model. Preserve Quick,
Adaptive, draws, debuts, neutral forecasts, rating updates and all
other sports. Resample whole seasons in pairs 20,000 times. These
historical games have informed earlier research. Do not retune the
rule after evaluation.

## Calculation

Consider all earlier non-neutral games in the current season.
For a team T and each opponent O already faced, find O's home
games against visitors other than T. Let N count those games and
M be the sum of O's signed run margins in them. Let S be the
league margin scale available before today's forecasts. As in the
[existing schedule rating](baseball_schedule.md), subtract 0.08
per home game in units of S.

    opponent value = (M / S − 0.08 × N) / (15 + N)
    schedule = sum of opponent values over meetings / (60 + team games)
    shift = clip(home schedule − away schedule, −0.10, +0.10)

Count each meeting separately, whether home or away. Recompute
opponent values using all eligible completed dates before today.
Excluding direct meetings prevents a team from raising its own
schedule estimate by losing badly on the road. The restriction to
opponents' home games also limits the variety of venues contributing
to each opponent's estimate. The inputs record the designated host,
so we cannot identify the actual park in every game.

Add the shift to final v48 log(home / away), holding the draw chance
fixed. Skip neutral fixtures, a missing scale and teams without
earlier non-neutral games this season.

## Development

We explored home and away splits of results, margins, scoring totals,
forecast errors and opponent strength. A trial using squared run
totals in each team's current role lost its earlier period gain when
we removed 2012. For earlier opponents we compared home, away and
combined results, with and without direct meetings. We tested several
weights and amounts of shrinkage. We chose home margins against other
visitors, with a penalty of 15 for each opponent and the existing
60-game penalty for the team. We used a weight of one. A weight of
0.8 also improved both probability scores and added correct picks
overall and after swings in each history.

In the [paired development replay](baseball_hosts_development.csv),
the half Brier improvement in each period and history survived
dropping any one season. Both scores fell in seven of ten earlier
seasons and all three recent seasons under both histories. Correct
picks increased by 18 with restarts and 21 with continuous history.
After swings the gains were 11 and nine. The histories overlap and
the search favors these results.

## Evaluation

**Keep v48.** Correct picks increased in all four full samples.
The trial gained 13 picks in 21,809 games with restarts and 15
in 21,866 games with continuous history. It lost 15 after swings
with restarts. Only one of six required comparisons improved on
both probability scores. The historical evaluation does not
establish that the pick gains would persist.

The [paired scores](baseball_hosts.csv) include separate swing
results for each period. The table gives trial minus v48. Negative
loss changes and positive pick changes favor the trial.

| History | MLB sample | Games | Half Brier change | Log loss change | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| Restart | 2014–19 | 14,539 | +0.00007760 | +0.00016077 | 375 | +5 |
| Restart | 2023–25 | 7,270 | −0.00000300 | −0.00000113 | 136 | +8 |
| Restart | After swings, both periods | 7,107 | +0.00005388 | +0.00010704 | 183 | −15 |
| Continuous | 2014–19 | 14,577 | +0.00008311 | +0.00017348 | 327 | +3 |
| Continuous | 2023–25 | 7,289 | +0.00000703 | +0.00001973 | 106 | +12 |
| Continuous | After swings, both periods | 7,107 | +0.00006079 | +0.00012007 | 152 | +10 |

In the full samples, both losses fell in just two of nine seasons
under either history. The paired 95% intervals for the change in
accuracy included zero in each required comparison. In 2014–19,
the half Brier intervals were +0.000019 to +0.000144 with restarts
and +0.000022 to +0.000149 with continuous history. Even excluding
2019, the season with the largest increase, both losses rose
over the remaining five seasons under both histories.

## Could a smaller weight pass?

For any multiplier w above zero and at most one, multiply the raw
schedule difference by w before applying the cap. The [log loss
bound](baseball_weights.py) uses the tangent at v48. Between any
two clipping points that tangent is linear in w plus a constant.
Dividing by w gives a monotone or constant function there, so the
minimum is at a clipping point, at one or in the limit near zero.

In 2014–19, the resulting lower bounds on mean log loss change
divided by w exceeded +0.000110 with restarts and +0.000123 with
continuous history. After swings across both periods they exceeded
+0.000056 and +0.000069. Thus every smaller positive weight would
still raise log loss in those four comparisons. We did not use
these results to select a new weight or a subset of games.

## Reproduction

Use the [pinned historical MLB inputs](records.md#reproduction).
The [paired replay](baseball_hosts.py) checks the stored scores,
coverage, controls and decision.

```sh
python -m research.league_blend.baseball_hosts --development --check
python -m research.league_blend.baseball_hosts --check
python -m pytest -q research/test_league_blend_study.py -k baseball_hosts
```

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
