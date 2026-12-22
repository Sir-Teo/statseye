# W628 · How strong a newcomer is

December 22, 2026. Written before any history below was fitted or scored. Only games, sides and dates were counted.

A side that turns up after the first season is taken by `fit` for an average one. The settings have a number for it, `Kind.new`, which only some ready-made settings use (soccer, tennis and the NFL quarterbacks). `fit` never looked for it.

## The change

After the search, that number alone is searched, from nought, on the games that counted. It is measured in units of how far apart sides are, and a step of 2 costs what one usual step does. A sport that nobody joins keeps nought.

On 27 kinds of history already used, beside `fit` as it is, in ten-thousandths. The mean is −17, the worst +1.8:

| T20 between nations | Women's T20 | Women's one-day | Women's nations | Women's college basketball | College football | Men's nations | Men's to 1989 | One-day cricket | College basketball | Lower T20 leagues |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| −87 | −81 | −68 | −44 | −38 | −37 | −36 | −30 | −18 | −14 | −14 |

The other sixteen lie between −5 and +2. Costs of a half, 1, 4 and 8 were looked at too. A freer search gained more on average, up to −24, and cost up to +18 in the English lower divisions.

## The test, once

| | Games | |
|---|---:|---|
| Clubs in six European cups, one history | 10,480 | 659 clubs |
| First divisions of Brazil, Denmark, the United States, Poland, Russia, Saudi Arabia and Ukraine, apart | 10,880 | promoted sides |
| National cups of ten countries, apart | 12,904 | small clubs that come and go |
| T20 cricket between Indian states | 824 | |

The football is from the Transfermarkt dataset (CC0) and none of it was used before. Its scores are as the file gives them. The cricket is from Cricsheet (ODC-By). Leagues with too few games for one window were left out before anything was scored.

Windows of 100 to 6,000 games, each counted on up to 1,500 games after it. A group's change is the mean over its sizes, each alike, and the mean is over the four. Whole weeks are resampled.

**It ships in `fit(past)` only if** all three hold, beside `fit` as it is:

1. the mean change has a 95% interval wholly below zero;
2. no group has one wholly above zero;
3. no group is worse by .002 or more on windows under 1,000 games.
