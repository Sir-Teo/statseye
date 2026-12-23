# Plan 65: one table of every score, and where scores land (W668)

Written before any forecast on the games below was scored with it.

**What was looked at.** Who wins and how much is scored are told apart, so nothing says how likely 2-1 is, or that both sides score. Histories already used, 34 of nine sports, were asked for the exact score of each game. Volleyball and cricket are left out, as a margin there is not of the same points as the total. Tennis, and five of football, were not asked.

**What changes.**

1. `statseye.exact` makes one table of every pair of scores. The total is kept as told. Given the total, the gap grows with how many points came and the luck with the root of it. The chances of who wins are kept.
2. Past games are counted by what a side scored, by how much the game was won, and by the pair, each against what was told. A count is believed as far as such counts stray from what was told by more than luck does, less two standard errors. No number is tuned for a sport.
3. The spread of totals was drawn to a normal while past games are few. It is now drawn to a gamma that leans as counts do: its skew is the spread over the mean. This changes the totals `statseye.scores` tells, and nothing of who wins.

Some thirty ways were tried on used games: the luck apart from the total, fixed trust of 5, 20 and 80 games, six sets of counts, zero to two standard errors, and three leans. At first the table was worse than Poisson in football. Points 1 (the gap) and 3 were found by asking why.

**On used games**, through the code as it stands, change in log loss of the exact score against the two forecasts apart: −.081 on average, −.052 / −.078 / −.096 / −.106 at 100 / 400 / 1,000 / 2,500 past games. Most in American football (−.47) and football (−.12), least in basketball and handball (−.01). Ice hockey was worse with 100 (+.025). Against Dixon and Coles, given the same expected scores, football is level (−.001). Beating a margin −.0013 against the margin's own forecast, the points of a side −.0037 against the two apart, beating a total −.0001 (−.0002 with 100).

**The test.** Sixteen histories of five sports, those of W667 without cricket. They were used for totals and margins before, but never for this. From scores alone. 100, 400, 1,000 and 2,500 past games, up to 600 games after each and up to six windows a size.

**The losses.** The log loss of the exact score, no score taken as less likely than one in a billion, against (a) the margin and the total as told today, multiplied, (b) Poisson for each side, and (c) Dixon and Coles, whose rho is found on the past games. Both (b) and (c) are given what each side is expected to score here. Then the mean log loss of six bars, at the 10th, 20th, 30th, 70th, 80th and 90th percentile of past games, for the margin, the points of a side, and the total. Whole weeks are drawn anew for the 95% intervals.

**The rule.** The table ships if (a) is wholly below zero on average over the sixteen histories, no history is both wholly worse there and worse by more than .01, the mean over the four of football against (c) is not wholly above zero, and neither beating a margin nor the points of a side is above zero on average. The lean of totals ships if beating a total is not above zero on average over the sixteen. Each stands by itself. Whatever fails is left out.
