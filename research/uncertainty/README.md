# W55–61 · Can we predict the size of our mistakes?

December 14, 2026 · [API](../../docs/uncertainty.md) · [Plan](plan.md) · [Execution protocol](replication.md) · [Attribution plan](attribution.md) · [Replay](replay.sh)

**Keep the simple error scale as a benchmark.** The larger model made money on recent NBA settlement simulations. We could not distinguish the incremental return from sampling noise, and matching a price in a minute bar does not establish an executable fill. No live model or order was changed.

## W55–56 · Walk forward across seven competitions

[NBA](nba.json) · [Transfer](transfer.json) · [Code](replay.py)

Use the same point forecast for each comparison. Learn only from outcomes released by the decision, including the reconstructed historical reporting delays. Changing all later outcomes left 9,173 earlier forecasts identical, including six with unresolved outcomes. It changed 3,056 later estimates. This check holds the upstream point forecasts fixed. There is also a separate 48-hour reporting delay stress.

Lower scores are better. Exact loss is negative log probability assigned to the realized margin. Ranked probability score (RPS) sums squared errors over the cumulative distribution. Compare within each row. We used 10,000 paired resamples of weeks within seasons, with four simultaneous comparisons per study.

| Sample | Games | Expanding exact | Portable exact | Expanding RPS | Portable RPS |
| --- | ---: | ---: | ---: | ---: | ---: |
| NBA, seasons ending 2020–26 | 8,289 | 3.99560 | 3.99544 | 7.54598 | 7.54860 |
| NFL | 1,359 | 3.86787 | 3.86872 | 7.28788 | 7.28644 |
| Five soccer leagues | 5,256 | 1.87249 | 1.87342 | .86634 | .86647 |

The portable model uses strength, season experience, rest and past errors. Adding rotation, availability and style inputs to NBA gave 3.99576 and 7.55012. Every primary difference interval included zero. The nominal 80% interval covered 82.59% of outcomes with the full model versus 81.04% expanding. It also widened from 33.63 to 34.81 points. The lowest and highest predicted quintiles had estimated RMSE 12.51 and 14.24 against observed 13.02 and 13.85. The spread between groups was overstated.

NBA uses the [W15](../impact/README.md) T−30 point model, with the partial 2026–27 season shown separately in the report. NFL and soccer use [W21](../universal/README.md) forecasts and [W45](../margins/README.md) previous-season scoring multipliers fit separately by league.

## W57–58 · Extracting information from market prices

[Results](market.json) · [Code](market.py)

Convert two winner prices to the same home orientation. Find a score distribution that preserves the mean winner probability. Use the W44 historical weights and a baseline scale of 13. For W57 multiply 13 by the full W55 forecast divided by expanding RMSE, then solve again. Give each game equal weight, including when it has many spread lines.

On 355 games and 8,675 usable spread books, the full model scored .166962 Brier, the unchanged winner anchor .166541 and the spread midpoints .166647. On 4,829 books with width at most one cent, those numbers were .197406, .196984 and .197365. The simultaneous intervals include zero.

W58 fits the scale to the spread midpoints themselves, on 369 games. All had at least three prices. The scale ranged from 11.75 to 14.50, with median 13.25. Exact loss changed by −.00382 [−.01419, +.00536] and RPS by −.00724 [−.03968, +.02089]. Using the same spread prices to evaluate trade selection would be circular.

## W59 and W61 · What created the recent paper return?

[Stress](stress.json) · [Attribution](attribution.json) · [Entry code](execution.py) · [Marking code](attribution.py)

One contract per game at most. Take the highest estimated surplus of at least one cent, net of the [W39 assumptions](../bridge/README.md). Charge the initial limit plus 7% of price times its complement, rounding the total debit upward to a cent. Require an observed ask at or below that limit in the exact entry minute. The volume column additionally requires positive reported volume that minute. Volume can belong to another transaction. Quote lag affects prices only. Each row is a separate replay of the same dates. Do not add the rows.

