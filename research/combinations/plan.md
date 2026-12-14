# W90 · Is there a public combination price to compare against?

Exploratory on the W42 games. A preliminary two-window API check found
cross-category markets and legs, and heavy traffic. Freeze the following
sample before measuring overlap, forecasts or returns. Read public endpoints
only. Never submit an RFQ, order or authentication material.

For each of 222 distinct T−30 decisions on the 355 recent W42 games,
request the most recent 1,000 public trades from the following 60 seconds.
Use the first page only. Discard trades at or before the decision. Preserve
the trade ID, time, side and quantity. Request the definitions for all
unique KXMVE tickers. Keep only standard KXMVECROSSCATEGORY-R contracts
whose legs are all W42 NBA props, whose games are all starting at the
sampled tip and whose component terms map exactly. Exclude block trades.
Keep the first qualifying trade per ticker after the cutoff, never choose
by price, size, direction or settlement. Count all exclusions. Verify
settlements against the legs and account for partial payouts separately.

Primary question is support. Count actual combinations in which at least
one player has multiple distinct stats and all legs have T−30 two-sided
prices at most two minutes old. Also count fully tight observations. Use
the issued market information at T−30 for every trial. Compare the print,
product of single-leg probabilities and W87 within-player tree multiplied
across players. Display absolute price gaps and squared payout error.
Repeat delaying inputs one minute. Minimum 100 unique comparable contracts
over 20 dates for uncertainty analysis. These are transaction-conditioned
diagnostics. A transaction is no proof of an executable bid, ask, fill or
opportunity on either side. Do not calculate strategy profit from prints.
