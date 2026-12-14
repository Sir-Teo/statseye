# W59–60 · Can the apparent return survive independent checks?

Precommitment after the W57 discovery. At zero reporting delay, profitable
point estimates at three entry delays coexisted with worse overall Brier.
No selection over execution lags or price filters.

## W59 · Existing 355 games

Reproduce W57 with one spread choice per game and the same price limit,
fee and held-to-settlement payoff. Compute returns on all signals at limit,
versus matches, reported volume, at most one cent quote width, only bets
matching at all three delays, absent entries and adverse missingness.
Break out weeks, sides and price bands. Report 10,000 paired resamples of
dates for 1/3/5 minutes and zero/one minute input latency. Require simultaneous
positive lower bounds for the six primary per-signal net estimates, positive
volume and common sets and positive returns after excluding the best day.
Expose how changes in the chosen subset affect apparent performance.

## W60 · Earlier archive

Freeze the same approach before acquiring the rest of the 2025–26 regular
season spread bars. Include every W7 game. Keep only spreads already
open at T−30 with validated contract terms and settlements. Use pinned
W38 bars for 1.5-point contracts. For every other eligible contract acquire
one-minute bars from T−34 through T−25. No missing-bar interpolation beyond
the existing W39 rule. No downselection by realized prices or outcomes.
Acquisition in deterministic date order, local cache only for replays.

Fit scoring weights on previous seasons only, with result and historical
spread both released before the first evaluation game. W55 full and expanding
scales must be those issued chronologically before the game. Apply W57
without tuning or changing the threshold. Report coverage, shared-book
Brier, all qualifying volume and entry-delay comparisons with the W59 rule.
Treat this as a chronological historical replication on different contracts,
not prospective evidence. This archive has fewer markets per game, previous
experience with its metadata and 1.5-point markets, and reused game results.
The discovery sample cannot rescue a failed replication.
