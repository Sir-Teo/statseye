# Who played: everything tried

December 25, 2026 · [How it is developed](plan-dev.md) · [the code](study.py) · [the tables](tables.py)

**In short.** Naming who played makes forecasts better in a file of an ordinary league, where the line-up of the game asked about is told: by .0014 [.0008, .0020] in log loss over four sports as built, behind a gate that shuts where names did not help. College basketball gained .0018, Australian football .0016, baseball .0015, and soccer nothing that can be told from chance. Two limits belong to that. In Australian football the whole gain of the confirming seasons is before 1973, and from 1973 to 1995 it is nothing. In college basketball most of it is there without knowing who starts today: it tells how experienced a side is. A share or minutes beside a name, a line-up guessed from the last games, and a strength for each player did not hold, so none of them is built, and nor is a list of who would be missed most.

Differences are in ten-thousandths of log loss, against the same file without the columns, so below nothing is better. Means are over leagues, then sports. Intervals are 95%, from weeks drawn anew within leagues. A star marks a sport whose whole interval lies on one side of zero.

## The choosing leagues: 79 files

Three seasons before, two in volleyball. AF is Australian football, IH ice hockey, VB volleyball.

| Line-up told | All five sports | AF | Basketball | IH | Soccer | VB |
|---|---|---|---|---|---|---|
| Counts, no gate | −30.9 [−42.6, −19.2] | −51.5* | −68.6* | −5.2* | −3.3 | −25.6 |
| Counts, need 0 | −23.2 [−33.2, −13.8] | −49.5* | −68.6* | −2.8 | +1.8 | +3.3 |
| **Counts, need 1** | **−21.5 [−30.4, −12.6]** | −40.1* | −66.9* | −1.9 | +0.9 | +0.5 |
| Counts, need 2 | −15.9 [−22.6, −9.3] | −25.5* | −49.6* | 0 | 0 | −4.5 |
| Counts, need 3 | −11.0 [−14.9, −7.2] | −20.6* | −34.6* | 0 | 0 | 0 |
| Counts, one standard error | −20.8 [−30.2, −11.9] | −41.0* | −66.9* | −1.9 | −1.1 | +6.7 |
| Counts, 1.64 standard errors | −11.1 [−15.7, −6.5] | −27.0* | −27.6* | −0.8 | 0 | 0 |
| Counts, need 1 and one standard error | −21.4 [−30.4, −12.5] | −37.6* | −66.9* | −1.9 | −1.1 | +0.5 |
| Strengths .3 and counts, no gate | −37.6 [−52.2, −23.4] | −55.7* | −87.0* | −4.7 | −6.7 | −33.6 |
| Strengths .5 and counts, no gate | −35.9 [−55.9, −16.3] | −57.2* | −94.4* | −2.8 | −5.8 | −19.5 |
| **Strengths .3 and counts, need 1** | −26.0 [−36.4, −15.7] | −41.8* | −82.4* | −2.3 | 0.0 | −3.6 |
| the same less counts, need 1 | −4.6 [−8.5, −0.6] | −1.7 | −15.6* | −0.4 | −1.0 | −4.1 |

Shares, in the four sports whose source has one: with no gate −33.7 [−57.9, −6.4], where names alone have −25.7. Behind the same gate they are better than names by −5.0 [−22.6, +15.7]: basketball −7.1, ice hockey −3.3, soccer −1.8, volleyball −7.8. So that is open.

Strengths, all looked at with no gate: shares of .3, .5, .7, .85 and the best of them on the past, drift none, half or all of the side's, carried over whole or as a side is, with the counts and without, 60 in all. Without the counts none came near them, at best −21.0 [−43.7, +0.8]. Drift and carry-over changed the mean by 2 at most. A share of .85 with the counts was worth nothing (+5.1 to −0.9), as soccer and volleyball were worse. A share found from the file was no better than .3 fixed (−34.3 against −37.6), so it is fixed.

**No line-up told.**

| | All five sports | AF | Basketball | IH | Soccer | VB |
|---|---|---|---|---|---|---|
| Counts, asked with nobody named | +41.8 [+28.7, +54.9] | +40.0* | +85.4* | +7.7* | +9.8 | +66.2* |
| Shares, asked with nobody named | +78.3 [+55.5, +100.5] | | +111.8* | +13.9* | +10.9 | +176.4* |
| Last game's line-up, no gate | −12.5 [−24.6, −0.4] | +0.2 | −36.6* | −5.6* | +2.2 | −22.9 |
| Seen most in the last five, no gate | −13.1 [−22.7, −3.7] | −6.9 | −31.4* | −5.3* | −1.9 | −20.0 |
| Last game's, need 1 | −3.9 [−8.5, +0.8] | 0 | −17.5 | −3.9 | −0.7 | +2.5 |
| **Last five, need 1** | −4.1 [−7.8, −0.3] | −0.1 | −13.9 | −4.7* | −0.6 | −1.0 |

