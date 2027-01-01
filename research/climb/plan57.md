# W659: what both sides score, in any sport

Written before the count. Seen before it: how many games each history has, what a usual total is, and how many have a closing total.

`statseye_lab.totals` says how much two sides will score between them. It has settings for football and the NFL, and for any other sport asks for two numbers. `statseye.scores.fit` finds the settings from the sport's own past scores, as `adapt.fit` does for who wins, and gives both together.

**What it does.** The same filter as before, over totals. Five numbers are looked for, each by itself, three times round, with a pull towards what is usual. Then:

- **Uneven sides.** The gap the winner's model expects, squared, is a fact of every game, and what it adds is learned.
- **The shape.** How totals spread around what was expected is read off the past games, and widens with the root of what is expected.
- **Past closing totals**, where given, teach as past lines do.

**Design seasons.** NBA, NHL and baseball to 2015, NFL to 2010, NBA to 1990, NFL to 1985, men's college basketball to 2010, college football to 2012, men's internationals to 1990, Australian football to 1995, Italian, Dutch and lower English football to 2004, and field hockey to 2009. Mean over these, on up to 600 games after each window:

| past games | squared error off the average so far, shared settings | found | and uneven sides |
|---|---|---|---|
| 100 | 4.7% | 5.3% | 5.4% |
| 400 | 5.7% | 6.8% | 7.7% |
| 1,000 | 7.1% | 8.4% | 9.5% |
| 2,500 | 9.3% | 10.8% | 12.5% |

Uneven sides matter in field hockey (5% to 15%) and football between nations (5% to 9%), and not in the NBA, NFL, NHL or baseball. Dropped in design: days of rest, time of the season, how strong the two sides are together, a size in place of a square, choosing whether to use it, and settings judged by past closing totals.

**Test.** Twenty histories: later seasons of nine of those, and eleven in which nothing was looked at. Windows of 100 to 2,500 past games and up to 600 after. The loss is the log loss of over or under, averaged over three totals: those that 30, 50 and 70% of the past games stayed under. Whole weeks are resampled, 95%.

**It ships if** the mean over the twenty is wholly below zero both beside the average so far and beside `Totals(typical, scale)`, which is what was there before, and no history is wholly worse than the average by more than .0010.

Told as well, with no claim: how it stands beside the closing total in the NBA, NFL, NHL and baseball. The closing total is given its usual error and shape from the past games.

**Sources.** Those of W594 to W657. Closing totals and the rugby scores are for private research. No number that ships is fitted on closing totals.
