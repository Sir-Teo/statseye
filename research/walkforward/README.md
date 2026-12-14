# W1 · Autoregressive NBA backtests

December 13, 2026. **Keep the player-history model in research.** It improved the accuracy of tight prop probabilities in this sample. Simulated net returns changed sign under longer execution delays and coarser fee rounding. The stronger game model still trailed closing lines.

The [initial plan](plan.md) covers previously examined archives. The stronger scoring baseline, delayed labels, shuffled histories and later dates are [follow-up checks](robustness.md). All results are exploratory. No live forecasts were rewritten and no orders were placed.

## How the replay works

1. Forecast 30 minutes before tip. Group all simultaneous decisions. Release historical outcomes at tip plus 12 hours. For later games with receipt timestamps, also require actual receipt. A result released exactly at the cutoff is eligible.
2. Compare a Monday UTC refit with the same model refreshed whenever additional outcomes become available. Both use the archived pregame features at every decision. A third model also uses the last available error and an exponentially weighted average of errors with 25% weight on the newest observation.
3. For games and players, the lagged errors come from earlier online forecasts without prices. Track teams separately, reverse the margin sign for the away team and expire histories after 90 days. Fit standardized ridge on released examples only, updating sums and cross-products on CPU.
4. For player props, track the over indicator minus the prior market midpoint for that player and stat. Use one representative threshold per game, player and stat. Thresholds may differ between games. Keep the underlying sports distributions fixed. Update the dependence among points, rebounds and assists, then refit the adjustment to market probabilities using sports projections and injury revisions.

## Games and players

After the 2016–17 warm-up, the [season results](longrun.json) cover nine complete regular seasons and part of 2026–27. The two archives initialize pregame histories separately at the 2022 boundary. Regression statistics carry across. The 11,104 games had 6,997 decision times, 1,491 distinct online training states and 233 weekly states. Player scores cover 228,710 appearances with a profile and positive minutes. We also forecast players who sat out, excluding them from conditional model training and scoring.

Lower is better in both tables. MAE is mean absolute error in the units of the target. Brier is mean squared probability error.

| Target | Weekly | Online | Online with lagged errors |
| --- | ---: | ---: | ---: |
| Win Brier | 0.214539 | 0.214552 | 0.214487 |
| Margin MAE | 10.6260 | 10.6269 | 10.6235 |
| Total MAE | 14.8178 | 14.8195 | 14.8155 |
| Minutes MAE | 4.7491 | 4.7468 | 4.7397 |
| Points MAE | 4.4934 | 4.4929 | 4.4914 |
| Rebounds MAE | 1.8955 | 1.8952 | 1.8949 |
| Assists MAE | 1.2984 | 1.2982 | 1.2976 |
| Made threes MAE | 0.8550 | 0.8550 | 0.8547 |
| Points + rebounds + assists MAE | 5.8721 | 5.8709 | 5.8676 |

The original baseline omitted team scoring history. Adding lagged errors cut total MAE from 16.655 to 15.493. Once both models used rolling team scoring features and a trailing league average, the gain fell to 0.0023 points. The 95% weekly block interval for the difference was −0.0245 to +0.0188.

On 11,102 matched games, closing totals and spreads had MAE of 14.350 and 10.267 versus 14.816 and 10.624 for the autoregressive forecast. On 1,328 matched winner prices, closing Brier was 0.198285 versus 0.208876. Closing lines have a timing advantage. We used them only for comparison.

## Player props

The [exchange replay](props.json) uses a separate, much shorter archive. After at least 21 days of training, four evaluation weeks covered 160 games and 9,933 scored props. The tight subset had 5,209 props with spreads up to one cent and quote ages up to 120 seconds. There were 99 decision times, 24 online training states and four weekly states. The weekly scores reproduce the [earlier comparison](../next/README.md) within 1e-12.

| Tight prop forecast | Brier |
| --- | ---: |
| Market midpoint | 0.239168 |
| Weekly sports blend | 0.239256 |
| Online sports blend | 0.239264 |
| Weekly joint model with injury revisions | 0.239269 |
| Online joint model with injury revisions | 0.239245 |
| Online joint model with revisions and player history | 0.238757 |
| Same model with training outcomes delayed an extra day | 0.238918 |

The player-history model improved on the midpoint in three weeks out of four and across all five stat categories in aggregate. The paired difference was −0.000410. Resampling whole games 10,000 times gave a 95% interval of −0.001054 to +0.000239. Removing the five games contributing the most improvement left −0.000142. With all spreads included, Brier was 0.236379 versus 0.236705. The extra-day test delays labels, leaving archived pregame features fixed.

In [100 shuffled replays](checks.json), we reassigned each pair of lagged errors to a random player within the same decision time and stat before fitting and predicting. Median Brier was 0.239290. None matched the original result. This tests whether the identity attached to the history matters in this sample. Differences in player roles and repeated testing limit the inference.

## Execution sensitivity

Include 44 nonparticipants for 5,253 contracts and use recorded exchange settlements, including fractional payouts. Simulate one contract when the forecast exceeds the ask by at least one cent after fees. Count a match only if the delayed same-side quote on that ticker is at the original limit or better. Historical candles cannot establish queue position or actual fills. The estimated fee is `0.07 × ask × (1 − ask)`. Rounding the total debit up changes which signals qualify.

| Simulated net for player-history model | 1 minute | 3 minutes | 5 minutes |
| --- | ---: | ---: | ---: |
| Debit rounded up to $0.0001 | +$4.06 | −$5.43 | −$4.67 |
| Debit rounded up to $0.01 | −$2.26 | −$9.54 | −$8.55 |

With finer fees and one minute of delay, 719 signals led to 534 observed later quotes and 474 matches across 142 games. Gross was $12.06 and fees were $7.9954. Two of four weeks were profitable. The game-resampled 95% interval for mean net per match was −3.43¢ to +5.39¢. The online injury model without lag features made +$5.90, +$5.24 and +$0.60 in the same three fine-fee scenarios. It remains an exploratory comparator.

## Later dates and replication

The [later replays](checks.json) reconstructed decisions from previously seen data. December 12 had eight games and 341 scored tight props. The player-history model trailed the midpoint, 0.242442 versus 0.241563. December 13 had four graded games at 8:45 p.m. Eastern and 206 scored props. The model led, 0.237509 versus 0.238614. One-minute simulated net with fine fees was −$2.55 and +$2.29 respectively.

December 12 lacked aligned injury changes, so revision indicators were zero. December 13 used recorded inputs and the first qualifying book within 90 seconds after each delay, unlike the historical minute candles. We kept the final archive correlation fixed on both days and updated regression and history with eligible December 12 outcomes. These reconstructions are separate from the live trial.

Run from the repository root with the existing arena environment, both pinned arena archives, frontier matrices, cached exchange and injury data, and local December 12–13 ledgers and settlement cache.

```sh
source .data/arena-env/bin/activate
bash research/walkforward/replay.sh
python -m pytest -q research
```

The offline script regenerates all three JSON reports and compares them byte for byte. Forecast arrays and the training trace stay under `.data/walkforward/`. The [tests](../test_walkforward.py) check release boundaries, simultaneous games, row order, future-label contamination, lag attribution, the shuffle control and agreement with past-only batch fits.
