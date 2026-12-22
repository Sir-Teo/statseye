# W635 · A side is known by all its games, and each competition keeps its own ways

December 22, 2026. Written before the test below was scored. Only games, sides, dates and names were looked at for it, and how long one replay takes.

Every round so far learned a competition from its own games. A cup club plays thirty league games a year that were thrown away. Put all games into `fit` as it is and forecasts get worse, for three reasons found on used games:

1. **One draw width for all.** Many a cup never ends level, as a shoot-out settles it. From these the filter learned that no game does, leagues included.
2. **One home edge for all.** In early rounds the small club is often host. The home side of the German cup lost by a goal on average.
3. **One kind of newcomer for all.** A village club and a promoted one both began at the average of the first division.

## The change

- Only games of the competition asked about choose the settings, set the start, and teach how wide a draw is.
- Each competition has a home edge of its own beside the common one, with a spread of .2.
- A side is itself and the league it plays in that season, which the fixtures tell beforehand.
- What another competition's game says of a side is so many times as noisy, from once up, and the number is looked for.
- **The choice:** all this is used only if it would have done better than the competition's own games on past ones that both were judged by. Otherwise nothing changes.

On Transfermarkt football from 2012 on, already used, beside `fit` on the competition's own games, in ten-thousandths:

| | 11 cups | 14 leagues |
|---|---:|---:|
| All games, only the settings chosen by the competition asked about, and draws taught by it | +42 | +41 |
| And a side's league | +17 | +39 |
| And home edges apart | −29 | +25 |
| And how much another competition's game is worth | −135 | +12 |
| **And the choice** | **−135**, better in all but one | **+5** |

The clubs in European cups gained most, −338.

## The test, once

| | Games asked about | Learned from beside them |
|---|---:|---|
| FA Cup, 1888 to 2012 | 14,558 | four divisions, League Cup |
| English League Cup, 1960 to 2012 | 6,844 | four divisions, FA Cup |
| European Cup, 1955 to 2012 | 5,696 | first divisions of eight countries |
| English league, four divisions apart, 1888 to 2012 | 183,860 | the other divisions, both cups; where harm would show |
| Men's cricket between nations: T20, one-day, Test | 7,054 | the other two forms |
| Women's cricket between nations: T20, one-day | 2,826 | the other form |
| County cricket: T20, Championship | 2,989 | the other form |
| Women's college volleyball, three levels apart | 65,890 | the other levels |

**What is new here is the question, not every game.** Each history has been used for competitions by themselves, the cups and volleyball in W633. None was ever learned from together with another, none had a part in the design above, and none of it is Transfermarkt's. In cricket nobody is put at home and there are no leagues, so only the first and fourth parts act.

The leagues of England, Germany and Spain were added from James P. Curley's engsoccerdata (GPL, for non-commercial use). Names that differ between its files were matched by hand. It is for private research, and nothing that ships is fitted on it.

Windows of 100 to 2,500 games of the competition asked about, counted on 400 to 1,000 after them, up to three a size, and only where the pool has under 60,000 games. The pool begins and ends with the window. A day is not split. A group's change is the mean over its sizes, each alike, and the mean is over the eight. Whole weeks are resampled.

**It is built into `fit` only if** all three hold, beside `fit` as it is on the competition's own games:

1. the mean change has a 95% interval wholly below zero;
2. no group has one wholly above zero;
3. no group is worse by .002 or more on windows under 1,000 games.

What it would have done without the choice is told beside it, and decides nothing.
