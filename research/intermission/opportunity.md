# W350 · Time remaining on court

Follow-up after W349. Is remaining opportunity itself predictable?
Use the W339 participants, warm season, partition settings and release
rules. The reconstructed remaining time is final minutes including
overtime less estimated first-half minutes. Keep small negative
differences in the continuous scores. For a distribution use nearest
quarter minutes, floored at zero. Predict mean time and probability of
at most two additional minutes on that grid. Do not filter nonreturns.
No smoothing with prior rates.

1. Compare to repeating the first half and half of pregame minutes.
2. Learn from pregame and first-half minutes, then add quarter roles,
   activity and flags, then lead and total, then foul count.
3. For mean absolute and squared errors compare complete versus both
   simple baselines, and each expansion versus its previous version.
   For Brier on very short remaining time compare successive learned
   forecasts. Paired game and week intervals with family correction
   per score, plus first and last four weeks, all participants.
   Describe players with three or more fouls, leads or deficits of
   at least 15, and under six first-half minutes. No subgroup tuning.
4. Check the complete version with two additional days of feedback
   delay. Report forecast accuracy only. No new market claim.
