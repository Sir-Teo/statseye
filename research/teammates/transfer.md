# W228 · Same update with soccer draws

Use the W205 five-league archive, two-day historical outcome delay,
one-year decay, and the same final three evaluation seasons. Also
evaluate a four-day lag. Use only the archived non-C Avg fields,
normalizing inverse decimal prices separately for match result and
over/under 2.5. These files do not establish when quotes were received.
Treat the exercise as a retrospective distribution test only.

Fit four event masks (home, draw, away, over 2.5) with the W224 solver
and fixed variance .01, starting from W205's full-match independent
Poisson prior. Compare to unchanged, result alone and total alone.
Benchmark against an independent market-only Poisson model. Invert the
total probability to get the combined goal rate and solve for the
home rate matching home win minus away win probability. Also update
that simpler distribution with the identical four masks. Compare with
raw normalized prices where available. Test on the same rows for all
models and disclose any omissions.

Primary outcome is exact score log loss. Grade result log loss, over
Brier and team goal RPS separately. Use paired game and week intervals
as in W224. Show exact loss by season and league. Require both upper
bounds below zero versus unchanged and market-only plus consistent
direction each season before calling the history-based model superior.
