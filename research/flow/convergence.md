# Follow-up on paired winner prices

Added after seeing W7. Predicting the individual prices was more successful than predicting their average. Test whether predictable convergence explains this. Preserve all original scores. Keep the same release clock, forecasts and observed price pairs. Do not select a new trading strategy.

1. For both the initial and later pair write the common price as (home + inverted away)/2 and the half difference as (home − inverted away)/2. The average squared error over the two individual forecasts is exactly the sum of squared errors for these two components. Use the two individual forecasts to derive the model components. A directly fitted nonlinear forecast of the later common price can differ from the average of individual forecasts.
2. Add a one-parameter autoregressive control. Estimate persistence of the half difference by least squares through zero, bounded between 0 and 1, on all earlier games released by Monday. Preserve the starting common price. No team information, traded price, volume or game labels. Compare squared errors, weekly wins and intervals with the original individual prices. Estimate how much of each model's improvement comes from the half difference.
3. Repeat with lagged inputs, each season, narrow books and disagreement. Treat this decomposition as exploratory, since the W7 results suggested it.
