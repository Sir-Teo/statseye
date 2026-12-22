# Prospective collection and evaluation

StatsEye runs the NBA collector in one local process. It samples public feeds, archives the exact response bytes, updates a recorded ledger, generates pregame forecasts and grades them after final box scores arrive. The historical experiment and the live ledger are separate.

[Snapshot and recovery procedure](recovery.md) · [Current evidence and review criteria](../research/decisions.md)

## Check the running collector

Run these commands from the repository root. The macOS worker uses the frozen control, minutes challenger and separate lineup trial in this workspace.

```sh
source .venv/bin/activate
python examples/live_service.py status
python -m statseye.live status
python -m statseye.live games
python -m statseye.live props
python examples/prop_snapshot.py > .data/live/prop-snapshot.md
python -m statseye.live history --event 0022600349
python -m statseye.live grade
python -m statseye.live audit --shadow .data/arena/minutes-2027.json --trial .data/arena/starter-2027.json
```

- Check that the worker is running and that the UTC `finished` time advances each minute. An old success can remain on disk after a process stops. `errors` covers the latest cycle. Inspect the daily polling logs for earlier failures and skipped feeds. Empty `forecasts` means the cycle wrote no new forecast.
- `games` lists upcoming games with the latest generated time, probabilities and candidate count. Participants are ordered home then away. `history` prints an event's changes as JSON lines. It hides uninterrupted same-price renewals. Each full forecast includes player estimates, model identifiers, feature and state identifiers, quote revisions, cutoff, snapshot ID and input watermark.
- `grade` computes the current comparison at 90, 30 and 5 minutes. The service also refreshes `.data/live/evaluation.json` about every ten minutes. Zero graded games means no scored evidence yet.
- `audit` replays the frozen history and recorded inputs for each stored forecast from the selected model. Add `--event GAME_ID` to audit a single game. The check fails on mismatched input hashes, state, price snapshots, timing or predictions. Preserve the exact training artifacts and archive vintage.

The launcher manages one macOS user agent. The commands below start and stop the current worker. Startup on subsequent logins is controlled separately with `enable-login` and `disable-login`. The configured workspace has login startup enabled through `~/Library/LaunchAgents/local.statseye.nba.plist`. To turn collection off completely, disable login startup before stopping the worker. The helper only removes a matching configuration. Disable it before changing the checkout location or launcher configuration.

The agent restarts on abnormal exit. It cannot collect during sleep, logout, power loss or a network outage. After a reboot it starts when this user logs in. The collector exits from July 1 UTC of the target season's end year. Remove the login item once the season ends. No remote host is provisioned.

```sh
# Turn off
python examples/live_service.py disable-login
python examples/live_service.py stop

# Turn on
python examples/live_service.py start
python examples/live_service.py enable-login
```

For a foreground POSIX process, use `python -m statseye.live run --exchange --shadow .data/arena/minutes-2027.json --trial .data/arena/starter-2027.json` and stop with Ctrl-C. Use `once` instead of `run` for one cycle. A file lock guards a single collector per root. A failed one-shot poll returns a nonzero status. For a durable deployment run the foreground command under a service manager on an always-on host.

## Inputs and resolution

