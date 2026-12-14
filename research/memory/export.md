# W217 · Frozen CPU scorer

Package W212 personal as a separate downstream scorer requiring T−15
pregame context, W166 conditional forecasts and W12 calibration
features. Save a numerical coefficient table and reference-date
sufficient statistics by identity. Unknown identities start with
zero history. Age state forward from the freeze time. Explicitly
reject requests before the snapshot. Do not install a live job.

Check every 2026–27 evaluation week with coefficients using labels
released by that Monday and state using labels released by each exact
cutoff. Compare player means and all five distribution scores with
the offline replay. Verify unknown-identity behavior, test a save/load
round trip without pickle, check the actual size and report the
last label received. Snapshotting on December 14 cannot recover missing
historical results after the archived panel ends. This is an engineering
parity test on old rows, separate from prospective scoring.