A model taught with names must never be asked without them. That is the first two rows.

**Harm, with shuffled names.** Counts with no gate cost +2.0, with need 0 +0.6 and the gate opened in 22% of the files, with need 1 +0.3 and 3%, with need 2 nothing and 0%. Strengths of .3 with drift half cost +36.5 with no gate and +1.2 with need 1.

**One season before in place of three,** as with a small file, 407 games on average. Need 1 opened in 11% of the files: −5.4 [−8.9, −2.0], basketball −27.3, soccer +1.6, shuffled +0.3. The last five: −0.8 [−1.8, +0.3].

Also looked at: a mean of the two forecasts, weighed by how much better the past was told, in place of an open or shut gate. −27.1 for counts at best. It was not in the plan, asks for two filters at once and gives no plain answer to whether names are used, so it is not taken.

## The choice, before the confirming leagues are read

1. **To decide on names:** counts as `Contest.people` has them, used where they told the past better by more than 1.
2. Shares: counts and shares with the same need, against names with it.
3. No line-up told: those seen most in the last five games, as many as last time, where that told the past better by more than 1. Else the side alone.
4. Strengths: a share of .3, the drift of the side, carried over whole, beside the counts, with the same need, against names with it.

The confirming files of baseball hold all that the source calls major leagues, the Negro leagues among them. Minutes are there only for the college games, so the second question rests on one league.

## The confirming leagues, read once

This is the study's code. What was built differs a little, and [its numbers are below](#as-built-counted-again).

79 files, 55,219 games told: 47 of Australian football, 25 of baseball, 2 of college basketball and 5 of soccer.

| | All four sports | Australian football | Baseball | Basketball | Soccer |
|---|---|---|---|---|---|
| **Names, need 1** | **−14.3 [−18.6, −10.3]** | −19.4* | −15.3* | −22.7* | 0 |
| the same with shuffled names | +0.2 [0.0, +0.5] | +0.5* | +0.1 | 0.0 | +0.4 |
| Names, no gate | −18.5 [−26.5, −10.1] | −39.4* | −15.6* | −22.7* | +3.7 |
| Shares, need 1, less names | −0.1 [−2.4, +2.1] | | | −0.1 | |
| Last five, need 1, no line-up told | +0.8 [−0.8, +2.3] | 0 | +4.9* | −1.7 | 0 |
| Strengths, need 1, less names | +5.6 [−0.6, +12.5] | −1.3 | −2.2* | +22.7* | +3.4 |

The gate for names opened in 17 of 47 files of Australian football, 24 of 25 of baseball, both of basketball and none of 5 of soccer, and in 3% of the files with shuffled names.

By the rule written down beforehand:

1. **Names are built.** The whole interval is below zero, three sports of four are better, none is worse, and shuffled names cost next to nothing.
2. **Shares are not.** They were worth nothing beside names. That rests on one league. A number beside a name is read past, and the user is told.
3. **A line-up that is not told is not guessed.** In baseball that made forecasts clearly worse, .0005 with the gate at work: who pitches changes from day to day. Such games are told from the sides alone.
4. **Strengths of players are not built, and so nothing tells who would be missed most.** In college basketball they were so much worse on the past that their gate stayed shut, where names alone had helped.

Looked at, and not chosen: last game's line-up with no gate, which has −10.8 [−18.3, −4.1], clear in Australian football and basketball. It was not what had been chosen, and on the choosing leagues it was worth nothing in Australian football. Asked with nobody named, a model taught with names was worse again, by +22.3 [+12.7, +32.3].

## What was built

[`statseye.who_played`](../../src/statseye/who_played.py), the columns in `statseye sport` and `statseye gui`, and nothing else. It keeps two filters: one that never saw a name, and one with names that is asked only of games with both line-ups.

The study found settings from margins alone. The command also learns how much is scored, and lets what a margin is of that teach strength. So the whole way from a file to a forecast was run once more on choosing leagues, with the standard error of a game: NBA −71.8 ± 14.1, WNBA −65.7 ± 19.4, and every third season of the AFL −35.4 ± 17.0. The study has −69.2, −64.6 and −40.1 for these. For the confirming leagues this was not repeated.

Four rules were built that the study did not have, and none was tried by itself before the confirming leagues were read:

- A gate needs 50 past games with both line-ups after the first 30%.
- A line-up with fewer than half as many names as usual is not used.
- A game with one name on both sides is not used. The study kept such games.
- A game is told from the sides alone if more than half of a line-up was never named before, and the gate counts it so too. This came from a review after the confirming leagues had been read: the same people written another way look like strangers, and were told as a near certain defeat with no word about it.

