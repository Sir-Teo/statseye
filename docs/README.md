# Guides

[StatsEye](../README.md) · [Studies](../research/README.md) · [Decisions](../research/decisions.md)

## Start here

Any sport, from a file of scores.

- [StatsEye in a browser](gui.md): drop a file on a page
- [One strength filter for any sport](skill.md): who wins, by how much and how much is scored, and the columns a file can have
- [Your own league, as a season to explore](own.md): what moved a chance, what if, any earlier day, and its rules for level sides
- [Races, and any contest of many](race.md)

## The season application

`python -m statseye.engine.season app`, for the NBA or for your own league.

- [Every page as one application](application.md): every page behind one selection
- [Seasons](seasons.md): how a season is played out to seeds, brackets and a title
- [Every horizon from one place](horizons.md): the next game, the week, the season
- [Where a season ends](final.md): the final table
- [Tomorrow: one edition for one day](tomorrow.md)
- [Before each game](slate.md)
- [What moved, why, and what matters next](insight.md): why a chance moved, and which game matters next
- [What it would take](takes.md): what a side needs
- [Held together](together.md): questions about several things at once
- [One place to ask](centre.md): eight questions from one place
- [Questions in words](ask.md)
- [What you believe, worked back from](beliefs.md): give your own chances and see what follows
- [Two people, one chance](between.md): where two people differ
- [Everything predicted, and what follows from it](predictions.md)
- [A workspace for scenarios](workspace.md): scenarios kept and compared
- [Several changes at once](studio.md)
- [A season on one page](chronicle.md): a whole season, day by day
- [A night on one page](dashboard.md): a whole night of games
- [Several sports on one page](explorer.md)
- [Who played, and with whom](people.md)
- [Players beside the seasons](players.md)
- [What surrounds a game, and what players have done](context.md)
- [Starting cold](startup.md): how fast it opens

## Predict, and be held to it

Say what you expect before you are told.

- [One place to predict from](predict.md)
- [A season gone by, from a day in it](travel.md): live through a past season from any day in it
- [Predict, and again a week on](weekon.md)
- [A question without a name](blind.md)
- [A few predictions each week, and what came of them](challenges.md)
- [Several people on one round](party.md): several people on one round
- [A result that went another way, and the season with it](otherwise.md)
- [How you have done so far](record.md)
- [How your judgment is changing](develop.md)
- [Which records to predict from](sources.md): which records it takes
- [Which seasons gone by are here](coverage.md): which past seasons are here
- [Trying it with people](pilot-two-people.md): a plan for trying it with people

## How good it is

What was counted, and what it does not show.

- [Which questions it answers reliably](trust.md)
- [How far ahead it sees](reach.md)
- [Whole seasons, over and over](replays.md): every kind of prediction, over whole seasons
- [The same questions of every sport](yardstick.md)
- [Can the grading fail](benchmark.md): whether the grading can fail
- [Check the whole engine](evaluation.md)
- [Research held to an order](study.md): studies held to an order
- [Rehearse a season evaluation offline](season-rehearsal.md): the scoring of a season, rehearsed on invented teams
- [Strengths that are not sure, and that move (v3.0, in development)](dynamics.md): strengths that are not sure and that move: the plan
- [Strengths that move: what past seasons show (development)](dynamics-development.md): and what past seasons showed

## The engine, from code

For programs of your own.

- [One interface for every forecast](unified.md): one interface for every forecast: questions, scenarios, replay and scorecard
- [Data and historical replay](engine.md): data, time and replay, and adding a feed or sport
- [From event history to an NBA forecast](forecast.md): NBA games and players, with injury scenarios
- [A shared forecast clock for games and player stats](online.md): one forecast clock for games and players
- [From the next action to the champion](trajectories.md)
- [Possessions, drives, sequences and service games](units.md)

## Kept running

Live games and services.

- [Prospective collection and evaluation](live.md): the NBA collector and its evaluation
- [Live nights](nights.md)
- [A projection kept up to date](timeline.md)
- [A projector left running](service.md)
- [Kept current](current.md): the pages kept current
- [Issued on schedule](issue.md): editions issued on schedule
- [What was published](published.md)
- [What was said, and when](history.md)
- [What a watch delivered](nightly.md)
- [The recorded service, as it stood](recorded.md)
- [A rehearsal with trouble](rehearsal.md): fifteen games at once with everything going wrong
- [Every sport, the same way](reliability.md): every sport run the same way
- [Recovering live data](recovery.md): getting live data back

