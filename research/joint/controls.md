# W68–69 · Pressure test the NFL finding

W67 improved exact scores by .2833 nats relative to a conditional normal
model and had little effect on total RPS. Written after this observation,
before computing new controls or postseason results.

W68 reproduces W67 on the same regular seasons. W69 uses all postseason
games of seasons 2016–25 in the pinned NFL file. W67 training and
evaluation excluded all of them. Learn from regular seasons only including
the one immediately preceding each playoff run. Freeze training across all
postseason rounds. Remove draw mass in the postseason. W69 is a retrospective
transfer exercise in a different phase of the same sport.

Every model uses the same forecast margin probabilities. Compare W67
frequencies to three controls on exact score log loss.

1. Base W67 conditional normal.
2. Empirical independent team scores conditioned on the predicted margin.
   Pool both sides of earlier regular games. Give the histogram a prior
   of 100 observations distributed as a discrete normal centered at 22.5
   points with SD 10. No forecast of total points.
3. Keep the W67 weights but drop the dependence shift in total location.

Require all three simultaneous upper bounds below zero separately per
split, with 10,000 paired weekly resamples stratified by season. For the
short postseason use whole seasons as clusters. Report side score,
total log loss, over, push and total RPS comparisons. Compare over to
normalized two-sided archive prices after issue on graded outcomes.
Do not use these results to select a trading policy.
