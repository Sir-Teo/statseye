# W627 · How bold to be, learned as results come

December 22, 2026. Written before any history below was fitted or scored. Only games, sides and dates were counted.

W625 lets the filter learn the width of a draw and the spread that tells who wins. It does nothing where nothing ends level. There the spread alone can be learned. It says how bold the chances are for a given gap in strength.

A third number, a spread that grows with the gap between the sides, was tried first. It gave .0002 on average and is dropped.

On eleven such histories, all used before, fifteen pairs of a first doubt and of what comes back with each game were looked at, in 301 windows. A doubt of .2 with .004 back was better in all eleven: in ten-thousandths, −20 in both college basketballs, −15 in college football, −21 and −11 in two kinds of one-day cricket, −6 in women's T20, −1 to −5 in the NBA, hockey, baseball, the WNBA and men's T20 between nations. The mean was −9. Quicker ones had a larger mean and harmed the WNBA or the NBA.

## The test, once

| | Games | |
|---|---:|---|
| Baseball, 1895 to 1960 | 84,124 | Retrosheet, never read before |
| College baseball, 2012 to 2026 | 117,945 | SportsDataverse, private research |
| Women's one-day cricket between nations | 606 | Cricsheet, ODC-By |
| T20 leagues of Pakistan, the Caribbean, Bangladesh and Australia (women) | 1,804 | Cricsheet, ODC-By |

84 windows of 100 to 6,000 games, each counted on up to 1,500 games after it; cricket has windows of 100 and 200 only. A sport's change is the mean over its sizes, each alike, and the mean is over the four. Whole weeks are resampled.

**It ships in `fit(past)` only if** all three hold, beside `fit` as it is:

1. the mean change has a 95% interval wholly below zero;
2. no sport has one wholly above zero;
3. no sport is worse by .002 or more on windows under 1,000 games.
