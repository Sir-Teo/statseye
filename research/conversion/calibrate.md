# W408–409 · Can prior released questions correct a probability bias?

W404 showed a 4.57 percentage point NFL overestimate for both
thresholds. This is an exploratory follow-up on the same data,
including the other five panels as transparency checks. No new
thresholds, price information, market orders or deployment.

Take the W404 primary joint law's probability for both events.
Apply the existing OddsUpdate intercept alone, then separately
intercept and probability logit, default regularization and bound.
These are forecasts for one specified binary question only. Fit
on previously scored out-of-sample questions through Monday UTC,
separately by panel. Use no warmup outcomes in this calibration.
No changes in the first week. Perturb future labels and verify
the earlier predictions. Repeat with 48 hours extra delay to both
forecast and feedback using the same thresholds. Compare against
uncalibrated for Brier and log loss, with W404 paired tests and
two contrasts. Require the original criteria. Report calibration
in the large for all models and panels. No hyperparameter search.
