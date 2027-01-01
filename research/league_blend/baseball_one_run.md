# One-run baseball games at home and away

## Decision rule

Compare against v54 with the [baseball winner benchmark](baseball_runs.md).
Develop on MLB 2004–13 and 2020–22. Freeze one calculation before
evaluating 2014–19 and 2023–25 separately. Use automatic draws and
no promotion. Restart each season and separately carry history from
2004 or 2020. Score after two earlier results including a win.
Forecast each date before learning any of its results, including
doubleheaders.

Require lower game-weighted half Brier and natural log loss in all
four comparisons. Require both losses to fall after [swings in form](swing.md)
pooled across periods with each history. For each history also require
at least as many correct picks across periods overall and after swings,
sharing credit equally for tied favorites. Resample whole seasons in
pairs 20,000 times. Keep swing labels out of forecasts. Preserve Quick,
Adaptive, draw chances, rating updates, debuts, neutral fixtures and
other sports. These games have appeared in earlier studies. Do not
tune to the evaluation results.

## Calculation

Count earlier games this season by venue, excluding neutral sites.
For each team compute the following value separately as host and
visitor. Count every game of a doubleheader. Either a win or a loss
by exactly one run counts as a one-run game.

```text
rate = (one-run games − 0.30 × games) / (20 + games)
balance = rate at home − rate away
shift = clip(0.20 × (host balance − visitor balance), −0.10, 0.10)
```

This compares two fractions after adding 20 games with six one-run
results at each venue. Add the shift to final home win log odds
conditional on a decisive outcome. Skip neutral games and fixtures
where either team lacks a non-neutral game this season.

## Development

The distribution of margins may vary by venue. For example, a host
can end the game as soon as it takes the lead in the final inning.
A team's record of narrow games could reflect the teams it faced,
scoring conditions or chance. The designated host cannot always tell
us which ballpark was used.

We compared totals, absolute and squared margins and one-run games.
We tested home records alone, differences between home and away,
changes to confidence and changes to winner odds. We also varied
weights, shrinkage and the use of a fixed or running league rate.
The fixed 30% rate avoids relying on the first few league scores.
We chose a weight of 0.20 with 20 prior games because both probability
losses fell and picks improved in each period under both histories.
The development results reflect that selection. Removing 2021 reversed
the half Brier improvement in 2020–22 under both histories.

| MLB sample | History | Games | Half Brier, v54 → trial | Log loss, v54 → trial | Picks changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 2004–13 | Restart | 24,207 | 0.2451334 → 0.2451082 | 0.6837950 → 0.6837472 | 753 | +31 |
| 2020–22 | Restart | 5,735 | 0.2419710 → 0.2419479 | 0.6769546 → 0.6769115 | 115 | +1 |
| After swings, both periods | Restart | 9,801 | 0.2440963 → 0.2440273 | 0.6812968 → 0.6811600 | 292 | +6 |
| 2004–13 | Continuous | 24,295 | 0.2443742 → 0.2443447 | 0.6823012 → 0.6822438 | 615 | +37 |
| 2020–22 | Continuous | 5,755 | 0.2411979 → 0.2411597 | 0.6753385 → 0.6752632 | 92 | +10 |
| After swings, both periods | Continuous | 9,801 | 0.2434668 → 0.2433874 | 0.6800143 → 0.6798548 | 260 | +20 |

The [development replay](baseball_one_run_development.csv) gained
32 correct picks overall with restarts and 47 with continuous history.
In 2020–22 alone, the trial lost five correct picks after swings with
restarts. The earlier period more than offset that loss.

## Evaluation

**Keep v54.** Across both periods the trial gained 17 correct picks
with restarts and 13 with continuous history. After swings, it lost
12 and nine respectively. Half Brier and log loss rose in all six
required comparisons. The [paired results](baseball_one_run.csv)
include separate swing results for each period. The two histories
cover many of the same games.

