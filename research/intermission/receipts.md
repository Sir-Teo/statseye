# W352 · One-slate halftime receipt audit

December 14, 2026. Use the 11 precommitted W321 games. Preflight
found 38 point markets on the first game. No orders or forecast
changes. Capture ESPN and Kalshi player points every 30 seconds
from scheduled start plus 45 through just under 100 minutes per
game. Keep request and local receipt times, response header time,
errors, content hashes and raw responses. Stop after the slate.
A missing response stays missing.

Identify the first local receipt containing End Period Q2 and
still in Q2. A first observation already in Q3 is a miss. Freeze
the W338 minute rule using that receipt plus five seconds instead
of the last source time, report clock discrepancy. Require a current
play snapshot and prices each strictly before the cutoff by at most
45 seconds. Do not reach back past errors. Report revisions to the
first-half play sequence and two-sided points offers with positive
sizes of at least one. For each delay of one, three or five minutes
repeat on the exact same contracts and measure how often each side
is still available at the original price or better. Count missing
snapshots and exclude resumed play. No outcome selections or fills.
