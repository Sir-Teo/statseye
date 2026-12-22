# W642: a small league borrows from a bigger one, and a shorter search

Written before the count. Seen before it: how many games and windows each league has.

**Borrowing.** W641 never switched a game's other numbers on with 100 games, as so few cannot tell what a shot or a rebound is worth. A
bigger league of the same sport can. `fit(past, like=found.settings)` takes those weights from there and all else from the league's
own games. One number is then looked for, along the first of the ways in which sports differ. The weights are dropped if past games were told worse by
3 or more in summed log loss, and give way to the league's own where these are better by more than 3.

**Found on** pairs within football, volleyball, college basketball, T20 and one-day cricket and tennis: −.0094 at 50 games, −.0064 at 100,
−.0044 at 200, −.0035 at 400, −.0021 at 1,000 and −.0004 at 2,500. There the bigger league's games could be later than the smaller one's.
Taking all of the bigger league's settings was worse than the league's own, and letting the weights fade with games gave nothing more.

**A shorter search.** What the numbers are worth was looked for along four ways and one more, and doubled the time of `fit`. Along one way and one more it took some 40% more
in place of 105%, for −.0040 against −.0040 on 454 windows used before.

**Test of borrowing.** Seven pairs that were not used in finding this: tennis challengers and qualifying from the two tours, men's T20 leagues from county
T20, women's T20 leagues and one-day cricket from cricket between nations, and the WNBA and NBA from college basketball. The bigger league has only
what was played before the forecasts, its last 2,500 games and at least 300. 50 to 1,000 games to learn from. Some of these leagues' games were
scored in earlier rounds, and the WNBA is where other numbers did harm.

**It ships if** the mean change against the same `fit` without `like` has its 95% interval wholly below zero, and no group is wholly above zero.

**Test of the shorter search.** Eighteen leagues of W640 and W641, in windows that lie between those scored there, against the search of W641. **It ships if** the
interval of the mean ends below +.0003, no league is worse by .002 or more, and it adds at most 60% to the time at 1,000 games.

**Not used:** football-data.co.uk, whose terms leave out bots and AI. Its files used in W594, W640 and W641 are left out here.
