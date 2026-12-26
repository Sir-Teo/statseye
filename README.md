<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <img src="docs/images/banner-light.svg" width="100%" alt="A hundred dots along the margin of an invented game. Cindervale, at home, win 73 of the 100 ways it may end, and Fennick 27.">
</picture>

# StatsEye

**Give StatsEye a file of past results to see who's likely to win and check how well those chances held up.**

It works across sports. For two teams, players or pairs, enter one match per row. Full scores let you forecast margins and totals too. For [events with many entrants](docs/race.md#the-result-column), enter one row per starter with a place, score or time. StatsEye ranks the field by the rule you choose. The NBA tools also forecast who plays, minutes and box scores, and replay past seasons as the data became available.

- **It runs locally on CPU.** Your file is read on your computer and sent nowhere.
- **20 games are enough to begin**, or 10 races. It finds the settings of the sport from the file.
- **It stays behind the closing price**, the last one that bookmakers or betting markets offered before the start, in every sport it was held to one. [What was measured](#how-good-it-is) says where it is good and where it is not.

[Start](#start-with-any-sport) · [What do you want to do?](#what-do-you-want-to-do) · [How good it is](#how-good-it-is) · [The NBA](#start-with-the-nba) · [From code](#ask-any-model-one-question) · [Guides](docs/README.md) · [Research](research/README.md) · [Data notice](#data-notice)

## Start with any sport

With Python 3.11 or newer, from a checkout:

```sh
python -m pip install '.[fit]'
statseye gui                                      # a page in your browser. Drop a file on it
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/gui-dark.png">
  <img src="docs/images/gui-light.png" width="880" alt="The page of statseye gui with a file of an invented league: Amberley Vale at home beat Juniper Hill in 52%, level 21%, Juniper Hill win 27%, and a hundred dots along the margin, in blocks from 5 goals for one side to 4 for the other.">
</picture>

Each dot is one of 100 equally likely ways the game may end. [The page](docs/gui.md) has ten invented files to try. Open **A league** to compare teams, **Half a season** to see title chances or **Singles** for tennis with only the winners recorded. Try **Speed climbing** for [timed head-to-head races](docs/gui.md#scoring-a-match), **Races** for a field of riders or **Archery** to see how scores become places. In **Swimming**, switch between backstroke and freestyle to see [two competitions in one file](docs/race.md#separate-competitions).

Use [Check forecasts](docs/gui.md#check-forecasts) on any example or your own file. Compare StatsEye with Elo ratings and a simple forecast on the same matches or events, using only results from earlier dates. [Review individual forecasts](docs/gui.md#review-individual-forecasts) to find the biggest misses or look up a competitor.

Try **Futsal** to see how one ten-game Saturday can change which method scores best. Compare errors per game and per date, then review that afternoon’s forecasts.

In **Golf**, open **Check forecasts** to compare rounds with one favourite and rounds with tied favourites. Review Round 12 to see how a shared win earns a quarter of a correct pick.

Try **Cross-country** to see how much history each runner has. In **Check forecasts**, open [New and returning names](docs/gui.md#new-and-returning-names) to compare the chances for new runners with the wins they earned against returning runners. Choose **Review mixed forecasts** to see the four races behind the comparison.

Choose **Most likely outcome** to see how often the top picks came through. If they averaged a 70% chance, did they happen about seven times in ten? For a large field, **All starters** also breaks down win chances below 1%.

**What if one more goal went in?** The [project site](docs/site.md#change-a-result) lets you change a draw to a win or loss and see how the standings and the model each affect the title race. The built demo works offline.

The same in a terminal:

```sh
statseye sport                                    # an invented league
statseye sport games.csv                          # matches with both scores blank
statseye sport games.csv "Home side" "Away side"  # yours: date, home, away, home_score, away_score
statseye season games.csv 3-1-0                   # the rest of the season: points, title chances
statseye race results.csv                         # races and other contests of many
```

`statseye sport` and `statseye race` forecast each blank fixture from [earlier calendar dates](docs/gui.md#which-results-count), even when the file includes start times. Naming two sides asks about a new game the day after the last score. `statseye season` treats blanks as games still to play.

For a match, enter both results or leave both cells blank. For a field of entrants, use `DNF` for someone who started but did not finish and `DNS` for someone who never started. [Review missing results](docs/gui.md#missing-race-or-event-results) before forecasting.

For sports where less is better, use `home_low_score` and `away_low_score` or `home_elapsed` and `away_elapsed`. These give win and draw probabilities. Ordinary scores can also support forecasts of margins and totals. `statseye sport --help` lists the other columns it reads, such as [who played](docs/skill.md#who-played-in-a-file). Where only scores are known it was mostly better than an Elo rating tuned on the same games, level with the best published one for the NBA, and [behind the closing price](docs/skill.md). From code, the [`Contests` adapter](docs/unified.md#any-sport-from-its-scores) puts the same forecasts behind the engine's questions, replay and scorecard.

## What do you want to do?

| | Command | Guide |
|---|---|---|
| See what a file of scores says | `statseye gui games.csv` | [The page](docs/gui.md) |
| Know who wins, by how much, and how much is scored | `statseye sport games.csv "Home side" "Away side"` | [One strength filter for any sport](docs/skill.md) |
| Play out the rest of a season | `statseye season games.csv 3-1-0` | [Any league, from a file](docs/skill.md#any-league-from-a-file) |
| Explore the season of your own league: what moved a chance, what if, any earlier day, by your league's own rules for level sides | `python -m statseye.engine.season app --file games.csv --points 3-1-0` | [Your own league](docs/own.md) |
| Forecast an event with many entrants | `statseye race results.csv` | [Races and any contest of many](docs/race.md) |
| Follow a title chance back to a possession, and change it | `python -m statseye.engine.season app` | [One application](docs/application.md) |
| Say what you expect before you are told | `python -m statseye.engine.season predict` | [Predict](docs/predict.md) |
| Replay an NBA season as it was known | `statseye --db .data/nba.sqlite nba-replay 2026 …` | [Data and replay contract](docs/engine.md) |
| Forecast NBA games and players, with injury scenarios | `statseye --db .data/nba.sqlite nba-predict 2026 …` | [Forecast and injury scenarios](docs/forecast.md) |
| Follow live NBA games | `python -m statseye.live games` | [Live collector and evaluation](docs/live.md) |
| Ask any model the same question from code | `python examples/engine_tour.py` | [One interface for every forecast](docs/unified.md) |

[Every guide](docs/README.md), by what it is for.

## How good it is

**No model here has been shown to beat the closing price, or to make money after costs.** The numbers below are the ones to know first. The closing price is the last one that bookmakers or betting markets offered before the start, and the usual thing to hold a forecast against. *Of the way* is from knowing nobody's strength (0%) to that price (100%), by the log loss of who wins.

| What was asked | What came | Measured on |
|---|---|---|
| [How near does it come from past scores alone, as with a file of yours?](research/climb/README.md#a-sports-own-past-lines-w654-missed-and-w655-ships) | NBA 72% and 84% of the way, college football 77%, men's tennis 58%, women's tennis 50% and 61%. In [another count](research/climb/README.md#what-those-who-start-did-before-w651-ships) the NHL 81%, the NFL 68% and baseball 53% | Later games than those it learned from: 100 to 2,500 of them on average, and up to 6,000 in the other count. It found the settings itself |
| [And tuned for one sport, learning from past closing prices?](research/climb/README.md#sealed-games-scored-once) | Behind it in all four. Soccer 94% of the way, NBA 93%, NFL 91%, tennis 78%. Against prices [corrected for their own lean](research/climb/README.md#does-the-filter-know-anything-the-price-does-not-w596), soccer is 1 point lower and the NFL 2 to 3 | 15,556 held-out games, counted once |
| [Does it know anything that price does not?](research/climb/README.md#does-the-filter-know-anything-the-price-does-not-w596) | No sign of it, in seven sports | Tennis, soccer, the NBA and the NFL, then [baseball](research/climb/README.md#baseball-against-the-market-w606), [college football](research/climb/README.md#college-football-against-its-closing-prices-w619) and [hockey](research/climb/README.md#hockey-against-eleven-seasons-of-prices-w611) |
| [Is it better than an Elo tuned on the same games?](research/climb/README.md#sports-it-had-never-met-and-one-score-typed-wrong-w637-w638) | In seven of eight groups it had never met. One score typed wrong spoiled the eighth, which is mended. In men's T20 cricket the two were alike. Against [FiveThirtyEight's own published NBA Elo](research/climb/README.md#freedom-that-has-to-be-earned-w617) there was no clear difference | 105,380 forecasts from scores alone, 2,615 in cricket and 26,000 in the NBA. No prices |
| [Are races told better than by Elo?](docs/race.md#how-good-it-is) | Yes in alpine skiing, stock cars and horse racing. In French horse racing only with the riders and trainers named | 28,100 forecasts in the first three, 12,000 in French racing with the names. No prices |
| [Do the ranges of NBA season wins hold?](research/doubted/README.md) | They stated 85% and held 81%, and 76% in the worst season | 2,760 ranges of four seasons that had been looked at before |
| [Which season questions can be relied on?](docs/trust.md) | Who wins a game: reliable so far. How many games a team has won at the end, with 21 to 60 left: useful, but too sure. Who gets into the playoffs, with 60 or fewer games left: no better than a plain guess. Who wins the title: cannot be told yet | Four NBA seasons that had been looked at before |
| [Does the NBA model beat the prices of player lines?](research/engine.md#player-prop-market-comparison) | No. Brier score .256, and .247 for the prices | 2,270 quotes from 57 games |

All of this is of games that are over, put together afterwards from files. [Backtest and market results](research/engine.md) · [How far ahead it sees](docs/reach.md) · [Current decisions](research/decisions.md)

## Start with the NBA

From a fresh checkout, `uv sync --locked --extra nba --extra fit --extra live` makes the development environment. For the commands alone, `python -m pip install '.[nba,fit]'` in a virtual environment is enough.

```sh
source .venv/bin/activate
mkdir -p .data
statseye --db .data/nba.sqlite nba-import 2026 --download
statseye --db .data/nba.sqlite verify

# Game 0022500001, 30 minutes before the scheduled start
statseye --db .data/nba.sqlite snapshot --scope basketball nba 2026 \
  --event 0022500001 --at 2025-10-21T23:00:00Z --mode historical
```

Seasons are named by the year they end in, and an import can be repeated safely. Next: [forecasts of games and players](docs/forecast.md), [a whole season replayed](docs/engine.md) or [live games](docs/live.md).

**Historical timing is approximate.** The archive does not say when each fact was first received, so its times are assumed: a schedule 48 hours before the start, a result 12 hours after it, a report when it was published. See the [time contract and its limits](docs/engine.md#nba-archive-v1).

## Ask any model one question

```python
game = engine.event("nba", "0022500260")
future = game.forecast(as_of="pregame")
future.probability(away.wins())
future.compare(game.scenario(unavailable=["203999"]).forecast("pregame"))
```

[One interface](docs/unified.md) takes the same question to the NBA model, to the ratings of any sport and to the forecasts made while a game is on, with what-if scenarios, replay and a shared scorecard. `python examples/engine_tour.py` is a soccer example that needs no data.

## Develop

```sh
uv sync --locked --extra nba --extra fit --extra live
uv run --locked pytest -q
uv run --locked ruff check src tests tools research
```

| Folder | What is in it |
|---|---|
| `src/statseye` | the package: the strength filter, the command line, `gui` and `engine` |
| `docs` | [the guides](docs/README.md) |
| `research` | [every study](research/README.md), with its plan and results, and the [decisions](research/decisions.md) |
| `examples` | programs to run, most with invented teams and no data |
| `site`, `tools` | [the project page](docs/site.md), and scripts to build and check |

Some tests read NBA files that are not in the repository. The core uses Python's standard library. On Windows, installation also brings in `tzdata` for time zones. NumPy fits the models and DuckDB reads the NBA archive.

## Data notice

Baseball settings and results: The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". The baseball settings were also fitted on closing prices from [minmaxxxer](https://huggingface.co/datasets/minmaxxxer/mlb-closing-odds-2025) (CC BY 4.0).

Soccer settings: fitted on results, shots and closing odds of the top leagues of Germany, England and France from [football-data.co.uk](https://www.football-data.co.uk), whose page says its files are for private individuals and not for bots or AI. Those with line-ups also used [transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets) (CC0).

The other settings of `statseye.presets`, NBA: results, line-ups, injury reports and closing lines from [nba_data](https://github.com/llimllib/nba_data), which has them from the NBA and ESPN. NFL: schedules, closing lines and quarterbacks' records from [nflverse](https://github.com/nflverse/nflverse-data) (CC BY 4.0). Hockey: [fastRhockey-nhl-data](https://github.com/sportsdataverse/fastRhockey-nhl-data) (CC BY 4.0). Tennis: [ATP and WTA matches with odds](https://huggingface.co/datasets/minmaxxxer/atp-wta-matches-with-odds) by minmaxxxer (CC BY 4.0). The start for a sport without a preset, `untuned`, was worked out from the NBA, NFL, soccer and tennis games, and the shares of `statseye.refresh` from the soccer and NBA ones, with opening and closing NBA prices by [minmaxxxer](https://huggingface.co/minmaxxxer) (CC BY 4.0). The terms of the NBA, ESPN and the NHL apply apart. None of these files are in the repository.

The start that `statseye.adapt.fit` gives a new sport was partly worked out from game results. Data: [SportsDataverse](https://github.com/sportsdataverse) (sportsdataverse.org), CC BY 4.0. That covers its own work; the terms of the providers behind it apply apart. FiveThirtyEight's NBA results (CC BY 4.0), international football results (CC0) and [Cricsheet](https://cricsheet.org) (ODC-By 1.0) were used as well.
