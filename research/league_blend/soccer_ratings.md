# Soccer ratings that revisit earlier opponents

## Decision rule

Compare one fixed change to [v37](v37.csv) against the
[soccer win benchmark](soccer_history.md). Develop on seasons starting
in 2010–18 in the top English and German divisions. Evaluate on
2019–24 in those leagues and check transfer on all available seasons
of the other 20 divisions. Earlier studies used these historical
archives. Freeze the rule before evaluation and do not retune it on
those results.

Require strictly lower game-weighted half Brier and natural log loss
on each sample and in the pooled 2–99 range of earlier league results
under each history. Across all 22 divisions also require at least as
many correct picks under each history, sharing credit among joint
favorites. Report every division and history range. Use promotion
and automatic draws. Score from two earlier results including a win,
withholding all results on the forecast date. Restart each season
and separately use continuous history from the start of each file.
Preserve Quick, Adaptive, draw probabilities, existing rating updates,
first appearances and forecasts in other sports.

## Calculation

A team may have faced strong opponents before those opponents
established their records. Refit a separate set of team ratings
after every complete date, using all matches this season. Use
the league's root mean square goal difference S as known before
the forecast. Define the adjusted margin on each earlier fixture
as the home goal difference divided by S minus 0.225 for home
advantage. Subtract nothing at neutral venues.

Estimate one rating per team by minimizing squared errors between
the adjusted margins and the differences in ratings. Add a penalty
of ten times the sum of squared distances from starting ratings.
Start each team at 90% of its last rating in the immediately
preceding season in the file, or zero if absent. Keep the starting
rating through the team's first match. Fit goal differences and
venue indicators separately so that today's scale applies to
carried ratings too.

With at least 20 earlier league results and two teams previously
seen, take twice the host's rating minus twice the visitor's and
add 0.45 at non-neutral venues. Move the home win log odds given
a decisive result 15% toward this target, limiting the move to
±0.25. Preserve the probability of a draw and split the remaining
probability using the new odds.

## Development

We compared raw goal differences, capped margins, square roots of
margin sizes with the original signs and results alone. We varied
the penalty, carryover, conversion to log odds and weight on the
new ratings. We also tried measuring the change from Blend's own
margin rating. A move toward ratings fitted to the full goal
differences improved both probability losses in each division
under both histories. The first 2–19 results were an exception.
We compared waiting for 20 league results with requiring more team
appearances and phasing in the adjustment gradually. Selection on
these matches makes the development results optimistic.

| History | Games | Half Brier, v37 → trial | Log loss, v37 → trial | Net correct |
|---|---:|---:|---:|---:|
| Restart | 6,047 | 0.298580 → 0.298470 | 1.000521 → 1.000172 | +5 |
| Continuous | 6,159 | 0.292866 → 0.292822 | 0.984090 → 0.983888 | +10 |

## Evaluation

**Keep v37.** Both probability losses rose in the main sample under
both histories. Germany improved on both measures. England's losses
more than offset those gains. In England the trial also lost seven
correct picks with restarts and three with continuous history. In
Germany it gained three with restarts and broke even with continuous
history.

See the [paired scores](soccer_ratings.csv) for all divisions. The
last column gives the net change in correct picks.

| Sample | History | Games | Half Brier, v37 → trial | Log loss, v37 → trial | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | 0.3004652 → 0.3005246 | 1.0050990 → 1.0052958 | 51 | −4 |
| England and Germany | Continuous | 4,116 | 0.2935815 → 0.2936460 | 0.9857918 → 0.9859879 | 39 | −3 |
| Other 20 divisions | Restart | 36,929 | 0.3082372 → 0.3081819 | 1.0272170 → 1.0271271 | 342 | −6 |
| Other 20 divisions | Continuous | 37,413 | 0.3049643 → 0.3049097 | 1.0177745 → 1.0176317 | 378 | +8 |
| All 22 divisions | Restart | 40,963 | 0.3074718 → 0.3074278 | 1.0250388 → 1.0249772 | 393 | −10 |
| All 22 divisions | Continuous | 41,529 | 0.3038362 → 0.3037934 | 1.0146047 → 1.0144955 | 417 | +5 |

The first three ranges below partition the pooled results. The
last pair combines the two shorter ranges for the benchmark.

| Earlier league results | History | Games | Half Brier, v37 → trial | Log loss, v37 → trial | Favorites changed | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 2–19 | Restart | 1,852 | 0.3210341 → 0.3210341 | 1.0627316 → 1.0627316 | 0 | 0 |
| 2–19 | Continuous | 315 | 0.3203474 → 0.3203474 | 1.0614853 → 1.0614853 | 0 | 0 |
| 20–99 | Restart | 9,476 | 0.3147935 → 0.3146795 | 1.0460252 → 1.0458010 | 129 | −3 |
| 20–99 | Continuous | 1,610 | 0.3211081 → 0.3208431 | 1.0632342 → 1.0625473 | 26 | +4 |
| 100+ | Restart | 29,635 | 0.3042831 → 0.3042587 | 1.0159728 → 1.0159592 | 264 | −7 |
| 100+ | Continuous | 39,604 | 0.3030027 → 0.3029686 | 1.0122549 → 1.0121683 | 391 | +1 |
| 2–99 | Restart | 11,328 | 0.3158138 → 0.3157184 | 1.0487565 → 1.0485690 | 129 | −3 |
| 2–99 | Continuous | 1,925 | 0.3209837 → 0.3207620 | 1.0629480 → 1.0623735 | 26 | +4 |

## What drove the result?

Across the two main divisions, games where the favorite stayed the
same accounted for 75% of the increase in total half Brier with
restarts and 94% with continuous history. Their shares of the log
loss increase were 80% and 95%. The setback extended beyond the
games where the new estimate switched the pick.

A smaller weight on the same correction cannot pass the main log
loss requirement. The [slope at zero](paired.py) for scaling the
log-odds change was +0.000097 with restarts and +0.000128 with
continuous history. Log loss is convex along this path with fixed
draws, and no observed outcome reached the scoring floor.

Both losses fell in 11 of 20 transfer divisions with restarts and
15 with continuous history. Removing any one division from the
[transfer scores](soccer_ratings.csv) still left both losses lower
in each history. With continuous history France's top division
accounted for nine extra correct picks. The remaining 19 divisions
lost one correct pick in total.

We resampled the 20 divisions 20,000 times with both forecasts for
each match paired. These are the middle 95% intervals for the trial
minus v37, weighting each match equally.

| Transfer history | Half Brier | Log loss | Correct picks, percentage points |
|---|---:|---:|---:|
| Restart | −0.000111 to +0.000009 | −0.000272 to +0.000123 | −0.085 to +0.047 |
| Continuous | −0.000086 to −0.000022 | −0.000233 to −0.000043 | −0.070 to +0.111 |

The continuous transfer results are encouraging for probabilities.
Both accuracy intervals include zero. The two histories overlap,
and these intervals do not account for repeated use of the leagues.

## Reproduce

Use the [primary inputs](sports.md#reproduce) and [additional soccer
divisions](../entrants/README.md#reproduce). The [replay](soccer_ratings.py)
checks the [v23 soccer results](soccer_history.csv), which remained
unchanged through v37. It checks each forecast against the controls,
the saved scores by division and history, and the failed comparisons.

```sh
python -m research.league_blend.soccer_ratings --development --workers 4
python -m research.league_blend.soccer_ratings --check --workers 4
```
