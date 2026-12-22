# W639: one side under two names

Written before the count. Seen before it: how many games and names each file has, and in design a dozen of the college names.

**Why.** W638 showed that a fault in the data can cost more than most changes to the model gain. On eleven histories
already used, eight faults were put in on purpose, with 100, 400 and 1,000 games to learn from. Games told twice (5%), host and
guest swapped (5%) and dates 30 days out (5%) cost under .0005 on average, and are let be. Winners told wrong (5%) cost
.004 to .009, and cannot be seen. One side in ten under a second name cost .0015 to .0044, and can.

**What is new.** `statseye.check.doubts(past)` lists margins that cannot be true and pairs of names that may be one side.
Two names are a pair if their words are alike, rare words counting for more, and they never met or played on one day. Days on
which both should have played, and did not, count for them. Its numbers were set by eye on names matched by hand for
W635 to W637. It changes nothing by itself. `rename` joins those the user agrees with.

**First test, the names.** Four archives of college sport number each school. Every name is in them once a game.

**Second test, the forecasts.** The last 2,000 league games of one source, then a season from another that spells most clubs
otherwise, for seven countries and up to five seasons, 27 in all. *Every* pair said is joined with nobody looking. True names
are read from the season both sources hold. The names and days of a season are used, as they are known before it; its scores are not.

**It ships if**, in men's and women's college football together, at least 80% of the pairs said are right; and if the
season's log loss with all pairs joined is below that of the files as they came, with the mean 95% interval wholly below zero and
no country wholly worse. How many of the true pairs are found is reported, with no bar: initials such as UConn cannot be.

**Sources.** engsoccerdata (James P. Curley, GPL, non-commercial), openfootball/football.json (CC0), octonion (MIT; from
stats.ncaa.org, whose own terms apply). Private research.
