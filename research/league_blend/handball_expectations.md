# Handball results relative to pregame expectations

## Decision rule

Compare against [v43](v43.csv) on the [handball benchmark](handball_goals.md).
Develop on Bundesliga seasons starting in 2010–12. Fix one adjustment before
evaluating 2013–15 with promotion and automatic draws. Use season restarts
and separately carry history from 2010. Score after at least two earlier
results including a win. Withhold the complete forecast date. These
seasons have appeared in earlier studies. Keep the rule fixed after
evaluation.

Require lower game-weighted half Brier and natural log loss and at least
as many correct picks under each history. Give equal credit to joint
favorites. Preserve Quick, Adaptive, draws, neutral fixtures, season
debuts, rating updates and other sports. Report each season, affected
games and paired uncertainty by season.

## Calculation

A team that wins against a strong opponent beats a lower expectation
than a team that wins against a weak one. For each earlier game this
season, take the team's result (+1 for a win, 0 for a draw, −1 for a loss).
Subtract its **v43 pregame** win probability minus loss probability.
For games before Blend can make a forecast, use zero as the expected
result. The new adjustment never enters later expectations.

Divide each team's sum by its number of games plus four. Subtract
the visitor's rate from the host's. Add half the difference, clipped
to ±0.25, to the decisive home win log odds. Split the probability
remaining after draws using the new odds. Require an earlier result
this season for each team and skip neutral fixtures.

## Development

We compared margins, recent records, strength of earlier opponents,
the size and sign of forecasting errors and results by venue. We
tried records from the last three or eight games and the full season,
several weights, and omitting matches before forecasts were available.
Using the whole season and keeping the first results gave a gain in
correct picks with both histories at a weight of 0.5. The 2011
continuous scores worsened slightly. Selection on the development
games makes the pooled improvements optimistic.

| Development history | Games | Half Brier, v43 → trial | Log loss, v43 → trial | Net correct |
|---|---:|---:|---:|---:|
| Restart | 902 | 0.2048533 → 0.2033376 | 0.7236731 → 0.7184444 | +3 |
| Continuous | 913 | 0.1975341 → 0.1967819 | 0.6980939 → 0.6955080 | +1 |

## Evaluation

**Keep v43.** Half Brier rose under both histories. Log loss fell
with a restart and rose with continuous history. The trial lost
one correct pick with restarts and broke even with continuous
history. All 891 affected games in each replay are included in
the [paired comparison](handball_expectations.csv).

| Season starts | History | Games | Half Brier, v43 → trial | Log loss, v43 → trial | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 2013–15 | Restart | 904 | 0.2205452 → 0.2207150 | 0.7707434 → 0.7698301 | 21 | −1 |
| 2013 | Restart | 301 | 0.2272722 → 0.2266201 | 0.7968372 → 0.7942204 | 7 | +3 |
| 2014 | Restart | 336 | 0.2334594 → 0.2345367 | 0.8017250 → 0.8038646 | 9 | −3 |
| 2015 | Restart | 267 | 0.1967099 → 0.1966644 | 0.7023387 → 0.6995041 | 5 | −1 |
| 2013–15 | Continuous | 920 | 0.2097177 → 0.2103064 | 0.7318448 → 0.7329096 | 15 | 0 |
| 2013 | Continuous | 306 | 0.2159250 → 0.2167695 | 0.7533186 → 0.7552402 | 3 | 0 |
| 2014 | Continuous | 342 | 0.2220022 → 0.2234906 | 0.7654652 → 0.7695157 | 6 | −1 |
| 2015 | Continuous | 272 | 0.1872883 → 0.1864582 | 0.6654140 → 0.6617609 | 6 | +1 |

With restarts, v43 correctly picked eight of the 21 games where
the favorite changed. The trial got seven right. With continuous
history each forecast got five of 15 right. The other 905 games
accounted for the rise in both continuous probability losses.

Resampling the three seasons as paired blocks 20,000 times gave
the following 95% intervals for the trial minus v43. All include
zero. The histories overlap and three seasons from one league
give little evidence about future competitions.

