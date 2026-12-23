# Plan 61: what is steady in the numbers of a side is left out (W663)

Written before any forecast on the games below was scored.

**Why.** W662 lets a total learn from what else was counted, and was .0008 worse than without with 5,000 past games. On games already used, 1,500 games after each window, that is not chance everywhere: the gain falls from 1,000 to 5,000 past games in college basketball, men's and women's, and turns into a loss in women's college volleyball. The cause looked for first, that old games mislead, is not it: 5,000 games of a college season are one year.

**What it is.** Some sides always score more than their numbers say, or less: they shoot better, or play differently. With few games that is small beside the luck that the numbers take away. With many games it is what is left, and it does not go away by more games.

**What changes.** For each side, the gap between what the numbers of its games show and what was scored in them is averaged as games come in. It counts as nothing at first, half at 30 games, and half of the games behind it are left a season later. That of both sides, as known before a game, is taken off what the game shows. The weights, the floor of 500 games and the bar on past games stay. Both numbers, 30 and a half, were chosen on the used games:

| Past games | Log loss beside no numbers, as in W662 | 30 games, a half left | 10 games | 30, all left | 60 games |
|---:|---:|---:|---:|---:|---:|
| 1,000 | −.00097 | −.00100 | −.00094 | −.00099 | −.00106 |
| 2,500 | −.00044 | −.00110 | −.00111 | −.00106 | −.00091 |
| 5,000 | +.00003 | −.00079 | −.00083 | −.00071 | −.00066 |

Means over eleven histories. It was looked at for who wins too, over fourteen, and gave next to nothing there, so `adapt.fit` stays as it is.

**The test.** Eleven histories in which nothing counted was ever used for how much is scored: the NBA in 2025 and 2026, college basketball in 2026 (men, women), MLB 1925 to 1960 and 2010 to 2015, college volleyball in 2025 (women, first level), T20 cricket between clubs (men) and between nations (women), tennis in up to three sets (men, women: how many games are played), and rugby union. 700, 1,000, 2,500 and 5,000 past games, 600 games after each, up to eight windows a size, all in `frozen61.json`. Tennis is for research only. No betting line is used.

**The loss** is that of W662: the log loss of three bars at the 30th, 50th and 70th percentile of past totals. Whole weeks are drawn anew for the 95% intervals.

**The rule.** It ships if, beside W662 as it is, the mean over the histories is wholly below zero, and no history is both wholly worse and worse by more than .0010. Otherwise it is left out. Told with it, whatever comes: each size, above all 5,000, and all of it beside no numbers at all. If with it the numbers are still wholly worse than none at 5,000 past games, that is said first.