## As built, counted again

After the review, all 79 confirming files went the whole way of the command, scores and all. Nothing was chosen by this.

| | All four sports | Australian football | Baseball | Basketball | Soccer |
|---|---|---|---|---|---|
| **As built** | **−13.6 [−19.8, −7.8]** | −16.3 [−26.3, −6.6] | −15.2 [−22.7, −7.7] | −17.6 [−27.6, −8.1] | −5.2 [−23.3, +12.4] |
| Gate open | | 15 of 47 | 23 of 25 | 2 of 2 | 1 of 5 |
| without the rule on strangers | −13.5 [−18.1, −9.3] | −15.5 [−25.4, −5.8] | −15.9 [−23.3, −8.4] | −22.7 [−35.7, −10.8] | 0 |
| Gate open | | 15 of 47 | 24 of 25 | 2 of 2 | 0 of 5 |

**The rule on strangers costs college basketball a fifth of its gain.** There 419 of 9,898 games have a side of strangers, mostly small colleges that seldom meet the others, and names were right to count them as weak. In the other sports it touched 36 games of 45,285. It is kept all the same, as a slip in writing names would do far more harm. Whether it should spare a side that was never in the file was not tried. In soccer it opened one gate, by a gain of 1.00, and that is luck.

**One name on both sides.** 38 of 6,589 games of Australian football have that. Leaving them out moved the mean there from −19.5 to −15.5 and shut the gate in two files of 17, 1954 among them, where the gain fell from 1.06 to 0.97. This and the row order below show how much hangs on a gain close to 1.

**When.** In Australian football 1949 to 1972 has −35.7 [−56.2, −15.3], and 1973 to 1995 has −0.7 [−7.9, +7.5], with the gate open in two seasons of 23. The gain in modern Australian football rests on the choosing seasons alone. In baseball both halves hold: −17.7 [−28.7, −7.6] up to 1958 and −10.6 [−19.8, −1.1] from 1994.

**Who starts, or who belongs to the side?** The shuffled names above are dealt among all sides, so they cannot tell. So each side's line-ups were dealt out, once, among its own games of the same season. A line-up then says who belongs to the side and not who starts today.

| | College basketball | Baseball from 1994 | Australian football |
|---|---|---|---|
| True line-ups, no gate | −17.6 | −10.6 | −40.4 |
| Dealt within the side and season, no gate | −13.0 | −0.1 | −8.6 |
| True line-ups, as built | −17.6 | −10.6 | −16.3 |
| Dealt, as built | −13.0 | +2.7 | −0.6 |

So in college basketball most of the gain is how experienced a squad is. In baseball all of it is who starts that day. In Australian football most is. Dealt line-ups hold people of later games of the season, so what they keep is at most this much. Baseball up to 1958 was not dealt.

## What this rests on, and where it is weak

- **These leagues are not fresh.** Earlier studies read their scores, though never with names. The method itself, counting how often people were seen, comes from W649, which had read other seasons of three of the four sports.
- **The gate is careful.** With no gate Australian football gained twice as much. After one season in place of three it opened in one file of ten.
- **A gain close to 1 can go either way.** Games of one day are taken in the order of their rows. With its rows in 12 other orders, the file told 1965 had gains from 0.96 to 1.12, and the gate opened in 8. Files with a gain well away from 1 did not change.
- **Soccer is five small files,** of one season before and one told. That the gate stays shut there says little of files with many seasons. In the choosing leagues it opened in 5 of 27, and those gained nothing.
- **Line-ups are those of the record,** not of an announcement. A late change is in them as if it had been known. In Australian football it is all who played, late replacements with them. In a file with everybody who came on in the course of a game, names tell something of the result, and the gate could open wrongly. The page and the command say to write who started.
- **One competition.** Where a file has several and one is asked about, names were never tried here, so they are left out there.
- The baseball files hold the Negro leagues as well, as the source does. 4,338 of its line-ups are not complete, and those games were not asked.
- The first run over baseball was cut off by a time limit before its last file. Nothing was kept or seen of it, and the same code ran again.
- The choosing leagues had a file in which three finals stand without sides or score. They are skipped.

## Sources

[AFL-Data-Analysis](https://github.com/akareen/AFL-Data-Analysis) (MIT, taken from AFL Tables, whose own terms apply apart). [SportsDataverse](https://github.com/sportsdataverse/sportsdataverse-data) for basketball and ice hockey (compilation CC BY 4.0, whose providers' own terms apply apart). [volleystat](https://cran.r-project.org/package=volleystat) (CC0). [transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets) (CC0). For baseball: the information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at www.retrosheet.org. None of it is kept in this repository.
