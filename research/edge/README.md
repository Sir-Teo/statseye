# NBA price discovery and returns after costs

December 13, 2026 · [Initial plan](plan.md) · [G1 scores](results.json) · [G2 validation](validation.json) · [G3 participation check](selection.json) · [G4 follow-up](followup.json)

**Decision. Keep the three E1 systems unchanged.** A simple blend showed positive simulated returns in four historical weeks under one fee assumption. It lost money in the additional eight-game check. The live trial still has too few outcomes to support a conclusion. All figures below are paper estimates.

## What happens after costs?

We reconstructed a pregame sample from raw player ladders, keeping one representative threshold per game, player and stat with a projection. Each decision is 30 minutes before scheduled tip. Both sides must be present, spread at most one cent and bar age at most 120 seconds. Four expanding Monday tests followed 21 days of initialization. Training labels had to be available by the fold boundary using a 12-hour embargo after scheduled tip. Previous research used these weeks.

For each forecast we compared both sides with the displayed ask. We required at least 1¢ of estimated margin after the fee for a single contract. We simulated taking the same side only when the exact same ticker had a valid bar ending one minute later and its ask was no higher than the original limit. Missing and worse quotes count as unmatched. Each delay is a separate scenario. No resting orders, chasing a different threshold or reinvesting proceeds.

