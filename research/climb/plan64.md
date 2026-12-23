# Plan 64: margins grow with the root of how much is expected (W667)

Written before any forecast on the games below was scored with it.

**What was looked at.** Who wins and how much is scored were learned apart: the total knows of the gap between the sides, but the margin did not know of the total. Over 49 histories already used, 2,500 past games, the size of a margin's surprise goes with the log of how much is expected to be scored: correlation +.079 (standard error .012), above nothing in 39 of 41 histories with that many. The gap itself grows too, +.039 (.008). Whether either is so was asked among seven links between the two; the others were smaller or mixed in sign.

**What changes.** Points that come one by one make a gap and a spread that both grow as the root of how many come. So the gap, the spread and the doubt of the margin are all taken times the root of the expected total over the usual one, held between .4 and 2.5 times. No number is fitted. Where a sport can end level, a level end grows rarer with more expected. Where it cannot, who wins stays the same and only by how much changes. It is left out where past margins speak against it: where beating six margins was told worse so by more than .3 in summed log loss.

Fitted powers in place of the root were tried, one or two of them. They did better on margins in volleyball and worse on who wins in football, and are not used.

On used games, through the code as it stands, change in log loss at 100 / 400 / 1,000 / 2,500 past games: beating a margin −.0000 / −.0005 / −.0005 / −.0008. Better in volleyball (−.0018), field hockey (−.0016) and football (−.0009), worse in cricket (+.0008), little in others. Who wins −.0000 / −.0001 / −.0000 / −.0001, all of it in football (−.0002).

**The test.** Nineteen histories of six sports: the eighteen of W664, and women's one-day cricket. They were used for totals before, and some for who wins, but not for this. From scores alone. 100, 400, 1,000 and 2,500 past games, up to 600 games after each and up to eight windows a size.

**The loss.** First, beating a margin: the mean log loss of six bars, at the 10th, 20th, 30th, 70th, 80th and 90th percentile of past margins. Second, that of who wins. Whole weeks are drawn anew for the 95% intervals.

**The rule.** It ships if, for beating a margin, the mean over the nineteen is wholly below zero, the mean over the six sports is below zero, and no history is both wholly worse and worse by more than .0020, and if for who wins neither the mean over the nineteen nor that over the four of football is above zero. Otherwise it is left out.
