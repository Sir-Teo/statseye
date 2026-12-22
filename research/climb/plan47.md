# W649: a side whose people have played more before

Written before the count. Seen before it: how many games, people and home wins each history has.

**Why.** From 1,000 games on, better settings are worth next to nothing. What was worth most in this project was knowing who plays, and each sport had code of its own for it. This is one way for all of them, from names alone.
Whoever picks a side knows its people better than we do. So how often each starter was seen before says something of how good they are.

**What is new.** `Contest.people` gives who starts on each side. The filter counts in how many earlier games it saw each of them. The mean of the log of one more than that, home less away, is a fact of the contest, and the filter learns its worth from each result.
It begins at half of how far apart sides are, and as unsure (`PEOPLE = (.5, .5)`). `fit` adds it wherever games name their people. It looks for nothing and takes one more replay.

**Found on** eighteen histories: fourteen kinds of cricket, baseball 2010 to 2015, one season of the NHL, and the English and Turkish first divisions. In the filter it was −.0029 on average over the next 1,000 games: −.0044 from 100 games, −.0033 from 300, −.0023 from 1,000 and −.0015 from 2,500.
The worst was Test cricket, +.0008. Fourteen starting beliefs gave −.0013 to −.0031, and letting old games fade in two years gave less, so they do not fade.

**Dropped before it**, on the same data: a strength of each person learned from results, −.0003 at best on average and worse between nations, and −.0007 ± .0006 where cricketers of fifteen T20 leagues were learned together; and what cricketers did with bat and ball before, −.0010 ± .0007.

**Test.** Eleven groups in which this was never asked. The starting fives of the NBA, the WNBA and men's and women's colleges; the nine who bat first in baseball, 1961 to 1990 and 2016 to 2025; who dressed in the NHL, 2011 to 2026; the elevens of twelve football leagues, in two groups;
domestic cricket of women and men; and one-day cricket of lesser nations. All are public before the start, in the NHL about half an hour. The history of a window begins with the window, so nobody has been seen before it.
Up to eight windows a size, 100 to 2,500 games to learn from, up to 1,000 after. Settings are found once. Beside it, not part of the rule, the same with the side's own name for its people, which tells how much is only that a side was seen more. Whole weeks are resampled.

**It ships if both hold.**

1. The 95% interval of the mean of the eleven lies wholly below zero.
2. No group is wholly above zero.

If it misses, `Contest.people` goes.

**Sources.** SportsDataverse player box scores (CC BY 4.0, from ESPN and the NHL, whose terms apply apart), Retrosheet, dcaribou/transfermarkt-datasets (CC0) and Cricsheet (ODC-By).
