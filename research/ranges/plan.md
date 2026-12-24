# Do season ranges and strength in play hold on real games?

**Status: approved by the owner on December 24, 2026 ([decision](../decisions.md)), and frozen by the commit that
adds this line, together with [data.py](data.py) and [evaluate.py](evaluate.py).** No result of the seasons below
had been fetched by then. Both methods were made on invented leagues alone. Everything is counted once.

## What is asked

1. **Ranges.** Do 80% ranges for the points a team ends a season with hold nearer to what they state with the
   doubt that `statseye.doubt.learn` finds than with the doubt as the filter tells it?
2. **In play.** Is the result told better at halftime by `FinishLive(before=Contests(...))` than by the same
   table without `before`?

## Data

No season below was read before in this repository, for teaching or for counting. That was checked against every
study's loaders before this was written, and took out many leagues that had seemed fresh.

| League | Sport | Seasons read, by the year they begin | Counted from | Games | Points | Halves | Source |
|---|---|---|---|---:|---|---|---|
| 3. Liga, Germany | Soccer | 2008 to 2020 | 2011 | 380 | 3, 1, 0 | yes | OpenLigaDB (ODbL) |
| Segunda Division, Spain | Soccer | 2012 to 2017 | 2015 | 462 | 3, 1, 0 | if there | openfootball (CC0) |
| Serie B, Italy | Soccer | 2013 to 2018 | 2016 | 462, then 342 | 3, 1, 0 | if there | openfootball (CC0) |
| Ligue 2, France | Soccer | 2014 to 2018 | 2017 | 380 | 3, 1, 0 | if there | openfootball (CC0) |
| NHL | Ice hockey | 1949 to 1966 | 1952 | 210 | 2, 1, 0 | no | NHLData on CRAN (CC0) |
| VFL | Australian football | 1946 to 1959 | 1949 | even | 4, 2, 0 | yes | AFL-Data-Analysis (MIT), from AFL Tables |
| Bundesliga, men | Volleyball | 2013 to 2018 | 2016 | each twice | wins | no | volleystat on CRAN (CC0) |
| Bundesliga, women | Volleyball | 2013 to 2018 | 2016 | each twice | wins | no | volleystat on CRAN (CC0) |

- The first three seasons only teach. Play-offs and finals are taken out, in soccer by leaving out any game after
  two clubs have met once at each ground. Points taken from a club by a ruling are not known here, so points are
  those won in play. Volleyball counts wins, though its own table goes by sets as well.
- **A season is counted only whole:** no club played over one game more than another, the number of games is within
  two of what is told above, and no game is listed twice. One that is not whole still teaches. This goes by who
  played whom, and never by scores.
- A league is asked in play if 95% of its counted games have a halftime score.
- The files are recorded by hash when fetched. `data check` then prints numbers of games, first and last days,
  names of clubs and shares with a half, and no score. **Until the count, only how a file is read may be put
  right**, such as the name of a column or of a club that is written in two ways, and each such change is told in the results.

## How

- A game is told at noon of its day and its result is out twelve hours later. Clubs keep to the real schedule,
  with the days on which games were played in the end.
- **Ranges.** Each season is told after a quarter and after half of its games, up to the end of that day. The
  settings are found by `adapt.fit` from all that was out by then. `play_out` runs 10,000 seasons with seed 1.
  One way takes what `doubt.learn` finds, the other a doubt times one. Nothing else differs.
- The range is that of `End.points(team, 0.8)`. It holds if the points at the end lie in it, ends included. As
  points are whole, it states more than 80%: the share of the 10,000 seasons in it.
- **In play.** `Finish(12, 3, reflect=False)` for soccer, as the documents show, and `Finish(160, 16,
  reflect=False)` for Australian football, both pooled over leads as is the default. A game with a side that has
  less at the end than at halftime is a slip and is left out. One with more after halftime than the table takes
  is not learned from, and is counted.

## What decides

| Question | Main number | It passes if |
|---|---|---|
| Ranges | For each league, how far the mean share that held is from the mean share stated, as told, less the same put right. Over all teams, both cuts and all counted seasons. Then the mean over leagues | The interval is above zero, and in no sport is the distance put right over 3 points more than as told |
| In play | Log loss of the result with strength less without, by league, then the mean over leagues | The interval is below zero, and no league's own interval is above zero |

Intervals are 97.5% ones, as there are two questions, from 10,000 draws: of whole seasons within each league for
the ranges, and of weeks within each league in play. The first question needs six leagues of three sports with
two counted seasons or more, and the second needs two leagues. With less there is no verdict, which is no fail.

The ranked probability score of the final points and the log loss of the title are reported whatever they say, and
decide nothing. On invented leagues the title was told no better.

## What this can and cannot show

Known before the count, from invented leagues of the same shape and a simulation of the rule:

- Five leagues have only two or three counted seasons, so the interval for the ranges is somewhat too narrow. Where
  neither way is nearer it passes about 2 to 3% of the time, where 1.25% is meant.
- Distances of few seasons are partly chance, which pulls the main number towards zero, and the rule on sports is
  a point estimate. So the test is hard to pass: with ranges 6 points too narrow as told and right when put right, it
  passes in about half of the cases. **A fail is weak evidence against the ranges.**
- The whole code was run on six invented sets of leagues of this shape. The ranges as told stated 84% and held 81
  to 84%; put right they held 83 to 85%. The ranges passed in one of the six, and strength in play in all six.

Three of the sports are of old or lower leagues. What holds there need not hold in the NBA, which has no unread
season and is not asked.

## What follows

A pass lets the documents say so. It changes no default: that needs a decision of its own. A fail is reported in
the same place, and the option stays marked as untested or is taken away. E1, its journals and its timing are not
touched.

```bash
python -m research.ranges.data fetch
python -m research.ranges.data check
python -m research.ranges.evaluate <commit of this plan>
```

The R packages are read with `rdata` 1.1.0, which is no dependency of statseye. The inner loop of `fit` was compiled for speed,
which gives the same numbers.
