# Data and historical replay

The engine answers two related questions. A snapshot gives the facts for one event at a cutoff. A replay walks the competition clock, updating state and emitting decisions according to the schedule visible at each instant. A model can consume that stream without querying future games.

## Reproduce a decision

```python
from datetime import UTC, datetime, timedelta
from statseye import Deadline, Ledger, Scope, timeline

with Ledger(".data/nba.sqlite") as db:
    view = db.view(Scope("basketball", "nba", "2026"), mode="historical")
    print("Save this watermark", view.watermark)
    for item in timeline(
        view,
        source="nba-archive-v1",
        until=datetime(2025, 10, 22, tzinfo=UTC),
        leads=[timedelta(minutes=30)],
    ):
        if isinstance(item, Deadline):
            print(item.snapshot.to_dict())
        # A stateful model would also consume Fact updates here.
```

Save the database identity or backup, watermark, scope, mode, schedule source, lead times, window, code version and output hashes. A watermark is a batch number local to one ledger. Reopen the same ledger with `db.view(..., watermark=n)` or pass `--watermark n`. This freezes membership even if a subsequent import backfills records with older timestamps. The same batch number in a separately built database can refer to different inputs.

A snapshot ID hashes its schema, scope, event, cutoff, mode and ordered visible facts. Unrelated later batches leave the ID unchanged. The example NBA feature ID additionally hashes the reducer version, snapshot ID, window and derived values including prior game IDs and result revisions. A snapshot ID alone cannot identify an entire training set.

## Time and revisions

Use ISO timestamps with seconds and a numeric offset or `Z`. UTC precision is one microsecond. A fact becomes usable at the **latest** supplied publication, receipt and processing-ready timestamp. Equality at the cutoff counts. `effective_at` describes the event a fact refers to and never makes it visible earlier.

| Basis | Required field | Included by |
| --- | --- | --- |
| `recorded` (default) | `received_at` from a trusted collection process | recorded and historical |
| `reported` | `published_at` from the source | historical only |
| `estimated` | `ready_at` from a documented convention | historical only |

Provide `ready_at` when validation or transformation adds latency. These are producer assertions. The engine cannot authenticate past receipt times or detect future information embedded in an arbitrary payload. A batch creation time records the import, not original collection. Pin and retain the actual watermark for a live forecast. Keep retrospective and collected feeds under distinct sources.

Within one sport, competition and season, the logical key is `(event_id, source, kind, subject)`. Each revision is a full replacement of the value. Highest eligible revision wins, even when versions arrive out of order. An exact retry is free of side effects. Reusing a revision with changed content or timestamps aborts the batch. Use `withdrawn=true` and `value=null` with a higher revision to remove the previous value. A later higher revision can restore it. Withdrawals appear in change streams and disappear from snapshots. Do not write hypothetical overrides into the ledger.

## Add a feed or sport

Start with [the tennis fixture](../examples/tennis.jsonl). Feed one UTF-8 JSON object per line to `ingest` or yield `Fact` objects to `Ledger.append(records, provenance=metadata)` in Python. A failed row rolls back the entire batch. Keep batches short for ongoing feeds. Supply a source version and file digest or durable reference in provenance.

- `scope` holds string IDs for `sport`, `competition` and `season`. Use a consistent event ID across sources and distinct source names. Preserve leading zeros. Resolve provider identities upstream and reject ambiguous matches.
- `revision` is an integer from 0 through 2⁶³−1. Derive it from source ordering. Use the original receipt envelope when retrying a message.
- `subject` defaults to `_` for event-level records. It can distinguish players, markets, providers or other entities. For an incremental injury feed, give each player a separate subject. For complete reports, replace the entire report.
- `value` is a finite JSON object except for withdrawals. Version your metric definitions, units and missingness rules in the adapter. Keep a measured zero distinct from an unknown observation. The core keeps conflicting sources separate.
- `schedule` requires the event-level subject. Its status is `scheduled`, `postponed`, `cancelled`, `started` or `final`. A scheduled event needs `starts_at`. Optional `participants` is an ordered list of unique IDs with no two-team requirement.
- Reserve `result` for event-level final outcomes. Use a different kind for live scores, partial results and projections. Use `price_quote` for a timestamped set of decimal prices. Other kinds are extensible. Implement sport-specific validation and reducers outside the clock.

## Timestamped quotes

Submit one `price_quote` observation per complete market. Use `source` for the provider and a stable `subject` for the offer slot. Reuse the slot and increment the revision when the main line changes. Give simultaneous alternate lines distinct slots. Withdraw suspended offers. Always include `published_at` and a producer-defined `expires_at` strictly later than publication. Recorded mode also requires `received_at`. Here is an illustrative value for the envelope.

