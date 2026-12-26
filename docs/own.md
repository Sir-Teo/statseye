# Your own league, as a season to explore

A file of scores is enough to open a season in [the application](application.md): what moved a chance, what if a game ends otherwise, which game matters, and all of it as it was known on any earlier day. It also answers questions in set phrases, such as "chance that Ivy Bridge wins the title". Other wordings are refused with examples of what can be asked.

```bash
python -m statseye.engine.season app --file games.csv --points 3-1-0
```

Or open the file in [the page](gui.md) and press **Open this season** under "Explore a whole season". Both need NumPy (`statseye[fit]`).

[Module](../src/statseye/engine/season/own.py) · [Tests](../tests/test_engine_season_own.py), [of the rules](../tests/test_engine_season_own_rules.py) and [of what is scored](../tests/test_engine_season_own_scored.py) · [One application](application.md) · [The page](gui.md) · [The strength filter](skill.md)

The file is that of `statseye season`: `date`, `home`, `away`, `home_score` and `away_score`, with a row without scores for each game to come. `season`, `competition`, `neutral` and [the other columns](skill.md#any-league-from-a-file) are read as there. [Who played](skill.md#who-played-in-a-file) is not used here, as games to come have no line-ups yet.

| Option | What it chooses |
|---|---|
| `--points 3-1-0` | what a win, a level game and a loss are worth, in whole numbers. Without it a win is 1 |
| `--level "margin, scored"` | [what parts sides that are level on points](#sides-that-are-level), in that order. Without it the margins of all games, and then a lot |
| `--adjust "Everton -8 2024-02-26"` | [points that no game gave](#points-taken-or-given), taken with `-` or given with `+`, and the day it was decided. It can be given again |
| `--competition NAME` | one of several. Without it, the only one that has games to come |
| `--season NAME` | one of several. Without it, the one with games to come, or the last |

`--view`, `--select`, `--with`, `--keep` and `--port` work as for the other places. `--doubt` and `--exact` do not go with it, since its chances always keep the doubt about each side. A season that is over opens where a third of its results were still to come, or later where fewer than 20 results were known by then.

The page has a field for each of these. `statseye season` takes the points and not the other rules.

### Sides that are level

| Word | What counts, the most first |
|---|---|
| `each other` | the points a game each side took in its games against the others it is level with |
| `margin` | the sum of its margins in all games, such as goal difference |
| `scored` | all the goals or points it scored itself, in all games |
| `wins` | the games it won |
| `lot` | nothing: a lot, drawn anew in each season that is played out |

Name them in the order of your league, with commas between them. `head to head`, `goal difference`, `goals scored` and `goals for` are understood too. Many soccer leagues go by `margin, scored`. **A lot always comes last**, so that every season that is played out has a whole order. In the table of today a tie that only a lot could part is left standing.

`each other` is exact about four things:

- **It is points for each game, not their sum**, so a side that has met the others more often gains nothing by that. Once all have met equally often, both come to the same.
- **Where one of the level sides has played none of the others yet, the rule is passed over** for all of them, and the next one decides.
- **Among three or more it is one table of the games between them all.** Once a rule parts some of them, the rules begin again from the first for those still level, and only the games among those count then. Some leagues go on to the next rule instead, and that cannot be chosen.
- **The margins in the games between them are no rule here**, nor is anything else of those games.

`margin` and `scored` are refused where the file has only who won. A file where every win is by the same margin is taken for one of those. So are goals scored away, fair play, a play-off and other rules, since they are not there. `goals` alone is refused too, as it could mean either `margin` or `scored`.

### What is scored in a game to come

**With `scored` each game to come still gets its margin first, and then a score that goes with it.** With the same seed every winner and every margin is the one it was without the word. Only the order of sides level on all rules before it can change. Scores are whole numbers, never below nothing, and home less away is always the margin.

How likely each score is with a margin comes from [what is told of exact scores](skill.md#how-many-points): how much both sides score, and which scores this sport lands on. In sports with very high scores, such as basketball, the total is drawn without that last part, as the table of all scores would take too long. Where past games all had the same total, or the winner always had the same score, that is kept.

- **The doubt about how much a side scores is shared by all its games** in a season that is played out. A side that turns out to score more does so in all of them. The doubt is not widened by how much sides' scoring may still drift. That drift counts as luck of each game, so the sums vary a little less than they should.
- **What was scored already counts as the file has it**, and the table shows it in a column of its own.
- **Nothing is called settled by goals scored while games are left**, since a side can still score any number. Only points settle a place until then.
- **A what-if can give the score or only the winner.** With only the winner, a game to come gets a margin and a score. If a game that is over is changed to a winner and no score, margins and scores are unknown, and ties that need them are left open, as with `margin`.
- **It takes longer.** Playing out 8,000 seasons took 0.40 s and not 0.37 for a soccer league, 1.5 and not 0.7 for the NFL and 4.0 and not 1.1 for the NBA, on one core of a rented computer. Without the word nothing changes and nothing is slower.
- **Parts that play out many days take two to three times as long.** Each day has chances of its own, so what may be scored is worked out again for every game. The table below has it for `margin, scored` beside `margin`, with 4,000 seasons.
- **Ask has no question about goals scored.** `scored(...)` is refused there. The table shows what was scored so far, and places in all answers go by it.

| Seconds, once each | Half of Ligue 1 left, `margin` | `margin, scored` | A quarter of the NBA left, `margin` | `margin, scored` |
|---|---:|---:|---:|---:|
| Replay, the season | 39 | 84 | not tried | not tried |
| What made a chance | 5 | 14 | 76 | 199 |
| Insight | 31 | 64 | 87 | 166 |

**Do such scores look like real ones?** As a check of sense, past seasons that earlier studies here had read already were played out from the middle, and [put beside what came](../research/scored/README.md). It is no count of how good the chances are. In soccer a game had 2.6 to 3.0 goals, and 2.3 to 3.0 in truth. Big wins are played out too seldom there, as they were before this word, so goals can come out a little low. In the NFL it was 46.2 points and 45.3 in truth. The sums of the sides were inside their 80% ranges for 75 to 83% of sides in soccer, but only for 66 to 70% in the NFL, WNBA and handball. There the ranges are too narrow.

### Points taken or given

Write the side as in the file, then the points with their sign, then the day: `Everton -8 2024-02-26`. It is read from the right, so a name can have spaces, commas and numbers in it. A comma after the side or after the points does no harm. `+` is for points a side brings along, such as those of an earlier stage. On the page each goes on a line of its own. A side can have several on different days, so a deduction that was made smaller later is two of them: `Everton -10 2023-11-17` and `Everton +4 2024-02-26`.

**They count wherever a total or a place is told**: in the table of today, in every season that is played out, in a what-if, in what is already settled, and in questions about points. Under "What made a chance" they have a line of their own. They are in no game between two sides, so `each other` does not see them, and they change nobody's strength.

**They are known from the midnight that ends their day, as a result is.** An earlier day does not know them, and a test changes a later one and finds every earlier day as it was. **Without a day they are taken to be known from the start**, and "How the file was read" says so. Then an earlier day knows of a deduction nobody had decided yet. If the day is after the last result, the season goes on until then.

Refused are sides that do not play in that season, with the names near to it, points without a sign, in fractions, none at all or over 1,000, a day that cannot be read or is after tomorrow, and the same side twice on one day.

Tried once on eight real seasons with points taken away, from the files of [the count below](#how-it-did-on-real-leagues): in all eight the last table had the published points of every side, and with margins alone in six the whole published order. One of the six is the Premier League of 2023-24, with the days put in by hand: 10 taken from Everton, 4 given back and 2 taken, and 4 taken from Nottingham Forest. In League One 2012-13 and Ligue 1 2023-24 two sides were level on points and on goal difference. With `margin, scored` the first is as published. **The second is not:** Ligue 1 put Metz before Lorient by the goals scored away in the two games between them, a rule that is not there. `margin, scored` puts Lorient first, and `margin, each other` leaves the tie.

With `margin, scored`, 44 of 45 finished soccer tables were the published ones from first to last, and that of Ligue 1 is the one that was not. In eight of them that word parted two sides. [Which ones](../research/scored/README.md).

## The same chances as the commands

For a future game the explorer and `statseye sport` agree given the same results. The tests hold the two together on four invented files, on the last day and nine days earlier, to twelve digits. What one page says of a game is what every page says.

A season is played out as `statseye season` does it: all strengths are drawn once for each season, as unsure as they are, then drift, and each game has luck of its own. The tests compare the chance to end first and last with the command's, for the same settings, and find no more between them than chance leaves open. `statseye season` run by itself can find slightly other settings than `statseye sport`. Tried once on four invented files with 20,000 seasons, its chances to end first or last were within 0.008 of those here. Two things differ:

- **Only who won.** Where the file has 1 and 0 for every score, the command parts sides that are level by a margin it makes up for the games to come. A real table of that league has no margin, so here a lot parts them. In one invented league a chance to end first differed by 0.06 for that reason. The points of the sides agree, and the test proves it by parting the command's own points by lot.
- **Whole margins.** A game that is played out ends by a whole number and by at least 1, so the average margin of the played out games is a little off the one told for a game: up to 0.7 points in an invented basketball league.

## What was known when

**No later score has a part in an earlier day.** What a sport is like, such as how much home is worth and how fast strengths change, is found from the results themselves. Found once from the whole file it would carry later results into every earlier day. So for each moment asked about, all scores not known by then are taken out and the settings are found again. A test changes every later score and finds the earlier day as it was, to the last digit.

That takes a fit for each set of results. It is kept while the program runs, so no page fits again for the same moment. Under "What made a chance", what a result taught of the sides is told with the settings as they were. What finding them again changed has a line of its own, and so have the results of other competitions in the file. A result that is put in, or put in otherwise, teaches the ratings only where "Learn the ratings from it too" is chosen.

**A result counts as known at the midnight that ends its day.** The calendar dates in the file are the clock, shown as UTC. All results of a day come in together, even if the file gives start times. A late game in America, under its local date, may end after midnight in UTC. The schedule is taken as known from 30 days before the season. When each part of it was really announced is not in the file.

**Games without a score are still to be played.** The latest view uses all results known by then, including any on or after an unscored game's date. Under Explore, "How the file was read" counts postponed games and blanks on the last result date separately. To forecast an unscored game as of its original date, use [Unscored matches](gui.md#which-results-count) or `statseye sport games.csv`.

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
- a rule for sides that are level that is not one of [these](#sides-that-are-level), and [points taken or given](#points-taken-or-given) that cannot be read
- a score such as `nan` or `inf`, and a score dated after tomorrow
- two names that differ only by spaces
- a file without a column `season` whose games run over New Year, as the year of the date would cut one season in two. Give its games one word in that column, or choose the year by name if it is a season of its own

Where a refusal is about one row it names the line of the file.

"How the file was read" under Explore also tells of what looks wrong in the file, such as results with an empty season. Those notes are of the whole file as it is now, whatever day is looked at.

## What is not there

- **How reliable it is for your league is not known.** Every answer says "Never measured". The counts under Reliability are of other competitions. Beside it stands how the same way of telling did on 93 past seasons of other leagues, as [below](#how-it-did-on-real-leagues).
- **The table knows only the rules you give it.** Without `--level` and `--adjust` it goes by points, then by the sum of the margins, then by lot. Goals scored away, the margins between those who are level, and every other rule of your league are left out.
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

With a C compiler on the computer, `python -m statseye._fast` builds [the compiled loop](skill.md) once. Run it again after an update that changes the loop. Nothing is built unless you ask. From 1,000 games on, `statseye sport`, `statseye season` and the page say so where the loop is missing and could be built.
