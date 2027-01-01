# Baseball games in the previous two days

## Decision rule

Test one change to v27 on the [close baseball benchmark](close.md).
Develop on 2004–13 and 2020–22. Evaluate separately on 2014–19 and
2023–25. Restart each season and also carry history forward from the
start of the corresponding development period. Hold out the whole
date, including doubleheaders. Score after at least two earlier
results including a win. The historical games overlap earlier trials.
Keep the rule fixed once evaluation starts.

Require lower game-weighted half Brier and natural log loss in each
of the four comparisons. Within each history, require no net loss
of correct picks across the two periods either overall or after a
[swing in form](swing.md). Split credit among tied favorites. Keep
Quick, Adaptive, training, draw estimates, first appearances and all
other sports unchanged. Report how results differ when a team has
multiple recorded games on either of the two dates.

## Calculation

Use the number of results in the current season dated yesterday
plus half the number dated two days ago. When both teams have a
result in the previous seven days of the season, add 0.08 times the
away count minus 0.08 times the home count to the final home win
log odds conditional on a decisive game. Limit the change to ±0.12.
Apply this after the [season record adjustment](baseball_records.md).

The [earlier rest comparison](records.md) looked at each team's most
recent appearance. Here every game counts separately. The
[local replay](data.py) uses completion dates for suspended games.
Two results on a date do not necessarily mean two full games were
played that day. Scores alone cannot measure player fatigue.

## Development

We compared earlier wins, margins, venues, rematches and counts over
several windows. Recent game counts showed a more consistent link with
forecast errors than individual past margins did. In the selected
two-day rule, both losses fell after swings in both development periods
and histories. With yesterday weighted twice as much as the day
before, the trial picked more winners than v27 in each period and
history. We tried several weights, so development gains are optimistic.

| Development | Restart half Brier, v27 → trial | Net correct | Continuous half Brier, v27 → trial | Net correct |
|---|---:|---:|---:|---:|
| 2004–13 | 0.245153 → 0.245128 | +4 | 0.244390 → 0.244361 | +31 |
| 2020–22 | 0.241999 → 0.241922 | +16 | 0.241211 → 0.241139 | +1 |

## Evaluation

**Keep v27.** The trial improved both probability scores only in
2014–19 with season restarts. In 2023–25 it picked more winners but
raised both losses with either history. Across both periods the trial
gained three correct picks in 21,809 restart games and lost nine in
21,866 continuous games.

The table shows changes against v27. Lower loss is better. The swing
rows are subsets of the row immediately above. The two histories
overlap.

| MLB period | History | Games | Half Brier change | Log loss change | Changed favorites | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 2023–25 | Restart | 7,270 | +0.000122 | +0.000246 | 85 | +3 |
| After a swing | Restart | 2,365 | +0.000167 | +0.000347 | 31 | +3 |
| 2023–25 | Continuous | 7,289 | +0.000124 | +0.000248 | 76 | +4 |
| After a swing | Continuous | 2,365 | +0.000163 | +0.000336 | 26 | −2 |
| 2014–19 | Restart | 14,539 | −0.000004 | −0.000006 | 172 | 0 |
| After a swing | Restart | 4,742 | +0.000031 | +0.000064 | 52 | 0 |
| 2014–19 | Continuous | 14,577 | +0.000001 | +0.000003 | 181 | −13 |
| After a swing | Continuous | 4,742 | +0.000026 | +0.000055 | 57 | −5 |

On the 7,107 games after a swing, the trial gained three correct picks
with restarts and lost seven with continuous history. Both losses rose
in all three recent seasons under each history. The middle 95% of
20,000 paired whole-season resamples for the change in half Brier on
recent swing games ranged from +0.000093 to +0.000247 with restarts
and +0.000082 to +0.000231 with continuous history. Only three seasons
contribute. Both intervals for 2014–19 included zero.

## Which schedules contributed?

Among games where the two-day counts changed the forecast, separate
those with multiple results for either team on at least one of the two
earlier dates. The other group has at most one per team per date.
The same games qualified under each history.

| MLB period | Earlier schedule | Games | Restart half Brier change | Net correct | Continuous half Brier change | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 2023–25 | Multiple | 177 | −0.0005995 | −6 | −0.0006321 | −1 |
| 2023–25 | At most one | 967 | +0.0010250 | +9 | +0.0010510 | +5 |
| 2014–19 | Multiple | 302 | +0.0017858 | +1 | +0.0017383 | +1 |
| 2014–19 | At most one | 1,997 | −0.0003004 | −1 | −0.0002552 | −14 |

The two groups traded places between periods. Restricting the schedule
rule to either group would still leave higher overall error in one
period. After a swing, both groups had higher half Brier and log loss
in both periods with either history. In 2023–25 with restarts, 69
games after a swing fell in the multiple-results group. The trial
changed six picks in those games and got all six wrong.

## Reproduce

Use the [pinned local MLB files](records.md#reproduction). The
[replay](baseball_load.py) verifies the [paired scores](baseball_load.csv)
and checks coverage and baseline metrics against the [v25 baseball
replay](baseball_records.csv). Versions 26 and 27 changed other sports.
The replay prints the schedule groups with total loss differences.
Divide these differences by each group’s game count for the last table.

```sh
python -m research.league_blend.baseball_load --development --workers 4
python -m research.league_blend.baseball_load --check --workers 4
```

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
