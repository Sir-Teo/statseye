# W195 · Forward test of missing totals and coherent player forecasts

Local measurement only for the December 14, 2026 Eastern NBA slate.
Read the four existing E1, W11, W17, W19 records selected at T−30,
including exact source hashes, participant, roster and deadline checks.
Use the W121 frozen W24 smoother and W76 rank densities. Freeze
this code and these artifacts before recording any question. No new
requests, live model changes or orders. Stop by December 15 at
19:00 UTC. Do not backfill a missed decision.

Issue once per game in the 15 seconds ending at T−14. Take the
schedule and latest recorded book per series as of the start of the
window with an explicit watermark. Require an active scheduled game
at issue, latest unwithdrawn book expiring after the deadline,
publication age at most 120 seconds at the deadline, and 0 to 5 cent
width. Weight by actual age in minutes. A missing or invalid book
provides no quotes. Store book hashes, quote and candidate counts,
and the hash of the parent distribution. No PRA quote enters any
prediction. Keep PRA offers for scoring only. A separate replay must
reconstruct the exact prediction from the original watermark. Reject
changed parent, malformed records or a broken journal. Void changed
tip, participants or cancelled games. Keep empty coverage visible.

Score positive minutes after official result receipt and tip plus
12 hours. Store immutable forecasts for all W19 players including
those with no quoted statistics. Primary PRA population has non-PRA
context and no admissible PRA quote. Separate all with context,
quoted, no context, and one-cent thresholds. Compare W24, direct
cross-stat, independent, points-centered tree and fitted cube.
Score RPS and exact-count loss at the W24 support with overflow at
the highest index. Compare Brier with withheld midpoint on tight
lines. Score three-count joint log loss and four-count log loss
for independence, legal independence, W193 tree, fitted cube and
the W196 weighted feasible threes conditional with fitted cube.
Report zero-minute withdrawals and any invalid records separately.
Freeze grades using the first observed eligible result and its
watermark. No model selection, significance or trading claim from
one slate. The earlier archived examples exercise handoff integrity
only and never enter the journal.
