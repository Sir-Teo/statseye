# Research

Every study behind StatsEye, by what it is about. Most have a plan written before the results, and those that failed are kept.

[One strength filter](../docs/skill.md) for any sport beat the earlier cross-sport model on held-out NBA, NFL, soccer and tennis games, and stayed behind the closing price in all four. Given past scores alone, it [finds its own settings](../docs/skill.md#let-a-sport-find-its-own-settings): in five sports it had not met, it beat its start in all five, mostly from a few hundred games. It can start from 20 games and [goes on learning the sport](../docs/skill.md#let-a-sport-find-its-own-settings) as results come. [Say who starts and what they did before](../docs/skill.md#let-a-sport-find-its-own-settings), and it learns what that is worth, in any sport, [from other competitions too](../docs/skill.md#let-a-sport-find-its-own-settings). [Races and other contests of many](../docs/race.md) go by the same idea: on alpine skiing, stock cars and horse racing, none met before, it beat an Elo tuned on the same races. See the [results and their limits](climb/README.md).

[Current decisions and two live questions](decisions.md) · [Study inventory](inventory.json) · [Recovery](../docs/recovery.md) · December 14, 2026

Run `uv run --locked pytest -q` to collect the engine and research tests together. The [experiment guide](decisions.md#6-reproduce-and-audit) includes setup and verification commands.

## Any sport from a file of scores

- [Blend is frozen: v7 against v56 on games not yet played](freeze/README.md)
- [Scoring forecasts saved before play](rounds/README.md)
- [A separate check for first appearances](entrants/README.md)
- [Adaptive league forecasts with short histories, new teams and changing strengths](adaptive/README.md) · [Guide](../docs/gui.md#adaptive-league)
- [Combining Quick and Adaptive across 213 league-seasons](league_blend/README.md) · [Evaluation plan](league_blend/plan.md)
- [Who wins from the score at half-time, tested once on 1,780 soccer games](live/README.md) · [Plan](live/plan.md) · [Other minutes and sports](live/wider.md)
- [European cups told with the clubs' own leagues, tested once on 1,229 games](europe/README.md) · [Plan](europe/plan.md)
- [The German Cup told with the clubs' leagues, tested once on 252 games](pokal/README.md) · [Plan](pokal/plan.md)
- [The German leagues told together, no gain](pyramid/README.md)
- [The play-offs of the NFL: places are told well, the Super Bowl is not](playoffs/README.md)
- [More seasons: a better forecast of soccer leagues, no gain in the NFL](history/README.md)
- [A better start for leagues with few results, tested once on 100 unseen league-seasons](small/README.md) · [Plan](small/plan.md)
- [Testing the odds for competitors with no earlier appearances](first_starts/README.md)
- [Testing forecast confidence on matches and fields](confidence/README.md)
- [The strength filter, from its first test to its limits](climb/README.md) · [What was tried since for more accuracy, and did not hold](better/log.md)
- [Naming who played](who/log.md) · [Guide](../docs/skill.md)
- [Seasons of one's own file, held to 93 real ones](owned/README.md) · [Guide](../docs/own.md)
- [Goals scored as a rule for level sides](scored/README.md)
- [Season ranges with a doubt about the strengths](doubted/README.md) · [Ranges, and strength while a game is on](ranges/README.md)

## Games, scores and margins

- [NBA game winners, historical spreads and same-time prices](winners/README.md)
- [Cross-sport walk-forward models, player distributions and one-cent quotes](universal/README.md)
- [Rank calibration across game margins, NBA props and 22 soccer divisions](calibration/README.md) · [Calibration API](../docs/calibration.md)
- [Integer score margins across NBA, NFL and soccer](margins/README.md) · [CPU fitting and forecast API](../docs/margins.md)
- [Joint NBA and NFL scores, overtime and paired player props](joint/README.md) · [Joint probability APIs](../docs/joint.md)
- [Partial pooling and safe extrapolation](../docs/sharing.md) · [NBA, NFL and NHL totals and later dates](sharing/README.md)
- [Reconciling overlapping forecasts](../docs/evidence.md) · [NBA game and player prices, soccer scores and draws](teammates/README.md)
- [Autoregressive NBA backtests and delayed execution](walkforward/README.md)
- [Cross-sport replay and forecast attribution](../docs/transfer.md) · [NBA, NFL and NHL results](crossclock/README.md)
- [Transfer across five soccer leagues](transfer-results.txt)

## Players, line-ups and injuries

- [Try the NBA Minutes lab](workload/scenario.html) · [Changing workload](../docs/exposure.md) · [Two-season tests](workload/README.md)
- [Lineup changes and variable choices](../docs/substitutions.md) · [NBA replacements, shot attempts and the first substitution](replacements/README.md)
- [Teammate workloads and injury scenarios](../docs/peers.md) · [NBA player, game and market tests and NFL snap forecasts](ripple/README.md)
- [Paired forecasts and NBA injury scenarios](../docs/paths.md) · [NBA simulations and joint forecasts across three sports](paths/README.md)
- [Updating player availability forecasts](../docs/odds-update.md) · [Injury-feed outages and market listings](availability/README.md)
- [NBA starter forecasts, receipt audit and paper comparison](starters/README.md) · [Roster probabilities and injury scenarios](../docs/roster.md)
- [Adjusting player workloads](../docs/allocation.md) · [NBA availability and NFL snap forecasts](allocation/README.md)
- [Learning from delayed player statistics](../docs/memory.md) · [NBA player roles and NFL snap forecasts](memory/README.md)
- [Opponent matchups, player roles and the paired forecast trial](matchups/README.md)
- [Updating from the latest player, team and opponent forecast errors](feedback/README.md)
- [Possession ratings, opponent rotations and a prospective player comparison](possessions/README.md)
- [Expected rotations, game winners and price movement after availability changes](impact/README.md)
- [Minutes uncertainty and player prop calibration across 22 weeks](dispersion/README.md)
- [Starting lineups, substitution history and the 15-minute paper trial](stints/README.md)
- [Teammate absences, shot attempts and player roles](redistribution/README.md)
- [Live participation trial and sensitivity to repeated injury reports](receipt/README.md)
- [Player participation, weekly error updates and report delays](participation/README.md)
- [Injury reports, teammate forecasts and delayed player quotes](revisions/README.md)
- [Roster-aware forecasts and December 14 paper pilot](rotation/README.md)
- [Player roles, team forecasts and nested cost tests](dynamic/README.md)
- [Player distributions, outages and matched exchange prices](frontier/README.md)
- [Starting lineup trial](lineup-report.md)
- [Architecture comparison and late injury tests](arena/README.md)

## While a game is on

- [The live comparison: independent, market-informed and outage-trained forecasts](race/README.md) · [Its rules](race/plan.md)
- [Third-quarter updates and hidden thresholds](restart/README.md)
- [Updating counts during play](../docs/remainder.md) · [NBA and NFL halftime tests](intermission/README.md) · [Explore NBA player forecasts](intermission/explorer.html)
- [Serving count models on CPU](../docs/count-forest.md) · [Live halftime trial](halftime/README.md) · [Prior-season replication](replication/README.md) · [Individual trade checks](halftape/README.md)
- [Forecasting the rest of a game](../docs/finish.md) · [NBA final minutes, overtime and soccer halftime tests](endgame/README.md)
- [Training on uneven game snapshots](../docs/checkpoints.md) · [NFL and college football transfer](field/README.md) · [Fourth-quarter scenario tool](field/scenario.html)
- [Replaying ordered updates across sports](../docs/feedclock.md) · [In-game NBA forecasts, feed delays and market tests](realtime/README.md)
- [Forecast attempts and successes in any sport](../docs/chances.md) · [NBA, NFL, soccer and tennis results](conversion/README.md)
- [Forecast successive events and workload](../docs/stages.md) · [Market behavior and conversion tests across five sports](stages/README.md)

## Counts, and outcomes that hang together

- [Consistent count forecasts and simulations](../docs/counts.md) · [NBA joint box scores and prospective test](coherent/README.md)
- [Allocating totals across players or periods](../docs/sums.md) · [NBA injury scenarios and soccer goals by half](teamplay/README.md)
- [Forecasting missing statistics](../docs/conditioning.md) · [NBA player totals and team scores across three sports](conditional/README.md)
- [Calibrate opportunity counts and vary success dispersion](../docs/count-tilt.md) · [Cross-sport backtests and NBA prices](pairs/README.md)
- [Link forecasts for opponents and teammates](../docs/opponents.md) · [Four-sport tests and historical replication](opponents/README.md)
- [Reconcile related forecasts and measure costs](../docs/reconcile.md) · [16-division replication and NBA execution tests](reconcile/README.md)
- [Actual NBA combination trades and local receipt audit](combinations/README.md) · [Learning dependence between outcomes](../docs/dependence.md)
- [Whole-player NBA outcomes, price movement and settlement replay](linked/README.md) · [Related outcomes and threshold API](../docs/events.md)
- [Forecast uncertainty and NBA execution tests](uncertainty/README.md) · [Online error model](../docs/uncertainty.md)

## Prices, delays and trading on paper

- [Forward comparison of game prices, score distributions and player points](courtside/README.md) · [Live protocol](courtside/pilot.md)
- [Pricing across providers, 17 held-out soccer divisions and NBA prop tests](trust/README.md) · [Offline price forecast](../docs/consensus.md)
- [NBA, soccer and tennis price forecasts and execution tests](signals/README.md) · [Delayed residual replay](../docs/residual.md)
- [Price movements across soccer, tennis and NBA, with a recorded soccer trial](fixtures/README.md)
- [NBA spread price discovery, player transfer and live paper test](bridge/README.md) · [Streaming threshold and blend API](../docs/ladder.md)
- [Paired winner prices, volume and order-book imbalance](flow/README.md)
- [Measure price changes after spreads and fees](../docs/discovery.md) · [NBA halftime replay and live paper trial](discovery/README.md)
- [Read displayed order-book depth](../docs/depth.md) · [Forecast delays and quantity checks](capacity/README.md)
- [Delayed paper execution](../docs/execution.md) · [Late reports and NBA player contract replay](lateprops/README.md)
- [Coverage and price forecasts](../docs/observation.md) · [Local quote validation and forward test](retention/README.md)
- [Comparing forecasts with delayed results](../docs/sequence.md) · [NBA price, queue and coverage experiments](liquidity/README.md) · [Five-minute live price trial](price_trial/README.md)
- [Passive orders, trade records, exit costs and queue depth](passive/README.md)
- [Missing quotes, visible quantity and paired pregame measurements](visibility/README.md)
- [Execution delays, missing minute bars and visible depth](execution/README.md)
- [Prior-season exchange replication](prior/README.md)
- [Market depth, independent prices and joint player forecasts](next/README.md)
- [NBA market timing, joint player forecasts and simulated returns after costs](edge/README.md)
- [Fresh one-cent NBA lines, price movement and live scoring](tight/README.md)

## First results, and how it is built

- [NBA and NFL results, including player forecasts](trial-results.txt)
- [Simulation cost and numerical precision](simulation-results.txt)
- [Forecasting architecture and historical injury override](design.md)
- [Original NBA research and benchmarks](nba.md)
