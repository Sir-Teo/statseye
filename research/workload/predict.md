# W372–378 · Forecast the workload change from information available at the break

W366 showed a roughly 13.5% reduction in conditional count RPS if
remaining minutes were supplied. That information is absent at
halftime. Unconditional reallocation hurt teammate forecasts. Freeze
the following follow-up on the same two calendars before generating
new features. No minutes or labels from the target second half.

* W372. Reconstruct substitution timing through the Q2 end marker,
  including last exit, last entry, sub count, first-quarter closing
  role and previous closing stretches. Calculate each player's
  previous 15 released same-club appearances this season, averaging
  first and second half minutes, minutes by quarter, late activity,
  fouls, role and typical substitution timing. Include mismatches
  with typical first-half role, nonreturns and workload variability.
  Team rotation depth, teammate projected minutes and teammate foul
  pressure use only current pregame and first-half records. No
  automatic redistribution. Retain missing histories with flags.
* W373. Fit the same W350 partitions with additional timing and team
  inputs, then with all history. Fit a separate histogram gradient
  boosting regressor for the difference between actual remaining
  minutes and half the pregame projection. Max 12 leaves, 100
  iterations, .06 learning rate, minimum 75 rows per leaf, L2 10,
  seed 372, no early stopping. Weekly refit from released labels.
  Convert the boosted mean into a new minute distribution by tilting
  the full-history distribution by .65 of the mean difference,
  bounded at three minutes of change and support [0.5,30].
  Test the average of the original W350 law and this updated one as
  the primary challenger. Include a version with 48 hours more delay
  to all new training and history. No statistical tuning or model
  selection. Use the same grouped one-minute support and floor as W364.
* W374. Compare all five changes to the original on mean absolute
  error, minute distribution RPS, log loss and Brier for two or fewer
  rounded minutes remaining. Evaluate early and late, missing history,
  high fouls and under six first-half minutes. Check the new history
  with pending labels changed.
* W375. Use the unchanged W365 linkage to translate each projected
  workload law into five count forecasts. This time no actual second-
  half exposures enter the model. Compare each against W340 role.
  Report conditional count rankings without prices on every W339
  participant. Primary ensemble. Require lower RPS and log loss on
  four or more stats, both halves and both game and week intervals
  below zero on both calendars. Use the same release and uncertainty
  rules as W366, 20,000 draws, five contrasts within loss. Require
  the primary minute forecast to pass MAE and RPS on both calendars.
* W376–378. Test the unchanged quarter market correction with the
  primary update against midpoint and quarter role on W343 and W353
  tight lines. Apply the W345 execution rule. Keep results separate
  from the original replication and disclose uncertainty. Do not
  deploy or tune on these games.
