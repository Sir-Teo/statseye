# StatsEye

StatsEye replays sports data as it became available and forecasts NBA outcomes, player appearances, minutes and box scores. It runs locally on CPU. The core uses Python and SQLite. DuckDB reads NBA archives and NumPy fits compact models. The saved pregame model uses only the standard library for inference. The halftime models use NumPy.

[One interface for every forecast](docs/unified.md) · [Cross-sport forecasting guide](docs/online.md) · [One strength filter for any sport](docs/skill.md) · [Races and any contest of many](docs/race.md) · [Four-sport replay and NBA prop audit](research/universal/README.md) · [Live collector and evaluation](docs/live.md) · [Player distributions, outages and matched exchange prices](research/frontier/README.md) · [Starting lineup trial](research/lineup-report.md) · [Architecture comparison and late injury tests](research/arena/README.md) · [Forecast and injury scenarios](docs/forecast.md) · [Backtest and market results](research/engine.md) · [Data and replay contract](docs/engine.md)

## Start with any sport

A file of past scores is enough. With Python 3.11 or newer:

```sh
python -m pip install '.[fit]'
statseye sport                                    # an invented league
statseye sport games.csv "Home side" "Away side"  # yours: date, home, away, home_score, away_score
statseye season games.csv 3-1-0                   # the rest of the season: points, title chances
statseye race results.csv                         # races and other contests of many
```

