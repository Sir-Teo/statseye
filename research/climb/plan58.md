# W660: where a game is played, who starts it and what is known of it, for how much is scored

Written before the count. Seen before it: how many games each history has, what a usual total is, how many have a closing total, and how well closing totals go with totals, which was needed to see that they were joined to the right games.

W659 left `statseye.scores` behind the closing total. Three things that a bookmaker has and it had not:

- **The place.** Beside the side that is at home there, a place pushes totals up or down. It is one more part of the same filter, with one fixed spread, .1 of the spread of totals, of which .95 is left a season later. Nothing is looked for.
- **Who starts.** What each starter did before (`Played.did`), as W651 has it for who wins, but added up over both sides and not taken off each other. The worth is that of W651.
- **What is known.** Numbers known beforehand that favour neither side, such as wind (`Scored.known`). One is used only if past totals would have been told clearly better with it, by the rule of W657.

**Design seasons.** NBA to 2008, WNBA to 2013, college basketball to 2018 (men) and 2020 (women), baseball 1961 to 1974, NHL to 2016/17, NFL to 2010, and Spain, France and Portugal in football. The place was tried on the design seasons of W659. Mean loss over nine, on up to 600 games after each window:

| past games | as W659 | and the place | and who starts | and what is known |
|---|---|---|---|---|
| 100 | .60346 | .60311 | .60248 | .60248 |
| 400 | .59501 | .59509 | .59368 | .59356 |
| 1,000 | .59034 | .58991 | .58860 | .58845 |
| 2,500 | .60021 | .59994 | .59862 | .59853 |

The place is small and not sure in design by itself; it is largest in baseball. Dropped in design: a push on the total of each person's own, and settings looked for again with starters in.

**Test.** The place: the twenty histories of W659, their second use. Who starts: ten histories, all later than or other than the design seasons. What is known: the NFL (wind, cold, a roof) and baseball (heat, wind). The weather is that of the game itself and not of a forecast, so it says what a perfect forecast is worth. The same five numbers drawn by lot are given to the WNBA, to see what looking costs. Windows, loss and intervals as in W659.

**Each ships by itself:**

1. The place, if the mean of its twenty is wholly below zero and no history is wholly worse by more than .0010.
2. Who starts, if the mean of its ten is wholly below zero and none is wholly worse by more than .0010.
3. What is known, if the mean of its two is wholly below zero and the numbers drawn by lot are not wholly worse by more than .0010.

Told as well, with no claim: how all of it stands beside the closing total in the NBA, NFL and baseball.

**Put right on the way.** W659 read the baseball file of closing prices as if a row were one game. It holds the home side of one game and the visitors of the next, as `books.py` says, and the total goes with the row before. So its baseball games had the runs of two games and a closing total of neither. Some games of the NBA and NHL in 2020 and 2021 were dated a year early too. `both_right` counts W659 again with that put right (results66.json). It still ships by its rule. What was said of baseball beside the closing total was wrong: the closing total is ahead by .0109 [.0080, .0137], and not level.

**Sources.** Those of W651, W657 and W659. Closing totals are for private research. No number that ships is fitted on them.
