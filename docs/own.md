# Your own league, as a season to explore

A file of scores is enough to open a season in [the application](application.md): what moved a chance, what if a game ends otherwise, which game matters, and all of it as it was known on any earlier day. It also answers questions in set phrases, such as "chance that Ivy Bridge wins the title". Other wordings are refused with examples of what can be asked.

```bash
python -m statseye.engine.season app --file games.csv --points 3-1-0
```

Or open the file in [the page](gui.md) and press **Open this season** under "Explore a whole season". Both need NumPy (`statseye[fit]`).

[Module](../src/statseye/engine/season/own.py) · [Tests](../tests/test_engine_season_own.py) · [One application](application.md) · [The page](gui.md) · [The strength filter](skill.md)

The file is that of `statseye season`: `date`, `home`, `away`, `home_score` and `away_score`, with a row without scores for each game to come. `season`, `competition`, `neutral` and [the other columns](skill.md#any-league-from-a-file) are read as there.

| Option | What it chooses |
|---|---|
| `--points 3-1-0` | what a win, a level game and a loss are worth, in whole numbers. Without it a win is 1 |
| `--competition NAME` | one of several. Without it, the only one that has games to come |
| `--season NAME` | one of several. Without it, the one with games to come, or the last |

`--view`, `--select`, `--with`, `--keep` and `--port` work as for the other places. `--doubt` and `--exact` do not go with it, since its chances always keep the doubt about each side. A season that is over opens where a third of its results were still to come, or later where fewer than 20 results were known by then.

## The same chances as the commands

A game's chance is what `statseye sport` tells of it from the same file. The tests hold the two together on four invented files, on the last day and nine days earlier, to twelve digits. What one page says of a game is what every page says.

A season is played out as `statseye season` does it: all strengths are drawn once for each season, as unsure as they are, then drift, and each game has luck of its own. The tests compare the chance to end first and last with the command's, for the same settings, and find no more between them than chance leaves open. `statseye season` run by itself can find slightly other settings than `statseye sport`. Tried once on four invented files with 20,000 seasons, its chances to end first or last were within 0.008 of those here. Two things differ:

- **Only who won.** Where the file has 1 and 0 for every score, the command parts sides that are level by a margin it makes up for the games to come. A real table of that league has no margin, so here a lot parts them. In one invented league a chance to end first differed by 0.06 for that reason. The points of the sides agree, and the test proves it by parting the command's own points by lot.
- **Whole margins.** A game that is played out ends by a whole number and by at least 1, so the average margin of the played out games is a little off the one told for a game: up to 0.7 points in an invented basketball league.

## What was known when

**No later score has a part in an earlier day.** What a sport is like, such as how much home is worth and how fast strengths change, is found from the results themselves. Found once from the whole file it would carry later results into every earlier day. So for each moment asked about, all scores not known by then are taken out and the settings are found again. A test changes every later score and finds the earlier day as it was, to the last digit.

That takes a fit for each set of results. It is kept while the program runs, so no page fits again for the same moment. Under "What made a chance", what a result taught of the sides is told with the settings as they were. What finding them again changed has a line of its own, and so have the results of other competitions in the file. A result that is put in, or put in otherwise, teaches the ratings only where "Learn the ratings from it too" is chosen.

**A result counts as known at the midnight that ends its day.** The file has a day, no hour and no time zone, so its own dates are the clock, shown as UTC. On that clock no result is known before its game, and all games of a day come in together. By the clock on the wall it can be some hours off: a late game in America, under its local date, ends after midnight in UTC. The order of the days is as the file has it. The schedule is taken as known from 30 days before the season. When each part of it was really announced is not in the file.

Three things are read from the file as a whole, whatever day is asked about: that a game may end level, whether scores tell more than who won, and who takes part. So are numbers in columns such as `home_known_rest`, since when they were known is not in the file.

Before 20 results are known there are no chances, and the page says so.

## What is refused

Each with a sentence that says what to do:

- fewer than 20 games with a score in the whole file, or none that anybody won
- sides in groups that never meet, since they have no table together
- several competitions, or games to come in two seasons, and none chosen
- the same two sides twice on one day
- a row with no name, one name on both sides, or no date that can be read
- a side that seems to have withdrawn: three or more games gone by without a score, and no result since
- pairs of people who change partners
- points in fractions, and more than 1,000 for a win. 2-1-0 gives the same table as 1-0.5-0
- a score such as `nan` or `inf`, and a score dated after tomorrow
- two names that differ only by spaces
- a file without a column `season` whose games run over New Year, as the year of the date would cut one season in two. Give its games one word in that column, or choose the year by name if it is a season of its own

Where a refusal is about one row it names the line of the file.

A single game gone by without a score is taken to be put off and still to be played, and "How the file was read" under Explore says so. So it does for what looks wrong in the file, such as results with an empty season. Those notes are of the whole file as it is now, whatever day is looked at.

## What is not there

- **How reliable it is for your league is not known.** Every answer says "Never measured". The counts under Reliability are of other competitions. Beside it stands how the same way of telling did on 93 past seasons of other leagues, as [below](#how-it-did-on-real-leagues).
- **The table goes by points, then by the sum of the margins, then by lot.** Games between those who are level, points taken away and every other rule of your league are left out.
- **No play-offs.** What comes after the table is not played.
- **No players, no line-ups and no course of a game.** Those parts say so. A side cannot be withdrawn there either, and nobody can be put out.
- **No hours, so no night to follow.** Under Replay "A day" has the chances before the games of a day and after all of them, and nothing in between. "Next games" has the next day with a game, not tomorrow.
- **"Season in full" under Replay is for games that somebody wins**, so a league with level games does not have it.
- Where every game is on neutral ground, "A at B" and "home win" only tell which column a side stands in.

## How it did on real leagues

93 past seasons of 13 leagues in seven sports went through this as files of scores, each asked about at five moments with every later score taken out. The plan was written and pushed first, and it was [counted once](../research/owned/README.md). Two plain guesses stood beside it: all sides are alike, and each side goes on as it did. Over the six sports with enough seasons:

| | On average, beside both guesses | By the rule of [the five words](trust.md) |
|---|---|---|
| How many points each side ends with | nearer at every moment, by 20% at half of the season. Its 80% ranges held what they stated within 2 points | Cannot be told yet: nearer in 67 to 87 of 91 seasons, and the rule asks for all |
| Who ends in the top quarter | nearer at every moment, by less the later it is | Cannot be told yet: nearer in 74 of 91 seasons at first, and in about half of them from the middle of the season |
| Who wins the next games | nearer at every moment, by 3 to 7% | Cannot be told yet: nearer in 65 to 77 of 91 |
| Who ends first, or last | nearer until half of the season is gone for first, and a quarter for last. After that no gain that can be shown. The chances to end last were too sure | No better than a plain guess: nearer in 16 to 36 of 76 to 91 |

**None of them was your league.** Most are top divisions of professional sport, with two whole seasons before the one asked about, and most were read by earlier studies here. The Reliability part shows this table with its numbers, and what went less well.

## Your file stays in memory

The page hands the file to the application through a pipe between two processes on your computer. Neither writes it anywhere, and it is not among the arguments of a process, which others on the computer could see. With `--keep FOLDER` the command keeps the questions and scenarios you name, which can have names of sides in them.

The application shows the names in your file as text and never as part of a page. Names longer than 80 characters are cut in addresses and questions, and shown in full.

## How long it takes

With 4,000 seasons, on four cores of a rented computer that had other work, in Chromium from the page. Read them as an order of size.

| | 10 clubs, 3 seasons, 235 results | 20 clubs, 1 season, 380 games, 230 results |
|---|---:|---:|
| From the press to the first page | 5 to 7 s | 10 s |
| What made a chance, 7 days | 5 s | 11 to 14 s |

While it opens it says what it is doing and for how long. The whole season day by day needs a fit for each day with a result, and took half a minute for the first file. It says how far it is. It keeps what it worked out while the program runs, so this is the wait of the first time.

These are seconds from a later version, on the same kind of computer but without the browser, for invented files of 3 seasons of which the last is two thirds over. The version before ran on the same files right before it, told the same numbers, and stands in brackets.

| | First page | "What moved" under Insight | "Season in full" |
|---|---:|---:|---:|
| 8 sides, 240 games | 2 (2) | 23 (33) | 38 (72) |
| 10 sides, 270 games | 2 (3) | 31 (43) | 56 (112) |
| The same 10 sides, with the compiled loop | 1 (1) | 9 (11) | 56 (110) |

With a C compiler on the computer, `python -m statseye._fast` builds [the compiled loop](skill.md) once. Run it again after an update that changes the loop. Nothing is built unless you ask.
