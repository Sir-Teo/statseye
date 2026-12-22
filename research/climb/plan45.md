# W647: settings looked for from twenty games on, and with less looking

Written before the count. Seen before it: how many games each history has.

**Why.** `fit` keeps the untuned start under 100 games, a line drawn by hand. And with other numbers of a game it takes twice as long as with scores alone, as it searches the same four ways again beside them.

**What changes.**

- `LEAST` goes from 100 games to 20. A game's other numbers still need 50.
- `WAYS` loses the fourth and weakest of its directions. The search for how strong a newcomer is stops at steps of .2 and not .1. The search beside other numbers moves in two ways and not four, starts with steps of .5 and not .7, and stops at .2.

**Found on** 29 histories used before, with settings found once. Looking from 20 games on, over the next 300: −.0028 at 20 games, −.0033 at 30, −.0043 at 45, −.0063 at 65 and −.0081 at 90. The worst history was +.0020.
Each shorter search was tried by itself, on 774 windows: between −.0001 and +.0000 on average, and none changed a history by more than .0014. Left out, as they cost accuracy: one number less for newcomers, +.0002, and no second search in the four ways, +.0004.
All three together were not counted before this.

**Test.** `short`: the twelve groups of W646, at 20, 30, 45, 65 and 90 games, up to 24 windows a size and 300 later games each. `long`: the same groups from 100 to 2,500 games, up to 8 windows a size and 1,000 later games.
`counted`: fourteen groups with other numbers. These were used to design it, so the windows are drawn anew by chance, and some overlap those seen. That part asks if anything broke, not if something was gained. Settings are found once in each. Whole weeks are resampled.

**Looking from 20 games on ships if** the 95% interval of the mean of `short` is wholly below zero, and no group is wholly above it.

**The shorter searches ship if all hold.**

1. In `long` and in `counted`, the upper end of the 95% interval of the mean is at most +.0003.
2. No group of either is wholly above +.0005.
3. In `counted` the time summed over the sizes is down by a quarter at least.

What misses is put back as it was.
