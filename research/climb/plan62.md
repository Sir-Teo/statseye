# Plan 62: what was not expected of the last games comes back a little (W664)

Written before any forecast on the games below was scored with it.

**Where the gap to the closing total is.** Looked at on games that were already used, with the opening and closing totals of one archive, cleaned of entries far from any total. Share of the spread of totals that is told, each with its average error taken off:

| | Games | This, with past closing totals | Opening total | Closing total |
|---|---:|---:|---:|---:|
| NBA, 2012 to 2022 | 12,850 | 36.2% | 35.5% | 37.4% |
| NFL, 2013 to 2021 | 2,058 | 5.5% | 6.2% | 8.4% |
| MLB, 2016 to 2021 | 10,538 | 2.8% | 3.0% | 4.0% |

In the NBA it is ahead of the opening total. It knows who started, and the opening total may not. In the NFL and baseball the two cannot be told apart. So most of what is missing comes in between the opening and the close. Of that, who is out, rest, wind and heat told 5% to 14% of how the closing total differs from the forecast. Betting lines were only looked at, and nothing is fitted on them.

**What was found on the way.** After a game with more points than expected, the closing total and the score of a side's next game were both above the forecast. Without any line, over 47 histories: what is left of a game and of the same side's game before go together by +.018 (standard error .003), +.011 two games before, and nothing beyond. It is gone after a week. It is strongest in basketball and cricket.

**What changes.** Each side carries the surprises of its last games, in units of the spread. Seven tenths are left after its next game, and it fades to a third in ten days besides. A new season begins at nothing. The next total is moved by a share of that of both sides. The share is found for each sport from its own past games, and is held to .02 with a doubt of .02. These four numbers were chosen on the used games, where they lie on a plateau.

On those games, 49 histories, through the code as it stands: −.0007 with 100 past games, −.0002 with 400, 1,000 and 2,500. In the NBA −.0000 to −.0021. It takes 5% longer.

Dropped in design: sides that meet again (it did not hold over sports), and one share for all sports (worse in baseball).

**The test.** Eighteen histories of six sports, listed in `frozen62.json`, from scores alone. None was looked at for this. The settings of the filter for totals were chosen in W659 on some of them (the NBA to 1990, the NFL to 1985, football in Italy and the Netherlands, ice hockey to 2015), which is the same for both ways. 100, 400, 1,000 and 2,500 past games, 600 games after each, up to eight windows a size. College windows last few days, so there an echo has little time to show, and their intervals rest on few weeks.

**The loss** is that of W662: the log loss of three bars at the 30th, 50th and 70th percentile of past totals. Whole weeks are drawn anew for the 95% intervals.

**The rule.** It ships if the mean over the histories is wholly below zero, no history is both wholly worse and worse by more than .0010, and the mean over the six sports, each counted once, is below zero. Six of the eighteen are basketball, where it is known to do best, which is why the last is asked. Otherwise it is left out. Told with it whatever comes: each size and each sport.