It finds the settings of the sport from the file, then tells who wins, by how much and how much is scored. `statseye sport --help` lists the other columns it reads. It needs 20 games to begin. On held-out games it is about as good as a well-tuned Elo where only scores are known, and [stays behind the closing price](docs/skill.md). From code, the [`Contests` adapter](docs/unified.md#any-sport-from-its-scores) puts the same forecasts behind the engine's questions, replay and scorecard.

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

[StatsEye Engine v1](docs/unified.md) puts the NBA pregame model, the cross-sport rating baseline and the in-play score tables behind one interface with scenarios, replay and a shared scorecard. It changes no model. `game.simulate(draws=16_384, seed=290)` draws whole NBA games from the existing paths simulator, so one question can span the winner, the total and any player, and each answer reports its Monte Carlo error. The same interface replays the NFL and tennis baselines, and an [event grammar](docs/unified.md#describe-a-game-as-actions) rebuilds NBA and NFL scores from play-by-play. Given a ledger of those actions the engine derives the state, teaches the in-play tables and forecasts with `game.forecast(as_of=timestamp)`. `engine.audit` reports which stored games break the rules, stop early or rebuild to the wrong score before a model learns from them. `engine.coverage` counts what can be forecast and graded, and `engine.history` describes past games (lead changes, runs, comebacks, time in the lead) with the same code for basketball and American football. [Questions about those games](docs/unified.md#ask-questions-of-the-past), such as `past.where(lead("4Q 02:00").between(-5, -1)).describe(win_rate)`, return each figure with its sample size, missing count and interval, and a definition that asks it again. An [offline intake](docs/unified.md#take-snapshots-of-a-source) reconciles successive snapshots of a source's play list into insertions, corrections, moves and withdrawals in a ledger of its own, keeping each snapshot's recorded receipt time. [Tennis](docs/unified.md#a-sport-without-a-clock-tennis), with no clock and scoring in points, games and sets, goes through the same actions, reducers, history and forecasts, and its rules [read a public archive of professional matches](docs/unified.md#real-matches) as a second, separate reader does. Every forecast holds [only the final scores the sport's rules allow](docs/unified.md#only-outcomes-the-rules-allow), whatever the model. An [identity registry](docs/unified.md#who-is-who-across-sources) keeps each source's names for players, teams, competitions and games, and the judgments that say which are one, so two sources' accounts of a season read as one history at any past cutoff. From that, [`merged.of(team_or_player)`](docs/unified.md#one-participants-side-of-the-games) turns every game to face one participant, so a single question covers their home and away games and follows a player through a trade. [Lineups](docs/unified.md#who-was-on-the-floor) follow a game's substitutions from its starters to give each player's time on the floor and the score meanwhile, list every place the play list contradicts itself, and agree with published box scores on real games. [Soccer](docs/unified.md#soccer-added-time-extra-time-and-kicks-from-the-mark) has rules of its own for added time, extra time, kicks from the mark and sendings off, and they rebuild 1,940 of 1,941 real matches of a public event data set to the recorded score. A [follower](docs/unified.md#follow-a-live-source) polls a live source, keeps every answer and takes it with the time it arrived, in a ledger apart from the collectors. The first game followed while it was played gave a [report on its collection](docs/unified.md#how-a-game-was-collected): half its plays arrived more than 43.5 seconds after the source's own time for them, and the source's scoreboard disagreed with its play list at 54 of 210 answers. Each moment of play is now classed by how the feed came to show it, and a score can be kept to the forecasts that could have been made in time. [Seasons](docs/seasons.md) go from a frozen schedule to seeds, brackets and title chances by each competition's own rules, and [trajectories](docs/trajectories.md) play one out action by action. `python examples/possession_to_title.py` follows one possession to the champion and back, with no data, [a timeline](docs/timeline.md) keeps a projection up to date as actions and corrections arrive, [a page](docs/dashboard.md) replays a whole night of simultaneous games, [another](docs/chronicle.md) a whole season day by day, [a third](docs/explorer.md) asks four sports the same questions, [a fourth](docs/people.md) shows who played, with whom and who was missing, [a workspace](docs/workspace.md) keeps and compares scenarios, [questions in words](docs/ask.md) are answered by the same code, [a service](docs/service.md) keeps projecting and recovers from crashes, [a rehearsal](docs/rehearsal.md) puts it through fifteen games at once with everything going wrong, [one application](docs/application.md) has all of it behind one selection, from a title chance back to a possession and on to another season (`python -m statseye.engine.season app`), [a season gone by](docs/travel.md) can be lived through from any day in it, with one's own predictions and nothing told before its time, [a question without a name](docs/blind.md) is dealt from one and told a thing at a time, [whole seasons](docs/replays.md) are replayed to hold every kind of prediction to what came, [how far ahead it sees](docs/reach.md) is counted from them, season by season, [which questions it answers reliably](docs/trust.md) is told beside every answer, [several things can be different at once](docs/studio.md), each taken apart from the others, [one place to predict from](docs/predict.md) takes your own chance of a game that is on, the next ones, a whole season or a season gone by before it tells the forecast, [studies](docs/study.md) are held to an order, and [one command](docs/evaluation.md) checks the machinery from end to end. Run `python examples/engine_tour.py` for a soccer example that needs no data.

[Predict](docs/predict.md) brings upcoming games, season projections and historical challenges together. [Rehearse a season evaluation](docs/season-rehearsal.md) runs the paired scoring procedure offline with four invented teams.

## Follow live NBA games

The [three-way live trial](research/race/README.md) runs separately from the collector. In the configured workspace, use `.data/arena-env/bin/python -m research.race.board --watch` to compare the independent, market-informed and outage-trained forecasts with the current prices. The board also shows the route chosen from source health and the latest paired scores.

The [prospective service](docs/live.md) collects injuries, lineups, game prices, two-sided player thresholds and final box scores. Inspect the current player comparisons with `python -m statseye.live props`. It records forecasts before tipoff and scores them at fixed lead times. In the configured workspace, run `python -m statseye.live games` to see the current slate or `python -m statseye.live grade` to inspect the results. The live worker needs a frozen archive, identity catalog and trained model.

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

## Forecasting research

[One strength filter](docs/skill.md) for any sport beat the earlier cross-sport model on held-out NBA, NFL, soccer and tennis games, and stayed behind the closing price in all four. Given past scores alone, it [finds its own settings](docs/skill.md#let-a-sport-find-its-own-settings): in five sports it had not met, it beat its start in all five, mostly from a few hundred games. It can start from 20 games and [goes on learning the sport](docs/skill.md#let-a-sport-find-its-own-settings) as results come. [Say who starts and what they did before](docs/skill.md#let-a-sport-find-its-own-settings), and it learns what that is worth, in any sport, [from other competitions too](docs/skill.md#let-a-sport-find-its-own-settings). [Races and other contests of many](docs/race.md) go by the same idea: on alpine skiing, stock cars and horse racing, none met before, it beat an Elo tuned on the same races. See the [results and their limits](research/climb/README.md).

[Current decisions and two live questions](research/decisions.md) · [Study inventory](research/inventory.json) · [Recovery](docs/recovery.md) · December 14, 2026

Run `uv run --locked pytest -q` to collect the engine and research tests together. The [experiment guide](research/decisions.md#6-reproduce-and-audit) includes setup and verification commands.

- [Third-quarter updates and hidden thresholds](research/restart/README.md)
- [Link forecasts for opponents and teammates](docs/opponents.md) · [Four-sport tests and historical replication](research/opponents/README.md)
- [Calibrate opportunity counts and vary success dispersion](docs/count-tilt.md) · [Cross-sport backtests and NBA prices](research/pairs/README.md)
- [Read displayed order-book depth](docs/depth.md) · [Forecast delays and quantity checks](research/capacity/README.md)
- [Reconcile related forecasts and measure costs](docs/reconcile.md) · [16-division replication and NBA execution tests](research/reconcile/README.md)
- [Forecast successive events and workload](docs/stages.md) · [Market behavior and conversion tests across five sports](research/stages/README.md)
- [Measure price changes after spreads and fees](docs/discovery.md) · [NBA halftime replay and live paper trial](research/discovery/README.md)
- [Forecast attempts and successes in any sport](docs/chances.md) · [NBA, NFL, soccer and tennis results](research/conversion/README.md)
- [Try the NBA Minutes lab](research/workload/scenario.html) · [Changing workload](docs/exposure.md) · [Two-season tests](research/workload/README.md)
- [Serving count models on CPU](docs/count-forest.md) · [Live halftime trial](research/halftime/README.md) · [Prior-season replication](research/replication/README.md) · [Individual trade checks](research/halftape/README.md)
- [Updating counts during play](docs/remainder.md) · [NBA and NFL halftime tests](research/intermission/README.md) · [Explore NBA player forecasts](research/intermission/explorer.html)
- [Training on uneven game snapshots](docs/checkpoints.md) · [NFL and college football transfer](research/field/README.md) · [Fourth-quarter scenario tool](research/field/scenario.html)
- [Replaying ordered updates across sports](docs/feedclock.md) · [In-game NBA forecasts, feed delays and market tests](research/realtime/README.md)
- [Forecasting the rest of a game](docs/finish.md) · [NBA final minutes, overtime and soccer halftime tests](research/endgame/README.md)
- [Paired forecasts and NBA injury scenarios](docs/paths.md) · [NBA simulations and joint forecasts across three sports](research/paths/README.md)
- [Lineup changes and variable choices](docs/substitutions.md) · [NBA replacements, shot attempts and the first substitution](research/replacements/README.md)
- [Teammate workloads and injury scenarios](docs/peers.md) · [NBA player, game and market tests and NFL snap forecasts](research/ripple/README.md)
- [Updating player availability forecasts](docs/odds-update.md) · [Injury-feed outages and market listings](research/availability/README.md)
- [Partial pooling and safe extrapolation](docs/sharing.md) · [NBA, NFL and NHL totals and later dates](research/sharing/README.md)
- [Cross-sport replay and forecast attribution](docs/transfer.md) · [NBA, NFL and NHL results](research/crossclock/README.md)
- [Forward comparison of game prices, score distributions and player points](research/courtside/README.md) · [Live protocol](research/courtside/pilot.md)
- [Reconciling overlapping forecasts](docs/evidence.md) · [NBA game and player prices, soccer scores and draws](research/teammates/README.md)
- [Learning from delayed player statistics](docs/memory.md) · [NBA player roles and NFL snap forecasts](research/memory/README.md)
- [Allocating totals across players or periods](docs/sums.md) · [NBA injury scenarios and soccer goals by half](research/teamplay/README.md)
- [Consistent count forecasts and simulations](docs/counts.md) · [NBA joint box scores and prospective test](research/coherent/README.md)
- [Forecasting missing statistics](docs/conditioning.md) · [NBA player totals and team scores across three sports](research/conditional/README.md)
- [Delayed paper execution](docs/execution.md) · [Late reports and NBA player contract replay](research/lateprops/README.md)
- [Adjusting player workloads](docs/allocation.md) · [NBA availability and NFL snap forecasts](research/allocation/README.md)
- [Coverage and price forecasts](docs/observation.md) · [Local quote validation and forward test](research/retention/README.md)
- [Comparing forecasts with delayed results](docs/sequence.md) · [NBA price, queue and coverage experiments](research/liquidity/README.md) · [Five-minute live price trial](research/price_trial/README.md)
- [NBA, soccer and tennis price forecasts and execution tests](research/signals/README.md) · [Delayed residual replay](docs/residual.md)
- [Actual NBA combination trades and local receipt audit](research/combinations/README.md) · [Learning dependence between outcomes](docs/dependence.md)
- [Whole-player NBA outcomes, price movement and settlement replay](research/linked/README.md) · [Related outcomes and threshold API](docs/events.md)
- [Joint NBA and NFL scores, overtime and paired player props](research/joint/README.md) · [Joint probability APIs](docs/joint.md)
- [Rank calibration across game margins, NBA props and 22 soccer divisions](research/calibration/README.md) · [Calibration API](docs/calibration.md)
- [Forecast uncertainty and NBA execution tests](research/uncertainty/README.md) · [Online error model](docs/uncertainty.md)
- [NBA starter forecasts, receipt audit and paper comparison](research/starters/README.md) · [Roster probabilities and injury scenarios](docs/roster.md)
- [Integer score margins across NBA, NFL and soccer](research/margins/README.md) · [CPU fitting and forecast API](docs/margins.md)
- [NBA spread price discovery, player transfer and live paper test](research/bridge/README.md) · [Streaming threshold and blend API](docs/ladder.md)
- [Price movements across soccer, tennis and NBA, with a recorded soccer trial](research/fixtures/README.md)
- [Pricing across providers, 17 held-out soccer divisions and NBA prop tests](research/trust/README.md) · [Offline price forecast](docs/consensus.md)
- [Cross-sport walk-forward models, player distributions and one-cent quotes](research/universal/README.md)
- [Opponent matchups, player roles and the paired forecast trial](research/matchups/README.md)
- [Updating from the latest player, team and opponent forecast errors](research/feedback/README.md)
- [Possession ratings, opponent rotations and a prospective player comparison](research/possessions/README.md)
- [Passive orders, trade records, exit costs and queue depth](research/passive/README.md)
- [Expected rotations, game winners and price movement after availability changes](research/impact/README.md)
- [Missing quotes, visible quantity and paired pregame measurements](research/visibility/README.md)
- [Minutes uncertainty and player prop calibration across 22 weeks](research/dispersion/README.md)
- [Starting lineups, substitution history and the 15-minute paper trial](research/stints/README.md)
- [Teammate absences, shot attempts and player roles](research/redistribution/README.md)
- [Live participation trial and sensitivity to repeated injury reports](research/receipt/README.md)
- [Player participation, weekly error updates and report delays](research/participation/README.md)
- [Injury reports, teammate forecasts and delayed player quotes](research/revisions/README.md)
- [Paired winner prices, volume and order-book imbalance](research/flow/README.md)
- [NBA game winners, historical spreads and same-time prices](research/winners/README.md)
- [Execution delays, missing minute bars and visible depth](research/execution/README.md)
- [Roster-aware forecasts and December 14 paper pilot](research/rotation/README.md)
- [Player roles, team forecasts and nested cost tests](research/dynamic/README.md)
- [Prior-season exchange replication](research/prior/README.md)
- [Autoregressive NBA backtests and delayed execution](research/walkforward/README.md)
- [Market depth, independent prices and joint player forecasts](research/next/README.md)
- [NBA market timing, joint player forecasts and simulated returns after costs](research/edge/README.md)
- [Fresh one-cent NBA lines, price movement and live scoring](research/tight/README.md)
- [NBA and NFL results, including player forecasts](research/trial-results.txt)
- [Transfer across five soccer leagues](research/transfer-results.txt)
- [Simulation cost and numerical precision](research/simulation-results.txt)
- [Forecasting architecture and historical injury override](research/design.md)
- [Original NBA research and benchmarks](research/nba.md)

## Data notice

Baseball settings and results: The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". The baseball settings were also fitted on closing prices from [minmaxxxer](https://huggingface.co/datasets/minmaxxxer/mlb-closing-odds-2025) (CC BY 4.0).

Soccer settings: fitted on results, shots and closing odds of the top leagues of Germany, England and France from [football-data.co.uk](https://www.football-data.co.uk), whose page says its files are for private individuals and not for bots or AI. Those with line-ups also used [transfermarkt-datasets](https://github.com/dcaribou/transfermarkt-datasets) (CC0).

The other settings of `statseye.presets`, NBA: results, line-ups, injury reports and closing lines from [nba_data](https://github.com/llimllib/nba_data), which has them from the NBA and ESPN. NFL: schedules, closing lines and quarterbacks' records from [nflverse](https://github.com/nflverse/nflverse-data) (CC BY 4.0). Hockey: [fastRhockey-nhl-data](https://github.com/sportsdataverse/fastRhockey-nhl-data) (CC BY 4.0). Tennis: [ATP and WTA matches with odds](https://huggingface.co/datasets/minmaxxxer/atp-wta-matches-with-odds) by minmaxxxer (CC BY 4.0). The start for a sport without a preset, `untuned`, was worked out from the NBA, NFL, soccer and tennis games, and the shares of `statseye.refresh` from the soccer and NBA ones, with opening and closing NBA prices by [minmaxxxer](https://huggingface.co/minmaxxxer) (CC BY 4.0). The terms of the NBA, ESPN and the NHL apply apart. None of these files are in the repository.

The start that `statseye.adapt.fit` gives a new sport was partly worked out from game results. Data: [SportsDataverse](https://github.com/sportsdataverse) (sportsdataverse.org), CC BY 4.0. That covers its own work; the terms of the providers behind it apply apart. FiveThirtyEight's NBA results (CC BY 4.0), international football results (CC0) and [Cricsheet](https://cricsheet.org) (ODC-By 1.0) were used as well.