| MLB sample | History | Games | Half Brier, v54 → trial | Log loss, v54 → trial | Picks changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 2014–19 | Restart | 14,539 | 0.2444721 → 0.2444873 | 0.6826629 → 0.6826920 | 346 | +14 |
| 2023–25 | Restart | 7,270 | 0.2446533 → 0.2446978 | 0.6823350 → 0.6824239 | 185 | +3 |
| After swings, both periods | Restart | 7,107 | 0.2453250 → 0.2453869 | 0.6850961 → 0.6852227 | 166 | −12 |
| 2014–19 | Continuous | 14,577 | 0.2435769 → 0.2435920 | 0.6807709 → 0.6807994 | 306 | +10 |
| 2023–25 | Continuous | 7,289 | 0.2434804 → 0.2435244 | 0.6798702 → 0.6799589 | 179 | +3 |
| After swings, both periods | Continuous | 7,107 | 0.2446528 → 0.2447151 | 0.6835916 → 0.6837195 | 171 | −9 |

The difference between games after swings and the remaining games
was particularly clear for winner picks. Of 531 changes with restarts,
166 came after swings. The other 365 changes gained 29 correct picks.
With continuous history, 171 of 485 changes came after swings.
The remaining 314 gained 22 correct picks. We did not use swing labels
to decide when to make predictions.

Half Brier fell in three of nine evaluation seasons with restarts
and four with continuous history. Both losses rose in 2024 and 2025
under both histories. For every required comparison, paired 95%
intervals for the changes in half Brier, log loss and accuracy all
included zero.

### Would a smaller adjustment pass?

No. For the 2023–25 games, every positive fraction of the chosen
weight up to one would increase log loss with either history. The
[log loss bound](baseball_weights.md) uses a tangent at the baseline
and accounts for the cap on log odds. Dividing by that fraction,
the lower bound on mean log loss change exceeds +0.000053 under
both histories. After swings across both periods it exceeds +0.000088
with restarts and +0.000090 with continuous history. This calculation
does not rule out smaller weights on 2014–19 alone.

### Would an average of the previous trials help?

We extended the [six-trial comparison](baseball_road.md#limits-of-fixed-averages)
with the [opponents' home margins](baseball_hosts.md) and the one-run
rule. All eight use the same baseball forecast as their baseline.
We used evaluation results for this diagnostic only. We did not
select a new model or forecast weights from them.

Consider v54 and those eight alternatives, using a single set of
nonnegative weights summing to one across all games and both histories.
We checked averages of probabilities and averages of final decisive
log odds with draw chances fixed. For either approach, any average
that passes must include both the four-day road rule and five-game
rule and give **less than 7.5% weight to the one-run trial**. This
is a necessary condition. We have no evidence that meeting it suffices.

For clarity, let A and B be mean half Brier changes in 2023–25 with
restarts and continuous history. Let C and L be mean half Brier and
log loss changes after swings across both periods with continuous
history. Let T be the continuous half Brier change for 2014–19.

The [calculation](baseball_bounds.py) checks these inequalities using
the [original bounds](baseball_bounds.csv) and [two additions](baseball_bounds_additions.csv).
It uses convexity for probability averages and log loss, and the
[half Brier curvature bound](baseball_high.md) for log odds averages.

- Without the road rule, every alternative has a positive lower
  bound on B + C/8 + 0.12 × T. The extra term accounts for the
  poor 2014–19 result of the opponents' home margins rule.
- Without the five-game rule, all other alternatives have a positive
  lower bound on B + L/4.
- In millionths, the lower bound on (5A + 11B + 6C)/22 exceeds
  +31.4 for the one-run rule and −2.52 for every other forecast.
  At 7.5% weight the combined bound already exceeds zero since
  0.075 × 31.4 − 0.925 × 2.52 = 0.024. Increasing its weight makes
  the bound larger. At least one of those scores must worsen.

## Reproduction

Use the [historical MLB inputs](records.md#reproduction).
The [replay](baseball_one_run.py) checks coverage, scores, unchanged
controls and decisions. The first bounds command verifies the original
six trials. The second replays the two additions and checks all eight
together.

```sh
python -m research.league_blend.baseball_one_run --development --check
python -m research.league_blend.baseball_one_run --check
python -m research.league_blend.baseball_bounds --check
python -m research.league_blend.baseball_bounds --additions --check
python -m pytest -q research/test_league_blend_study.py -k 'one_run or baseball_bounds'
```

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
