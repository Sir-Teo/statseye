# W633 · A side is known by whom it meets

December 22, 2026. Written before any history below was fitted or scored. Only games, sides, dates and names were looked at.

A side never seen before starts from the average, or since W628 from what newcomers are. But sides mostly meet others near their own level, and whom it is about to meet is known beforehand. So it may start nearer the level of that one.

## The change

`Kind.meet` is the share of the other side's strength, as known then, that is added to where a new side starts. It lies from 0 to 1. `fit` looks for it together with how strong a newcomer is. A share of a half costs what one usual step does. Where neither side has been seen it adds nothing.

On the 32 kinds of history already used, beside `fit` as it is, in ten-thousandths:

| | Mean | Worst | Best |
|---|---:|---:|---|
| **At most 1, a half costs a step** | −6.1 | +.6 | women's T20 −59, women's one-day −52, T20 between nations −22, men's nations −13, women's nations −11 |
| At most 1, a whole costs a step | −7.5 | +3.0 | |
| At most 1, a quarter costs a step | −3.6 | +.2 | |
| Set at a half and not looked for | −7.8 | +5.8 | |

The middle kind gains nothing: it is for sports where sides differ much and new ones keep coming. The first row was taken for doing least harm. A fall between seasons towards the level of those met gave −.5 and was dropped.

## The test, once

| | Games | |
|---|---:|---|
| FA Cup, 1871 to 2012 | 15,685 | small clubs come and go |
| European Cup, 1955 to 2012 | 5,696 | |
| English League Cup, 1960 to 2012 | 6,844 | league clubs of four levels |
| English non-league football 2012 to 2019, nine divisions apart | 34,729 | alike sides, where harm would show |
| First divisions of France, Holland and Italy to 1992, apart | 45,942 | the same |
| Women's college volleyball 2020 to 2024, three levels apart | 65,890 | |

The football is from James P. Curley's engsoccerdata (GPL, for non-commercial use) and the volleyball from ncaavolleyballr (MIT) after stats.ncaa.org. Both are for private research, and nothing that ships is fitted on them. A tournament's name written after a side's own was taken off, or it would have passed for a new side. Another source, of twelve ball sports, could not be had: its files are behind a check for robots.

Windows of 100 to 6,000 games, each counted on up to 1,500 games after it. A group's change is the mean over its sizes, each alike, and the mean is over the six. Whole weeks are resampled.

**It ships in `fit(past)` only if** all three hold, beside `fit` as it is:

1. the mean change has a 95% interval wholly below zero;
2. no group has one wholly above zero;
3. no group is worse by .002 or more on windows under 1,000 games.