[Kalshi's fee schedule](https://kalshi.com/docs/kalshi-fee-schedule.pdf) gives a general taker charge of 0.07 × price × (1 − price) with a series multiplier. The [series API](https://docs.kalshi.com/api-reference/market/get-series) returned quadratic fees with multiplier 1 for all five prop series when sampled. We rounded the total debit up to a whole cent for the conservative run and to $0.0001 for the fine-grained run. Both are scenarios. Account-level adjustments, historical fee changes, rebates, taxes and brokerage-specific charges are unmodeled.

[The unconditional test](execution-checks.md) restored 44 nonparticipant lines, yielding **5,253** projectable lines. All 44 had fractional settlements. Economic evaluation uses finalized exchange payouts, including 24 differences from binary box-score outcomes across the broader 19,891-row archive. The exact reason for each discrepancy remains unresolved. Brier scores use basketball labels conditional on positive minutes.

| Model and rounding | Signals | Quote present | At limit or better | Gross | Fees | Net | Positive weeks |
|---|---:|---:|---:|---:|---:|---:|---:|
| Independent, whole cent | 3,064 | 2,254 | 1,991 | $18.56 | $39.78 | −$21.22 | 1/4 |
| Independent, fine | 3,268 | 2,407 | 2,125 | $25.67 | $35.99 | −$10.32 | 1/4 |
| Simple blend, whole cent | 109 | 82 | 70 | $1.81 | $1.40 | +$0.41 | 1/4 |
| Simple blend, fine | 182 | 133 | 113 | $7.93 | $1.93 | +$6.00 | 4/4 |
| Abstain | 0 | 0 | 0 | $0 | $0 | $0 | 0/4 |

The simple blend estimates a single weight on the independent forecast each week, with the rest on the midpoint. The fitted weights ranged from 19.4% to 21.6%. Under finer rounding, the same 70 opportunities earned $0.61. The 43 additional opportunities contributed $5.39. Most of the difference came from selection.

**How fragile was the positive result?** The 113 matches gave an estimated +5.31¢ per contract with a game-resampled 95% interval of −4.55¢ to +15.23¢. Simulated net fell to $3.76 after three minutes, $2.50 after five minutes and $0.61 at one per game after one minute. A deliberately adverse stress retaining the least profitable 90% of matches lost $1.21. This last test uses hindsight to bound sensitivity. Prices can change between observations. Historical candles cannot establish depth, queue priority or fills. Counting all qualifying prices as fills can overstate returns.

We [froze G4](frozen.json) after seeing those results, using 18.63885% independent and the rest midpoint, based on all eligible prior training labels. On **343 additional lines across eight December 12 games**, 11 signals produced nine observed prices and six matches. Simulated net was **−$2.04** at one minute, −$0.39 at three and −$0.50 at five. These games had been examined for other models. Treat them as a secondary challenge. No strategy has demonstrated a persistent advantage.

## What improved prediction?

- **News timing.** We fetched winner histories for 355 historical games plus the first five games today. Across 167 windows with fresh quotes and newly out players on one side, the mean absolute change from the minute before release to five minutes afterward was 0.293 percentage points. Games without a nearby status revision at the same lead averaged 0.157 points. Signed movement away from the affected team averaged just 0.012 points. Restricting to 56 isolated changes reversed that direction. These controls are descriptive and can repeat. Reporting time may lag public knowledge. The live analysis uses first local receipt of five confirmed active starters, deduplicating simultaneous team confirmations. Earlier feed gaps can delay first observation.
- **Cross-market prices.** On 111 five-minute windows across five games, blending the normalized ESPN provider 100 home price and exchange midpoint lowered squared error predicting the later sportsbook quote from 0.0000916 to 0.0000617. The same blend worsened prediction of the later exchange midpoint from 0.0000759 to 0.0001719. This may reflect different publishing or polling delays. A [public Polymarket metadata feed](https://docs.polymarket.com/api-reference/events/get-event-by-slug) supplies a second player comparison. Require event, start time, player, stat, side and threshold agreement. Reject stale server and market timestamps. Metadata offers no executable depth. Contract settlement rules can differ. The direct order book was unavailable here.
- **Joint counts.** Approximate points, rebounds and assists jointly using marginal scales from player forecasts and correlations of prior standardized residuals. Reconcile market-implied locations so their sum equals the PRA location. Penalize changes more for precise quotes. Require all four fresh components, otherwise retain midpoint. On 5,209 conditional tight lines, Brier improved from 0.239168 to 0.239106 and improved in each week. The game-level interval for the difference spans −0.000141 to +0.000018. The eight extra games reversed the advantage, 0.241756 versus 0.241563. Only three one-minute matches met the conservative fee hurdle and they lost $1.17.
- **Conditional selection.** A regularized model learned how to weight sports and joint estimates by disagreement, stat, width, age, movement, activity and availability revisions. Brier was 0.239151. Its 11 matches lost $0.16. A separate rule choosing the strongest expert within a regime achieved 0.239154 and abstained throughout the main execution test. These small differences warrant fresh validation.

## Live evidence and operations

The [E1 ledger](../race/README.md) stays independent. A separate read-only process compares recorded forecasts with the first newly sourced, size-screened book after the delay, allowing up to 90 additional seconds for polling. A missing ticker or late book cannot be replaced with a later one. The five-minute lead can have zero matching snapshots. Local scores update as official game results and exchange settlements arrive.

- `.data/edge/live.json` separates original decisions, retrospective joint scores, G4 applied before its freeze, post-freeze reconstructions and verified pre-deadline G4 logs. The logged subset overlaps the forward set. Do not add their counts.
- `.data/edge/venues.json` tracks independent quotes and announcement windows. `.data/edge/watch.json` reports the worker heartbeat. The supplemental capture ends at the last scheduled tip. Tonight's temporary worker stops at 2 a.m. Eastern on December 14. It needs an awake, connected computer. No login item was added. Stop it early with `launchctl bootout gui/$(id -u)/local.statseye.edge.20261213`. The separate capture process has its own end time.
- The first two completed games yielded 92 fresh one-cent T−30 observations. The median lag was 91.5 seconds at the one-minute setting. The independent model lost $1.70 across 37 matched prices, the outage model lost $0.83 across 56, and the market-informed model abstained. The two retrospective G4 matches are excluded from prospective evidence.

## Reproduce

Use the configured local archives from [F1](../tight/README.md), D1 and E1, including the December 12 cache. Historical replay is offline and checks four reports byte for byte. The on-demand live commands read local snapshots and may fetch missing public settlements.

```sh
source .data/arena-env/bin/activate
bash research/edge/replay.sh
python -m pytest -q research
python -m research.edge.venues
python -m research.edge.live
```

Avoid ranking methods by their best historical slice. Require future, independently recorded results across many games, game-level uncertainty that excludes zero after accounting for model selection, and credible fill evidence before drawing any profitability conclusion.
