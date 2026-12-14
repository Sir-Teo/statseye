# W149–150 · Sensitivity of reported economics to missing bars

W146 found many unchanged local prices without a candle at the target.
W59 and W60 were seen. This reanalysis is diagnostic and cannot replace
the original rules. Keep the two cohorts separate. Use the same W57
signals, timestamp, prediction, chosen side, fees, initial limit and
settlement. Reconstruct both input latencies and all three entry lags.

W149. In addition to the exact bar compare carrying the most recent
two-sided spread book through missing minutes for at most two minutes
or through the full delay, clearing on a one-sided refresh. Reference
the same decision book even for stale inputs. Use continuing and
improved prices as matches at the original limit. Report losses or
gains from newly included signal matches, shared matches, overall net
and net per signal. Resample dates, 20,000 draws, 12 simultaneous
comparisons per season of each alternative versus exact. Price carry
does not establish order acceptance, depth or execution.

W150. Repeat W104 prop decisions at T−30 under W129's exact, two-minute
and full-delay labels. Use the W104 single-unit limit debit, include
fractional settlements and retain missing quotes at zero. Compare the
increment against exact at all three delays with six date tests. Assess
both the full set and a one-signal-per-game selection by greatest
projected surplus. Adjust each selection separately. These inputs lack
observed order depth and exact publication times.

Accounting clarification before execution. W104 debits the matched ask
up to the original limit. Use that same convention as primary for props
and report original-limit debit separately. Spreads use original-limit
debit throughout. The two-minute freshness clock starts at the actual
last bar time, including the original age.