```json
{"market":"player_total","player_id":"p12","stat":"pts","line":19.5,"odds":{"over":1.91,"under":1.97},"expires_at":"2026-01-01T20:05:00Z"}
```

Use `market_rows(snapshot)` from `statseye.markets` to inspect the latest revision, age, availability time and status. At expiry the price becomes inactive. The old offer never returns. Estimated quotes are unverified. Active prices are normalized by dividing each reciprocal by the sum of all reciprocals. The producer must supply all mutually exclusive outcomes, including a draw when relevant. For offers with a push, this normalization conditions on a decisive outcome.

An NBA forecast exposes these quotes separately in `observed_markets` when present. A new quote can change a snapshot ID without changing a team or player projection. A hypothetical lineup change leaves the actual observed offers intact. The archive's `price_archive` kind lacks these clocks and cannot produce a current comparator.

## Replay semantics

`View.at(cutoff)` streams the visible scope in key order. `View.snapshot(event_id, cutoff)` is event-local. `View.changes(until)` yields accepted changes in availability order, with the highest revision per key at each instant. Maintain state by replacement, including removals. For a stateful model, train only when an outcome becomes usable. Keep evaluations against finalized labels separate from feature generation.

The clock uses one specified schedule source. For each positive lead it considers `starts_at − lead`. A schedule published after that time cannot create a retroactive decision. New schedule versions invalidate pending deadlines. If a game is moved later it can have another decision at the same lead. Keep the cutoff and schedule revision in the decision key. A visible final result from **any** source permanently closes the pregame clock for that event in this replay, even if the result is subsequently withdrawn. This conservative rule avoids reopening a potentially played event. Use unique IDs for rematches.

At a shared timestamp, process all updates first, then emit decisions ordered by event ID. Both window ends are inclusive. `since` filters decisions only. Earlier changes still flow through the Python iterator to warm up state. State starts empty for each scope. Pass offseason carry-over explicitly to the reducer if needed.

## NBA archive v1

