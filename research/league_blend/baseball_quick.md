# Baseball forecasts when Quick and season ratings disagree

## Decision rule

Use the [baseball benchmark](baseball_weights.md) against v39.
[Baseball predictions](baseball_schedule.md) have been unchanged
since v36. Require lower game-weighted half Brier and natural log loss
in each of the four historical comparisons. Require both improvements
after [swings in form](swing.md) pooled over the two evaluation periods
under each history. Keep every favorite, including joint favorites,
draw probabilities, first appearances, Quick, Adaptive, model learning
and other sports unchanged. Use the swing label only for reporting.

Develop on MLB 2004–13 and 2020–22. Evaluate 2014–19 and 2023–25
separately, restarting each season and also retaining history from
2004 and 2020 respectively. Score from two earlier results including
a win. Withhold all results on a date, including doubleheaders.
The evaluation seasons recur in earlier studies. Use 20,000 paired
resamples of whole seasons to describe uncertainty.

## Calculation fixed before evaluation

Let S be the home win log odds from the existing [season rating
adjusted for opponent strength](baseball_schedule.md). This combines
wins and margins, counts the previous season at one third weight
and accounts for venue. Let Q be Quick's home win log odds given
a decisive result, after clipping the conditional probability to
0.005–0.995. Let z be the final v39 decisive home win log odds.

Add (S − Q) / 8 to z, limiting the change to 0.10 and half the
absolute value of z. Skip unavailable ratings and tied home and
away odds. Keep the original forecast if a draw would gain or lose
favorite status. Leave the draw probability untouched.

This shifts weight from Quick toward the season rating, even if
the final Blend probability already lies outside the range of the
two forecasts. It can move a 50% chance by at most 2.5 percentage
points before the favorite safeguard.

## Development

We examined the size and frequency of narrow and large margins,
home and away results, wins, and differences between the component
forecasts and season ratings. Several associations with past margins
varied by period. Moving away from Quick was more consistent.
We compared a shift toward the season rating, a shift away from
Quick and the combination above. We also tried adding weight to
one-run results, several shift sizes and allowing favorite changes.
We chose the existing opponent-adjusted rating and its one-eighth
weight to avoid fitting extra margin thresholds. Results on the
development seasons reflect these choices.

All six development comparisons passed. Half Brier fell in 12 of 13
seasons with restarts and nine with continuous history. For games
after swings, pooling obscured a loss in 2004–13 with continuous
history. Half Brier rose from 0.243863 to 0.243874 on those 7,861
games.

## Evaluation

**Keep v39.** Both probability scores worsened in all six required
comparisons. Each history covered the same nine evaluation seasons.
Only two seasons improved on half Brier under each history. No favorite
changed. The last two rows are subsets of the first four.

| MLB sample | History | Games | Half Brier, v39 → trial | Log loss, v39 → trial | Seasons with lower half Brier |
|---|---|---:|---:|---:|---:|
| 2023–25 | Restart | 7,270 | 0.2446533 → 0.2446875 | 0.6823350 → 0.6824032 | 0 of 3 |
| 2023–25 | Continuous | 7,289 | 0.2434804 → 0.2435034 | 0.6798702 → 0.6799169 | 1 of 3 |
| 2014–19 | Restart | 14,539 | 0.2444721 → 0.2444935 | 0.6826629 → 0.6827076 | 2 of 6 |
| 2014–19 | Continuous | 14,577 | 0.2435769 → 0.2436156 | 0.6807709 → 0.6808534 | 1 of 6 |
| After swings, pooled | Restart | 7,107 | 0.2453250 → 0.2454093 | 0.6850961 → 0.6852687 | 2 of 9 |
| After swings, pooled | Continuous | 7,107 | 0.2446528 → 0.2447362 | 0.6835916 → 0.6837594 | 2 of 9 |

With restarts, the trial raised total half Brier by 0.600 on the
7,107 games after swings and lowered it by 0.039 on the remaining
14,702 games. With continuous history, it raised total half Brier by
0.592 after swings and by 0.139 on the other 14,759 games. The 95%
interval for the mean change after swings was +0.000020 to +0.000146
with restarts and −0.000016 to +0.000174 with continuous history.
The small number of seasons limits what these intervals can establish
about future results.

### Would a smaller change help?

We checked three ways of reducing the shift without selecting a
replacement on evaluation games.

* Mixing the trial probabilities with v39 gave positive [initial
  slopes](paired.py) for half Brier and log loss on all six comparisons.
  Both losses are convex in probabilities. Even a small positive
  share of the trial would increase them here.
* Scaling the final capped log-odds change also gave positive initial
  slopes for log loss in every comparison. With draws fixed, log
  loss is convex in the decisive log odds.
* Shrinking the weight **before** the cap affects each game differently.
  The [lower bound on log loss](baseball_weights.py) uses the tangent
  at v39 and checks every weight where a cap starts to bind. For a
  fraction f of the proposed weight, with 0 < f ≤ 1, mean log loss
  after swings rises by at least 0.00012263 × f with restarts and
  0.00013724 × f with continuous history. The bound was inconclusive
  for 2014–19 overall with restarts. No smaller positive weight can
  pass both swing checks.

## Reproduction

Use the [local MLB records](README.md#reproduce-the-comparison).
The [paired replay](baseball_quick.py) checks the previous [baseball
controls](baseball_weights.csv), the [saved scores](baseball_quick.csv)
and all six decisions. It also verifies the path used for the bound.

```sh
python -m research.league_blend.baseball_quick --development
python -m research.league_blend.baseball_quick --check
```

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
