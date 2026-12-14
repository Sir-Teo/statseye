# W319–320 · Same-minute latency and attribution

Fixed after seeing the W312–315 current results, before grading the
earlier replication. This is an explanatory comparison. No new bets.
Anchor at the first observed state with zero added lag, including
unquoted games. At the same minute use 0/5/15/30 seconds of wall-time
lag. Never reselect the clock window, minute, price or label. Use the
existing weekly W313 coefficients. An older state may be outside the
trigger window but must still be in (0,120] in Q4 and at most 60 seconds
old. No extrapolation.

Keep one common cohort per window with all four snapshots. Report
the full funnel as well. Primary is 60 game seconds to allow the
slower observation to remain in the model domain. Report changed
leads and possession proxies, Brier and log loss of fresh and stale
context, and a diagnostic with only the previous-offense feature stale.
Compare each to fresh context by paired game and week intervals.
For the subset with two-sided prices, retain the same home midpoint
throughout. Also compare against unmodified midpoint on *all* priced
anchors using the quarter correction, falling back to midpoint on
missing data. Report seasons separately. This is an archive comparison,
not a measured latency distribution or an independent validation.
