<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/banner-dark.svg">
  <img src="docs/images/banner-light.svg" width="100%" alt="A hundred dots along the margin of an invented game. Cindervale, at home, win 73 of the 100 ways it may end, and Fennick 27.">
</picture>

# StatsEye

**A file of past scores is enough: StatsEye tells who wins, by how much and how the season ends, with how sure it is.**

It works for any sport of two sides, and for races. For the NBA it also forecasts who plays, minutes and box scores, and replays past seasons as the data became available.

- **It runs locally on CPU.** Your file is read on your computer and sent nowhere.
- **20 games are enough to begin**, or 10 races. It finds the settings of the sport from the file.
- **It stays behind the closing price**, the last one that bookmakers or betting markets offered before the start, in every sport it was held to one. [What was measured](#how-good-it-is) says where it is good and where it is not.

[Start](#start-with-any-sport) · [What do you want to do?](#what-do-you-want-to-do) · [The NBA](#start-with-the-nba) · [From code](#ask-any-model-one-question) · [How good it is](#how-good-it-is) · [Everything in the engine](#everything-in-the-engine) · [Research](#forecasting-research) · [Data notice](#data-notice)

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

Each dot is one of 100 ways the game may end, all as likely. The clubs are invented, and the page has three such files to try. [The page](docs/gui.md) also shows the games to come, the strengths and the rest of the season.

The same in a terminal:

```sh
statseye sport                                    # an invented league
statseye sport games.csv "Home side" "Away side"  # yours: date, home, away, home_score, away_score
statseye season games.csv 3-1-0                   # the rest of the season: points, title chances
statseye race results.csv                         # races and other contests of many
```

It tells who wins, by how much and how much is scored. `statseye sport --help` lists the other columns it reads. Where only scores are known it was mostly better than an Elo rating tuned on the same games, level with the best published one for the NBA, and [behind the closing price](docs/skill.md). From code, the [`Contests` adapter](docs/unified.md#any-sport-from-its-scores) puts the same forecasts behind the engine's questions, replay and scorecard.

## What do you want to do?

| | Command | Guide |
|---|---|---|
| See what a file of scores says | `statseye gui games.csv` | [The page](docs/gui.md) |
| Know who wins, by how much, and how much is scored | `statseye sport games.csv "Home side" "Away side"` | [One strength filter for any sport](docs/skill.md) |
| Play out the rest of a season | `statseye season games.csv 3-1-0` | [Any league, from a file](docs/skill.md#any-league-from-a-file) |
| Explore the season of your own league: what moved a chance, what if, any earlier day | `python -m statseye.engine.season app --file games.csv --points 3-1-0` | [Your own league](docs/own.md) |
| Forecast a race | `statseye race results.csv` | [Races and any contest of many](docs/race.md) |
| Follow a title chance back to a possession, and change it | `python -m statseye.engine.season app` | [One application](docs/application.md) |
| Say what you expect before you are told | `python -m statseye.engine.season predict` | [Predict](docs/predict.md) |
| Replay an NBA season as it was known | `statseye --db .data/nba.sqlite nba-replay 2026 …` | [Data and replay contract](docs/engine.md) |
| Forecast NBA games and players, with injury scenarios | `statseye --db .data/nba.sqlite nba-predict 2026 …` | [Forecast and injury scenarios](docs/forecast.md) |
| Follow live NBA games | `python -m statseye.live games` | [Live collector and evaluation](docs/live.md) |
| Bring your own feed of events | `statseye --db demo.sqlite ingest events.jsonl` | [Data and replay contract](docs/engine.md) |
| Ask any model the same question from code | `python examples/engine_tour.py` | [One interface for every forecast](docs/unified.md) |
| Check the machinery from end to end | `python -m statseye.engine.evaluate` | [One command](docs/evaluation.md) |
| Put up the project page | `python -m tools.build_site --into FOLDER` | [The site](docs/site.md) |

## Start with the NBA

Use Python 3.11 or newer. From a fresh checkout, run `uv sync --locked --extra nba --extra fit --extra live` for the development environment. Alternatively, create and activate a virtual environment and run `python -m pip install '.[nba,fit]'` for the CLI. For a nonstandard NBA schedule, pass `--expected-games N` to `nba-import`. The importer records this in the batch so training can enforce the same count. The generic engine also works with `python -m pip install .`.

```sh
source .venv/bin/activate
mkdir -p .data
statseye --db .data/nba.sqlite nba-import 2026 --download
statseye --db .data/nba.sqlite verify

# Game 0022500001, 30 minutes before the scheduled start
statseye --db .data/nba.sqlite snapshot --scope basketball nba 2026 \
  --event 0022500001 --at 2025-10-21T23:00:00Z --mode historical

# One row per regular-season game and lead time, in decision order
statseye --db .data/nba.sqlite nba-replay 2026 --mode historical \
  --until 2026-05-01T00:00:00Z --leads 1440 30 5 --output .data/2026-all-leads.jsonl
```

Season numbers are end years. Imports are safe to repeat. Export paths must be new. Each NBA replay row includes the schedule, latest eligible player report if present, and each team's last ten available results and mean margin. Use `nba-predict` for probabilities and player projections.

**Historical timing is approximate.** The archive lacks original receipt times. Its schedule becomes visible 48 hours before the archived tip, reports use publication time, and results and archived prices become visible 12 hours after tip. Default `recorded` mode requires actual receipt timestamps and excludes this archive. See the [time contract and limitations](docs/engine.md).

## Ask any model one question

```python
game = engine.event("nba", "0022500260")
future = game.forecast(as_of="pregame")
future.probability(away.wins())
future.compare(game.scenario(unavailable=["203999"]).forecast("pregame"))
```

[StatsEye Engine v1](docs/unified.md) puts the NBA pregame model, the cross-sport rating baseline and the in-play score tables behind one interface with scenarios, replay and a shared scorecard. It changes no model. `game.simulate(draws=16_384, seed=290)` draws whole NBA games from the existing paths simulator, so one question can span the winner, the total and any player, and each answer reports its Monte Carlo error. Run `python examples/engine_tour.py` for a soccer example that needs no data. [What else is in it](#everything-in-the-engine) is below.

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

## Run the forecast experiment

After activating the development environment, use the five pinned seasons for a two-season walk-forward comparison.

```sh
set -e
mkdir -p .data
for year in 2022 2023 2024 2025 2026; do
  statseye --db .data/nba.sqlite nba-import "$year" --download
done
statseye --db .data/nba.sqlite nba-backtest 2026 --mode historical \
  --first 2022 --test-from 2025 --lead 30
```

The [forecast guide](docs/forecast.md) includes a one-game example, multi-player absences, arbitrary prop lines and auditing. The [results](research/engine.md) include failures against market prices. These are historical development tests.

## Try a different sport offline

```sh
statseye --db demo.sqlite ingest examples/tennis.jsonl
statseye --db demo.sqlite replay --scope tennis demo 2026 --source organizer \
  --until 2026-06-01T16:00:00Z --leads 30 5
statseye --db demo.sqlite duel-backtest --scope tennis demo 2026 --source organizer \
  --scale 1 --until 2026-06-01T16:00:00Z --predictions
```

In this synthetic match, a fitness update published at 12:29 arrives at 12:31 UTC. The 12:30 snapshot still says `uncertain` and the 12:55 snapshot says `cleared`.

Read the [engine guide](docs/engine.md) for custom feeds, replay rules, reproducibility, backup and test commands. Run `statseye --help` to list commands.

## Everything in the engine

<details>
<summary><b>Games, actions and histories</b></summary>

- **Other sports.** The same interface replays the NFL and tennis baselines, and an [event grammar](docs/unified.md#describe-a-game-as-actions) rebuilds NBA and NFL scores from play-by-play. The [cross-sport forecasting guide](docs/online.md) has the rating baseline.
- **From a ledger of actions** the engine derives the state, teaches the in-play tables and forecasts with `game.forecast(as_of=timestamp)`. `engine.audit` reports which stored games break the rules, stop early or rebuild to the wrong score before a model learns from them. `engine.coverage` counts what can be forecast and graded.
- **Past games.** `engine.history` describes them (lead changes, runs, comebacks, time in the lead) with the same code for basketball and American football. [Questions about those games](docs/unified.md#ask-questions-of-the-past), such as `past.where(lead("4Q 02:00").between(-5, -1)).describe(win_rate)`, return each figure with its sample size, missing count and interval, and a definition that asks it again.
- **Only possible scores.** Every forecast holds [only the final scores the sport's rules allow](docs/unified.md#only-outcomes-the-rules-allow), whatever the model.
- **[Tennis](docs/unified.md#a-sport-without-a-clock-tennis)**, with no clock and scoring in points, games and sets, goes through the same actions, reducers, history and forecasts, and its rules [read a public archive of professional matches](docs/unified.md#real-matches) as a second, separate reader does.
- **[Soccer](docs/unified.md#soccer-added-time-extra-time-and-kicks-from-the-mark)** has rules of its own for added time, extra time, kicks from the mark and sendings off, and they rebuild 1,940 of 1,941 real matches of a public event data set to the recorded score.
- **[Lineups](docs/unified.md#who-was-on-the-floor)** follow a game's substitutions from its starters to give each player's time on the floor and the score meanwhile, list every place the play list contradicts itself, and agree with published box scores on real games.
- **[Trajectories](docs/trajectories.md)** play a game out action by action. `python examples/possession_to_title.py` follows one possession to the champion and back, with no data.

</details>

<details>
<summary><b>Sources, names and live collection</b></summary>

- An [offline intake](docs/unified.md#take-snapshots-of-a-source) reconciles successive snapshots of a source's play list into insertions, corrections, moves and withdrawals in a ledger of its own, keeping each snapshot's recorded receipt time.
- An [identity registry](docs/unified.md#who-is-who-across-sources) keeps each source's names for players, teams, competitions and games, and the judgments that say which are one, so two sources' accounts of a season read as one history at any past cutoff.
- From that, [`merged.of(team_or_player)`](docs/unified.md#one-participants-side-of-the-games) turns every game to face one participant, so a single question covers their home and away games and follows a player through a trade.
- A [follower](docs/unified.md#follow-a-live-source) polls a live source, keeps every answer and takes it with the time it arrived, in a ledger apart from the collectors.
- The first game followed while it was played gave a [report on its collection](docs/unified.md#how-a-game-was-collected): half its plays arrived more than 43.5 seconds after the source's own time for them, and the source's scoreboard disagreed with its play list at 54 of 210 answers. Each moment of play is now classed by how the feed came to show it, and a score can be kept to the forecasts that could have been made in time.

</details>

<details>
<summary><b>Whole seasons</b></summary>

- **[One application](docs/application.md)** has all of it behind one selection, from a title chance back to a possession and on to another season (`python -m statseye.engine.season app`).
- **[Seasons](docs/seasons.md)** go from a frozen schedule to seeds, brackets and title chances by each competition's own rules.
- **Pages:** [a whole night](docs/dashboard.md) of simultaneous games, [a whole season](docs/chronicle.md) day by day, [four sports](docs/explorer.md) asked the same questions, and [who played](docs/people.md), with whom and who was missing.
- **What if:** [a workspace](docs/workspace.md) keeps and compares scenarios, [several things can be different at once](docs/studio.md), each taken apart from the others, and [questions in words](docs/ask.md) are answered by the same code.
- **As it goes on:** [a timeline](docs/timeline.md) keeps a projection up to date as actions and corrections arrive, [a service](docs/service.md) keeps projecting and recovers from crashes, and [a rehearsal](docs/rehearsal.md) puts it through fifteen games at once with everything going wrong.

</details>

<details>
<summary><b>Predict, and be held to it</b></summary>

- **[Predict](docs/predict.md)** brings upcoming games, season projections and historical challenges together. It takes your own chance of a game that is on, the next ones, a whole season or a season gone by before it tells the forecast.
- [A season gone by](docs/travel.md) can be lived through from any day in it, with one's own predictions and nothing told before its time, and [a question without a name](docs/blind.md) is dealt from one and told a thing at a time.
- [Whole seasons](docs/replays.md) are replayed to hold every kind of prediction to what came, [how far ahead it sees](docs/reach.md) is counted from them, season by season, and [which questions it answers reliably](docs/trust.md) is told beside every answer.
- [Studies](docs/study.md) are held to an order, and [one command](docs/evaluation.md) checks the machinery from end to end.
- [Rehearse a season evaluation](docs/season-rehearsal.md) runs the paired scoring procedure offline with four invented teams.

</details>

<details>
<summary><b>Live NBA trials</b></summary>

### Follow live NBA games

The [three-way live trial](research/race/README.md) runs separately from the collector. In the configured workspace, use `.data/arena-env/bin/python -m research.race.board --watch` to compare the independent, market-informed and outage-trained forecasts with the current prices. The board also shows the route chosen from source health and the latest paired scores.

The [prospective service](docs/live.md) collects injuries, lineups, game prices, two-sided player thresholds and final box scores. Inspect the current player comparisons with `python -m statseye.live props`. It records forecasts before tipoff and scores them at fixed lead times. In the configured workspace, run `python -m statseye.live games` to see the current slate or `python -m statseye.live grade` to inspect the results. The live worker needs a frozen archive, identity catalog and trained model.

</details>

<details>
<summary><b>What it is made of</b></summary>

- The core uses Python and SQLite. DuckDB reads NBA archives and NumPy fits compact models. The saved pregame model uses only the standard library for inference. The halftime models use NumPy.
- The generic engine works with `python -m pip install .`, without any other package.
- The [engine guide](docs/engine.md) has custom feeds, replay rules, reproducibility, backup and test commands.

</details>

## Forecasting research

[One strength filter](docs/skill.md) for any sport beat the earlier cross-sport model on held-out NBA, NFL, soccer and tennis games, and stayed behind the closing price in all four. Given past scores alone, it [finds its own settings](docs/skill.md#let-a-sport-find-its-own-settings): in five sports it had not met, it beat its start in all five, mostly from a few hundred games. It can start from 20 games and [goes on learning the sport](docs/skill.md#let-a-sport-find-its-own-settings) as results come. [Say who starts and what they did before](docs/skill.md#let-a-sport-find-its-own-settings), and it learns what that is worth, in any sport, [from other competitions too](docs/skill.md#let-a-sport-find-its-own-settings). [Races and other contests of many](docs/race.md) go by the same idea: on alpine skiing, stock cars and horse racing, none met before, it beat an Elo tuned on the same races. See the [results and their limits](research/climb/README.md).

[Current decisions and two live questions](research/decisions.md) · [Study inventory](research/inventory.json) · [Recovery](docs/recovery.md) · December 14, 2026

Run `uv run --locked pytest -q` to collect the engine and research tests together. The [experiment guide](research/decisions.md#6-reproduce-and-audit) includes setup and verification commands.

Every study, by what it is about:

<details>
<summary><b>Games, scores and margins</b> (10)</summary>

- [NBA game winners, historical spreads and same-time prices](research/winners/README.md)
- [Cross-sport walk-forward models, player distributions and one-cent quotes](research/universal/README.md)
- [Rank calibration across game margins, NBA props and 22 soccer divisions](research/calibration/README.md) · [Calibration API](docs/calibration.md)
- [Integer score margins across NBA, NFL and soccer](research/margins/README.md) · [CPU fitting and forecast API](docs/margins.md)
- [Joint NBA and NFL scores, overtime and paired player props](research/joint/README.md) · [Joint probability APIs](docs/joint.md)
- [Partial pooling and safe extrapolation](docs/sharing.md) · [NBA, NFL and NHL totals and later dates](research/sharing/README.md)
- [Reconciling overlapping forecasts](docs/evidence.md) · [NBA game and player prices, soccer scores and draws](research/teammates/README.md)
- [Autoregressive NBA backtests and delayed execution](research/walkforward/README.md)
- [Cross-sport replay and forecast attribution](docs/transfer.md) · [NBA, NFL and NHL results](research/crossclock/README.md)
- [Transfer across five soccer leagues](research/transfer-results.txt)

</details>

<details>
<summary><b>Players, line-ups and injuries</b> (23)</summary>

- [Try the NBA Minutes lab](research/workload/scenario.html) · [Changing workload](docs/exposure.md) · [Two-season tests](research/workload/README.md)
- [Lineup changes and variable choices](docs/substitutions.md) · [NBA replacements, shot attempts and the first substitution](research/replacements/README.md)
- [Teammate workloads and injury scenarios](docs/peers.md) · [NBA player, game and market tests and NFL snap forecasts](research/ripple/README.md)
- [Paired forecasts and NBA injury scenarios](docs/paths.md) · [NBA simulations and joint forecasts across three sports](research/paths/README.md)
- [Updating player availability forecasts](docs/odds-update.md) · [Injury-feed outages and market listings](research/availability/README.md)
- [NBA starter forecasts, receipt audit and paper comparison](research/starters/README.md) · [Roster probabilities and injury scenarios](docs/roster.md)
- [Adjusting player workloads](docs/allocation.md) · [NBA availability and NFL snap forecasts](research/allocation/README.md)
- [Learning from delayed player statistics](docs/memory.md) · [NBA player roles and NFL snap forecasts](research/memory/README.md)
- [Opponent matchups, player roles and the paired forecast trial](research/matchups/README.md)
- [Updating from the latest player, team and opponent forecast errors](research/feedback/README.md)
- [Possession ratings, opponent rotations and a prospective player comparison](research/possessions/README.md)
- [Expected rotations, game winners and price movement after availability changes](research/impact/README.md)
- [Minutes uncertainty and player prop calibration across 22 weeks](research/dispersion/README.md)
- [Starting lineups, substitution history and the 15-minute paper trial](research/stints/README.md)
- [Teammate absences, shot attempts and player roles](research/redistribution/README.md)
- [Live participation trial and sensitivity to repeated injury reports](research/receipt/README.md)
- [Player participation, weekly error updates and report delays](research/participation/README.md)
- [Injury reports, teammate forecasts and delayed player quotes](research/revisions/README.md)
- [Roster-aware forecasts and December 14 paper pilot](research/rotation/README.md)
- [Player roles, team forecasts and nested cost tests](research/dynamic/README.md)
- [Player distributions, outages and matched exchange prices](research/frontier/README.md)
- [Starting lineup trial](research/lineup-report.md)
- [Architecture comparison and late injury tests](research/arena/README.md)

</details>

<details>
<summary><b>While a game is on</b> (8)</summary>

- [Third-quarter updates and hidden thresholds](research/restart/README.md)
- [Updating counts during play](docs/remainder.md) · [NBA and NFL halftime tests](research/intermission/README.md) · [Explore NBA player forecasts](research/intermission/explorer.html)
- [Serving count models on CPU](docs/count-forest.md) · [Live halftime trial](research/halftime/README.md) · [Prior-season replication](research/replication/README.md) · [Individual trade checks](research/halftape/README.md)
- [Forecasting the rest of a game](docs/finish.md) · [NBA final minutes, overtime and soccer halftime tests](research/endgame/README.md)
- [Training on uneven game snapshots](docs/checkpoints.md) · [NFL and college football transfer](research/field/README.md) · [Fourth-quarter scenario tool](research/field/scenario.html)
- [Replaying ordered updates across sports](docs/feedclock.md) · [In-game NBA forecasts, feed delays and market tests](research/realtime/README.md)
- [Forecast attempts and successes in any sport](docs/chances.md) · [NBA, NFL, soccer and tennis results](research/conversion/README.md)
- [Forecast successive events and workload](docs/stages.md) · [Market behavior and conversion tests across five sports](research/stages/README.md)

</details>

<details>
<summary><b>Counts, and outcomes that hang together</b> (9)</summary>

- [Consistent count forecasts and simulations](docs/counts.md) · [NBA joint box scores and prospective test](research/coherent/README.md)
- [Allocating totals across players or periods](docs/sums.md) · [NBA injury scenarios and soccer goals by half](research/teamplay/README.md)
- [Forecasting missing statistics](docs/conditioning.md) · [NBA player totals and team scores across three sports](research/conditional/README.md)
- [Calibrate opportunity counts and vary success dispersion](docs/count-tilt.md) · [Cross-sport backtests and NBA prices](research/pairs/README.md)
- [Link forecasts for opponents and teammates](docs/opponents.md) · [Four-sport tests and historical replication](research/opponents/README.md)
- [Reconcile related forecasts and measure costs](docs/reconcile.md) · [16-division replication and NBA execution tests](research/reconcile/README.md)
- [Actual NBA combination trades and local receipt audit](research/combinations/README.md) · [Learning dependence between outcomes](docs/dependence.md)
- [Whole-player NBA outcomes, price movement and settlement replay](research/linked/README.md) · [Related outcomes and threshold API](docs/events.md)
- [Forecast uncertainty and NBA execution tests](research/uncertainty/README.md) · [Online error model](docs/uncertainty.md)

</details>

<details>
<summary><b>Prices, delays and trading on paper</b> (18)</summary>

- [Forward comparison of game prices, score distributions and player points](research/courtside/README.md) · [Live protocol](research/courtside/pilot.md)
- [Pricing across providers, 17 held-out soccer divisions and NBA prop tests](research/trust/README.md) · [Offline price forecast](docs/consensus.md)
- [NBA, soccer and tennis price forecasts and execution tests](research/signals/README.md) · [Delayed residual replay](docs/residual.md)
- [Price movements across soccer, tennis and NBA, with a recorded soccer trial](research/fixtures/README.md)
- [NBA spread price discovery, player transfer and live paper test](research/bridge/README.md) · [Streaming threshold and blend API](docs/ladder.md)
- [Paired winner prices, volume and order-book imbalance](research/flow/README.md)
- [Measure price changes after spreads and fees](docs/discovery.md) · [NBA halftime replay and live paper trial](research/discovery/README.md)
- [Read displayed order-book depth](docs/depth.md) · [Forecast delays and quantity checks](research/capacity/README.md)
- [Delayed paper execution](docs/execution.md) · [Late reports and NBA player contract replay](research/lateprops/README.md)
- [Coverage and price forecasts](docs/observation.md) · [Local quote validation and forward test](research/retention/README.md)
- [Comparing forecasts with delayed results](docs/sequence.md) · [NBA price, queue and coverage experiments](research/liquidity/README.md) · [Five-minute live price trial](research/price_trial/README.md)
- [Passive orders, trade records, exit costs and queue depth](research/passive/README.md)
- [Missing quotes, visible quantity and paired pregame measurements](research/visibility/README.md)
- [Execution delays, missing minute bars and visible depth](research/execution/README.md)
- [Prior-season exchange replication](research/prior/README.md)
- [Market depth, independent prices and joint player forecasts](research/next/README.md)
- [NBA market timing, joint player forecasts and simulated returns after costs](research/edge/README.md)
- [Fresh one-cent NBA lines, price movement and live scoring](research/tight/README.md)

</details>

<details>
<summary><b>First results, and how it is built</b> (4)</summary>

- [NBA and NFL results, including player forecasts](research/trial-results.txt)
- [Simulation cost and numerical precision](research/simulation-results.txt)
- [Forecasting architecture and historical injury override](research/design.md)
- [Original NBA research and benchmarks](research/nba.md)

</details>

## Data notice

Baseball settings and results: The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". The baseball settings were also fitted on closing prices from [minmaxxxer](https://huggingface.co/datasets/minmaxxxer/mlb-closing-odds-2025) (CC BY 4.0).

Soccer settings: fitted on results, shots and closing odds of the top leagues of Germany, England and France from [football-data.co.uk](https://www.football-data.co.uk), whose page says its files are for private individuals and not for bots or AI. Those with line-ups also used [transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets) (CC0).

The other settings of `statseye.presets`, NBA: results, line-ups, injury reports and closing lines from [nba_data](https://github.com/llimllib/nba_data), which has them from the NBA and ESPN. NFL: schedules, closing lines and quarterbacks' records from [nflverse](https://github.com/nflverse/nflverse-data) (CC BY 4.0). Hockey: [fastRhockey-nhl-data](https://github.com/sportsdataverse/fastRhockey-nhl-data) (CC BY 4.0). Tennis: [ATP and WTA matches with odds](https://huggingface.co/datasets/minmaxxxer/atp-wta-matches-with-odds) by minmaxxxer (CC BY 4.0). The start for a sport without a preset, `untuned`, was worked out from the NBA, NFL, soccer and tennis games, and the shares of `statseye.refresh` from the soccer and NBA ones, with opening and closing NBA prices by [minmaxxxer](https://huggingface.co/minmaxxxer) (CC BY 4.0). The terms of the NBA, ESPN and the NHL apply apart. None of these files are in the repository.

The start that `statseye.adapt.fit` gives a new sport was partly worked out from game results. Data: [SportsDataverse](https://github.com/sportsdataverse) (sportsdataverse.org), CC BY 4.0. That covers its own work; the terms of the providers behind it apply apart. FiveThirtyEight's NBA results (CC BY 4.0), international football results (CC0) and [Cricsheet](https://cricsheet.org) (ODC-By 1.0) were used as well.
