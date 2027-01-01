# Large baseball margins five games earlier

## Decision rule

Use the [baseball benchmark](close.md) with [v33](v33.csv) as the
control. Develop on MLB 2004–13 and 2020–22. Score 2014–19 and 2023–25
separately, each with season restarts and with history from the start
of the corresponding development period. Score after two earlier
results including a win. Withhold the entire date, including both
games of doubleheaders. The evaluation seasons have appeared in
previous studies. Freeze one rule before scoring them.

Require lower game-weighted half Brier and natural log loss in all
four comparisons. Also require no net loss of correct picks across
the two periods under each history, both overall and after a
[swing in form](swing.md). Share credit for joint favorites. Keep
Quick, Adaptive, draw probabilities, debut forecasts, learning and
other sports unchanged. Resample whole seasons for uncertainty.

## Fixed calculation

Look for a repeating pattern in the scores. For each team, require
exactly one game six days earlier and exactly four games on the
intervening dates, all in the current season. An intervening
doubleheader counts twice. If the single game's absolute run margin
was at least the league margin scale available before today's games,
give the team +1 for a win or −1 for a loss. Otherwise give it zero.
The [scale](../../src/statseye/adaptive.py) is the root mean square
of earlier margins with extreme values capped as they enter the
history.

If both teams have appeared before, add 0.02 times the home team's
value minus 0.02 times the away team's value to the decisive home
win log odds. This moves a 50% chance by about half a percentage
point for one qualifying result, or one point for opposite results.
The correction can change the favorite.

The inputs omit starting pitchers. The schedule could line up with
a pitching rotation, but this comparison cannot identify who played.
[Completion dates](data.py) for suspended games can also differ from
the date the game started.

## Development

We compared lags by game count and by date, combinations of the two,
venue, repeat opponents, past odds, margins and unexpected results.
Five games back alone gave conflicting signals across periods. A
large margin five games and six days earlier was more consistent.
We tried several magnitude thresholds and weights, including
continuous adjustments that lost correct picks after swings. The
selected rule uses the existing margin scale to avoid dependence
on score units. Searching many variants makes development results
optimistic.

Across the development periods, both losses fell in each of the four
comparisons. The trial gained 22 correct picks in 29,942 games with
restarts and 34 in 30,050 with continuous history. After swings the
respective gains were ten and four, although both probability scores
worsened slightly after swings in 2004–13 under both histories.

## Evaluation

**Keep v33.** The probability scores improved in 2014–19 and worsened
in 2023–25 under both histories. The trial gained seven correct picks
in 21,809 games with season restarts and lost four in 21,866 games
with continuous history. After swings it lost four picks with restarts
and six with continuous history. The histories overlap.

| MLB seasons | History | Games | Half Brier, v33 → trial | Log loss, v33 → trial | Favorites changed | Net correct |
|---|---|---:|---|---|---:|---:|
| 2014–19 | Restart | 14,539 | 0.244489 → 0.244457 | 0.682695 → 0.682630 | 91 | +5 |
| 2014–19 | Continuous | 14,577 | 0.243579 → 0.243551 | 0.680774 → 0.680718 | 65 | −3 |
| 2023–25 | Restart | 7,270 | 0.244671 → 0.244697 | 0.682371 → 0.682424 | 38 | +2 |
| 2023–25 | Continuous | 7,289 | 0.243499 → 0.243529 | 0.679908 → 0.679966 | 47 | −1 |

The direction of the forecast error reversed. In 2014–19 with restarts,
teams receiving a boost won 1,489 of 2,789 affected games. Blend had
expected 1,434 wins and the trial expected 1,449. In 2023–25, boosted
teams won 801 of 1,570 affected games. Blend already expected 815
wins and the trial raised this to 823. The same pattern held with
continuous history.

After swings the two probability losses fell in every comparison,
even though the pick count fell in all four. Across 7,107 such games,
the trial changed just 34 favorites with restarts and 28 with continuous
history. A small change in probability can reverse the favorite when
the two sides are close.

We resampled whole seasons 20,000 times, keeping each pair of forecasts
together. In 2014–19 the paired 95% intervals for the change in half
Brier were −0.000053 to −0.000012 with restarts and −0.000048 to
−0.000010 with continuous history. In 2023–25 they were −0.000015
to +0.000081 and −0.000012 to +0.000084 respectively. The intervals
for pick accuracy included zero in all four comparisons. The recent
period has only three seasons.

## Would a smaller adjustment pass?

No. In 2023–25, [the derivative of mean log loss](paired.py) at zero
weight on the proposed log-odds adjustment was +0.0000392 with
restarts and +0.0000449 with continuous history. Log loss is convex
along this path with fixed draws, and no realized probability reaches
the scoring floor. Every smaller positive weight still raises log
loss in these games. Mixing the two forecasts directly also gives
positive initial derivatives for both losses in both recent histories.

## Reproduction

Use the [local MLB setup](records.md#reproduction). The
[replay](baseball_cycle.py) verifies the control against the
[previous baseball scores](baseball_records.csv), checks each
log-odds adjustment and reproduces the [paired scores](baseball_cycle.csv)
and decision.

```sh
python -m research.league_blend.baseball_cycle --development --workers 4
python -m research.league_blend.baseball_cycle --check --workers 4
```

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
