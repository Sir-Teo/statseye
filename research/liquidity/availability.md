# W128–131 · Model both sides and missing books

After W125, observed YES drift was much larger on books whose future
spread widened. Never select inputs by future width. Use all 21,116 W102
questions. Each is initially one cent wide. Previous studies inspected
these outcomes. Exploratory diagnostics only.

## W128 · What changed in the book?

Report paired errors of W103 and W126 forecasts by realized fifth-minute
width, which is unavailable at issue. Decompose movement into YES and NO
ask changes, summarize which quotes became more expensive and evaluate
what fraction of predicted movement was usable for a purchase. For each
of minutes 1, 3 and 5 and both sides, label each issued question missing,
ask below, equal to, or above its initial limit. Retain unobserved bars
as missing regardless of whether the last book could be carried.

## W129 · Forecast delayed availability

For each side and horizon separately forecast those four labels from
only earlier released questions. Use hierarchical categorical counts.
Global prior is one per class. Each subsequent level adds 30 pseudo
observations distributed according to its parent forecast. Compare
global, static (stat and a five-band bucket for the original side's
ask), recent activity (add age, how many of the last five minutes
were observed, any reported volume and any own midpoint change),
and a sports model (also add the sign of the W24 versus initial price
discrepancy, oriented to that side). Bucket five-minute observation
count as 0–2, 3–4 or 5. Release the four-class feedback one minute
after the target, including missing. No forward fill. Score half Brier
and combine improved and unchanged for a second binary score of
matching the original limit. Compare static to global, recent to static
and sports to recent. Adjust across 36 tests by Eastern date, 20,000
resamples. Report log loss, calibration and 48-hour feedback stress.

## W130 · Does it transfer?

Use the same hierarchy on W25's earlier archive as testing data with
empty history. Recover only the W103 inputs also present in W25.
Use a reduced activity hierarchy with age as the sole additional split
in both archives. Refit from scratch per archive. Primary is the
earlier price-match Brier at all three delays and both sides, comparing
age to static and sports to age (12 tests). The earlier W25 sample was
preselected, so this is a sensitivity check. Reconstruct its original
limits from midpoint and width. Confirm the later W25 subset matches
W102 exactly for these labels.

## W131 · Score intermediate costs and outcomes separately

For the W104 W24 unit strategy with its original cent-rounded taker
fees, fixed limits and side, keep the decision with the highest estimated
probability of matching per game, or the one with greatest initial
surplus as a control. Freeze side and ticker before looking at quotes.
Use W129 recent probabilities. Evaluate both on the identical original
game set including misses at zero. Primary paired increments are match
count and net for 1, 3 and 5 minutes (six tests). Stress volume and
worst intraminute quotes. This diagnostic cannot establish executable
depth, and availability alone cannot justify promotion.
