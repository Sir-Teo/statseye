# W444–475 · From joint probabilities to prices after costs

December 14, 2026 · [Use the three APIs](../../docs/reconcile.md) · [Replay locally](replay.sh)

**The workload model replicated on previously untested shot counts from 16 soccer divisions.** It predicts shots and shots on target together. Adding shot history to match prices failed to improve winner forecasts reliably. In NBA props, assuming immediate access at a displayed price accounted for much of the apparent profit. Keep live models unchanged.

## W452–460 · Transfer beyond the initial five soccer leagues

[Protocol](transfer.md) · [Coverage](fixtures.json) · [Count scores by division](transfer.json) · [Match and price scores](outcome.json)

The [W29 workbooks](../trust/README.md) from [Football-Data](https://www.football-data.co.uk/downloadm.php) include 17 divisions outside the five used in W391. We fixed inclusion using 100 complete shot pairs over 2021–22 and 2022–23. Sixteen divisions qualified. The English Conference first supplied usable pairs in the partial 2026–27 panel and stayed excluded. The match prices and winners had been studied previously. Their shot counts were new to the workload test.

We trained new trees across qualifying divisions using the two warmup seasons, and updated counts and rates with earlier released results every Monday. The model sees venue, division and each team's and opponent's histories at the cutoff. The workload version adjusts the conversion rate separately for each possible shot count. It integrates over all those possibilities before observing the actual workload. Eligibility for the count score requires complete observed pairs for both teams. The winner score keeps the priced games missing those pairs.

| Joint log loss, lower is better | Matches | Team rows | Historical rate | Constant offset | Workload | Learned blend |
|---|---:|---:|---:|---:|---:|---:|
| 2023–24 to 2025–26 | 16,206 | 32,412 | 4.86608 | 4.85413 | 4.84797 | 4.84690 |
| 2026–27 partial | 2,185 | 4,370 | 4.98876 | 4.97441 | 4.96545 | 4.96571 |

Workload beat the constant offset in 16 of 16 divisions over the three full seasons and 12 of 16 in the partial season. Pooled differences passed the prespecified checks in both periods. The simultaneous 95% weekly intervals were [−.00824, −.00403] and [−.01245, −.00571]. The extra blend passed only in the full seasons. These are new historical tests of the method with local training. They do not validate a shared set of trained weights.

The separate winner experiment started from the W30 average of four margin adjustments. We added each team's last 15 released goal and shooting balances relative to earlier market expectations. The combined model's Brier score was .301634 against .301633 for the initial market over 16,214 priced matches. The partial-season scores were .298186 and .298124. No model passed. In the full seasons 425 simulated selections at Bet365's initial quotes returned +27.24 units after a 2% charge on winnings. With the worse of the initial and closing price that fell to −6.58. The partial season returned −8.08 and −10.43 on 36 selections. Quotes may be asynchronous and their receipt times are unknown.

## W444–451 · Reconciling two forecast distributions

[Protocol](plan.md) · [Curve checksums](source.json) · [All scores](grade.json) · [Earlier workload study](../stages/README.md)

Hold the opportunity forecast fixed. Make the implied distribution of successful attempts agree with the direct forest after capping infeasible tails. No row allows more successes than attempts. The largest absolute marginal discrepancy from the feasible targets was below 4 × 10⁻¹³ in the ordinary replay.

| Joint log loss | Workload | Reconciled | Past-only blend |
|---|---:|---:|---:|
| Earlier NBA threes | 2.25200 | 2.25332 | 2.25166 |
| Recent NBA threes | 2.21826 | 2.22110 | 2.21793 |
| NFL passing | 5.35513 | 5.38834 | 5.35210 |
| Original soccer divisions | 4.89103 | 4.90028 | 4.89093 |
| ATP break points saved | 4.24086 | 4.27074 | 4.24083 |
| WTA break points saved | 4.50190 | 4.52115 | 4.50205 |

Reconciliation improved on W399's weighted allocation in all six panels but lost to W443's workload law in every panel. The weekly blend improved the mean in five, with no conclusive joint gain over W443. Standalone success ranked probability scores improved against workload on recent NBA and NFL after adjustment. No blend passed against direct success predictions. Use reconciliation only when matching a separate marginal is itself necessary.

## W461–465 · NBA made threes at halftime

[Protocol](threes.md) · [All scores and simulated matches](threes.json)

Join the exact athlete, game and issue time. Apply W345's quarter adjustment toward each model with an eight-cent cap. Grade all matching payouts. Two recent all-width payouts disagreed with official thresholds. They stay in the score. Lower Brier scores are better.

| Initial prices | Lines | Midpoint | Existing role revision | Direct revision | Workload revision |
|---|---:|---:|---:|---:|---:|
| Earlier, all widths | 544 | .193417 | .189360 | .189672 | .189520 |
| Recent, all widths | 11,280 | .135958 | .134387 | .134402 | .134476 |
| Earlier, at most one cent | 20 | .232575 | .223687 | .223801 | .225193 |
| Recent, at most one cent | 2,909 | .145326 | .144856 | .144830 | .144851 |

The four revisions including the blend passed against midpoint on both all-width panels. No new method passed against the existing role revision. The recent tight comparison passed only on log loss for role and direct. The earlier tight panel had 18 games, below the inference minimum. The recent tight workload revision generated 63 signals. Six, five and three met the delayed price and volume rules at one, three and five minutes. None cleared the economic tests.

## W466–475 · Why profit disappeared under delay

[Attribution protocol](friction.md) · [All five stats](friction.json) · [Price concession protocol](limits.md) · [Individual prints](limits.json) · [Original tape](../halftape/README.md)

For 50,080 recent halftime lines, 90.1% of the quarter revision's Brier improvement came before crossing the quoted interval. A further 5.6% came between the quote and the fee-adjusted price. The remaining 4.2% beyond fees was positive under both game and week resampling. This last component rewards larger predicted surpluses and assumes immediate access. It does not imply a positive delayed return. The earlier sample failed that last test.

Simulate one unit on the highest expected surplus per player-game of at least one cent after modeled fees. Each delay is a separate scenario. Count a delayed match only at the original limit or better with observed minute volume before the first recorded third-quarter play. Values are total net dollars with one dollar per winning unit.

| Recent quarter revision | Signals | Instant, ideal | 1 min | 3 min | 5 min |
|---|---:|---:|---:|---:|---:|
| All widths | 503 | +32.33 | −.86 | +4.50 | +.36 |
| Tight | 367 | +21.09 | −.55 | +4.33 | +1.41 |

The all-width one-minute replay matched 71 signals. The 432 missed positions would have earned 33.63 net in the hypothetical instant replay. Better prices on the matches saved .44. Thus +32.33 − 33.63 + .44 = −.86. Missing a position can avoid a loss too. The report separates missed gains and losses.

For tight lines we checked individual trades at six delays. Fix the chosen side and allow a higher price only when the original estimate still clears a one-cent surplus after the rounded fee. At one second the 367 signals split into 282 without a same-side aggressive trade during the next minute, 14 below one unit at the first timestamp, 16 too expensive and 55 qualifying prints. The original cap admitted 51. The flexible rule changed simulated net from +1.71 to +2.93, with an adjusted game interval of [−6.02, +12.87]. Flexible results at five and thirty seconds were −.08 and −1.16. Neither calendar passed. Another participant's print cannot prove availability to us.

## Reproduce and interpret

Run `sh research/reconcile/replay.sh` at the repository root in the CPU research environment with W29, W343, W353, W383, W391, W410 and W443 caches. The eight reports are compared byte for byte. No live journal or network access is required.

Clocks are reconstructed from the fixed source vintages. Soccer decisions occur 30 minutes before kickoff and feedback 12 hours after kickoff. The rate and blend fits use only prior released test outcomes. Perturbing unreleased pairs preserved 18,440 earlier team predictions and changed 18,342 later ones. We repeated learning with 48 hours of extra delay. We use 20,000 paired resamples separately by fixture and UTC week, simultaneous intervals within each planned family, both chronological halves and removal of the best game. See the individual protocols for thresholds. Repeated research on these calendars limits the evidence from any one test.
