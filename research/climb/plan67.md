# Plan 67: a margin as a share of what was scored, and how wide margins come (W670)

Written before any forecast on the games below was scored with it.

**What was looked at.** Whether the table of every score tells who wins better than the winner's own forecast does. It does not: on 34 used histories it was worse by .001 to .003 on average, more where games can end level, and stays held to it. Two other things were found on the way.

1. *A game's total says how much its margin is worth.* In volleyball and T20 cricket a side that wins by as much in fewer points was the more dominant. `statseye.scores` was told both numbers and learned who is better from the margin alone.
2. *Margins far from level come tighter than told.* How wide they are is found with who wins, which says little of it. In 29 of 34 used histories they came tighter, by 12% on average.

**What changes.**

1. *Share.* `statseye.scores` adds the margin divided by the total to the numbers counted in a game, `Played.measures`. What such numbers are worth is found as before, by one regression on past games, and they are used only where past games would have been told better. As every game of a sport has this one, it is held less firmly: 30 in place of 300, and it has to help by 2 in summed log loss in place of 3. Nothing is asked of the user.
2. *Width.* One number a sport: how many times as wide the spread far from level is, found by the loss of beating six margins in past games, and held near one (.07 in logs). It cannot change who wins.

Some forty ways were tried on used games: margins divided by five to eight powers of the total, less or more noise with it, the favourite's part of a high total taken off, the root of the total, only who won divided by it, seven pairs of how firmly it is held, and for the width four strengths, a centre below one, and judging by where each margin landed.

**On used games**, 44 histories of 12 kinds of sport, through this study's code. Who wins: −.0010 [−.0012, −.0008]; volleyball −.006, cricket −.003, football −.0006, all others within .0001; nothing with 100 games; 4 of 44 worse, at most by .0003. Beating a total with it: −.0001. Beating a margin with the width: −.0004 [−.0005, −.0002], 13 of 40 worse, at most .0019 (volleyball of the lower levels). The exact score with the width: −.0007 [−.0012, +.0002], so that is not settled; worst .012 (college basketball, women).

**The test.** Thirteen histories of five sports, from scores alone. Beach volleyball, FIVB and AVP, men and women: a sport never used here before, with pairs for sides, 20 years of it, downloaded for this. Football: England 1888 to 1939, and men's colleges. Rugby union and sevens between nations, women. College football of all levels, 2025 and 2026. Of these none was ever used for totals or exact scores; men's college football and women's rugby were used for who wins long ago. Cricket: women's T20 clubs, one-day games of counties and lower nations, of men's clubs and of women. The first two were scored in W664 and W667 for totals, all four for who wins before, none was looked at in this round. In cricket the margin is only who won, so there is no margin to beat. 100, 400, 1,000 and 2,500 past games, up to 600 games after each and up to six windows a size.

All matches of a beach event carry its first day, so none learns from another of the same event. Their margin is in sets and the total in points.

**The losses.** The log loss of who won; the mean log loss of beating nine margins, and nine totals; the log loss of the exact score, no less likely than one in a billion. Whole weeks are drawn anew for the 95% intervals.

**The rule.** Each stands by itself, on the mean over the histories.

- *Share* ships if who wins is wholly below zero and beating a total is not above zero on average.
- *Width* ships if beating a margin is wholly below zero and the exact score is not above zero on average.
- Neither ships if some history is both wholly worse by it and worse by more than .005, in who wins for the first and in beating a margin for the second.

Whether the share helps in beach volleyball by itself is told whatever it is. What fails is left out.
