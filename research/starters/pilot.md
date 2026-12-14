# W53 · December 14 starter comparison and injury observations

One-slate pilot, using the existing W11 T−30 anchor. No orders or edits
to the main ledger. Write only while a game is scheduled, between 33 and
30 minutes before tip. Require W11's original cutoff and both completions
in that window. Consume each W11 snapshot once. Grade the latest valid
issuance in the window. Do not backfill missing forecasts. Stop by
19:00 UTC December 15. Report omissions and pending games separately.

Rebuild W12 probabilities from W11's forecasts and frozen W12 rotation
histories. Compare W12, fixed participation, calibrated fixed participation
and an optional projected lineup. Refit the W50 season-ending 2027
calibration without the historical teammate-change flag, which is absent
from W11's live output. Check earlier-season training clocks. No learning on
the live slate. Check calibration against the historical Python model on all
partial-season players. For the optional branch, use a complete active
position-bearing projected five only if observed on the original game
before cutoff, with the last successful poll finished by cutoff and within
150 seconds. A projection adds log(3) to conditional starter log odds for
listed players. If all five are confirmed, use the exact starting set.
Otherwise keep the calibrated baseline when a usable five is unavailable.
Score Brier and log loss for starters against the original final ESPN box
identified by the collector's result batch, once that result is available
and tip plus 12 hours has elapsed. Keep nonparticipants. Recompute every
issued comparison from its source before grading. Any live gain needs
another slate.

As an independent data quality test capture the public ESPN NBA injuries
snapshot every ten minutes during the slate from worker launch through
the last scheduled tip. Preserve HTTP time, receipt, payload timestamp,
content hash, per-player update time, status and fantasy designation. Reject
stale/future clocks, ambiguous team links and duplicate player identities.
Flag unresolved names and apparent status conflicts. The source is a
league-wide list with no guaranteed mapping to a specific game. Never
reinterpret missing entries as healthy or convert reports to lineup
confirmations. The comparison does not consume these new observations.
