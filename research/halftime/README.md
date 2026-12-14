# W359–363 and W402–403 · Issuing halftime forecasts locally

December 14, 2026 · [Frozen plan](plan.md) · [Receipt protocol](../intermission/receipts.md) · [Follow-up](persistence.md) · [Count model API](../../docs/count-forest.md)

The one-slate pilot reads the existing pregame decisions and the local
W352 ESPN and points-market receipts for eleven scheduled games. It
issues its own forecasts in a separate hash-chained ledger. No orders,
polling changes or revisions to the other trials. The live worker and
the receipts collector require this machine awake, logged in and online.

## What a valid issue requires

1. Verify the original schedule, team pair, ESPN identity, frozen W19
   player distributions and upstream W17, W11 and E1 records. Rebuild
   W12 minutes from the original pregame watermark.
2. Use the first local Q2 end receipt for credited statistics. Add
   five seconds, move to the next strict whole minute and wait two
   more minutes. Require a current play snapshot under the same
   period-end ID strictly before decision and at most 45 seconds old.
3. Issue within 15 seconds or leave the game unissued. Store five
   distributions for matched first-half participants, including
   possible nonreturns. Missing or stale prices leave the athletic
   forecasts available. Active points thresholds also require identity,
   server time, price and two displayed size checks.
4. Grade athletic outcomes after both actual release and scheduled
   tip plus 12 hours. No settlement inference. Reconstruct the original
   predictions from source receipts during audit.
5. The separate [persistence check](persistence.py) starts the delay
   clock at actual issue completion. It tracks the first subsequent
   request and confirms the break with another play receipt. It never
   infers a fill. Allow the full 90-second verification window.

The receipts worker covers 45–100 minutes after each scheduled start.
The one-shot forecast process ends December 15 at 2 p.m. Eastern.
It does not register for subsequent logins. Check local status in
`.data/halftime/status.json` and `.data/intermission/20261214/status.json`.
Use the following read-only commands from the research environment.

```sh
python -m research.halftime.pilot audit
python -m research.halftime.pilot grade
python -m research.halftime.persistence
```

## Historical checks before launch

The [export](export.json) freezes ten NBA count forests using results
available by December 14 at 00:00 UTC. The compressed files occupy
3,301,115 bytes together. Smoothing weights replayed 46,640 rows.
Weekly snapshots reproduced every reference probability for 6,637
NBA appearances and 3,774 NFL team rows across three NFL statistics.
The [handoff test](check.json) issued for all 338 historical games
with deliberately missing prices, covering all 6,637 eligible players.
An additional 95 candidate lookups had no pregame match. The median
local inference time in the initial run was about seven milliseconds
per game after inputs were prepared. Network and pregame processing
take additional time.

Use `sh research/replication/replay.sh sports` for an offline rebuild
in a temporary folder. Historical checks do not write the live ledger.
One live slate can reveal timing failures and missing inputs. It
cannot establish a lasting market advantage.
