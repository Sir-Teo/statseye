# Who played: how it is developed

December 25, 2026. Written before anything was measured for this study. A scouting look came first. It tried many variants on the choosing leagues below, and they count as looked at. For the confirming leagues only the numbers of games and of complete line-ups were counted, no result.

## The question

A file of any sport of sides may say who played in each game: the columns home_players and away_players, names parted by ";", each with a share or minutes if one likes ("Ann:36"). Does that make forecasts better, found from the file alone and without the name of the sport? And does it do no harm where it is of no use?

## How it is asked

A file is one league: the three seasons before, and the season asked. Where a source has fewer, it is two (volleyball, college basketball) or one (the soccer leagues to confirm on). Settings, and whether names are used at all, are found from the seasons before only. Then the season is told game by game, each from what was out before it. The same file without the two columns gives the forecast it is paired with, by `statseye.adapt.fit` as it is.

Names are of those who started, or for Australian football and ice hockey of those listed for the game. A number beside a name is what a person could write in that column: that of the starters only.

## Variants

- **Counts.** How often a side's people were seen before, as `Contest.people` has it (W649).
- **Counts and shares.** The number beside a name as well, as `Played.did` has it (W651).
- **Strengths.** Each player has a strength, weight 1 over how many are named, and takes it along to another side. A share x of the spread between sides goes to the players, the rest stays with the side. x is found from the file among 0, .3, .5, .7 and .85, or fixed. Their drift is 0, half or all of the side's, and they keep all of their strength over the winter or as much as a side does. With the counts and without them.
- **The gate.** Names are used only if, after the first 30% of the seasons before, they would have told these games better by a need, in summed log loss. Needs of 0, 1, 2 and 3 are looked at, and a gain that must be so many standard errors (1 or 1.64) wide. With the gate shut the answer is that of the file without the columns.
- **No line-up told.** The side alone, or the line-up of its last game, or as many as usual of those seen most in its last five games. The last two have a gate of their own, which is judged on forecasts made that way.

Not tried again, as earlier studies dropped them: numbers beyond a share, form, fading, who usually plays, how long people played together.

## Leagues to choose on

All were read with names before, by the scouting look or earlier studies.

| Sport | Seasons told |
|---|---|
| Australian football | AFL 1999 to 2024 |
| Basketball | NBA 2019 to 2024, WNBA 2019 to 2024 |
| Ice hockey | NHL 2019 to 2024 |
| Volleyball | German first divisions, men and women, seasons ending 2016 to 2019 |
| Soccer | first divisions of Spain, France and Portugal, seasons beginning 2016 to 2024 |

## Leagues to confirm on, once

Their scores were read by earlier studies, their names never. So they are not fresh in the strict sense, and that will be said.

| Sport | Seasons told |
|---|---|
| Australian football | VFL and AFL 1949 to 1995 |
| Baseball | major leagues, every third season: 1904, 1907 to 1958, and 1994, 1997 to 2009 |
| Basketball | men's colleges, seasons ending 2012 and 2013 |
| Soccer | first divisions of Austria, Brazil, Poland, Saudi Arabia and the United States, the season beginning 2025, from one season before |

Not opened, and left for a last test: VFL 1897 to 1945, soccer leagues new in the source, the women's professional ice hockey league.

## Measures

**The primary one.** Log loss of who won in single games, names only, the line-up known before the start, the chosen gate at work, less that of the same file without players. The mean over the games of a league, then over leagues, then over sports. Only games with both line-ups complete count. Intervals are 95%, from 2,000 draws of weeks within each league.

Beside it:

1. The same with a share beside each name, where the source has one, against names only.
2. No line-up told, against the side alone.
3. Harm. The same files with all line-ups of a file shuffled among its sides and games, so that names say nothing. How often the gate opens, and what it costs.

## What must hold on the confirming leagues

1. **Names are built** if the primary mean over sports is below zero with its whole interval, at least two sports of four are below zero, no sport is above zero with its whole interval, and none is worse than +.001. And with shuffled names the mean over sports must be no worse than +.0005, with its interval below +.001.
2. **A share is built** if beside that names with it beat names alone, with the whole interval below zero, where the source has one. Otherwise a number beside a name is read past and the user is told so.
3. **A line-up not told is guessed** only if that beats the side alone with its whole interval over sports, and no sport is worse than +.0005. Otherwise such games are told from the side alone, the same as without the columns, bit for bit.
4. **"Who would be missed most" is built** only if strengths of players are chosen and beat the counts on the confirming leagues with the whole interval below zero. Counts say who was often there, not who is good.

If 1 fails, nothing is built in `src`, and the log says so. The choice is committed before the confirming leagues are read, and they are read once.
