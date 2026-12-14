# W151–152 · Predict poll coverage and price separately

W151 exercises the production paths on the W145 slate. This is a
retrospective initialization test using one already examined date. Use
the same six checkpoints, input freeze 15 seconds before each deadline,
one-cent width, publication age, first-receipt rule and 90-second window.
Both sides of every issued quote. At each release (deadline plus 390
seconds) update models only after recording predictions for earlier
cutoffs. Group simultaneous releases before any further issue.

Use a binary model for seeing a valid refreshed series. One update per
event, series and deadline regardless of the number of lines. Pool by
lead modulo 30 minutes then by publication age above or below one
minute. Conditional on refresh, model ask no higher than the original
limit, including a missing ticker as a failure. Pool by side, stat and
fifths of the original price, then by recent quote movement or lack of
history in the five minutes through input cutoff. All use Backoff with
strength 30 and one prior count per class. Also update a direct binary
model with the same quote groups on all labels.

W152. Same forecasts for regular season games December 14, 2026 through
January 10, 2027 Eastern. One current-login, read-only listener ending
January 11 19:00 UTC. No additional requests. Lock code and seed before
the first game. Initialize with W151 releases. Issue in the final 15
seconds only, with no replacement or backfill. Inputs and schedule
as of the cutoff, record the input watermark. Late changes to tip,
participants, cancellation or loss of schedule before release void
the record. Store missing and empty coverage and never future-fill.
Accumulate grades and train from issued, matured, nonvoid records.
Require deterministic recovery from the journal.

Primary score is end-to-end Brier per side, combining series and
conditional forecast by multiplication. Compare to direct, identical
conditional model with global series probability, and the assumption
of always matching. Secondary score on refreshed series only compares
recent activity with static and global. Report the gate per series,
unweighted game scores, days and coverage. No tuning. For a final
comparison require at least 20 Eastern game dates, 100 distinct games
and 90% of scheduled checkpoints issued with some lines. Use 20,000
paired date resamples with five simultaneous intervals. No success
claim unless the primary improves on all references with all three
upper bounds below zero. Report T−30 separately. Never equate an
observed ask with an executable fill.
