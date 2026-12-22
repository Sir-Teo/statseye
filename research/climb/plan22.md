# W617 · Freedom that has to be earned

December 22, 2026. Written after the design was chosen on histories already used, and before any result in the new ones was scored. Until now only counts and the spread of margins were looked at.

## What W616 left

Finding settings from a sport's own past helped five of six sports and hurt the NBA, which had 1.3 seasons to learn from. The histories of W614 and W616 are used up, so here they are for design.

## The design

171 windows of 150 to 6,000 games in six sports, each counted on up to 3,000 games after it. Twelve ways were compared: how far a number may leave the start (.12 to 1), judged by who won or by margins too.

Mean change over the sports, in ten-thousandths, judged by who won:

| Usual change allowed | 150 | 400 | 1,000 | 2,500 | 6,000 |
|---|---:|---:|---:|---:|---:|
| .12 | −3 | −2 | −8 | −12 | −23 |
| .25 | −2 | +2 | −13 | −13 | −28 |
| .5 | +7 | +8 | −11 | −9 | −30 |
| 1, as in W616 | +26 | +21 | −12 | −6 | −30 |

Judging by margins was no better. Short histories pay for freedom and long ones are paid for it. So `settle`:

- keeps the start under 1,000 games;
- allows .12 from there, and .25 from 5,000.

`begin` gives the start: `untuned(odds=False)` with the spread of margins and the share of level scores in the learning games. Nobody has to know the sport.

## The test, once

| Sport | History | Licence |
|---|---|---|
| NBA to 2015 | FiveThirtyEight's NBA Elo file, from 1946 | CC BY 4.0 |
| Football between nations | martj42/international_results, from 1990 | CC0 |
| WNBA, college basketball | sportsdataverse, from 1998 and 2002 | CC BY 4.0, as the repositories state |
| College football | sportsdataverse, 2002 to 2020 | CC BY 4.0, as the repository states |
| Cricket, men's T20, won or lost only | Cricsheet: internationals, Blast (IPL and Big Bash are too short) | ODC-By 1.0 |

Five of the six are sports or levels the project never had. Up to four windows of 1,000, of 2,500 and of 6,000 games are spread over each history, 50 in all. Each finds settings, and as many games after it are counted, 3,000 at most. Windows of different sizes may share games, and a week is resampled whole over all of them.

**It ships only if** all three hold:

1. the change averaged over the six sports, each counting alike, has a 95% interval wholly below zero;
2. no sport has one wholly above zero;
3. no sport is worse by .001 or more.
