# W656: better on clay than on grass

Written before the count. Seen before it: how many games of each history were played under each condition.

**Idea.** A side may be better or worse under one condition than under another. `Contest.on` says what a game is played on or under, in any sport: `("clay",)`. Each side then has, beside its strength anywhere, a part for each condition it met. Results on clay so teach something of grass, but less than of clay. The only new number is the share of how far sides are apart that goes by the condition. `fit` looks for it last, among 0, .1, … .7, thought to be .2 give or take .2. How far apart sides are stays as found.

**Design seasons.** Men's tennis 2001 to 2010 by surface, with and without lines; the NFL to 2013 by roof and by turf; football between nations 1980 to 2009, friendly or not; baseball to 2016 by day or night; men's cricket between nations, one-day and short, in Asia or not. Eight windows or more of each size.

| past games | tennis | tennis, with lines | one-day cricket | the four American and football ones, on average |
|---|---|---|---|---|
| 400 | −.0004 | −.0043 | −.0021 | near nothing |
| 1,000 | −.0009 | −.0041 | −.0024 | +.0003 |
| 2,500 | −.0029 | −.0073 | | +.0002 |
| 5,000 | −.0043 | −.0094 | | 0 |

**Dropped there.** Finding the drift and the trust in lines again together with the share: −.0009 on average for −.0008, at several times the work. A second condition beside the surface, indoors or outdoors: worse than the surface alone. A stronger pull to no share at all: loses most of the gain under 1,000 games.

**Test.** Nine histories, windows of 100 to 5,000 past games and up to 1,000 after. Six where a condition is known to matter: men's tennis 2011 to 2024 and women's 2007 to 2024, each with and without closing lines, by surface; women's short cricket between nations and Tests, in Asia or not. Three where it seemed to matter little, to see what is lost by giving one that says nothing: the NFL 2014 on by roof, football between nations 2010 on by friendly or not, baseball 2017 to 2021 by day or night. The histories themselves were used before, for other questions. None was asked this one.

Each window is fitted twice, without the condition and with it, and scored by the log loss of who won. Whole weeks are resampled, 95%.

**What ships.** The way as it is, if

- the mean over the six is wholly below zero, and
- the mean over the three is not above +.0010.

If it misses, it goes.

**Sources.** As in W594 (tennis), Cricsheet, Retrosheet, nflverse and international football results (martj42, CC0). Nothing that ships is a number fitted on closing lines.
