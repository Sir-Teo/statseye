# W658: what is with a side for some days only, and longer contests

Written before the count. Seen before it: how many games of each history have a line and how many are longer.

**What fades.** A player may be hurt, or in form, for a week or two. Results say too little to see it: strength that fades in days gained nothing in W592. A closing line says far more than a result. So where past games have lines, `fit` now also tries a second part for each side. Half of it is gone after ten days. It is as wide as .3, .5 or .7 of how far apart sides are, and the lasting part then drifts at .3 of its pace. The best of the three is taken if past lines were told better by 1 in summed log loss.

**Longer contests.** A match of best of five favours the better player more than one of best of three. `Contest.long` said so, and `fit` did not look at it. Now it looks for how much wider the gap is: 1, 1.1, 1.2, 1.35 or 1.5 times, thought to be 1.2 give or take .15 in logs.

**Design seasons.** Men's tennis 2003 to 2010; the NBA 2011 to 2017, the NFL 2014 on, the NHL 2016 to 2022, baseball 2017 to 2021 and college football 2015 to 2019, with lines; nine histories without.

| past games, tennis with lines and surface | without either | what fades | longer | both |
|---|---|---|---|---|
| 400 | .5869 | .5869 | .5864 | .5864 |
| 1,000 | .5846 | .5850 | .5840 | .5840 |
| 2,500 | .5834 | .5825 | .5825 | .5816 |
| 5,000 | .5761 | .5742 | .5754 | .5735 |

In sports of teams no width helped who won, and with the bar it was hardly ever taken. A full grid of 36 was no better than three widths. Without lines it was worse nearly everywhere, and is not looked for.

**Also dropped in design.** A home edge of each side's own, taken only where past games were told better by it: less than .0001 over thirteen histories.

**Test.** What fades, in eight histories with lines: tennis of men 2011 to 2024 and women 2007 to 2024, with the surface given and without; and to see that it stays away where it should, the NBA 2017 to 2021, the NFL 1999 to 2013, the NHL to 2016 and baseball to 2016. Longer contests, in the men's tennis with the surface given, with lines and without. These years were used before, for other questions. None was asked these.

Windows of 100 to 5,000 past games and up to 1,000 after, each fitted with and without, and scored by the log loss of who won. Whole weeks are resampled, 95%.

**What ships.** Each by itself.

- What fades, if the mean over the four of tennis is wholly below zero, and the mean over the four of teams is not above +.0005.
- Longer contests, if the mean over the two is wholly below zero.

What misses goes.

**Sources.** Those of W655 to W657. Prices are for private research, and nothing that ships is a number fitted on them but the three widths, the ten days and the .3, which were chosen on them by round numbers.
