# W239–249 · What transfers between sports?

December 14, 2026 · [Python APIs](../../docs/transfer.md) · [NBA protocol](plan.md) · [Transfer protocol](totals.md) · [NHL replication](hockey.md) · [Change-only follow-up](changes.md)

**Share the replay engine and feature definitions. Fit each sport separately for now.**
The same method improved five-minute forecasts of NBA and NFL total prices.
The hockey result was weaker. No total-price forecast qualified for a
simulated order at the required surplus. None of the player-point strategies
passed the accuracy and cost tests. The [live study](../courtside/pilot.md)
remains unchanged.

## W245–248 · Three sports, one forecasting question

At five-minute intervals from 75 to 10 minutes before scheduled start,
estimate the midpoint five minutes later. Each row represents one total
threshold at one decision. Compare carrying the current midpoint, using
that line's own history and adding related lines on the same game.
Measure mean squared error in cents squared. Lower is better.

| Sport | Archive games | Thresholds | Test games | Scored / issued | Carry | Own | Related, local fit | Reduction vs own |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| NBA | 355 | 10,295 | 213 | 49,024 / 61,488 | .23201 | .23129 | .21590 | 6.65% |
| NFL | 101 | 2,088 | 60 | 10,933 / 12,549 | .05150 | .05123 | .05000 | 2.38% |
| NHL | 369 | 3,829 | 228 | 16,623 / 19,724 | .07527 | .07616 | .07454 | 2.12% |

These are current-input results. On lines at most one cent wide,
local reductions against own were 6.99%, 2.54% and 2.23%. With input
delayed one minute, the all-line reductions were 8.70%, 2.99% and
2.22%. A delay also changes the comparison price, time span and
available sample. Those percentages do not imply a benefit from waiting.

The original [two-sport results](totals.json) passed the local test
against **both** carry and own using game and week intervals at both
delays. For [hockey](replication.json) the fit and scoring code were
hashed before fetching NHL candles. The local fit beat own, but the
game interval against carry was −.00167 to +.00018 cents squared.
The delayed version also missed. Only five evaluation weeks are
available, so the week bootstrap has limited resolution.

| Test sport | Local | Other sports only | Pooled |
|---|---:|---:|---:|
| NBA | .21590 | .22100 | .21617 |
| NFL | .05000 | .05248 | .05134 |
| NHL | .07454 | .16370 | .07635 |

NBA and NFL used each other for the external fit. For the NHL
replication, external training used both. All estimates used the
same feature definitions and clock. The gap in hockey illustrates
why a new league needs separate validation.

### Design and controls