| Data | Source and cadence | Interpretation |
|---|---|---|
| Schedules and game markets | [ESPN NBA scoreboard](https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard?dates=20261213), Eastern date, nominal 60 seconds today and 5 minutes yesterday | Regular season. Provider 100 home and away moneyline, home spread and game total, with prices on both sides. |
| Availability | [NBA injury reports](https://www.nba.com/players/injury-report), quarter-hour [PDF](https://ak-static.cms.nba.com/referee/injury/Injury-Report_2026-12-13_09_45AM.pdf) slots | The embedded publication time must match the Eastern slot. Pending teams and unresolved player names remain visible. An absent name is unknown. The original PDF retains the reasons. |
| Starters and rosters | [NBA daily lineups](https://www.nba.com/players/todays-lineups), [daily JSON](https://stats.nba.com/js/data/leaders/00_daily_lineups_20261213.json) each cycle with upcoming games | Preserve player IDs, expected or confirmed status, roster status and position separately by team. A confirmed roster can include bench and inactive players. |
| Labels and prior prices | [ESPN final summaries](https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event=401910097) after a final status, hourly rechecks for two days from tip | Check event, participants, scoring arithmetic and team totals. Minutes are ESPN whole minutes. Unknown identities or incomplete box scores block that result. Postgame price archives are history for later games only. |
| Player thresholds | [Kalshi public markets API](https://docs.kalshi.com/api-reference/market/get-markets) every two minutes while games are upcoming | Five unprotected full-game series for points, rebounds, assists, made threes and combined points, rebounds and assists. Read-only public data. |

These endpoints are best-effort public sources. They can change, lag or omit updates. Only observed states are captured. A change that reverses between polls may go unseen. A successful response does not guarantee complete provider coverage. The worker retries on later cycles, logs failures and retains the last accepted reports. Review their timestamps. A long outage may require separate recovery of missing finals. The worker does not fabricate historical receipts.

The lineup adapter validates both teams together. The live service quarantines malformed or duplicate games with a row number, ID when available and error in the poll log. Other valid games can still publish. Before 06:00 Eastern, a 403 or 404 for a lineup file that has not yet appeared in the process is logged as awaiting publication. Retry within 15 minutes or at 06:00, whichever comes first. Access errors after publication or outside that window remain visible.

The scoreboard's current `close` fields are samples as displayed. For these quotes `published_at` is the HTTP response date, **not a sportsbook timestamp**. The collector separately records local receipt and processing time, rejects future or overly old JSON responses and expires prices at the earlier of tip and 150 seconds from the response date. Incomplete or removed offers on a returned event withdraw the slot. No market quote is guaranteed executable. This feed has no live player prop prices.

**A displayed game price can be about 15 minutes old.** From December 13 to 20, 2026, no moneyline changed twice within 14 minutes, though it was polled every minute and each response carried a fresh date. The expiry above does not catch this. Do not time a market's reaction with these prices, and expect a comparison with them to flatter a forecast. See [W631](../research/climb/README.md#is-an-injury-report-already-in-the-price-w631).

When ESPN lists an unused reserve with a dash for minutes and a false did-not-play flag, the adapter requires an explicit coach's decision, a nonstarter flag and zero values for every remaining statistic, including shot attempts. Ambiguous rows still reject the final and trigger a retry. The next successful observation supplies the receipt time. Earlier forecasts remain unchanged.

### Player thresholds

`--exchange` fetches the five series sequentially with paced request starts. A 429 stops the sweep and defers the next attempt according to Retry-After or the fallback cooldown. Each completed series replaces the corresponding `player_book` per game, including an empty book if all returned offers are ineligible. A failed series retains its last receipt until expiry. Each compressed raw page has its own hash, response and receipt timestamps. Cached market status in `status.json` describes the last request for each series. Check the receipt ages and the `seconds_since_previous_poll` field for gaps.

The adapter requires the scheduled date, ordered team codes, player identity, binary contract type, strike and displayed threshold to agree. For example, 20+ points corresponds to over 19.5. Two-sided asks must lie strictly between zero and one, with at least one contract displayed on both sides and no crossed prices. Future metadata, unresolved identities, protected contracts and unsupported shapes are excluded. A page over 90 seconds old is rejected. Books expire 210 seconds after the oldest response date or at tip, whichever comes first. Response dates approximate observation times. The API metadata update field does not give an exact order-book tick timestamp.

`props` returns unexpired modeled lines from the latest forecast. Add `--event GAME_ID` for one game. The named Markdown export is a static snapshot. Both select one threshold per player and stat with the normalized Yes ask closest to 0.5, breaking ties by smaller combined ask, lower line and ticker. The full set remains in the ledger. Each projection uses the frozen count distribution conditional on playing. The exchange reference equals the Yes ask divided by the sum of Yes and No asks. It does not adjust for fees or predict execution.

The `exchange` section of each grade compares paired Brier scores for the selected lines and for every eligible threshold. Thresholds on the same player are correlated. The evaluator checks positive recorded minutes and grades statistical performance only. Contracts can have different payout rules, including fair-price settlement when the player never enters a game. Compare the [example contract terms](https://kalshi.com/markets/kxnbapts/nba-player-points/kxnbapts-26dec10minsac). No trade or account operation occurs.

The optional player prop path accepts recorded `price_quote` facts from another provider. Use the [quote contract](engine.md#timestamped-quotes) with `market=player_total`, a canonical player ID, `pts`, `reb`, `ast`, `fg3m` or `pra`, a line, two decimal prices and an expiry. Publish with a distinct source and stable subject. The forecast computes the over probability conditional on playing and a decisive outcome. Grading excludes pushes and nonparticipants. Provider-specific settlement rules require an adapter.

## Forecast and scoring contract

The NBA predictor warms a team and player state from the historical archive through the configured boundary. It excludes those event IDs from subsequent history. Each new final can update team ratings, recent form and player history. A correction rebuilds the post-boundary history. Training weights remain frozen. The first live run combined 355 current-season archived games with eight newly observed previous-day finals. They cannot receive retrospective forecasts.

The model uses prior games, rest and eligible injury reports. **Current odds and lineup confirmations are recorded for research.** They trigger fresh snapshots but do not enter the frozen game model as new predictive features. The challenger changes appearance and minutes estimates on teams with listed players and uses the baseline otherwise. Both sets of estimates are unconstrained. Conditional box-score means come from the original model. Candidates require recent team history. Players outside that set have no forecast.

A changed report, lineup, price, expiry state or historical state can trigger a new prediction. Same-price game quote renewals alone leave the forecast unchanged. Each refreshed exchange book triggers another snapshot to retain its exact thresholds and acquisition times. A 15-minute refresh bounds ordinary forecast age, with per-minute updates during the three minutes preceding each evaluation target. A decision finishing at or after scheduled start is discarded. A concurrent ledger commit invalidates an in-flight decision. An observed result or trusted started/final schedule permanently closes that event. Predictions cannot become features in subsequent live decision snapshots.

The daily feed sometimes lists a player twice on the same team, once with a starting position and once on the confirmed roster. Matching names and IDs allow these records to be combined. Active roster status alone cannot confirm an expected starter. An inactive listing supersedes the position. Conflicting duplicates still reject the response. Earlier rejected responses remain outside the live ledger.

The [lineup trial](../research/lineup-report.md) records a second model ID during each three-minute evaluation window. It computes its own paired reference and revised minutes from one snapshot. Only a team with five confirmed, position-bearing starters receives an adjustment. Other teams retain the reference. The `lineup_trial` report shows overall and confirmed starter and bench minutes errors. The baseline remains independently reproducible. Audit counts for the trial can be zero before the first window.

The **30-minute** target matches model training. The other two leads are exploratory. For each target use only the last prediction completed in the three minutes ending at that target, with matching event, schedule start, source and model. A late run cannot qualify. The evaluator distinguishes missing predictions, schedules unknown by the cutoff, pending results and graded rows. Cancelled or postponed games are excluded. Changed results can be graded again at a later watermark. Original forecasts remain unchanged.

- Compare win log loss, Brier score and accuracy. The multiclass Brier score is half the sum of the squared errors over all outcomes, equivalent to binary Brier for two sides. Only complete, active, unexpired moneylines with matching outcome names enter paired market comparisons.
- Compare minutes MAE and appearance Brier across both models on identical candidates, including zero minutes. Conditional stat MAE requires positive minutes. Rounding of very short appearances is a limitation. The game spread and total are retained for future models. Their prices are not scored as win probabilities.
- These are prospective measurements. A small sample, especially a set of correlated player props, cannot establish an advantage.

## Setup, storage and recovery

Install with `uv sync --locked --extra nba --extra fit --extra live`. In a new checkout, reproduce the [baseline](../research/engine.md) and optional [challenger](../research/arena/README.md). The session launcher also requires the [lineup artifact](../research/lineup-report.md). Raw data and fitted models are local and excluded from Git. The default archive is `ROOT/archive.sqlite`. For this deployment it is a relative link to the frozen warm-up database. If `--through` is omitted, the collector requires one unambiguous partial import cutoff in the target season’s archive provenance. The directory passed to `--catalog` must contain matching schedule, team_seasons and player_seasons Parquet files for the target year. The catalog maps identities. It supplies no outcomes to the forecast. A matchup must agree on Eastern date and both ordered team IDs. Unknown or rescheduled matchups can require a catalog update. No fuzzy identity matching is performed.

For another season supply `--model`, `--archive`, `--through`, `--catalog` and a new `--root` explicitly. The archive needs earlier seasons and some current-season results for warm-up. Use the same parameters for the audit. The shadow bundle must match the control. Preserve inputs before refreshing any files. The bundled example launcher is configured specifically for the 2027 end year.

| Local path under `.data/live` | Contents |
|---|---|
| `observations.sqlite` | Append-only recorded facts, prediction revisions and batch provenance |
| `raw/<sha256>.gz` | Content-addressed response bodies. Hash the decompressed bytes. |
| `polls-YYYY-MM-DD.jsonl` | Eastern-day log with request times, response dates, receipt times, hashes and errors |
| `status.json`, `evaluation.json` | Latest cycle and scoring summaries, atomically replaced |
| `worker.log`, `worker.err` | Background worker diagnostics |

Monitor disk space. There is no automatic deletion. Use `statseye --db .data/live/observations.sqlite verify` and `statseye --db .data/live/observations.sqlite backup .data/live-copy.sqlite` with a new destination. Back up raw files, logs, models, manifests and the historical seed separately. Stop the worker before restoring a verified database. SQLite consistency and hashes cannot authenticate the local clock or prove a feed's accuracy.

## Extending to another sport

The [prospective API](../src/statseye/prospective.py) has no NBA dependency. An adapter supplies identifiers and maps complete source responses into `Update` objects. Call `capture` with the real receipt time, a stable source name and a batch of updates. Each key is a full replacement. Pass a null value for a withdrawal. Record all inputs before predicting.

Call `decide` with the event and trusted schedule source, immutable model ID, current historical state digest and a function accepting a recorded snapshot. Return a `probabilities` mapping covering every possible winner or result including draws. Publish a final `result` with `outcome` equal to one of those keys. Use `grade` with a pinned recorded view. Change the optional player targets for sports with different participation rules. See the [three-outcome football tests](../tests/test_prospective.py) and [NBA integration tests](../tests/test_live.py). The bundled network poller is NBA-specific.

## What still has separate network access

The main collector publishes schedules, outcomes, injuries, lineups and player prices. The three E1 models share that ledger. The number of launch agents overstates the number of independent network clients. Several bounded pilots only read local stores. Other jobs collect play-by-play or second-level depth that the main ledger lacks. The main sweep's cooldown does not coordinate those other processes.

The two persistent login agents are the NBA collector and E1. Most December 14 pilots are session-scoped. A logout, sleep or crash can leave missing slots. Check `launchctl list | grep local.statseye`, the race board, the capacity board and the individual receipt journals. A live process alone is insufficient evidence of fresh data. Preserve gaps explicitly. Do not restart closed trials or replay order-book requests at a later price.

Before any future collection window, consolidate matching requests at the transport layer, record both local receipt time and source time once, and fan out pinned reads. Preserve distinct timing requirements for depth measurements. Do not substitute cached minute prices for measured second-level books.
