# W657: numbers known before a game

Written before the count. Seen before it: how many games of each history have each number, and that ranks and points in the tennis files are those from before each event (a champion's points rise at the next one and not at that one).

**Idea.** Most sports have numbers that are known before a game and say who is better or fresher: a ranking, days of rest, what the players would cost. `Contest.factors` could hold them, but `fit` left them out unless it was given settings by hand. Now it looks at each. The worth of a number is learned with every result, as a side's strength is. What `fit` decides is whether to use it at all, and how unsure its worth is at first: .1, .25, .5 or 1 of how far apart sides are, at the usual size of the number. The one that helps most is taken first, then the next that helps beside it. Each has to have told past games better by 1 in summed log loss, plus the log of how many numbers there are.

**Design seasons.** Days of rest and how busy each side was, in nine sports, worked out from the fixtures; ranks and ranking points in men's tennis, 2003 to 2010.

| past games | ranks in tennis | the same, with lines | rest in the NBA, 1980 to 2005 | rest elsewhere |
|---|---|---|---|---|
| 100 | −.0268 | −.0073 | 0 | +.0001 |
| 400 | −.0088 | −.0020 | 0 | +.0002 |
| 1,000 | +.0005 | −.0003 | −.0012 | +.0001 |
| 2,500 | +.0004 | −.0002 | −.0009 | +.0001 |
| 5,000 | −.0011 | −.0006 | −.0015 | −.0001 |

**A fault found on the way.** Men's tennis of 2001 and 2002 carries the first day of each event as the day of every match. Who had played most that day was who had won, and rest seemed to be worth .03. Those years were taken out, and with them the finding. W655 had them in 2 of 32 windows of men's tennis. Without these its figures are the same to .0004.

**Dropped there.** Rest worked out by the filter itself for every sport: it helps in the NBA alone. A lower bar with lines: nothing beyond .0001.

**Test.** Six histories where such a number should tell: fourteen football leagues since 2013 by the mean value of the eleven who start, each valued before the day; tennis of men 2011 to 2024 and women 2007 to 2024 by rank and points, without lines and with; the NBA 2011 to 2021 by rest. Four where it hardly should: rest in the NFL, the NHL and baseball, and five numbers drawn by lot in the WNBA. The football values and tennis ranks were used in W593 for the tuned models, not for this. Nothing of the football was looked at in the design here.

Each window is fitted twice, without the numbers and with them, and scored by the log loss of who won. Whole weeks are resampled, 95%.

**What ships.** The way as it is, if

- the mean over the six is wholly below zero, and
- the mean over the four is not above +.0010.

If it misses, it goes.

**To bear in mind.** Who starts is known about an hour before a football match, so that gain is for late forecasts.

**Sources.** Transfermarkt data by dcaribou (CC0), tennis as in W594, and those of W655 and W656. For tennis, private research alone.
