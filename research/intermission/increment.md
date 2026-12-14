# W347–349 · Does the sports information add anything?

Follow-up after seeing W343–346. The quarter revision improved Brier
and log loss on tight prices, but missed the execution gate. Use that
unchanged revision, no tuning and no new betting rule.

* W347. Compare to equally weighted (25%, cap eight cents) revisions
  toward half rate, pregame, minutes, or 50%. Include unchanged midpoint.
  Test on the original tight cohort with eight simultaneous contrasts
  per loss (five controls plus three delayed market controls below).
  Report leave-one-game-out sensitivity, weeks and early/late.
* W348. Check robustness to activity in the decision minute, to a
  directly preceding minute with an identical midpoint versus a
  different one, and equal player-game weight. Separate missing
  history. Check a single market per player-game chosen by proximity
  to half probability with ticker tie break. All sensitivity checks
  are descriptive. Do not exclude unfavorable subgroups.
* W349. Does the same first-half information still improve the newer
  midpoint one, three and five minutes later? Use the unchanged
  sports forecast and recompute the same quarter revision with the
  new price. Require tight two-sided prices at both ends and no Q3
  yet. Report the initial paired effect on this identical subset.
  Measure whether the midpoint moves in the direction of the original
  sports disagreement, in cents, both overall and on W345's one-per-
  player signals. Retain zero moves. Missing future prices are never
  carried and do not inform selection at the original decision.

Use official payout, 20,000 paired game and week draws. No independent
holdout. Future availability and volume can be outcome dependent.
