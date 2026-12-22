# W645: how bold to be, learned as results come, in every sport

Written before the count. Seen before it: how many games and sides each history has, and how often the home side won.

**Why.** `out` is the spread that turns a gap in strength into a chance. It changes no strength. Of all settings found from a short past it was the one furthest from its long-run value in what it cost:
.0016 to .0022 a forecast from 200 games to 2,500, looked at on 29 histories. It can go on learning as results come (`Settings.ends`). `fit` lets it only where games may end level. W627 tried the rest and
had −.0003 [−.0010, +.0005] on four histories, three of them baseball and cricket. That missed, and it did not ship.

**What changes.** Where nothing ends level, `fit` sets `ends` to `BOLD = (.2, .2, .004, .004)`. Only the last of each pair is used: a doubt of .2 to begin with, and .004 that comes back with each game. No game is replayed
more often for it.

**Found on** 1,139 windows of 29 histories used before: −.0016 on average, and at each size from 100 games to 2,500 between −.0012 and −.0021. No history was worse by .0001. Beside other numbers of a game it gave as much. Eight pairs of numbers were looked at.

**Looked at before it, and dropped**, all on the same windows: choosing settings by how well margins were told as well as wins, twelve ways, each worse on average; whole settings lent by other sports, at best −.0008 and +.009 in one; looking for `out` again after `fit`, or judging
by later games only, at best −.0006.

**Test.** Six groups of histories never read here: NAIA basketball, men's and women's college basketball below the first level, the EuroLeague and EuroCup, college football from 2021 to 2026, and women's tennis from 1990 to 2006.
Up to eight windows a size, with 100 to 2,500 games to learn from. Scores only. Whole weeks are resampled. The European files give no dates, so a side's games are put a week apart.

**It ships if both hold.**

1. The 95% interval of the mean of the six lies wholly below zero.
2. No group is wholly above zero.

If it misses, `BOLD` goes and `fit` is as it was.

**Sources.** octonion/basketball and basketball-w (MIT; results from naia.org, euroleague.net, eurocupbasketball.com and stats.ncaa.org, whose terms apply apart), SportsDataverse (CC BY 4.0, from stats.ncaa.org), and
Jeff Sackmann's tennis archive (CC BY-NC-SA 4.0, research only).