For completed seasons, the adapter reads the [public NBA archive](https://github.com/llimllib/nba_data/blob/main/docs/DATA_DICTIONARY.md) using the [pinned SHA-256 manifest](../src/statseye/nba.sha256). The built-in manifest accepts only seasons ending 2022–2026 and regular-season IDs beginning with `002`. It requires 1,230 games per season. For a season with another number of games, pass `--expected-games N` to `nba-import`, which records it so that training can hold the season to the same count. Each successful season is one transaction. The importer checks participant pairings, unique player IDs, scoring arithmetic, team and player point and minute totals, final margin, report statuses, report timing and price sides.

| Observation | First usable in historical mode | Interpretation |
| --- | --- | --- |
| `schedule` | Estimated tip minus 48 h | Archived scheduled tip, home then away IDs, neutral site flag. No original reschedule history. |
| `availability` | Saved report publication | Replaces the previous game report. All entries are keyed by player ID. |
| `result` | Estimated tip plus 12 h | Team and player box scores, including scoring, rebounding, assists, minutes and shooting. |
| `price_archive` | Estimated tip plus 12 h | Open and close fields by provider. No verified quote times for pregame use. |

Only selected reports were preserved. Identities and final statistics may reflect retrospective corrections. The timing conventions are assumptions, so this archive cannot certify what an operator actually knew at a historical instant. Leads beyond 48 hours have no eligible archived schedule. `nba-replay` requires explicit `--mode historical`. Other sources in the same scope can appear in its snapshots. Its form reducer reads only `nba-archive-v1` and resets each season.

`form[team_id]` includes the latest eligible named statuses, coverage (`listed` or `unknown`), recent game IDs, result revisions and average signed margin in points. No prior games yields a null average. A missing name or missing team report does not establish availability. Inspect the underlying report timestamp for staleness. A complete historical replay can still contain missing reports.

### Partially completed NBA seasons

`nba-import YEAR --partial-through UTC_TIMESTAMP --manifest PATH --folder DIR` accepts local files matching a trusted SHA-256 manifest. The schedule must cover 1,230 regular-season games. The adapter clips each fact at the requested release horizon. Games still inside the result delay may lack box scores, but every released result must be complete. Use a separate backup of the completed-seasons ledger for a retrospective partial import. The historical release assumptions still apply. Keep decisions inside the imported horizon.

Repeated identical snapshots are idempotent. The importer fails on revised content under the same logical revision. Rebuild a fresh historical ledger for a changed archive vintage, or ingest explicit higher revisions from a versioned feed. These snapshots do not capture an ongoing stream of original receipts. See the [December test](../research/engine.md) for a concrete example.

## Operations and tests

Use local storage, one connection per worker and one writer at a time. SQLite uses WAL, full synchronization and a 15-second busy timeout. A slow writer blocks other writers. A long-lived reader can let the WAL grow. Use a separate backup for long jobs. The change iterator retains one revision per logical key, plus the clock's event state and pending deadlines. The example NBA reducer retains per-team results for correction handling. Partition independent work by scope and carry over explicit state as needed. This is a single-host engine. The [prospective service](live.md) adds local NBA polling and evaluation. Distributed coordination is outside this configuration.

```sh
# From the repository root in the activated development environment
mkdir -p .data
for year in 2022 2023 2024 2025 2026; do
  statseye --db .data/nba.sqlite nba-import "$year" --download || break
done
statseye --db .data/nba.sqlite batches
statseye --db .data/nba.sqlite verify
statseye --db .data/nba.sqlite backup .data/verified-copy.sqlite
statseye --db .data/verified-copy.sqlite verify

ruff format --check src tests examples
ruff check src tests examples
pytest -q --cov=statseye --cov-branch --cov-fail-under=95
STATSEYE_NBA_CACHE=.data/nba pytest -q -s tests/test_archive.py
python examples/benchmark.py
```

Backups use SQLite's backup API, then verify the copy before creating the destination. Open the verified copy as a new ledger to restore. Avoid copying only the main file from an active database. Backups and file exports require a local filesystem with hard links and a new destination. Standard output can contain a partial stream if a command fails. Check exit status. Verification detects SQLite integrity issues, broken references, and inconsistent observation hashes or indexed fields. It is not cryptographic authentication against a malicious database editor.

On a checksum mismatch, keep the cached original. Inspect upstream changes and the schema, then version the adapter and update the manifest deliberately. Regenerating hashes blindly defeats the check. By December 2026 the source had published the five `team_game_logs` files again. They are accepted beside the first ones through [a second list](../src/statseye/nba-reissued.sha256). In each season every team total is the sum of its players' rows, the two sides' margins agree and every game is on the schedule. What differs from the first files was not compared, as those were not at hand. Raw files, ledgers and exports under `.data` are excluded from Git.

The offline tests include a randomized as-of oracle, schedule changes, source isolation, rollback, concurrent access, backup recovery, and incomplete or corrupt NBA feeds. The opt-in archive suite independently queries raw Parquet and checks report revision, prior results and mean margins at 24 hours, 30 minutes and 5 minutes for 6,150 games. The synthetic benchmark checks 1,000 deadlines against 100,500 observations. Timings depend on the local filesystem and CPU. No CI runs them at present: both suites are run by hand before a commit.

## Portability check with American football

[The NFL example](../examples/football_replay.py) uses the same Fact, Ledger, timeline and EventFold APIs. It reads the [pinned nflverse CSV](https://raw.githubusercontent.com/nflverse/nfldata/02e2990f15c75345801e7640fffc857a3363799b/data/games.csv). Kickoff uses Eastern time per the [nflverse field definitions](https://github.com/nflverse/nfldata/blob/master/DATASETS.md). Local timezone rules handle daylight saving. Schedules and results use the same illustrative −48 h and +12 h assumptions as the NBA experiment. Regular-season ties are preserved. The example starts ratings from zero each season and maps OAK to LV for team identity in the rating.

With the matching file in `.data/nfl.csv`, run `python examples/football_replay.py`. The script checks the SHA-256 digest, verifies the ledger, and compares every decision with a separate chronological calculation from raw CSV. Running twice produced the same result for 1,871 games, six ties and 5,613 deadlines across the 2019–2025 seasons. This tests portability of data handling and state updates. It does not fit an NFL forecasting model.

## Try it offline, with an invented tennis match

```sh
statseye --db demo.sqlite ingest examples/tennis.jsonl
statseye --db demo.sqlite replay --scope tennis demo 2026 --source organizer \
  --until 2026-06-01T16:00:00Z --leads 30 5
statseye --db demo.sqlite duel-backtest --scope tennis demo 2026 --source organizer \
  --scale 1 --until 2026-06-01T16:00:00Z --predictions
```

In this synthetic match, a fitness update published at 12:29 arrives at 12:31 UTC. The 12:30 snapshot still says `uncertain` and the 12:55 snapshot says `cleared`.
