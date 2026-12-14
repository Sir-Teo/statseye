# W11 · Attribution controls

Added after scoring the initial forecasts and price test. Pair features can pick up changing roles even without today's update. Compare the following variations while holding W4, the individual and team blocks, clock and calibration fixed. These tests do not change the pricing rule or the live trials.

- For the history control, use each teammate's last ten team-game appearance frequency and minutes per team game in the pair terms. The team block retains current forecasts.
- For the identity control, permute deviations of today's predicted participation and minutes from those last-ten averages across the other teammates within each subject's team. Keep the same permutation for both quantities, never include the subject, and preserve the sum of changes. These are synthetic deviations for a linear feature, not simulated probabilities. Use one fixed seeded circular permutation with random nonzero shift per subject, then refit through time.
- For the separation check, give the regression historical pair terms and actual deviations as distinct predictors. Report relative RPS against the team-only and original pair model. Inspect injury-change cases separately. Compare to the original team block on the same rows.

These comparisons measure predictive value given the features in the rest of the model. They cannot identify the causal effect of a particular teammate sitting out.
