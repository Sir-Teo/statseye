# W640: what else a game shows of its sides

Written before the count. Seen before it: how many games each file has, and which numbers it holds.

**Why.** `fit(past)` learns how strong a side is from margins alone. A margin is partly luck, and most sports count much
more: shots, runs, kills, rebounds. A user could give these before only by setting what each is worth and how noisy it is.

**What is new.** `Played.measures` may hold any numbers of a game, home less away, and `fit(past)` finds what they are worth.
How strong the sides were is known before a game, as far as it is, from earlier ones. One ridge regression finds the
weights by which the game's own numbers tell that best: a side's strength is in all of them, and the luck of the day is not in
what was known before. The weighed number then stands in for the margin when strength is learned. Who won is still told
by the margin. The settings are looked for again along the same four ways, with how firmly the weights are held back.

**When it is off.** The numbers are used only if past games would have been told better by more than 2 in summed log loss.
Otherwise nothing changes.

**Found on** football in Belgium, Turkey and Greece, county and men's international T20 cricket, the NFL, and college volleyball of the first
level and baseball. There the change was −.0059 [−.0071, −.0048]. Two numbers were chosen, how firmly (30 a number, where
3 to 100 gave nearly the same) and how clearly (2, of 1 to 4). A second pass gave nothing and was left out.

**Test.** Ten groups not used for this: five T20 leagues, women's T20, one-day cricket, college volleyball of levels two and three,
men's and women's college basketball, the WNBA, the NHL, football in Holland, Portugal and Scotland, and handball with its half-time score.
100 to 2,500 games to learn from, then the next 300 to 1,000, up to four windows a size. All numbers a file has are given.
Many of these games were scored in earlier rounds from margins alone. Shots helped the NHL in W604 with settings found for it.

**It ships if** the mean change has its 95% interval wholly below zero, no group is wholly above zero, and none is worse by .002 or
more over the sizes under 1,000 games. Whole weeks are resampled.

**Odds.** Some football files hold closing prices. They are not read here, and nothing is said of them.

**Sources.** Cricsheet (ODC-By), ncaavolleyballr (MIT, from stats.ncaa.org), SportsDataverse (CC BY 4.0, from ESPN and the NHL),
football-data.co.uk, OpenLigaDB (ODbL 1.0). The providers' own terms apply apart. Private research; nothing that ships is fitted on them
but the two numbers above.