| Quote lag | Entry delay | Signals | Matches | Settlement net | With volume | Net with volume | Simultaneous 95% interval, cents per signal |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 1 min | 157 | 93 | +665¢ | 12 | +31¢ | [−2.04, +11.01] |
| 0 | 3 min | 157 | 79 | +593¢ | 11 | +238¢ | [−2.52, +10.28] |
| 0 | 5 min | 157 | 74 | +590¢ | 11 | +67¢ | [−2.26, +9.88] |
| 1 min | 1 min | 160 | 88 | +807¢ | 11 | +166¢ | [−0.85, +11.34] |
| 1 min | 3 min | 160 | 68 | +418¢ | 9 | +193¢ | [−2.40, +7.77] |
| 1 min | 5 min | 160 | 77 | +675¢ | 9 | +50¢ | [−1.07, +9.66] |

The resampling unit was the Eastern game date (49 dates). Unmatched signals contribute zero. All six simultaneous lower bounds had to be positive. All six failed. At zero quote lag, 41 matches occurred at all three delays. They accounted for +565¢. This dependence is why different delays cannot count as separate replications. Stress results also include missed orders and an adverse scenario matching an additional 25% of missed winners and 50% of missed losers.

W61 compares full returns against a fixed scale and a trailing league-wide scale. All twelve paired intervals for incremental net per eligible game include zero. At a one-minute delay with current inputs, 83 of the 93 matches had two-sided quotes available at T−5 using the same two-minute carry rule. Midpoints moved +41¢ in aggregate in the chosen direction. Marked against entry cost including fees, they were down 131¢. The same 83 finished up 790¢. All six midpoint marks were negative after entry costs. A midpoint is a diagnostic valuation without any assumption of an executable exit.

## W60 · Earlier-season replication

[Collection](archive.py) · [Offline verification](verify.py) · [Decision rule](replication.md)

[Earlier results](earlier.json) · [Archive](archive.json) · [Grader and output hashes](verified.json)

**The frozen rule failed its replication criteria.** The 2025–26 archive covered 1,229 eligible W7 games, one without a qualifying spread. We selected all 14,514 eligible contracts open at T−30 across 1,228 games. The offline grader reconstructed 901 W38 histories and verified the 13,613 other responses from the [historical data interface](https://docs.kalshi.com/getting_started/historical_data). Earlier studies used some of these results and 1.5-point markets. This is a historical test with different contracts from W59.

| Quote lag | Entry delay | Signals | Matches | Settlement net | With volume | Net with volume | Simultaneous 95% interval, cents per signal |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 1 min | 388 | 229 | +756¢ | 69 | −235¢ | [−3.25, +7.39] |
| 0 | 3 min | 388 | 203 | +840¢ | 47 | +130¢ | [−2.13, +6.77] |
| 0 | 5 min | 388 | 214 | +357¢ | 52 | +50¢ | [−3.69, +5.94] |
| 1 min | 1 min | 388 | 222 | +570¢ | 69 | −431¢ | [−3.31, +6.52] |
| 1 min | 3 min | 388 | 202 | +313¢ | 47 | +17¢ | [−3.39, +5.15] |
| 1 min | 5 min | 388 | 217 | +356¢ | 54 | −37¢ | [−3.53, +5.91] |

All six net intervals included zero and three volume checks were negative. With current inputs 117 signals matched at all three delays and accounted for +737¢. At five minutes, dropping the single best date left +11¢. The overlapping totals measure sensitivity to execution assumptions. These are simulations at the quoted limit with one contract per selected game. No row establishes actual fills.

At zero quote lag, 1,222 games had 10,156 usable books. Game-weighted Brier was .193481 for W57 and .193314 for the spread midpoint. On 3,291 one-cent books across 1,073 games W57 scored .212097 vs .212455. Both paired intervals included zero. The [separate availability study](../liquidity/README.md) uses the same archive and preserves these original decisions.

Run `research/uncertainty/replay.sh` using the research environment and the W7, W15, W21, W38–40 and W44 source caches. The script checks completed reports and stays offline. Initial acquisition uses `STATSEYE_OFFLINE=0 python -m research.uncertainty.archive` and can resume from the local cache. On completion run `python -m research.uncertainty.verify`. It validates every reconstructed bar, event, term, payout and source hash before writing `.data/uncertainty/earlier.json` and its verification record. The optional macOS launchers run once in the current session. The offline grader waits on the acquisition lock. No broker or CI is involved.
