# W145–148 · Does a missing minute mean a missing ask?

The W129 and W132 studies measured the probability of matching an
original limit in an exact bar. That label requires a bar, two prices
and a sufficiently low ask. Separate observability from price. No
executions or profitability claims. December 13 New York time was
already used by previous pilots. This is a local transport check only.

W145. Select all six games with local scheduled facts and five stat
feeds, at leads 90, 75, 60, 45, 30 and 15 minutes. At each deadline
lock the latest local series revision available 15 seconds earlier,
published within two minutes of the deadline and valid through the
deadline. Use every one-cent quote, independent of model and future
coverage. For each side measure the first new local series receipt
published at or after deadline plus five minutes and ready no more
than 90 seconds later. No later replacement. Ask no higher than the
original limit counts as a match. Missing series or ticker counts as
failure for end-to-end scores. Report them separately. Keep hashes.

W146. Retrieve one-minute candles for the selected contracts and times.
Compare local targets against a) exact fifth minute and b) the last
observed bar since the original known quote, clearing on one-sided
books. Never use a later price to impute history. Report confusion
matrices and how often a missing candle still had a local match.
Recheck using only target series with known active receipts. Clocks
differ. Neither source is proof of execution.

W147. Use W102 pre-issue history and W129 grouping. Generate a second
label by carrying the starting book across missing bars for at most
five minutes, with explicit invalidations. Run the exact and carried
models autoregressively on all 21,116 questions, at five minutes.
Reproduce W129 exact scores. Freeze both after historical releases.
Compare static and activity against global, and activity against static
for both sides on the carried label (six date-adjusted comparisons).
Measure W129's probability of a match conditional on seeing a valid
book as an additional diagnostic.

W148. Challenge the frozen models on W145 receipts using the subset
whose last price from the three bars ending at the deadline agrees
with the local starting quote. Ignore all future data in this selection.
Construct activity from five bars ending at the deadline. Never use
the eventual availability of candles as evidence of actual live issue.
Report the full eligible set, matching subset and the subset by lead.
Compare to a baseline that always assumes the initial limit survives.
No significance claims from six games.
