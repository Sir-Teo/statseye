# W624 · How wide a draw is

December 22, 2026. Written before any of the four histories below was fitted or scored. Only their games, sides and dates were counted.

## What was found on histories already used

`fit` with no start sets the width of a draw as if all sides were equal, and then narrows it with the spread as it searches. So it told too few draws in all eight such histories looked at: 18% where 23% came between nations, 9% where 15% came between women's nations.

**A flaw in the count was found on the way.** `surprise` took a game as level when its margin was inside the draw's width. A width past one goal then made wins by one into draws, and a wide draw paid. It now asks whether nothing was between the sides. W617's count is unchanged. W618's is not: from 100 games of Australian football it had been taken in. That sport's change over all sizes is −.0005 [−.0014, +.0004] and not −.0032, and the mean −.0334 and not −.0339. Its three conditions still hold.

## The change

After the search, the forecasts of the games that counted are kept. The width of a draw and the spread that tells who wins are moved to where they make what came likeliest. Each is held back by a pull of .1 in logs. The filter never reads either as it learns, so strengths stay as they were. A sport without draws is left alone, as is a start of one's own.

Beside `fit` as it is, on used histories, in ten-thousandths:

| Games to learn from | 100 | 200 | 400 | 1,000 | 2,500 | 6,000 |
|---|---:|---:|---:|---:|---:|---:|
| Six soccer leagues | −7 | −16 | −27 | −47 | | |
| Men's nations since 1990 | +19 | −4 | −22 | −62 | −56 | −109 |
| Women's nations | −33 | −54 | −92 | −95 | −187 | −241 |

## The test, once

| | Games | |
|---|---:|---|
| English second to fourth leagues, 1998 to 2016 | 29,806 | footballcsv, CC0 |
| Bundesliga, 1963 to 2010 | 14,324 | footballcsv, CC0 |
| Men's nations, 1872 to 1989 | 17,117 | martj42, CC0, the part never read before |
| NFL, 1920 to 1973, when games could end level | 5,305 | FiveThirtyEight, MIT |

131 windows of 100 to 6,000 games, each counted on up to 1,500 games after it. A sport's change is the mean over its sizes, each alike, and the mean is over the four. Whole weeks are resampled.

**It ships only if** all three hold, beside `fit` as it is with the count put right:

1. the mean change has a 95% interval wholly below zero;
2. no sport has one wholly above zero;
3. no sport is worse by .002 or more on windows under 1,000 games.
