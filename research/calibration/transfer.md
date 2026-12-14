# W65 · Replicate the soccer result on 17 other divisions

Written after seeing W62 and before extracting the margins of the other
divisions. Use the same 17 divisions as W29, all games with initial
average prices. The W29 study examined results, market prices and quote
movement in these games. They were excluded from W62 and its design.
Reconstruct full goal differences from the six pinned workbooks.

Within each league use the W21 adaptive price-history model. Use its
unchanged soccer settings, 12-hour historical release delay and fallback
to actual margin on missing previous closing prices. Train separately
in each division from 2021–22 onward. Produce W62 expanding and calibrated
distributions at T−30. Report three complete seasons ending 2024–26 and
partial 2027 separately. Retain the same ten bins and prior.

Require pooled improvements on exact loss and ranked probability score
over expanding RMS and the W46 fitted conditional correction for both
measures. Four simultaneous comparisons per split using 10,000 paired
samples of weeks within season. Show league and season directions.
Compare outcome Brier to original W21, initial and closing market
probabilities over matched games. Never use current prices for these
forecasts. These results cannot establish tradeability.
