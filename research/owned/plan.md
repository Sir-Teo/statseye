# How often what is told of your own season came true: the plan

December 25, 2026 · [Code](evaluate.py) · [Data](data.py) · [Hashes of the files](sources.sha256) · [What it was frozen as](frozen.json) · [Tests](../test_owned.py) · [Your own league](../../docs/own.md) · [The words](../../docs/trust.md)

**Nothing has been counted yet.** No forecast was made of any of these seasons and set beside what came, not even one to try the code. That was tried on invented leagues. Of the real files only the data were checked: how many games, which sides, the final tables, and how long a fit takes. Six files were opened as far as one forecast to time it, and none of its chances was printed or looked at.

## Why

[The season application](../../docs/own.md) opens anybody's own file of scores. Every answer there says "Never measured", and that is true. This counts how such answers did in 93 past seasons of 13 leagues in seven sports. **It tells how they did in those leagues, and not how they do in yours.**

## What is asked, and when

A file is what a user would have: the season asked about and the two before it, with day, sides, scores, and whether the ground was neutral. Nothing else that the sources have is in it. Only the sources of the NFL, NBA and WNBA tell of neutral ground. That of the WNBA does not for 2020, when all games were played in one place, so all of them are marked here. **In the other leagues no game is marked**, and it should be for some NHL games of 1992 and 1993, which the league put in other cities, and in the AFL of 2020 many that were played far from the home side's ground. They stand as home games, as they would in the file of a user who did not know.

Each season is asked about when a tenth, a quarter, half, three quarters and nine tenths of its games had been played, at the midnight that ends the day on which that share was reached. Never before 20 results of the file were known, as the application gives no chances before that.

At each moment every later score is taken out of the rows. They then go the way of a user's file: `own.place`, `Application`, its own selection and world, with its own 4,000 seasons and seed 42. A test changes all later scores and finds the same rows, and the same answers. Settings are found again at each moment, as the page does. All of it runs with NumPy, as for whoever has not built the [compiled loop](../../src/statseye/_fast.py). The tests of the package hold both to the same numbers within rounding.

A game that was broken off and ended later has its score from the day it ended. If the application refuses a file at some moment, that moment has no part in any line, and the tables name it with the reason.

One thing is known too early. The days of games to come are those on which they were played in the end, and not those of the schedule as it stood. A game that was put off stands on its later day from the start.

## What is counted

| | What is told | Score, lower is nearer |
|---|---|---|
| points | how many points each side ends with, of sides with games left | the ranked score, as a share of all points a side could win. Beside it how much the 80% ranges state and hold, and their width |
| first | the chance of each side to end first | Brier |
| last | the same for last | Brier |
| top | the same for the top quarter of the table, a quarter of the sides, rounded | Brier |
| games | who wins each game after this look and up to the next one | Brier over home win, level and away win |

For chances the log loss, a table of what was said beside how often it came in ten bands, and the sureness slope are told too: 1 is as sure as it should be, and less is too sure. For the log loss and the slope a chance of none or all of 4,000 seasons counts as half a season off. They decide nothing.

A place is by the application's own table: points, then margins, then lot. Sides level on both share the places, as a lot would give them. A moment at which all ways hold a question settled for every side has no answer to it.

**Two plain guesses stand beside each answer,** made from the same rows, both from the table as it stands, with 4,000 seasons:

- **alike**: every side is as good as every other. Each game to come ends as one drawn by lot from all results in the file, home against away.
- **carried**: each side goes on as it did. For each game left it gets the points and margin of one of its own games of this season, drawn by lot, whoever it meets. On average that is its points per game so far carried on. For a single game it is the share of the home side's games won and of the away side's lost, averaged, and so for the other ways.

## How seasons are put together

Answers of one season hang together, so a season counts once. Seasons are averaged in a league, then leagues in a sport, then sports. No league or sport decides by its size. A sport with fewer than four counted seasons is shown by itself and has no part in what is told of all: that is handball, with two. Intervals are from whole seasons drawn again within their leagues, 4,000 times. Few seasons drawn again vary too little, by n - 1 in n for n seasons, and each league's spread is widened by that. With fewer than five seasons no interval is given, so the Handball-Bundesliga, Ligue 1, the Eredivisie, League One and League Two stand without one. Where such leagues are part of a sport the interval is still a rough one. A league with a single season in a line adds nothing to its width. It says nothing of leagues that are not here. Every sport and every league is shown, the leagues when asked for.

