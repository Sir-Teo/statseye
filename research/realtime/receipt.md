# W321 · December 14 receipt audit

Read-only experiment for the 11 ESPN fixtures scheduled today. Freeze the
board and both Kalshi winner tickers per fixture before play. Each fixture
has a fixed collection interval from 90 through 240 minutes after scheduled
start, exclusive at the end. One public summary per game and one combined
public market snapshot per cycle. Target a 30-second cadence. Never make up
missed cycles. Stop after the last interval or when disk headroom runs low.
No credentials, order submission, model training or changes to other jobs.
Run only in the current local login session.

Keep compressed raw responses, hashes, start, server Date and local time
after reading the entire body. Preserve retries as separate observations.
Grade first-seen play ages, suffix reversals and quote coverage. Only match
a price received before the play snapshot, at most 60 seconds old. No
inference about earlier availability. Exclude the initial backlog from
first-seen age estimates. This measures the combined effects of publishing,
source timestamps, network and polling on one machine. No profit inference.
