# W97 · Freeze inputs before sampling future combo trades

December 14, 2026 Eastern time. Fixed 11-game W41 slate. No orders or
quote requests. Use each distinct ten-minute W95 decision from 90 through
10 minutes before scheduled tip. Snapshot the local player books available
15 seconds before each decision. Require publication no more than 120
seconds before the decision and validity beyond that instant. Persist
the full usable snapshot and source hashes before the decision. Late,
missing or irreproducible decisions cannot be backfilled.

The pricing rule is frozen in advance. The particular combinations are
identified from trades after the snapshot, so these are prospective inputs
with retrospective scoring, not individually issued combo quotes. Follow
W95 for transaction selection. Score only when every requested leg in the
frozen snapshot matches the contract identity. Count unmatched, unsettled,
fractional and conflicting payouts. Compare product, W87, W92 information
and W92 pairwise to the YES trade and settlement, equally weighting each
unique ticker. Report the multi-stat subset and the all-tight subset. One
date is a plumbing and coverage check only.

Begin grading at 18:00 UTC December 15 using public completed trades and
definitions only. The sampling process is local and bounded, with no
automatic restart. Stop after grading or if the session ends. No network
reads by this worker while recording the snapshots.
