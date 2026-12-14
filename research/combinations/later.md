# W95–96 · Later trades and receipt audit

Exploratory historical replication on two dates used previously for other
studies. Protocol fixed before collecting their combo trades. Use the 14
games on December 12–13 from W40, excluding all other dates. Freeze W92
pairwise and information rules and compare against W87, the product and
the actual transaction. Use W76 density tables fitted entirely on results
released no later than December 10 UTC plus the existing W24 release lag.
Require latest actual training release strictly before every decision.

W95. On the union of ten-minute grid points from 90 to 10 minutes before
each game, sample one public page of up to 1,000 trades in the following
minute. Standard cross-category only, all legs in the five W42 series,
all games on the decision's Eastern date and at least ten minutes away.
Require exact contracts and identities. Use each ticker's earliest
qualifying trade, including if observations are missing at that time.
One forecast per trade. Reconstruct prior bar inputs with zero and one
minute input lag and up to two minutes of carry. Primary is zero lag.
Same diagnostics as W94, including one-cent and binary-only checks.
Report counts and errors separately by day. No inference on two dates.

W96. Replace the leg prices with local receipts. Require the latest
snapshot available by the forecast timestamp, published by that time
and at most 120 seconds old, unexpired and containing all required
keys for the event and statistic. Never fill a missing leg with a
historical candle. Report coverage, the same outputs as W95 where
possible and matched price differences. The combos are identified after
the transaction. These are retrospective tests, never actionable quotes.
