# W652: people are known from other competitions, too

Written before the count. Seen before it: how many games and people each history has, how long five fits take, and that these five kept the fact on their own past games. These sports and most of these competitions were met before in other questions, but none of their games was scored on this one.

**Why.** Who starts tells more the more often each was seen (W649). But a league that is new, or short, has seen nobody. Most of its people have played elsewhere: nine in ten in the newest cricket leagues, half in a football league.

**What is new.** With `fit(games, about=...)`, how often a side's people were seen in *other* competitions is a fact of its own, `Settings.elsewhere`, beside how often they were seen in this one. It begins at the same worth, and its worth is learned from this competition's results. It is kept only if past games of this competition surprise less with it. No side has to play in both. Until now both counts went into one, and what people did (`Played.did`) was left out with `about`. Now that is used too, from this competition's own games.

**Found on** thirteen histories: eight of cricket, the Spanish, Portuguese and English first divisions, and the first 45% of the NBA and WNBA beside the colleges. Counted always it was −.0022 on average, best in men's games between nations (−.0116) and women's (−.0071), but +.0005 in the NBA and +.0012 in the WNBA. There, those with college games behind them are the newcomers. Kept only where the past was told better it was −.0016, and the worst was +.0003.

**Dropped before it**, on the same histories: one count for both (−.0009), what people did elsewhere, as it is or in each competition's own scale (−.0002 and −.0001), and a worth that begins at nothing (−.0018).

**Also dropped this round**, on the sixteen histories of W651 or on 28 without names: looking for the settings again with names known (0.0000), more carry-over between seasons to begin with (better in 20 of 37), rates in place of totals (−.0002 beside them), recent form of each person (−.0001), rest days in any sport (0.0000, though −.0013 in the NBA), and everyone available in place of those who start (+.002 over five).

**Test.** Nine groups. Eleven football leagues, eleven newer cricket leagues of women and men, and the later 55% of the NBA and WNBA, all beside others in which no side of theirs plays. Two European and eleven national football cups, and one-day cricket of lesser nations, where sides play in both. Others are given from three years before a window on. Up to eight windows a size, 50 to 2,500 games to learn from, up to 1,000 after. It is set beside the same settings with `elsewhere` empty. Whole weeks are resampled.

**It ships if all hold.**

1. The 95% interval of the mean of the nine lies wholly below zero.
2. No group is wholly above zero.
3. Beside the way until W651, with one count and no `did`, the mean is not wholly above zero, nor is any of the three groups whose sides play in both.

If it misses, `Settings.elsewhere` goes, and `about` is again as it was.

**Sources.** Those of W649 and W651. No price is read.