## The rule, set before the count

The words, the rule and its limits are those of [trust.md](../../docs/trust.md) as they are, and the code calls the same function. For each question, at each share of the season gone, for each sport and over all sports:

- **Cannot be told yet**: fewer than three seasons or 30 answers, or the seasons do not agree. First and last happen once in a season, so they take ten seasons.
- **No better than a plain guess**: nearer than both plain guesses in half of the seasons or fewer.
- **Reliable so far**: nearer than both in every season, and about as sure as it should have been.
- **Useful, but too sure**: nearer in every season, but its ranges held at least 5 points less than they stated, or its chances were over 5% further off than if each were right.
- **Never measured**: nothing was counted.

**What this rule will likely do is known now.** It was made for a few seasons of one league. "Every season" is a great deal to ask of 91 seasons over all sports, so there most answers can be expected to end as "cannot be told yet" even if they are useful, and one bad season is enough. It is hard on who ends first, last and in the top quarter too. In one season one side ends first, and one of two plain guesses is easily nearer to that by luck. In 30 seasons of three invented leagues the forecast to end first at half of the season had a score of .046 on average, beside .063 and .068, and was nearer than both in only 7. The rule calls that "no better than a plain guess".

**Even a forecast that could not be better would get these words.** `python -m research.owned.ideal` makes 60 invented seasons of 16 sides and 240 games, and a forecaster who knows how good every side is and the law of every game. He was nearer than both plain guesses

| Asked at half of the season | Seasons of 60 | His score, and theirs | Word |
|---|---|---|---|
| points | 58 | .030, .048 and .047 | Cannot be told yet |
| first | 30 | .023, .035 and .037 | No better than a plain guess |
| last | 21 | .031, .037 and .038 | No better than a plain guess |
| top quarter | 40 | .061, .084 and .086 | Cannot be told yet |
| games | 52 | .290, .321 and .310 | Cannot be told yet |

So for first and last the word tells more of the luck of one season than of the forecast. That is why how much nearer the forecast is on average than each plain guess, with its interval, is told beside every word and is part of every sentence below, whatever comes out. It changes no word. It is "nearer" or "further off" only if the whole interval is, and there are 25 such lines for each guess over all sports, so one or two could be so by luck. The rule stays as it is all the same, and the number of seasons is told with it. In that rule each league counted by itself. Here leagues of one sport are put together, which trust.md left to a study of its own. This is that study, and its words are not put into the count that comes with the package.

It is counted once. Nothing is fitted, chosen or changed by it.

**If a mistake in the code is found after a season was counted,** the way on is this and no other: repair it, then `python -m research.owned.evaluate freeze --after-mistake "what was wrong"`. That moves what was counted to a folder of its own beside it, deletes nothing, and writes the reason and the hash of what was frozen before into [frozen.json](frozen.json). Then all 93 seasons are counted anew. The tables name the mistake, and the report has to tell what it changed. It is for mistakes, and not for results that do not please.

## What the application could say after it

A file does not name its sport to the application. So only the line over all sports could be told to everybody, with the list of sports beside it. Each sentence begins "{asks}, with about {gone} of the season gone. Counted over past seasons of {where}: " and ends " Your league was not among them, so for it this was never measured." Between them stands, by the word, and then what came out on average:

| Word | Sentence |
|---|---|
| Reliable so far | Forecasts made this way were nearer to what came than both plain guesses in all {n} seasons, and about as sure as they should have been. |
| Useful, but too sure | Forecasts made this way were nearer to what came than both plain guesses in all {n} seasons, but they were too sure of themselves. |
| No better than a plain guess | Forecasts made this way were nearer to what came than both plain guesses in only {near} of {n} seasons. By the rule set beforehand that is no better than a plain guess. |
| Cannot be told yet | Forecasts made this way were nearer to what came than both plain guesses in {near} of {n} seasons. By the rule set beforehand it cannot be told yet whether to rely on them. |
| Never measured | Nothing was counted of this. |

After the word, for "the guess that all sides are alike" and then for "the guess that each goes on as it did":

| The interval of the average difference | Sentence |
|---|---|
| all of it below nothing | On average they were nearer than {guess} |
| all of it above nothing | On average they were further off than {guess} |
| else, or none given | On average they were not clearly nearer or further off than {guess} |

