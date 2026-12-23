# Plan 63: the spread of a total goes with how uneven the sides are, where past games say so (W666)

Written before any forecast on the games below was scored with it.

**What was looked at.** 49 histories already used, 400 and 2,500 past games. On average the spread that is told is right: the mean squared surprise is 1.01 and 0.99 of what it should be. Nor does it matter how far off a side's own past games were. But in some sports a surprise is larger or smaller where the sides are uneven: smaller in men's volleyball and college American football, larger in cricket between nations.

**What changes.** The log of the spread goes with the gap between the sides, as the forecast of who wins tells it, and with the log of how much is expected. Both weights are found from the past games of the sport, thought to be 0 at first with a doubt of .2 each. They are used only where past games were told better by 3 in summed log loss, all told, as for other numbers of a game. Otherwise nothing changes at all.

On the used games, change in log loss of three bars, 400 / 1,000 / 2,500 past games: T20 cricket between nations, men, 0 / −.0011 / −.0052, women −.0014 / −.0047 / too few games. Over all other sports about nothing, from −.0014 to +.0004 a history. Without the condition it was worse with few games. So the gain was found in cricket between nations, and the question is whether it holds for cricket never looked at, and does no harm elsewhere.

**The test.** Three histories of cricket: women's one-day games of nations and leagues, 973 that were never used for totals, men's one-day games of counties and lower nations, and women's T20 of clubs. And the fifteen other histories of W664, which were not looked at for this. From scores alone. 400, 700 and 1,000 past games in cricket, 400, 1,000 and 2,500 elsewhere, up to 600 games after each and up to eight windows a size. In cricket there is room for one or two windows a size, so its intervals will be wide.

**Corrected before scoring.** The first freeze counted 1,284 women's one-day games, some of them twice, as they are in two files. The run stopped on that history before anything was scored. Each is now taken once, and the windows were drawn again.

**The loss** is that of W662: three bars at the 30th, 50th and 70th percentile of past totals. Nine bars, from the 10th to the 90th, are told beside it. Whole weeks are drawn anew for the 95% intervals.

**The rule.** It ships if the mean over the three of cricket is wholly below zero, the mean over the fifteen others is not above +.0001, and no history is both wholly worse and worse by more than .0010. Otherwise it is left out.
