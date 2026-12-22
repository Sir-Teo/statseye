# W646: settings found again as results come

Written before the count. Seen before it: how many games each history has and how many ended level.

**Why.** `fit` finds the settings of a sport once. Its guide showed `found.model()`, which goes on learning how strong sides are, but keeps settings found from a short past however many results follow. Anybody could call `fit` again,
but the tool neither did so nor said when. Since the compiled loop, finding them again is cheap.

**What is new.** `statseye.adapt.Live(past)`, with `learn` and `forecast`. When a forecast is asked and `GROW = 1.25` times as many results are out as at the last look, it calls `fit` on all of them. Nothing else is new: no other number is changed.

**Found on** 570 windows of 29 histories used before, up to 1,000 later games each, or 2,500 after a past of 2,500. Beside settings found once: −.0056 on average with scores only and −.0075 with other numbers of a game too.
By games at the start, scores only: 50 −.018, 100 −.006, 200 −.005, 400 −.002, 1,000 −.0008, 2,500 −.0010. The worst history was men's one-day cricket, +.0007 and with other numbers +.0029.
Looking again at 1.1 times as many gave .0004 more for twice the work, at 1.5 times .0004 less for a third, and at twice as many about .001 less.
In a first count Australian football was worse by .011. That was the scoring: once a game has ended level, three outcomes are told and not two. So where only one of the two tells of level games, both are judged on who won, given that somebody did.

**Test.** Twelve groups in which this was never asked. Six were read for W645 only, for how bold to be. Six have level games and were read earlier for other questions. Up to six windows a size, with 50, 200, 1,000 or 2,500 games at the start and
1,000 later ones, or 300 where there is no room. Both ways start from the results that were out by the first forecast, and learn from every later one. Scores only. Whole weeks are resampled. It is run through `Live` itself.

**It ships if both hold.**

1. The 95% interval of the mean of the twelve lies wholly below zero.
2. No group is wholly above zero.

If it misses, `Live` goes.

**What it cannot show.** This is against settings that are never found again. Someone who already calls `fit` every week gains nothing, and nothing is said of a closing price.