Each ends with the numbers: "({a:+.4f}, 95% from {b:+.4f} to {c:+.4f}, and below nothing is nearer)." or "({a:+.4f}, and too few seasons for an interval)."

A bad word is told as plainly as a good one. In no case does "Never measured" go away for the user's own league. Whether any of this is put into the application is the owner's decision, after the count.

## The leagues

The latest ten whole seasons of each league, or as many as there are. Ten, as first and last take ten. Seasons are named by the year they begin in, but those of the NBA by the year they end in.

| League | Sport | Points | Counted | Source |
|---|---|---|---|---|
| NFL | American football | 2-1-0 | 2015–2021, 2023–2025 | nflverse |
| NBA | basketball | 1-0-0 | 2005–2012, 2014, 2015 | FiveThirtyEight |
| WNBA | basketball | 1-0-0 | 2016, 2017, 2019–2026 | SportsDataverse |
| NHL to 1999 | ice hockey | 2-1-0 | 1988–1993, 1995–1998 | NHLData |
| MLB | baseball | 1-0-0 | 2010, 2012, 2014, 2017, 2022, 2023, 2025 | Retrosheet |
| AFL | Australian football | 4-2-0 | 2014, 2016–2024 | AFL-Data-Analysis |
| Handball-Bundesliga | handball | 2-1-0 | 2013, 2014 | OpenLigaDB |
| Premier League | soccer | 3-1-0 | 2014–2022, 2024 | openfootball |
| Bundesliga | soccer | 3-1-0 | 2013–2020, 2022, 2023 | openfootball |
| Ligue 1 | soccer | 3-1-0 | 2017, 2018, 2020, 2022 | openfootball |
| Eredivisie | soccer | 3-1-0 | 2020–2022, 2024 | openfootball |
| League One | soccer | 3-1-0 | 2014, 2020 | openfootball |
| League Two | soccer | 3-1-0 | 2012, 2014, 2015, 2020 | openfootball |

**One table of all.** The NFL, NBA, WNBA, NHL and MLB play in conferences and divisions, and the application makes one table of everybody. That one table is what is counted. Its first and last are not the champion and not anything those leagues hand out. The same goes for the order of sides level on points, which most leagues settle otherwise than by margins.

**Left out by rule, before anything was counted:** a season with sides that did not all play the same number of games, or in soccer and handball did not all meet home and away; one in which a side withdrew; one with points taken away or a result given without play; one that the application refuses; and one whose two seasons before are not in the source. These are the ones, beside those older than the ten, those at the start of a source and those a source does not have whole:

- NFL 2022, a game called off. NBA 2013, the same. AFL 2015, the same.
- WNBA 2018: a game was given to one side without being played.
- NHL 1994: the two conferences never met, so the application refuses the file.
- MLB 2006–2009, 2011, 2013, 2015, 2016, 2018–2021 and 2024: 161 or 163 games of some sides, and in 2020 58.
- AFL 2013: Essendon was put down to ninth, whatever its results.
- Handball-Bundesliga 2012: the source has no result of a game that was played. 2015: HSV Hamburg withdrew, and its results were struck off.
- Premier League 2023: Everton and Nottingham Forest had points taken away.
- Bundesliga 2021: Bochum against Mönchengladbach was broken off and given to one side. 2024: Union Berlin against Bochum ended level and was given to one side.
- Ligue 1 2016: a game was broken off and given to one side. 2019: stopped early. 2021: Lyon and Nice had a point taken away. 2023: Montpellier had a point taken away. 2024: Montpellier against Saint-Étienne was broken off and given to one side, which was ruled weeks after the day it has in the source.
- Eredivisie 2023: Vitesse had points taken away.
- League One 2012: Portsmouth and Coventry City had points taken away. 2013: Coventry City had points taken away. 2015: Bury had points taken away.
- League Two 2013: AFC Wimbledon had points taken away.

Such seasons can still be among the two before a season that is counted, as they would be in a user's file.

A season in which the source itself marks a game as given to one side is refused by the code too. The saved pages of all seasons counted were searched for games broken off or given, and there was no other.