| History | Half Brier change | Log loss change | Accuracy change in percentage points |
|---|---:|---:|---:|
| Restart | −0.000652 to +0.001077 | −0.002835 to +0.002140 | −0.893 to +0.997 |
| Continuous | −0.000830 to +0.001488 | −0.003653 to +0.004051 | −0.292 to +0.368 |

## Can a fixed average pass?

The [later comparison](handball_balance.md) adds a second draw
trial to the table and checks continuous draw error as well.
The results below refer to the original alternatives.

We extended the [four-trial check](handball_margins.md) on the
same evaluation matches. The [replay](handball_mixtures.py)
checks that the outcomes, seasons and control probabilities
match game by game. For Quick and Adaptive, we used each model’s
odds of winning given a decisive result with v43’s draw estimate.
These two rows therefore differ from the unmodified input forecasts.

**The nine handball trials alone cannot help as a fixed probability
average with v43.** In continuous history, the initial derivatives
of both losses toward every trial were positive. For example,
scaling the new pregame error adjustment from zero has a log loss
derivative of +0.000342290 in decisive log odds. For all eight trials
with fixed draws this derivative was positive, so averaging their
decisive log odds with v43 cannot reduce continuous log loss either.

**Adding Quick and Adaptive to the eight fixed-draw trials still
cannot lower half Brier under both histories with the same weights.**
The following calculation concerns probability averages. The
[full table](handball_mixtures.csv) includes log loss, pick changes
and development results. Each of the first two numeric columns
is the initial derivative of mean half Brier as we move from v43
toward one alternative.

| Alternative | Restart | Continuous | Continuous + 0.06 × restart |
|---|---:|---:|---:|
| [Win records](handball.md) | +0.000342054 | +0.000747358 | +0.000767881 |
| Earlier results relative to expectations | −0.000183311 | +0.000324649 | +0.000313651 |
| [Extra margin weight](strength.md) | −0.000740718 | +0.000052433 | +0.000007990 |
| [Confidence with short records](handball_confidence.md) | −0.000027107 | +0.000053087 | +0.000051461 |
| [Margins by venue](handball_margins.md) | +0.000320605 | +0.000198329 | +0.000217566 |
| [Refitted opponent ratings](handball_schedule.md) | −0.000255009 | +0.000170292 | +0.000154991 |
| [Recent away games](handball_away.md) | −0.000083404 | +0.000075237 | +0.000070233 |
| [Goal totals in wins](handball_goals.md) | +0.000076506 | +0.000004635 | +0.000009226 |
| Quick with v43 draws | −0.000167078 | +0.000309109 | +0.000299084 |
| Adaptive with v43 draws | +0.001184955 | −0.000065077 | +0.000006021 |

To see why this rules out a joint improvement, let each candidate
receive a nonnegative weight and let all weights including v43’s
sum to one. The [initial derivative](paired.py) toward that average
is the same weighted sum of the individual derivatives. The
derivative toward v43 itself is zero.

A forecast that lowered both half Brier scores would lower **any**
positive sum of them. We chose 0.06 after evaluation to check one
such sum. The Adaptive row needs a multiplier above about 0.0549
to become positive, while the margin weight row needs one below
about 0.0708. At 0.06 the entire last column is positive. Half
Brier is convex in the probabilities, so the combined loss must
increase for any positive total weight on these alternatives.
The multiplier serves only to prove this claim. It does not enter
a forecast or change the adoption criteria.

The [draw pooling trial](handball_draws.md) changes draw estimates.
It is included in the first check and excluded from the second.
The log loss argument uses convexity on the paths checked here.
Realized probabilities stay above the scoring floor between
endpoints. These results do not cover weights that vary by game,
different weights for each history, or new seasons.

## Reproduction

Use the [local inputs](sports.md#reproduce). The [trial](handball_expectations.py)
checks Quick, Adaptive and draw estimates, bounds the adjustment, and
compares the scores with the [earlier control](handball.csv).
The mixture check also reproduces the earlier trials’ saved scores
where available.

```sh
python -m research.league_blend.handball_expectations --development
python -m research.league_blend.handball_expectations --check
python -m research.league_blend.handball_mixtures --check
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0.
