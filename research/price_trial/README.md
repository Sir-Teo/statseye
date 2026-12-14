# W121 · Five-minute NBA price trial

[Protocol](pilot.md) · [Coefficients and sources](export.json) · [Previous-slate structural check](check.json)

One local listener reads decisions from the existing NBA pilots. It compares the
unchanged price, a price regression and the same regression with a smoothed
player forecast. We froze W103 after 12,772 historical observations. W125–127
activity and intercept experiments have no effect on these weights. This is a
test of real receipt timing and prediction quality on the December 14, 2026
Eastern slate. The listener has no order interface.

Each game needs matching upstream decisions before T−30. Store predictions
in a separate SQLite ledger. Grade against the first local qualifying
refresh per stat starting at T−25 within 90 seconds. Keep missing targets,
including when the ticker vanishes from that first refresh. The report
shows raw coverage, observed squared error, equal-game results and a
sensitivity treating absent prices as unchanged. A missing upstream
decision cannot be recreated after the deadline. See the [selection
and grading code](pilot.py).

## Operations

From the repository root in the research environment, run
`research/price_trial/replay.sh` with the W103 caches, local fact store
and archived pilot ledgers available. It reproduces the export and checks
298 historical predictions and 295 observed labels across six games,
in memory. It prints the identities that the live process must use.
This command never launches a writer.

For this slate only, the current macOS login session uses
`python -m research.price_trial.launch` once. The equivalent foreground
entry point is `python -m research.price_trial.pilot --record`. A file
lock prevents a second writer. The process closes at 19:00 UTC December 15.
There is no automatic restart after logout. The local files under
`.data/price_trial/` include `status.json` (heartbeat, errors and issue
count), `grade.json` (coverage and scores), `dec14.sqlite` (issued records),
and the launcher logs `pilot.log` and `pilot.err`. An empty grade before
the first deadline supplies no evidence about forecast quality.
