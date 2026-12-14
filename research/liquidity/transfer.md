# W132–135 · Does an expected match mean a good price?

Lock before W60 import completes or inspecting that score. Keep the
existing W60 protocol separate. These are secondary tests on the same
sample. Use W59 aligned spreads and W60 in separate streams with cold
starts. The higher side always means a larger home margin.

W132 and W133. Transfer the W129 hierarchy and four label definitions
to all T−30 one-cent-wide spread quotes, no filtering on future books.
Use a single stat group, preserving the five price bins. Last split is
the direction of W57's matchup-adjusted probability versus quote. Measure
match Brier, comparing recent to static, recent to global, and last split
to recent over both sides and 1, 3 and 5 minutes. 18 simultaneous tests
in each season. Retain incomplete quote paths as misses. Report the
same with 48 hours of additional delay as a diagnostic.

W134. Estimate incremental value of knowing whether a quote may still
be available. Compare three schedules on the exact same W57 signals,
including wider quotes. Take the earliest minute, use the highest
estimated match probability of 1, 3 or 5 minutes, or use the lowest.
Break ties by earliest. The model for this test trains on all quoted
spreads and inserts the one-cent vs other width flag into the static
group. Use the recent model and identical W60 economics at the frozen
limit. Compare both alternatives to one minute on match count and net
with 20,000 paired date draws, four contrasts per season. Retain original
signals without a future quote as zero. Repeat at positive volume.

W135. Conditional fill diagnostic. For all W57 signals, score W57
payout forecasts and original midpoints separately on matched and
unmatched signals at 1, 3 and 5 minutes. Compare simulated matched
settlement margin versus missed signal margin if it had filled at the
limit. Compute the difference between matched and unconditional net per
signal, assigning the missing leg zero in actual accounting. These
are descriptions of selection, never available features.
