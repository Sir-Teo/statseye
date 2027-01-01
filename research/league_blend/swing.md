# Picks after a swing in form

This analysis describes v18 before the [v19 basketball change](surprises.md).
The [updated archive results](archive.md#what-changed-in-v19) show how the
comparison changed.

Across the [433-season archive](archive.md), Blend v18 made 566 more correct
picks than Quick with season restarts. That total includes **30 fewer
correct picks after a swing in form** and 596 more in the remaining
190,688 games. The latter group includes teams with short histories.

After a swing, Blend still reduced both measures of probability error.
The 95% interval for the change in pick accuracy includes zero. We
resampled the 30 competitions 20,000 times, keeping the forecasts for
each game together and giving each game equal weight.

| Measure on 53,342 games | Quick | Blend | Paired 95% interval for Blend minus Quick |
|---|---:|---:|---:|
| Half Brier | 0.245419 | 0.244820 | −0.000842 to −0.000369 |
| Log loss | 0.736981 | 0.735262 | −0.004789 to −0.000216 |
| Correct picks | 58.77% | 58.71% | −0.130 to +0.371 percentage points |

## Where the picks differed

Count a disagreement when the two forecasts give different sets of
outcomes the highest probability. Split credit among tied favorites.
The gap is the difference in percentage points between Blend's two
highest probabilities, including a draw where possible. Each range
includes its lower bound.

| Gap | Disagreements after a swing | Net correct picks | Other disagreements | Net correct picks |
|---|---:|---:|---:|---:|
| Under 2 | 1,453 | −27 | 4,773 | +83 |
| 2 to under 5 | 1,185 | −2 | 4,383 | +72 |
| 5 to under 10 | 506 | −13 | 2,517 | +184 |
| 10 or more | 155 | +12 | 1,406 | +257 |

The closest calls account for 27 of the net 30 lost picks. The result
varied by sport. Baseball contributed nearly half of the disagreements,
which motivated a [test of extra weight for Quick](close.md). That trial
failed the season restart benchmark.

| Sport after a swing | Games | Disagreements | Net correct picks |
|---|---:|---:|---:|
| Baseball | 16,908 | 1,578 | −26 |
| Basketball | 18,010 | 916 | −34 |
| Ice hockey | 11,031 | 547 | −9 |
| Soccer | 6,691 | 243 | +38 |
| American football | 174 | 6 | +2 |
| Australian football | 329 | 6 | 0 |
| Handball | 199 | 3 | −1 |

## How to read the result

Both teams need 15 earlier games in the season. Count a win as one, a
draw as half and a loss as zero. Flag a swing if either team's average
over the latest five differs from its preceding ten by at least 40
percentage points. On dates with multiple games for a team, use that
day's average once per appearance. All games on a date are forecast
before learning any results for that date.

Opponent strength and chance can produce a swing. These groups describe
past forecasts on reused games, including development seasons. Choosing
a model from the best historical subgroup would need separate validation.

## Reproduction

Follow the [archive setup](archive.md#reproduce-the-comparison), then run
the [replay](swing.py) to check the [paired scores](swing.csv).

```sh
python -m research.league_blend.swing --check --workers 5
```

Scoring starts after two results including a win. The replay uses v18
and verifies the pooled restart and swing scores against v16. The two
intervening changes affect college football, outside this archive.

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
