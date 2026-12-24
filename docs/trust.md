# Which questions it answers reliably

[How far ahead it sees](reach.md) · [Every kind of prediction, over and over](replays.md) · [Asking in words](ask.md) · [Several changes at once](studio.md) · [A season gone by](travel.md) · [One place to predict from](predict.md) · [Decision record](../research/decisions.md) · [How it is worked out](../src/statseye/engine/season/trust.py) · [Tests](../tests/test_engine_season_trust.py) · [Strengths that move, in development](dynamics.md)

The forecast answers a great many questions, and it is not equally good at them. This takes every kind of question, by how far ahead it is, and gives it one of five words. The **Reliability** part of the application shows all of them, and the same word stands beside every answer in Ask and Predictions, in a round of a season gone by, and in a blind round.

```bash
python -m statseye.engine.season trust        # everything that was counted, as a page
python -m statseye.engine.season app --nba 2026    # then Reliability
```

## The words

| | |
|---|---|
| ✓ Reliable so far | nearer to what came than everything plain in every season, and about as sure as it should have been |
| ~ Useful, but too sure | nearer in every season, but its ranges held at least 5 points less than they were said to, or its chances were over 5% further off than they would be if each were right. The middle of it is worth something, and its sureness is not |
| × No better than a plain guess | no nearer than something plain in half of the seasons or more |
| ? Cannot be told yet | fewer than three seasons or 30 answers, or the seasons do not agree, or it was only ever set beside its own answer without what was given |
| – Never measured | nothing of it was ever held to what came, or nothing can be |

Plain is what needs to know nothing of who is good: the same season with every team as good as every other, and every way that is open as likely as every other. Where two things are asked together it is also the two chances multiplied. The forecast has to be nearer than all of them.

The seasons are what counts, and not the answers in them. Thousands of answers of one season hang together, so a season counts once. What happens once in a season, as the title is won once, takes ten seasons.

## What was found

Ten seasons, with 4,000 seasons drawn at each of 328 moments: the NBA from 2022–23 to 2025–26, the Premier League, La Liga, the Bundesliga, Serie A and Ligue 1 of 2017–18, and the women's singles of the 2014 Australian Open. Each league is counted by itself, so the word for one of them rests on its one season.

**Of the NBA**, with four seasons, by [the forecast the NBA had until December 24, 2026](seasons.md#keeping-the-doubt-about-each-team):

| | Word |
|---|---|
| Who wins a game, from tomorrow to more than three months ahead | ✓ |
| By how much the home side wins it | ✓ |
| Whether a team wins more than half of its games of the next week, all of them, and how many | ✓ |
| How many games a team has won at the end, with 10 or fewer left | ✓ |
| The same with 11 or more left | ~ its ranges were said to hold 84 to 88% and held 52 to 81% |
| Whether a team gets to a later round, with 11 to 20 games left | ~ |
| Whether a team gets into the playoffs, at any distance | × |
| In which place a team ends, with 60 or fewer games left | × |
| Who meets whom in a round | × |
| Whether a team wins its next game and its season ends as asked, with 11 or more left | × |
| Who wins the title | ? four seasons are four champions |
| A game that is on | ? only one season has the plays |
| How a season ends with a result given or put in | ? |

**Of the Premier League and the tournament** there is one season each, so of everything that was counted the word is that it cannot be told yet. Nothing was counted where those have no such thing, such as knockout rounds in a league, and the page says that for each.

**Never measured**, in any sport: a result put in that did not come about, a player put out or back in, a game moved or called off, a team withdrawn, a possession that went another way, which results matter most, points or draws over a season, games of a postseason, most things asked together, and anything of a player. Those of players belong to [a trial that is still on](../research/decisions.md).

## How an answer gets its word

A question is taken apart as [Ask](ask.md) read it. `chance of wins(BOS) >= 55` is how many games a team has won at the end, with as many games left as that team has. `chance of beats(BOS, next)` is who wins a game, so many days ahead. Where a question has parts that were never counted together, each part is given its own word, and the whole is told by the one that says least.

With a result put in, the answer is about a season in which that result stands. What was counted is only of results that then came about. Whether this one will is not known, so both are said.

A word is only given where the forecast is the very one that was counted: made the same way, with the same numbers in it. Another provider, an invented season and a competition that was never counted get none. A test with the archives at hand plays the first moment of each of the ten seasons again and holds it to the simulation that was counted.

## Counting again

```bash
python -m statseye.engine.season replays --nba 2023 2024 2025 2026 --into .archives/replays
python -m statseye.engine.season trust --nba 2023 2024 2025 2026 \
    --from .archives/replays --into my-count.json
python -m statseye.engine.season app --nba 2026 --measured my-count.json
```

`--soccer FOLDER --league all` adds the five leagues of the soccer archive, and `--code NAME` counts what other code kept. The count names the forecast that the kept seasons were made with, which for the NBA may be the one of before. `--from` takes several folders and `--code` can be given again, for seasons that were replayed at different times. A season is counted only if it is kept as one whole run: every moment once, of one version of the code, of the same files, draws and seed, and holding what was issued to the letter. The count that comes with the package was made of [ten seasons](coverage.md): the six of before as they were kept then, and four leagues replayed since.

The first makes the forecasts and the second counts them. `--measured` shows another count in place of [the one that comes with the package](../src/statseye/engine/season/trust.json), also in `travel`. That file has counts and no team, game or player. Neither command asks a network for anything.

## What is not claimed

- That it will go on like this. "So far" is of ten seasons that are over. Four of them are of one league, with the same format and much the same teams, and five are of one year of soccer.
- That five leagues of soccer make the word for any one of them surer. Each is counted by itself, as a competition of its own, and so each has one season behind it and mostly says "cannot be told yet". To count them as one would be a change to the rule, and belongs to a study of its own.
- That the rule was set before anybody looked. It was written down after the four NBA seasons [had been counted](reach.md), and its limits are round numbers that were chosen then. This is what was found, and no test of it. A test would be of seasons that nobody has counted yet, and belongs to a study of its own.
- That "reliable" is the same as good. It is nearer than knowing nothing of who is good. Whether it is nearer than a bookmaker, or anybody else, was not looked at.
- That "no better than a plain guess" means worthless. The plain answer knows the table and the schedule, which is most of what there is to know late in a season.
- That a word is of one answer. It is of many like it. One that was reliable over four seasons can be far off tomorrow.
- That anything was learned, chosen or changed by this. The NBA's forecast was changed on December 24, 2026, by a [decision](../research/decisions.md) on [another count](../research/doubted/README.md).