## Building blocks

Small modules, each usable alone. Most need the `fit` extra.

- [Integer score margins](margins.md)
- [Joint probability forecasts](joint.md)
- [Exact distributions and simulations of linked counts](counts.md)
- [From a total to its contributors](sums.md)
- [Forecasting related outcomes](events.md)
- [Inferring relationships between binary forecasts](dependence.md)
- [One distribution for overlapping predictions](evidence.md)
- [Combining forecasts for related outcomes](reconcile.md)
- [Using related forecasts when a market is missing](conditioning.md)
- [Partial pooling with delayed feedback](sharing.md)
- [Testing transfer across sports](transfer.md)
- [Correcting an ordered probability forecast](calibration.md)
- [How uncertain is a point forecast?](uncertainty.md)
- [Learning from delayed forecast errors](residual.md)
- [Updating a binary forecast with new evidence](odds-update.md)
- [Comparing forecasts as results arrive](sequence.md)
- [Historical rates when data arrives late](memory.md)
- [Training on multiple snapshots from each event](checkpoints.md)
- [Forecasting the rest of a game](finish.md)
- [Forecast a count during play](remainder.md)
- [Serve a frozen count model on CPU](count-forest.md)
- [Separate the number of chances from the pattern of successes](count-tilt.md)
- [Predict chances and successes together](chances.md)
- [Forecasting successive events and workload](stages.md)
- [Replaying a stream at a decision time](feedclock.md)
- [Pregame roster probabilities](roster.md)
- [Adjusting forecasts when a player becomes unavailable](allocation.md)
- [Change a player's remaining workload](exposure.md)
- [Forecasting with teammates](peers.md)
- [Forecasting lineup changes and variable choices](substitutions.md)
- [Link forecasts for two competitors](opponents.md)
- [Paired forecasts and NBA injury scenarios](paths.md)
- [Forecast a later consensus price offline](consensus.md)
- [Threshold forecasts in a stream](ladder.md)
- [Measuring a price change](discovery.md)
- [Measuring displayed capacity](depth.md)
- [Paper execution at delayed observations](execution.md)
- [Forecasting an outcome when the observation can be missing](observation.md)

## About the project

- [The project site](site.md)
- [StatsEye implementation brief through v3.0.0](season-simulation-roadmap.md): the brief the season engine was first built to

## What the engine can do, at more length

### Games, actions and histories

- **Other sports.** The same interface replays the NFL and tennis baselines, and an [event grammar](unified.md#describe-a-game-as-actions) rebuilds NBA and NFL scores from play-by-play. The [cross-sport forecasting guide](online.md) has the rating baseline.
- **From a ledger of actions** the engine derives the state, teaches the in-play tables and forecasts with `game.forecast(as_of=timestamp)`. `engine.audit` reports which stored games break the rules, stop early or rebuild to the wrong score before a model learns from them. `engine.coverage` counts what can be forecast and graded.
- **Past games.** `engine.history` describes them (lead changes, runs, comebacks, time in the lead) with the same code for basketball and American football. [Questions about those games](unified.md#ask-questions-of-the-past), such as `past.where(lead("4Q 02:00").between(-5, -1)).describe(win_rate)`, return each figure with its sample size, missing count and interval, and a definition that asks it again.
- **Only possible scores.** Every forecast holds [only the final scores the sport's rules allow](unified.md#only-outcomes-the-rules-allow), whatever the model.
- **[Tennis](unified.md#a-sport-without-a-clock-tennis)**, with no clock and scoring in points, games and sets, goes through the same actions, reducers, history and forecasts, and its rules [read a public archive of professional matches](unified.md#real-matches) as a second, separate reader does.
- **[Soccer](unified.md#soccer-added-time-extra-time-and-kicks-from-the-mark)** has rules of its own for added time, extra time, kicks from the mark and sendings off, and they rebuild 1,940 of 1,941 real matches of a public event data set to the recorded score.
- **[Lineups](unified.md#who-was-on-the-floor)** follow a game's substitutions from its starters to give each player's time on the floor and the score meanwhile, list every place the play list contradicts itself, and agree with published box scores on real games.
- **[Trajectories](trajectories.md)** play a game out action by action. `python examples/possession_to_title.py` follows one possession to the champion and back, with no data.

### Sources, names and live collection

- An [offline intake](unified.md#take-snapshots-of-a-source) reconciles successive snapshots of a source's play list into insertions, corrections, moves and withdrawals in a ledger of its own, keeping each snapshot's recorded receipt time.
- An [identity registry](unified.md#who-is-who-across-sources) keeps each source's names for players, teams, competitions and games, and the judgments that say which are one, so two sources' accounts of a season read as one history at any past cutoff.
- From that, [`merged.of(team_or_player)`](unified.md#one-participants-side-of-the-games) turns every game to face one participant, so a single question covers their home and away games and follows a player through a trade.
- A [follower](unified.md#follow-a-live-source) polls a live source, keeps every answer and takes it with the time it arrived, in a ledger apart from the collectors.
- The first game followed while it was played gave a [report on its collection](unified.md#how-a-game-was-collected): half its plays arrived more than 43.5 seconds after the source's own time for them, and the source's scoreboard disagreed with its play list at 54 of 210 answers. Each moment of play is now classed by how the feed came to show it, and a score can be kept to the forecasts that could have been made in time.

### Whole seasons

- **[One application](application.md)** has all of it behind one selection, from a title chance back to a possession and on to another season (`python -m statseye.engine.season app`).
- **[Seasons](seasons.md)** go from a frozen schedule to seeds, brackets and title chances by each competition's own rules.
- **Pages:** [a whole night](dashboard.md) of simultaneous games, [a whole season](chronicle.md) day by day, [four sports](explorer.md) asked the same questions, and [who played](people.md), with whom and who was missing.
- **What if:** [a workspace](workspace.md) keeps and compares scenarios, [several things can be different at once](studio.md), each taken apart from the others, and [questions in words](ask.md) are answered by the same code.
- **As it goes on:** [a timeline](timeline.md) keeps a projection up to date as actions and corrections arrive, [a service](service.md) keeps projecting and recovers from crashes, and [a rehearsal](rehearsal.md) puts it through fifteen games at once with everything going wrong.

### Predict, and be held to it

- **[Predict](predict.md)** brings upcoming games, season projections and historical challenges together. It takes your own chance of a game that is on, the next ones, a whole season or a season gone by before it tells the forecast.
- [A season gone by](travel.md) can be lived through from any day in it, with one's own predictions and nothing told before its time, and [a question without a name](blind.md) is dealt from one and told a thing at a time.
- [Whole seasons](replays.md) are replayed to hold every kind of prediction to what came, [how far ahead it sees](reach.md) is counted from them, season by season, and [which questions it answers reliably](trust.md) is told beside every answer.
- [Studies](study.md) are held to an order, and [one command](evaluation.md) checks the machinery from end to end.
- [Rehearse a season evaluation](season-rehearsal.md) runs the paired scoring procedure offline with four invented teams.

### Live NBA trials

The [three-way live trial](../research/race/README.md) runs separately from the collector. In the configured workspace, use `.data/arena-env/bin/python -m research.race.board --watch` to compare the independent, market-informed and outage-trained forecasts with the current prices. The board also shows the route chosen from source health and the latest paired scores.

The [prospective service](live.md) collects injuries, lineups, game prices, two-sided player thresholds and final box scores. Inspect the current player comparisons with `python -m statseye.live props`. It records forecasts before tipoff and scores them at fixed lead times. In the configured workspace, run `python -m statseye.live games` to see the current slate or `python -m statseye.live grade` to inspect the results. The live worker needs a frozen archive, identity catalog and trained model.

### What it is made of

- The core uses Python and SQLite. DuckDB reads NBA archives and NumPy fits compact models. The saved pregame model uses only the standard library for inference. The halftime models use NumPy.
- The generic engine works with `python -m pip install .`, without any other package.
- The [engine guide](engine.md) has custom feeds, replay rules, reproducibility, backup and test commands.
