# W626 · The soccer settings for those without odds

December 22, 2026. Written before any season below was scored. Only games and dates were counted.

`preset("soccer", odds=False)` sets the width of a draw once, as `fit` did before W625. On eleven leagues from 2019 on, all used before, learning it as results come changed its loss by −.0045 [−.0056, −.0034], better in ten. **With past odds the same gave −.0007 [−.0016, +.0001] and was worse in the three leagues those settings were tuned on, so `preset("soccer")` is left as it is.**

Nothing is tuned: the numbers are `statseye.adapt.ENDS`, frozen for W625.

## The test, once

| | Seasons | Games |
|---|---|---:|
| England, first division | 1992–93 to 2018–19 | 10,506 |
| Germany, first division | 2010–11 to 2018–19 | 2,754 |
| Spain, first division | 2012–13 to 2018–19 | 2,660 |

From footballcsv, CC0. Every season is before the first that was used of these leagues for this question. Each league begins from nothing and its first 200 games only teach. Whole weeks are resampled.

**It ships in `preset("soccer", odds=False)` only if** both hold:

1. over all games the change in log loss has a 95% interval wholly below zero;
2. no league has one wholly above zero.