**Changes made to the files:** clubs and franchises that a source has under two names have one, also those that moved. In baseball a game that was broken off is put on the day it was ended, or the next on which the two do not meet, and the second game of a day between the same sides is put on the next day on which the two do not meet, since the application refuses two on one day and asks for that. The day of a WNBA game is that of New York.

**Not used, though looked at:** Cricsheet, as its site now lets only browsers it has checked download, so there is no cricket. The NHL since 1999, the volleyball leagues and others that give a point for some losses, since `--points` has no such thing. Spain, Italy and others that part level sides by their own games first. football-data.co.uk, whose page says it is not for bots.

## How the data were checked

Every season has the same number of games for each side. Then won, level and lost of every side were held to the final table that Wikipedia has of that season, and in soccer and handball the goals too. All sides of 92 of the 93 seasons are as published. In the Handball-Bundesliga of 2014 two sides, Lemgo and Melsungen, have five goals fewer each way in the source, with the same games won. The records were compared and not the names, as each source spells them in its own way. So in leagues where nobody goes up or down `python -m research.owned.data check` names every side that is new or gone from one season to the next: in the seasons counted and the two before each, only sides that did begin then. `python -m research.owned.data tables` does it again.

## What was seen before

Most of these leagues were read by studies here before, and yours was not. `statseye.adapt.fit` begins from settings and directions found in [earlier studies](../climb/README.md):

- **Used to find them:** the NFL, NBA, WNBA, MLB and first divisions of soccer, and the NHL since 2009. The usual start was tuned on the NBA, the NFL, the Premier League, the Bundesliga, Ligue 1 and tennis. The four directions in which sports differ are from ten sports, among them all these. Many of the seasons counted here were among those, the exact years by study, so take all of them as used.
- **Used to test or refine it later:** Australian football to March 2025, the Handball-Bundesliga, the Eredivisie, and the lower English divisions at least until 2018. Later studies chose smaller parts of the filter on some of them.
- **Fresh:** the NHL to 1999. The [study of ranges](../ranges/README.md) used the same package for 1949 to 1966 and no season after. No study here had read those counted, or the two before each. It is one league of a sport whose later seasons were used. It is told by itself as "fresh" in the results.

How the application draws a season, with [the doubt widened](../../src/statseye/doubt.py), was looked at on eight other leagues in that study of ranges. None of the seasons counted here was in it.

## Licences

Read on December 25, 2026. The files are kept as they came, outside this repository, and none is passed on.

| Source | Licence | Beside it |
|---|---|---|
| [nflverse-data](https://github.com/nflverse/nflverse-data), `schedules/games.csv` | CC BY 4.0 | the file has betting lines too. They are not read |
| [FiveThirtyEight](https://github.com/fivethirtyeight/data/tree/master/nba-elo) | CC BY 4.0 | games from Basketball-Reference, whose own terms apply apart. Its forecasts are not read |
| [SportsDataverse](https://github.com/sportsdataverse/sportsdataverse-data) (sportsdataverse.org) | CC BY 4.0 for its own work | games from ESPN, whose terms apply apart. Its [notice](https://github.com/sportsdataverse/sportsdataverse-data/blob/main/DATA-USE.md) allows private research, and publishing noncommercial work with credit |
| [NHLData](https://cran.r-project.org/package=NHLData) on CRAN | CC0 | |
| [Retrosheet](https://www.retrosheet.org) game logs | free for any use with its notice | The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". |
| [AFL-Data-Analysis](https://github.com/akareen/AFL-Data-Analysis) | MIT | scores from AFL Tables, whose own terms apply apart |
| [OpenLigaDB](https://www.openligadb.de) | ODbL 1.0 | Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0 |
| [openfootball](https://github.com/openfootball/football.json) | CC0 | |
| Wikipedia, for the check of tables only | CC BY-SA 4.0 | |

## Running it

```bash
OPENBLAS_NUM_THREADS=1 PYTHONPATH=src python -m research.owned.evaluate run --workers 4
```

It refuses to run if this page, the code, the package, NumPy or a file of the data is not what [frozen.json](frozen.json) and [sources.sha256](sources.sha256) name. It looks again after each season and before anything is told. Each season is kept in one file, written whole, and a run that was stopped goes on with those that are missing. It tells how far it is and nothing of what it finds. Only when all 93 are there does it judge them, write `results.json` and print the tables. `show` in place of `run` prints them again, and `show --leagues` each league too. If the run is killed, its workers end within seconds.
