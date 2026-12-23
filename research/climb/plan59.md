# W661: what else was counted in a game, for how much is scored

Written before the count. Seen before it: how many games each history has, what is usual of each number, and how many games have a closing total.

A score is partly luck. How often a side shot, lost the ball or took a rebound tells more of how it plays than how many shots went in on one night. `adapt.fit` learns who wins from such numbers since W641. `statseye.scores` did not.

**What it does.** `Scored.counted` holds what else was counted in a game, both sides together. The weights are found as in W641, by the same code: those by which a game's own numbers best tell the total that was expected *before* it, held back by the same 300 for each number. The weighed number stands in for the total when it is learned, never when a forecast is judged. Six levels of noise are looked at, from that of the total alone down to .4 of it. It is used only if past totals would have been told better by 3 in summed log loss, which is also the bar of W641. Nothing about it was chosen anew but the six levels.

**Design seasons.** Those of W660, up to 600 games after each window. Mean change in log loss, and how many of six windows used it:

| past games | NBA | WNBA | college, men | college, women | baseball | NHL | football, Spain and France |
|---|---|---|---|---|---|---|---|
| 1,000 | −.0021 (4) | −.0001 (2) | −.0027 (6) | −.0032 (6) | .0000 (2) | +.0011 (2) | .0000 (0) |
| 2,500 | −.0038 (5) | | −.0031 (6) | −.0009 (5) | .0000 (3) | +.0003 (2) | .0000 (0) |

With 400 games it was used in 1 window of 42, and with 100 in none.

**Dropped in design:**

- Each number beside the league's recent average, with a memory of 100, 300 or 1,000 games. No better.
- Fifteen numbers of an NBA game and not nine. No clear difference.
- **Who is missing.** In the NBA of 2013 to 2018, the usual minutes and numbers of those who were there, beside what the side usually had. Held loosely and firmly, it changed the loss by +.0138 and +.0002 at 400 games, +.0016 and −.0012 at 1,000 and +.0013 and +.0001 at 2,500: nothing to rely on. Those who start are already known since W660. Who the coach leaves on the bench is known only afterwards, and was not used.

**Test.** Eleven histories. Six are later seasons of those above, and their games were read before for other questions, in W660 among others. Five were not looked at for this one: college football, team numbers of the NFL, Australian football, college baseball and German handball with its half-time score. Windows, loss and intervals as in W659. Eight numbers drawn by lot are given to the WNBA. The football files that may be used have goals and assists alone, so football is left out.

**It ships if** the mean over the eleven is wholly below zero, no history is wholly worse by more than .0010, and the numbers drawn by lot are not wholly worse by more than .0010.

Told as well, with no claim: what it adds beside past closing totals, and how it stands beside the closing total, in the NBA, NFL and baseball.

**Sources.** Those of W640 and W657 to W660. Closing totals are for private research. No number that ships is fitted on them.
