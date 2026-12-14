# W476–482 · Observed depth after actual forecasts

December 14, 2026 Eastern. Local public market data only. No actions
on any account. Freeze both cohorts before collecting. The list
of fixtures is fixed by slate.json and the two original journal IDs.

1. Pregame. From 11:15 through 15:49 inclusive assign one fixture
   per clock minute cycling through the eleven sorted event IDs.
   Take only the first E1 issue in that minute for that event and
   scheduled tip. Include all issued player contracts at most one
   cent wide. Evaluate each of independent, informed and fallback
   separately on those same contracts. Repeated decisions overlap.
2. Halftime. Use only genuine published W361 rows for the same games.
   Keep every issued tight points line and W345 quarter revision,
   with selection by highest surplus per player for signal analysis.
   Also show all tight starting lines. Sort by ticker in both
   cohorts. Cap a batch at the first 100, flag truncation and retain
   any excess lines in coverage as unrequested.
3. At 2, 10, 40, 120 and 300 seconds after actual forecast completion,
   capture a single batch of full order books from the existing
   public endpoint. Start in the first five seconds after the
   target and require local receipt within eight seconds of target.
   Require HTTP Date strictly after target and no later than receipt.
   Whole-second dates justify starting past the next second boundary.
   Log the attempt before sending. No retries or substitution. Keep
   raw bytes and hashes and all failures. Skip expired pregame contracts
   except at 300 seconds, which is a subsequent price label only.
   Require pregame validity through receipt for any capacity check.
   Record remaining quote life and actual latency. Reject unexpected and duplicate instruments,
   crossed books and invalid price or size precision. One-sided books
   count only in coverage. A snapshot is a single observation.
4. For halftime, require the first post-receipt local play request
   to confirm the original period-end marker within 45 seconds.
   Veto an observed restart between cutoff and confirmation. Wait
   the entire grading window and verify W361 replay first. Separate
   unconfirmed and pending from confirmed observations.
5. Check both initial sides at their own limits for one, ten and
   100 units using displayed quantities across levels. Model side
   points toward the estimate from the midpoint, omit exact ties.
   Show one cent surplus after the rounded single-unit debit as
   a subset and repeat with the W471 flexible limit. Measure changes
   to displayed price and size, amount matched under ideal access,
   missing evidence, adverse moves to the last midpoint and
   simulated costs. Do not call visible quantity an execution.
   Retain missing books as failures for unconditional coverage.
6. Close capture by Dec 15 at 00:15 Eastern. No persistent login job.
   Keep collection separate from the original forecasters and
   from outcome settlement. Use stored receipts for subsequent audits.
   No inference about profit from a single slate.
