# Recovering live data

Run from the checkout with the development environment active. Git contains the code and research reports. Keep the observations and model bundles private and outside Git.

## Make a snapshot

```sh
python -m tools.backup
```

The default destination is `~/StatsEye-backups/<UTC timestamp>/`. Use `--destination` for a second approved, mounted private volume. A second directory on the same physical disk cannot survive loss of that disk. There is no automatic deletion or recurring backup. Check free space first.

The [selection policy](../tools/backup.py) includes all SQLite databases, append journals, service definitions, the live tree, historical warm-up database, NBA catalog, primary and shadow models, race bundles, depth and receipt journals, and selected raw data. It excludes environments, symbolic links, transient lock files and many regenerable historical research caches. This is a recovery set for live collection. Full historical replay can require additional source archives.

The primary ledger uses its verified online backup API. Other databases use SQLite online backups with integrity checks, including committed WAL transactions. Each database has its own snapshot instant. Ordinary files are copied at their observed length. The last incomplete JSON Lines record is excluded. A private staging directory is published only after a SHA-256 readback. The manifest records the ledger watermark and snapshot window. No cross-database transaction or protection against malicious manifest alteration is implied.

## Verify and rehearse

Set `snapshot` to the directory printed by the backup command. The example uses the current trial's relative bundle paths.

```sh
snapshot="$HOME/StatsEye-backups/20261214T170424.915994Z"
python -m tools.backup --verify "$snapshot"
python -m tools.restore_check "$snapshot" --archive dec13.sqlite \
  --model models/nba-2027.json --shadow arena/minutes-2027.json \
  --trial arena/starter-2027.json
```

The check rehashes the snapshot, verifies a scratch copy of the ledger and its watermark, loads the catalog, rebuilds the warm-up state, and checks the control and trial model identities against saved status. It makes no feed requests and starts no workers. It does not assert consistency across pilot cutoffs.

## Recover after data loss

1. Stop writers before switching directories. Keep any damaged tree intact for reconciliation. Verify the backup first. Restore into a fresh private staging directory, never over an open database or an old WAL.
2. Copy the snapshot tree into the recovery checkout's private `.data` directory. For this deployment create the relative link `.data/live/archive.sqlite` pointing to `../dec13.sqlite`, or supply the matching `--archive` explicitly. Links are excluded from backups. Check local launcher paths before loading a service definition.
3. Recheck the restored hashes and run the ledger verification. Compare journal watermarks with the restored primary ledger before restarting readers. Quarantine references to unavailable watermarks. Preserve original timestamps and holes. Never reconstruct a missing prospective forecast using outcomes that have since arrived.
4. Start the main collector once, verify fresh status and matching identities, then start the read-only competition worker. Check [live operations](live.md) and the [E1 guide](../research/race/README.md). Restore date-bound collectors only if their protocol still permits collection.
