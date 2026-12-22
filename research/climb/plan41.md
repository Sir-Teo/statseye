# W643: a game is known by what came after it as well

Written before the count. Seen before it: how many games each history has, and which numbers it holds.

**Why.** `fit` finds what a shot or a rebound is worth by how strong the sides were known to be. It read that only from the games before each
one, which say little early on. All of these games are past when `fit` runs. So those after a game may speak of its sides too.

**What changes.** The past is replayed once more, backwards. What a game's sides were worth is the middle of what the games before it and those after it
say. Neither knows the game itself. That is sharper, so less has to be searched for: one axis, where there were five. The weights are held to nothing
by 30 a number, not 300 with a search, and past games must have been told better by 2 in summed log loss, not 3. No forecast reads a later result:
only games out before the forecasts are used, as before.

**Found on** 21 sports of W640 and W641, football from football-data.co.uk and handball left out. The change beside no other numbers was −.0051, where the way that ships
had −.0042, and the WNBA +.0010 with both. The time of `fit` grew by 20% and not by 100%. Seventeen other versions were looked at. One with a second axis gave −.0055 for 39%. The
plainer one is taken.

**Test, first part.** Five histories in which this was not tried: MLB from 1960 to 2004, Australian football from 1960 to 1989, men's tennis challengers, women's qualifying and
125s, and other one-day cricket. The two in tennis were part of W642. 100 to 2,500 games to learn from.

**Second part.** Fourteen leagues used to find it, in four other windows a size, from 400 games on. They overlap in part with those seen.

**It ships if all of these hold.**

1. Beside no other numbers, no group of the first part is wholly above zero, and their mean is below zero.
2. Beside the way that ships, the 95% interval of the mean ends below +.0003 in both parts.
3. It adds at most 40% to the time at 1,000 games.

It is called more accurate only if the interval in 2 is wholly below zero.

**Sources.** Retrosheet, akareen/AFL-Data-Analysis (MIT), the tennis archives (research only), Cricsheet (ODC-By), SportsDataverse (CC BY 4.0), ncaavolleyballr (MIT).
