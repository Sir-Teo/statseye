# Baseball rematches within a week

## Decision rule

Compare a single fixed adjustment against [v16](v16.csv) on the
[baseball record benchmark](records.md). Develop on MLB 2004–13 and
2020–22. Evaluate 2023–25 with continuous history from 2020 and
2014–19 with continuous history from 2004. Also restart each season in
both evaluations. Require lower game-weighted half Brier and log loss
and unchanged favorites in all four comparisons. Keep all games after
at least two earlier results including a win. These archives have been
used before. Do not retune the rule on evaluation seasons.

## Hypothesis and development

In a series, a single large win increases one team's rating and decreases
the other's. Both changes affect the next game between them. A team's
advantage in a particular game may be temporary. The score file has no
information about starters or lineups.

On the development seasons we checked earlier wins, margins, venues,
gaps between games, and repeated opponents. Recent margins against the
same opponent had a negative association with the next forecast error
(actual home win minus predicted probability). We looked at several
windows and caps. An unrestricted correction lost correct picks in the
older development block. Limit the correction so it cannot reverse a
pick. Development estimates reflect this selection.

## Fixed calculation

For each earlier game between these teams in the previous seven days of
the current season, take the run difference from today's home team's
perspective. Divide by the league margin scale available before today's
games and clip each value to ±2.5. Subtract 0.02 times the sum from
decisive home win log odds, limiting the change to the smaller of 0.12
and half the absolute original log odds. Preserve draw chances and skip
the adjustment if it would change the set of favorites, including ties.

Use the [existing score inputs](data.py) with completion dates for
suspended games. Withhold the whole date, including doubleheaders.
Keep Quick, Adaptive and all rating updates fixed.

## Results

**Keep the existing baseball forecast.** Both probability losses fell in
both development periods with either history. In evaluation, three of
four comparisons passed. In 2014–19 with continuous history, half Brier
rose by 0.000000449 and log loss rose by 0.000000184. The differences
are smaller than one millionth. The decision uses the
unrounded scores. No favorite changed.

| MLB seasons | History | Games | Affected | Half Brier, v16 → trial | Log loss, v16 → trial |
|---|---|---:|---:|---:|---:|
| 2023–25 | Restart | 7,270 | 4,844 | 0.244761151 → 0.244619324 | 0.682561633 → 0.682275389 |
| 2023–25 | Continuous | 7,289 | 4,846 | 0.243601250 → 0.243438074 | 0.680118174 → 0.679786993 |
| 2014–19 | Restart | 14,539 | 9,770 | 0.244553964 → 0.244550963 | 0.682827092 → 0.682823633 |
| 2014–19 | Continuous | 14,577 | 9,774 | 0.243628271 → 0.243628720 | 0.680873243 → 0.680873427 |

Each history improved both scores in two of the three recent seasons
and three of the six earlier seasons. The paired 95% intervals include
zero for both metrics in every comparison. For example, recent half
Brier changes ranged from −0.000255 to +0.000020 with restarts and
−0.000298 to +0.000035 with continuous history. Intervals resample
whole seasons 20,000 times. The histories overlap.

## Reproduction

Use the [local setup](records.md#reproduction). The [replay](rematches.py)
checks the [paired scores](rematches.csv), including coverage, changes in
home probabilities and the set of favorites on every game.

```sh
python -m research.league_blend.rematches --development --workers 4
python -m research.league_blend.rematches --check --workers 4
```

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
