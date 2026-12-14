# W72–74 · Player-count dependence

Written before estimating the player pairs. W71's overtime adjustment
did not improve the tested event combinations. Test a different approach
learning associations directly from released probability ranks.

Use a 6 by 6 checkerboard copula with 500 prior pairs distributed uniformly.
For each released pair allocate one count across rank cells in proportion
to the overlap of each observed outcome's forecast probability interval
with the six equal bins. Fit the two uniform marginals by alternating
row and column normalization. Learn separately for each pair of statistics.
Keep the two original probabilities unchanged for every prediction.

W72. Use W24 points, rebounds, assists and threes. All six same-player
pairs. Forecast conditional on appearance and learn only from released
appearances. Evaluate changes in exact pair log loss versus independence.
Compare weekly within 2025–26 and report partial 2026–27 separately.
Also use median thresholds selected by each forecast without observing
the result. Score four categories and the binary conjunction. Audit
future-outcome mutations and delay feedback 48 hours.

W73. Evaluate the learned surface at actual one-cent prop market thresholds
on the W25 panel for same-player, same-game pairs with distinct stats.
Use quoted midpoints for both marginal probabilities. Require distinct
outcomes with the same player ID, same cutoff, both graded. Report
four-category log loss and conjunction Brier versus multiplying midpoints.
Weight games equally, averaging within game. Report by archive and pooled.
Compare another arm using the W24 marginals.

W74. Separate players in the same game, same thresholds and panel.
Learn from earlier released paired binary outcomes and their originally
issued midpoint probabilities. Pool by same or different team and
stat pair. Treat different thresholds on the same player-stat as repeated
observations and normalize total training weight to one per game per
group. Use a 50-game prior in this sparse arm. Evaluate as W73.

10,000 paired week resamples. Simultaneous intervals across six primary
W72 exact losses, and four primary W73–74 midpoint comparisons (two
scores times two populations). Secondary analyses are descriptive.
No assumption that an exchange offers a paired contract at independent
prices. No return claims from probability results.
