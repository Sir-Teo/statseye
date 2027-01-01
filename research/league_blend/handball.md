# Handball wins over five and thirty games

## Protocol

Follow the [prior handball comparison](strength.md). Use the Bundesliga
archive with promotion on. Develop on seasons starting in 2010–12 and
score 2013–15 against v13. Include fixtures after at least two earlier
results including a win. Hold out the entire current date. Restart at
each season for one comparison and continue from 2010 for the other.
Require lower game-weighted half Brier and natural log loss in **each**
history. Report top picks with credit shared for ties, affected games,
variation by season and the [v9](v9.csv) control scores. Hold both input
models, draw probabilities and all other sports fixed. Prior comparisons
used these archives. No tuning on the evaluation games.

## Calculation

Use the [basketball record](records.md) convention for wins (+1), ties
(0), losses (−1) and multiple appearances on a date. For each team,
sum the last five values and divide by their count plus four. Repeat
for the last 30 appearances. Sum both rates and take the difference
between the home and visiting team. Add 0.20 times that difference to
the decisive home win log odds, clipped to ±0.30. Skip when either team
is making its first appearance. Never feed this change back into ratings.

Development included venue effects, margins, confidence, records over
different windows and home and away splits. Five-game records appeared
more useful than five-game margins. Combining short and longer records
reduced the reliance on a single window. We also explored venue effects
in Australian football, where results varied considerably across seasons
and some choices lost picks. We did not take an Australian football
adjustment to evaluation.

## Results

**Keep the existing handball forecast.** In development both losses
fell in each of the three seasons with both histories. Correct-pick
totals held steady. The improvement did not repeat in the next three
seasons combined. These histories overlap and should be read separately.

| Seasons | History | Games | Half Brier, current → trial | Log loss, current → trial | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 2010–12 | Restart | 902 | 0.204853 → 0.203313 | 0.723673 → 0.717853 | 21 | 0 |
| 2010–12 | Continuous | 913 | 0.197534 → 0.196565 | 0.698094 → 0.694034 | 12 | 0 |
| 2013–15 | Restart | 904 | 0.220545 → 0.221314 | 0.770743 → 0.770875 | 23 | −1 |
| 2013–15 | Continuous | 920 | 0.209718 → 0.210779 | 0.731845 → 0.734499 | 10 | −2 |

With restarts, the adjustment changed probabilities in 870 matches.
Both losses fell in 2013, both rose in 2014 and only log loss fell in
2015. With continuous history, 911 matches changed. Half Brier rose in
all three seasons and log loss fell only in 2015.

The 2014 season contributed the largest increase in both losses
under both histories. Resampling whole seasons 20,000 times gave
paired 95% intervals for the change in half Brier of −0.000228 to
+0.001823 with restarts and +0.000093 to +0.002315 with continuous
history. Just three seasons and one league limit these estimates.
See the [scores by season and affected group](handball.csv).

## Reproduce

Use the [existing score files](sports.md#reproduce). The
[replay](handball.py) uses a single fit for each history, since
the adjustment only affects the final forecast. The check verifies
the control, sample sizes, scores, changed picks and both decisions.

```sh
python -m research.league_blend.handball --development
python -m research.league_blend.handball --check
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0.
