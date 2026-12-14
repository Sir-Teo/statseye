# W44–45 · Score differences across sports

Written before scoring these comparisons. All seasons, including Dec 12–13,
have been used in earlier exploratory work. Nothing here is an untouched test.

## Shared hypothesis

The chance of each integer score difference depends on the scoring rules.
Learn one symmetric multiplier per absolute margin on a discrete Gaussian
grid, with zero disallowed in the NBA and allowed for NFL and soccer.
Use 5 pseudo observations per bin, pool at 3 scale units and clip ratios
to [0.1, 10]. Compare with a flat multiplier. Use scale 13, 14 and 1.65
respectively per W21. No price tuning or strategy selection.

## W44 · Same-game NBA markets

Fit the multipliers once using only earlier seasons' released closing spreads
and outcomes. At T−30 infer location from the mean of the two winner midpoints,
from all observed spreads (weighted squared error, inverse width squared with
one-cent floor and inverse one plus age), and jointly (equal weight to each
market family). Fall back to winner with fewer than three paired spreads.
Use W39 missingness rules. Compare joint probabilities with two-winner mean
and individual spread midpoints on common support. Repeat with the information
cut off one minute earlier. Primary family is winner and spread Brier delta
at each latency. Use 10,000 paired calendar-day bootstrap draws and two-sided
Bonferroni intervals. Weight games equally. Report both windows, one-cent
and central (40–60%) diagnostics and log loss. No multiple counting of strikes
as independent observations.

For each joint forecast allow one best contract per game across both sides of
the winner and spread books with at least one cent expected net after W6 fees.
At 1, 3 and 5 minutes after decision require a fresh ask at or below the
original limit. Charge the limit and round fees on one contract. Also require
positive bar volume as a sensitivity. These observations cannot prove fills.

## W45 · Transfer to independent pregame models

Forecast the entire margin distribution from W15 NBA full and lagged pregame
locations, plus W21 price-weighted locations on NFL and the five soccer
leagues. Each season fit only on earlier released pregame errors for that
competition and model. Evaluate W21 test seasons (including NBA 2027 through
the W15 snapshot). Track exact-margin log loss, ranked probability score
and winner Brier including draws. Primary is improvement in exact log loss
over the uncorrected discrete distribution for NBA full, NFL and pooled soccer.
Use paired calendar-week bootstrap within season with Bonferroni across three.
Show season splits and compare outcome probabilities to original winner models.
Audit sensitivity to future label changes. A density improvement alone is
insufficient to claim superior winner forecasts, market edge or execution.
