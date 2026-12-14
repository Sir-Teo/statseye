# W115 · Can a new division borrow the adjustment?

After W113. Same W33 benchmark. For each target division, learn the
single residual coefficient only on the other 16 divisions' earlier
released W33 errors. No outcomes from the target division enter the
coefficient. Each team still has its own history. Also delay the rating
updates in all divisions until seven days between starts, so they match
W33's movement history. Use these clocks for training and prediction.
Stress the rating and residual layer at 28 days. Keep W33 fixed in both
runs. Compare the seven-day model to W33 at close and actual result,
each of the four periods separately, eight contrasts. W34 four-week
circular resampling. Check that corrupting target division closing labels
only at the regression stage never changes that division's predictions.
Report the share of divisions with lower average loss. Historical only.
