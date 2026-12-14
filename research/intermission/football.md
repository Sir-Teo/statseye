# W351 · Can the same replay learn football counts?

Freeze before scoring NFL team counts. Reuse W323 plays and schedule
for every completed game through December 10, 2026. Use the first-half
play prefix through the last second-quarter row. Count nflverse flags
on plays with a possession team for rush attempts, completed passes
and sacks taken. These are feed counts including overtime, without
official box-score reconciliation. Do not use later plays to correct
earlier ones. No price or strength input.

Use 2010–2019 to learn fixed ExtraTrees cells for the remaining count
with the W340 parameters. Score 2020–2026 partial on Monday UTC
batches, releasing results 12 hours after scheduled start, also 60
hours. Use the shared replay to update cell distributions on released
games only. Use support 0–95 with one part per million uniform.
Compare the unconditional historical remaining count with conditioning
on first-half counts (both teams, all three stats) and home indicator,
then add signed lead, absolute margin and combined points. Also report
the error of simply repeating first-half output.

Compare the contextual forecast against the counts-only control,
the latter versus unconditional, and the delayed contextual model
versus counts only. Use RPS and exact log loss, simultaneous game and
week intervals per measure over all nine comparisons. Require benefit
on both scores, both intervals, and in each of 2020–22 and 2023–26
before recommending context per stat. Show all seasons. Perturb the
pending targets. This tests portability of the code and feature idea,
without transferring fitted NBA parameters or claiming receipt times.