- The [NBA](archive.json), [NFL](football.json) and [NHL](hockey.json)
  panels use public [Kalshi market data](https://external-api.kalshi.com/trade-api/v2/markets)
  for October 20 through December 10, 2026 Eastern. We matched the
  original NBA calendar, the [pinned nflverse schedule](https://github.com/nflverse/nfldata/blob/02e2990f15c75345801e7640fffc857a3363799b/data/games.csv)
  and eight [NHL weekly schedules](https://api-web.nhle.com/v1/schedule/2026-10-20).
  Every included payout matched the final score. All NFL and NHL
  games in scope matched. One extra NFL and 19 extra NHL events
  fell outside the date range. Historical schedule timestamps may
  incorporate later corrections.
- Train on Monday UTC after two initial weeks. Use only labels
  released by that boundary, embargoed to 12 hours after scheduled
  start. Missing targets never train. The standardized ridge penalty
  is 500 and changes are capped at five cents. No sport identity
  enters the feature matrix. Pooling weights observations equally.
- Own uses lead, price, width, age, 1/5/10 minute changes and missing
  flags. Related adds interpolation between surrounding prices, gaps
  in units of the median visible spacing, ordering conflicts, movement
  on other lines and interactions with stale and wide quotes.
  A two-sided quote lasts up to two missing minutes. A one-sided
  observation clears it. Results include exact-target sensitivity.
- Change future quotes across sports while preserving availability.
  Require identical earlier features and forecasts and changed later
  predictions. Report 20,000 paired resamples by game and by week
  with family-wise 95% intervals within each sport, delay and subset.
  These adjustments do not cover all historical research iterations.
  The many lines within a game do not constitute independent games.
- W247 uses the earliest qualifying decision per game, best surplus
  at that instant, initial limit, and exact quotes after one or three
  minutes. The required surplus after the simulated debit is one
  cent. Even the largest estimated surplus across W246–248 was
  about 0.60 cents. With zero orders we cannot estimate realized
  returns. See the separate settlement and execution sections in
  both result files.

### W249 · Can changes alone transfer?

After the hockey miss, [repeat](changes.json) with all three sports.
Replace price levels and interpolation with capped changes and
proximity-weighted changes on other lines. Mirror signed training
rows to force equal and opposite adjustments. With current inputs,
the external fit reduced error relative to carry by 2.75% for NBA
and 1.53% for NFL but increased it by 0.34% for NHL. Removing levels
helped the hockey transfer comparison. The league mix also changed
for NBA and NFL. No fit passed all controls across all three sports.
This is exploratory reuse of the same sample.

## W239–244 · NBA game prices and player points

[Reconstruction](clocks.json) combines the total histories with
11,715 spreads and 355 home winner contracts. All 355 games had
each market family at T−90, T−30, T−15 and T−5. The 16,142 usable
T−30 prices matched the earlier archive in level, side, midpoint
and age-adjusted weight. Use the [W233 cohort](../courtside/README.md)
of 339 games, 9,965 player candidates and 7,306 appearances for
the [forecast comparison](forecast.json).

| Price time | Exact score log loss | Team ranked probability score | Winner log loss | W24 player points ranked probability score |
|---|---:|---:|---:|---:|
| T−90 | 7.63405 | 6.42930 | .60470 | 2.282729 |
| T−30 | 7.62094 | 6.39676 | .60062 | 2.282347 |
| T−15 | 7.61340 | 6.39199 | .60087 | 2.282344 |
| T−5 | 7.61651 | 6.39105 | .60077 | 2.282334 |

The team model is fixed at T−30 and player participation at T−15.
T−90 is a stale-price diagnostic. No T−5 forecast enters earlier
decisions. Relative to the team prior, T−30 prices improved exact
score loss from 7.72314 to 7.62094. Updating prices again to T−15
gave an uncertain change, with week bounds of −.02617 to +.00486.
The W24 player improvement from T−30 to T−15 was about .000003.
The conditional and alternative D1 results are also included.

[W242](market.json) tested eight fixed corrections on one-cent
player lines. The W24 T−30 level correction had the largest average
settlement score gain at all three leads. Its week intervals included
zero. [W243](attribute.json) decomposes this into alignment, squared
adjustment and execution costs. At T−14, skipped lines accounted
for .634 of the .703 summed gain. Only 112 of 5,813 lines qualified
and 17 met the one-minute price and volume proxy.

| Lead | Lines | Matches at +1 | Net at +1 | Net at +3 | Net at +5 |
|---|---:|---:|---:|---:|---:|
| T−14 | 5,813 | 17 | +1.76 | +.22 | −.27 |
| T−12 | 5,966 | 13 | +.70 | −1.31 | −1.37 |
| T−10 | 5,701 | 15 | −1.26 | −1.90 | −.32 |

Each net is the sum in units of full payout, one unit per simulated
match. The leads overlap. The debit proxy rounds price plus
0.07 × price × (1 − price) up to the next cent. The order must still
meet its limit with at least one unit of volume in the exact delayed
minute. Candle volume cannot establish queue position or fills.
For T−14 at +1 the decomposition is 2.135 in settlement relative to
midpoint, less .085 spread, plus .040 improvement, less .330 fees.

[W244](adaptive.json) updated five corrections only after the latest
of the settlement timestamp, update timestamp and scheduled start
plus 12 hours. The [game-only correction](adaptive.md) reduced
Brier loss by .000026, .000017 and .000003 across the leads. The
full model worsened all three. Repeating with 48 hours of extra
delay and flipping unreleased labels checked timing. No variant
passed the accuracy and cost tests.

## Reproduce locally

From the repository root with the existing research environment,
pinned upstream archives and captured raw responses available, run

```sh
source .data/arena-env/bin/activate
research/crossclock/replay.sh
```

The script disables network retrieval and compares eleven regenerated
JSON results byte for byte. Raw responses and intermediate arrays
remain under the ignored `.data` directory. A fresh clone needs
the upstream caches. The collection modules use public endpoints
when offline mode is disabled. Later responses may differ from the
pinned hashes. No live database, broker or CI job is needed.
