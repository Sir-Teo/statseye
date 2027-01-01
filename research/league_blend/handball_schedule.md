# Revisiting earlier handball opponents

## Decision rule

Compare one change with [v33](v33.csv) on the [handball margin benchmark](handball_margins.md).
Develop on the Bundesliga seasons starting in 2010–12, then evaluate
2013–15 with promotion enabled and automatic draws. Use season restarts
and separately carry history forward from 2010. Withhold all results
from the forecast date and score after two earlier results including
a win.

Require lower game-weighted half Brier and natural log loss and at
least as many correct picks under **each** history. Split credit among
joint favorites. Keep both input forecasts, draw probabilities,
first appearances, existing rating updates and other sports unchanged.
With no home advantage at neutral venues the comparison is symmetric.
Report results by season and for affected games, with paired season
resampling for uncertainty. The same historical games have appeared in
earlier studies. Do not retune on the evaluation seasons.

## Fixed calculation

Blend updates each team's margin rating when a game ends. Here we
also refit a separate set of ratings after each complete date. A
team's earlier opponents can gain or lose strength as more results
arrive, even on dates when that team does not play.

Use every game so far this season. Divide each home margin by the
league's [current margin scale](../../src/statseye/adaptive.py) and
subtract 0.25 for the home advantage, zero at neutral venues. Estimate
one rating per team by minimizing the sum of squared differences
between these adjusted margins and the corresponding home minus
away ratings. Add a penalty of twice each squared distance from the
team's starting rating. Start at 65% of its final rating in the
previous season, or zero without that record. Keep the starting value
until the team's first game of the season.

For two returning teams, form a target of three times the rating
difference plus 0.40 for home advantage, zero at neutral venues.
Move the decisive home win log odds 10% toward this target, limiting
the change to ±0.30. Preserve the probability of a draw and divide
the remaining probability using the new odds.

## Development

We compared scoring margins, wins and combinations of both, varying
the venue allowance, penalty, carryover, slope and forecast weight.
We also checked venue counts and the contribution of opponent strength
alone. The small adjustment using margins lowered half Brier in all
three development seasons with either history. With continuous history
log loss rose slightly in 2011. Searching multiple specifications
on a small sample makes these results optimistic.

| History | Games | Half Brier, v33 → trial | Log loss, v33 → trial | Favorites changed | Net correct |
|---|---:|---|---|---:|---:|
| Restart | 902 | 0.204853 → 0.204193 | 0.723673 → 0.721427 | 3 | +1 |
| Continuous | 913 | 0.197534 → 0.197235 | 0.698094 → 0.696975 | 8 | 0 |

## Evaluation

**Keep v33.** With restarts, both probability losses fell but five
correct picks were lost. With continuous history, two more picks were
correct but both losses rose. The histories overlap.

| History | Games | Half Brier, v33 → trial | Log loss, v33 → trial | Favorites changed | Net correct |
|---|---:|---|---|---:|---:|
| Restart | 904 | 0.220545 → 0.220361 | 0.770743 → 0.769783 | 17 | −5 |
| Continuous | 920 | 0.209718 → 0.209940 | 0.731845 → 0.732318 | 3 | +2 |

The table below shows trial minus v33. Negative loss changes favor
the trial. Both losses rose in 2014 and fell in 2015 under either
history. No favorite changed in 2014 with continuous history, even
though this was the largest increase in both losses.

| Season | History | Games | Half Brier change | Log loss change | Net correct |
|---|---|---:|---:|---:|---:|
| 2013 | Restart | 301 | −0.000691 | −0.002192 | −2 |
| 2014 | Restart | 336 | +0.000495 | +0.000923 | −5 |
| 2015 | Restart | 267 | −0.000467 | −0.001942 | +2 |
| 2013 | Continuous | 306 | +0.000061 | +0.000206 | +1 |
| 2014 | Continuous | 342 | +0.001021 | +0.002760 | 0 |
| 2015 | Continuous | 272 | −0.000602 | −0.002101 | +1 |

The 2014 archive has 19 teams, compared with 18 in 2013 and 17 in
2015. After scoring, we checked whether games involving sides absent
the previous season explained the 2014 setback. Both losses rose even
when both teams had played in 2013. Those 237 games with restarts
accounted for 89% of the increase in total half Brier. The corresponding
240 games with continuous history accounted for 80%. The labels used
to check this never entered the forecasts.

Resampling the three seasons 20,000 times with both forecasts paired
gave 95% intervals for the half Brier change of −0.000691 to +0.000495
with restarts and −0.000602 to +0.001021 with continuous history.
The log loss intervals also included zero. Three seasons from one
competition give little information about future performance.

Reducing the weight alone cannot meet the continuous log loss
requirement. The [derivative at zero](paired.py) was positive
(+0.000335) for scaling the proposed log-odds shift. Log loss is
convex along this path with fixed draws. No observed probability
reached the scoring floor.

## Reproduction

With the [local inputs](sports.md#reproduce), run the
[replay](handball_schedule.py) to check the [control](handball.csv)
and [scores by season and affected group](handball_schedule.csv).

```sh
python -m research.league_blend.handball_schedule --development
python -m research.league_blend.handball_schedule --check
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0.
