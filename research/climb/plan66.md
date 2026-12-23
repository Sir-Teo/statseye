# Plan 66: margins two apart, trust that past games find, and sides that score by themselves (W669)

Written before any forecast on the games below was scored with it.

**What was looked at.** The table of W668 was behind Dixon and Coles in the top divisions of Germany and the Netherlands, by .010 to .012. On used games, 33 histories of nine sports, it was taken apart to see why: the counts help everywhere, but in sports of few points what they start from was worse than Poisson. Three things were wrong.

**What changes.**

1. *Two apart.* The table took from the margin's forecast how wide a tie is. But within one total margins stand two apart, and an odd total has no tie. Each margin now takes what lies within one of it. Who wins is held to what was told at the end, as before.
2. *Trust.* What is usual of totals, a gamma that leans as counts do, was given the weight of 100 games in every sport. Now each weight from 12.5 games to a million is as likely at first, and past games tell which, by how evenly they fall in ten parts that are equally likely if it is right. A whole number stands for all that rounds to it. This changes the totals `statseye.scores` tells.
3. *Alone.* Past games tell how far the table is drawn to one where each side scores by itself, one point at a time. One number a sport, from none to one, where past games are likeliest.

Some twenty-five ways were tried on used games: fixed weights of 50 to a million games, five, six, ten, twenty and forty parts, whole numbers as points or as spans, the best weight or all by how likely they are, four ways to split a total, and drawing to Poisson before or after who wins is held.

**On used games**, through the code as it stands, change in log loss of the exact score: −.0146 [−.0155, −.0136] for all three, −.022 / −.017 / −.012 / −.007 at 100 / 400 / 1,000 / 2,500 past games, and every one of the 33 better. One by one −.0049, −.0068 and −.0030. The third does next to nothing for baseball and handball, and was worse for one history of the NBA (+.003). Beating a total −.0005, four histories slightly worse (at most +.0002). Beating a margin −.0016 against the margin's own forecast. Football against Dixon and Coles −.017, though one of its five histories is still +.002 behind.

**The test.** Eleven histories of six sports. None was ever used for totals or exact scores. Some were used for who wins, before W659. Football: England 1946 to 2003, Spain 1928 to 2008, the FA Cup, nations 1872 to 1990. American football: NFL 1920 to 1959, college football of all levels 2021 to 2024. Basketball: ABA, and EuroLeague with EuroCup, whose games have no dates and are put a week apart. Rugby union and rugby sevens between nations. MLB 2022 to 2026. No ice hockey was left. From scores alone. 100, 400, 1,000 and 2,500 past games, up to 600 games after each and up to six windows a size.

**The losses.** As in plan 65: the log loss of the exact score, no score less likely than one in a billion, and the mean log loss of six bars for the total and the margin. The three are added in the order above, each against the one before. Whole weeks are drawn anew for the 95% intervals.

**The rule.** Each stands by itself, on the mean over the eleven histories.

- *Two apart* ships if the exact score is wholly below zero.
- *Trust* ships if the exact score is wholly below zero and beating a total is not above zero on average.
- *Alone* ships if the exact score is wholly below zero.
- None ships if some history is both wholly worse by it and worse by more than .01.

How football does against Dixon and Coles is told whatever it is. What fails is left out.
