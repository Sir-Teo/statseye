# StatsEye

StatsEye replays sports data as it became available and forecasts NBA outcomes, player appearances, minutes and box scores. It runs locally on CPU. The core uses Python and SQLite. DuckDB reads NBA archives and NumPy fits compact models. Inference with a saved model uses only the standard library.

[Live collector and evaluation](docs/live.md) · [Player distributions, outages and matched exchange prices](research/frontier/README.md) · [Starting lineup trial](research/lineup-report.md) · [Architecture comparison and late injury tests](research/arena/README.md) · [Forecast and injury scenarios](docs/forecast.md) · [Backtest and market results](research/engine.md) · [Data and replay contract](docs/engine.md)

## Start with the NBA

Use Python 3.11 or newer. From a fresh checkout, run `uv sync --locked --extra nba --extra fit --extra live` for the development environment. Alternatively, create and activate a virtual environment and run `python -m pip install '.[nba,fit]'` for the CLI. The generic engine also works with `python -m pip install .`.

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
```

In this synthetic match, a fitness update published at 12:29 arrives at 12:31 UTC. The 12:30 snapshot still says `uncertain` and the 12:55 snapshot says `cleared`.

Read the [engine guide](docs/engine.md) for custom feeds, replay rules, reproducibility, backup and test commands. Run `statseye --help` to list commands.

## Forecasting research

[Read the forecasting experiments and build recommendation](research/decisions.md) · December 13, 2026

The [experiment guide](research/decisions.md#6-reproduce-and-audit) includes setup and verification commands.

- [NBA market timing, joint player forecasts and simulated returns after costs](research/edge/README.md)
- [Fresh one-cent NBA lines, price movement and live scoring](research/tight/README.md)
- [NBA and NFL results, including player forecasts](research/trial-results.txt)
- [Transfer across five soccer leagues](research/transfer-results.txt)
- [Simulation cost and numerical precision](research/simulation-results.txt)
- [Forecasting architecture and historical injury override](research/design.md)
- [Original NBA research and benchmarks](research/nba.md)
