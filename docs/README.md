# Guides

[Home](../README.md) · [Research](../research/README.md) · [Design decisions](../research/decisions.md)

## Start here

Open [StatsEye in your browser](gui.md) with `statseye gui`. Choose **A league** to explore a match or **Half a season** for the title race. The [first-match example](../examples/first-match.csv) shows how to enter a new team with no results.

| I want to… | Guide |
|---|---|
| Prepare a CSV | [Two sides](gui.md#scoring-a-match) · [A field of competitors](gui.md#scoring-a-field) |
| Estimate the next result | [Match forecasts](skill.md) · [Races and rankings](race.md) |
| Forecast with little history | [Adaptive league and Blend](gui.md#adaptive-league) · [Minimum history](gui.md#which-results-count) |
| Save forecasts before play | [Track rounds](gui.md#track-forecasts) · [Score a single forecast file](gui.md#score-saved-forecasts) |
| Check last week’s predictions | [Score a round and prepare the next](gui.md#when-results-come-in) |
| Check the inputs | [Missing race results](gui.md#missing-race-or-event-results) · [Match history and venues](gui.md#match-details) |
| Check probability estimates | [Historical replay](gui.md#check-forecasts) · [Individual games](gui.md#review-individual-forecasts) · [New competitors](gui.md#new-and-returning-names) |
| Explore a season | [Your own league](own.md) · [NBA season explorer](application.md) |

Guides that import `statseye_lab` describe models from past studies. They need a checkout of the repository, as the installed package leaves them out.

## The season application

Start with `python -m statseye.engine.season app`. Choose a season and a date, then explore the games still to play.

- **Standings** · [Season simulations](seasons.md) · [Final table](final.md) · [Playoff paths and requirements](takes.md)
- **Time ranges** · [Forecast horizons](horizons.md) · [Tomorrow](tomorrow.md) · [Pregame slate](slate.md) · [What changed](insight.md)
- **Questions** · [Question browser](centre.md) · [Natural language](ask.md) · [Joint outcomes](together.md) · [Prediction details](predictions.md)
- **Scenarios** · [Saved scenarios](workspace.md) · [Multiple changes](studio.md) · [Personal estimates](beliefs.md) · [Compare opinions](between.md)
- **Season views** · [Season summary](chronicle.md) · [Game night](dashboard.md) · [Multiple sports](explorer.md)
- **Players** · [Teammates](people.md) · [Player forecasts](players.md) · [Game context](context.md)
- **Performance** · [Startup time](startup.md)

## Make and review your own picks

- **Make picks** · [Start predicting](predict.md) · [Revisit a past date](travel.md) · [Weekly picks](weekon.md) · [Hidden names](blind.md)
- **Play together** · [Challenges](challenges.md) · [Group rounds](party.md) · [Two-person pilot](pilot-two-people.md)
- **Review** · [Your record](record.md) · [Progress over time](develop.md) · [Alternate outcomes](otherwise.md)
- **Available games** · [Data sources](sources.md) · [Season coverage](coverage.md)

## Accuracy and reliability

- **League studies** · [0.2.0 results](../research/league_blend/release.md) · [How Blend works](../research/league_blend/README.md) · [First appearances](../research/entrants/README.md) · [Testing before play](../research/rounds/README.md)
- **Comparisons** · [Matches and market prices](../research/climb/README.md) · [Races and rankings](../research/race/README.md)
- **Reliability** · [Which questions to trust](trust.md) · [How far ahead](reach.md) · [Whole-season replays](replays.md) · [Cross-sport comparisons](yardstick.md)
- **Validation** · [Evaluation](evaluation.md) · [Benchmark checks](benchmark.md) · [Study design](study.md) · [Offline rehearsal](season-rehearsal.md)
- **Research in progress** · [Changes in team strength](dynamics.md) · [Development results](dynamics-development.md)

## Python API and simulation

Begin with [the Python interface](unified.md). Run `python examples/engine_tour.py` from the source folder for a working example.

- **Data** · [Historical replay and timing](engine.md) · [Game and player forecasts](forecast.md) · [Shared forecast clock](online.md)
- **Simulation** · [From individual actions to titles](trajectories.md) · [Possessions, drives and service games](units.md)

## Operations

<details>
<summary>Live collection, publishing and recovery</summary>

- [Live NBA collection](live.md) · [Game nights](nights.md) · [Projection timeline](timeline.md) · [Background service](service.md)
- [Current views](current.md) · [Scheduled editions](issue.md) · [Published forecasts](published.md) · [Forecast history](history.md)
- [Nightly checks](nightly.md) · [Service recordings](recorded.md) · [Failure rehearsal](rehearsal.md) · [Reliability](reliability.md) · [Recovery](recovery.md)

</details>

## Model reference

<details>
<summary>Model and evaluation reference</summary>

Most of these modules need the `fit` extra.

- **Distributions** · [Margins](margins.md) · [Joint forecasts](joint.md) · [Linked counts](counts.md) · [Contributors](sums.md) · [Related events](events.md) · [Dependence](dependence.md)
- **Combining evidence** · [Overlapping forecasts](evidence.md) · [Reconciliation](reconcile.md) · [Missing markets](conditioning.md) · [Partial pooling](sharing.md) · [Transfer](transfer.md)
- **Evaluation** · [Calibration](calibration.md) · [Uncertainty](uncertainty.md) · [Delayed errors](residual.md) · [Odds updates](odds-update.md) · [Sequential comparisons](sequence.md) · [Historical rates](memory.md)
- **In-game forecasts** · [Snapshots](checkpoints.md) · [Game finishes](finish.md) · [Remaining counts](remainder.md) · [CPU inference](count-forest.md) · [Success rates](count-tilt.md) · [Opportunities](chances.md) · [Workload](stages.md) · [Decision timing](feedclock.md)
- **Players** · [Rosters](roster.md) · [Injury adjustments](allocation.md) · [Exposure](exposure.md) · [Teammates](peers.md) · [Substitutions](substitutions.md) · [Opponents](opponents.md) · [Paired scenarios](paths.md)
- **Market studies** · [Consensus](consensus.md) · [Thresholds](ladder.md) · [Price changes](discovery.md) · [Depth](depth.md) · [Paper execution](execution.md) · [Missing outcomes](observation.md)

</details>

## About the project

[Project website](site.md) · [Original season simulator brief](season-simulation-roadmap.md)
