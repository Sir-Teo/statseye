# W98–115 · Can sports forecasts anticipate later prices?

December 14, 2026 · [Replay API](../../docs/residual.md) · [Reproduce](replay.sh) · [Prior work on linked outcomes](../linked/README.md)

**Keep the sports residual as a candidate for predicting later prices. Keep the existing live outcome models unchanged.** A stronger NBA price forecast did little for settlement accuracy and none of the five broad payout models passed the execution test. The clearest cross-sport gain depended on fresh feedback. No orders were sent.

## NBA player prices

[Protocol](expansion.md) · [Coverage](expanded.json) · [Five-minute forecasts](transfer.json) · [Reissue and settlement](duration.json) · [Player exclusions](increment.json)

At 30 minutes before tip we used every W86 one-cent contract across 355 games. All 21,116 initial prices and ages reconciled to W42. The new paths also reproduced all five minutes of quotes, highs, reported volume and observation flags for the 5,253 W88 contracts. We matched 20,159 W24 player forecasts to the exact cutoff. The other 957 used the market midpoint. Participation and the existence of future quotes never determined eligibility.

The price model uses distance to 50%, its cube and age times distance. The sports model adds W24's estimated probability minus the midpoint. Both have pooled and stat-specific coefficients. The [portable learner](../../src/statseye/residual.py) reproduced the original NBA forecasts within 10⁻¹². It updates only after a five-minute target has been available for another minute. Errors below are mean squared **cents**, measured at the exact fifth minute. Lower is better.

| Panel | Observed / issued | Unchanged | Price model | With sports | Reduction vs price |
|---|---:|---:|---:|---:|---:|
| All | 12,772 / 21,116 | 1.65880 | 1.65682 | 1.63147 | 1.53% |
| Outside W88 tickers | 9,234 / 15,863 | 1.61498 | 1.61268 | 1.59605 | 1.03% |
| Also exclude W88 tickers from training | 9,234 / 15,863 | 1.61498 | 1.61261 | 1.59832 | 0.89% |
| Exclude all W88 player-games from training and scoring | 4,795 / 8,061 | 1.46163 | 1.45917 | 1.45547 | 0.25% |

* W103's outside-ticker gain appeared in all five statistics, seven of eight weeks and with equal game weighting. The change was −0.01663 cents² with simultaneous date bounds [−0.02750, −0.00792]. With missing targets imputed as unchanged, sports scored 0.93781 versus 0.94577 for price and 0.94010 unchanged. This sensitivity cannot identify the missing price.
* W114 removed all overlapping player-games. The difference against unchanged included zero. Freezing the correction after the median date left only 607 observed targets in this stricter sample, with inconclusive results. The corresponding full-panel freeze scored 1.75413 versus 1.77454 for price across 8,393 exact targets. This freezes the learned correction only. The upstream sports model continues its historical updates.
* W106 reissued after one or three minutes using an observed price and a stronger control that includes the intervening change. On outside tickers the sports feature reduced remaining error 0.55% after one minute and 0.22% after three. Only the first comparison against the fitted control excluded zero. Neither beat unchanged conclusively. Coverage differs across delays.
* W107 used the movement predictions directly for settlement. Sports scored .187562, price .187584 and unchanged .187583 over all 21,116. The sports minus unchanged interval was [−.00004835, +.00000763]. Fractional payouts remain in the score.

### Execution and transaction flow

[Execution plan](plan.md) · [Combination payouts](payout.json) · [Components](panel.json) · [Forecasts](replay.json) · [Execution](execution.json) · [Broad execution and timing](timing.json)

For one hypothetical contract, require at least 1¢ modeled surplus after the ask and a cost of 7% times price times its complement, rounding total debit up to a cent. Keep the original side and limit. Match at the observed ask if at or below the limit, else record zero. Each delay is a separate replay of the same signals. Additional scenarios require volume or use the worst quoted ask in the minute. Neither proves executable quantity or priority.

| W104 sports payout model | Signals | Matches | Gross | Net | Net requiring volume |
|---|---:|---:|---:|---:|---:|
| 1 minute | 169 | 89 | +$1.19 | −$0.51 | −$2.26 |
| 3 minutes | 169 | 66 | +$1.90 | +$0.60 | −$2.69 |
| 5 minutes | 169 | 60 | −$0.39 | −$1.57 | −$1.60 |

All five models failed the joint gate across 45 scenarios. W105 waited three minutes instead of one on just two signals. Net was −$0.74. The small overlap leaves little evidence on timing. W86's binary-appearance scores and the settlement scores here use different labels and denominators.

W98–101 used the [W91 and W95 trade samples](../combinations/README.md). The 366 main combinations with complete component prices scored .127093 at the trade, .129454 for the dependence model and .127153 with a learned convex blend. The fitted model weight averaged 0.74%. No adjusted comparison cleared zero.

We then reconstructed 16,683 component windows for 2,073 trades, confirming 21,072 prior price observations. With current quotes, adding signed transaction flow increased five-minute error from 0.87025 to 0.93560 cents² on 2,154 tight observed targets. The price-only model's small advantage over unchanged reversed on the two later dates. The linked model scored .179723 versus .178257 unchanged at settlement on 4,115 questions. Restricting execution to the first tight issue per ticker, that model lost $18.97, $20.10 and $23.84 across the three exact-quote delays. All six model and input-delay combinations failed. Sampling, activity and overlapping legs limit generalization.

## Soccer, tennis and NBA games

[W108 plan](duration.md) · [Cross-sport results](cross.json) · [Division and season challenges](challenge.json) · [Stronger references](reference.json) · [Incremental test](increment.json) · [Transfer stress](embargo.json)

We model half the difference between the two sides' closing probabilities, preserving draw mass. W108 uses price, prior movement and a rating forecast. Each competition learns separately. Against the initial price, WTA closing error fell 3.24% on 2,699 matches in 2026. W110 found a smaller, inconclusive 1.28% reduction on 2,823 in 2025. All four ATP/WTA season outcome intervals included zero. After the W34 synthetic delay and costs, all four simulated returns were negative. The NBA game comparison had only 973 paired prices and no conclusive improvement. The small outcome gain in five soccer leagues did not repeat consistently in 17 other divisions.

W109 reduced closing error 0.71–0.85% versus the initial average across four periods in those 17 divisions. W111 showed that a simpler fixed movement rule beat it in two earlier seasons. W112's multi-provider W33 model beat both the standalone model and a half-and-half blend in all four recent periods. W113 instead estimated one coefficient on the difference between the rating and the market to correct W33's own remaining closing errors. W115 excluded each target division from fitting that coefficient and also delayed its rating updates. Teams retain their own histories.

| Season ending | Matches | W113 reduction vs W33 | W115 reduction vs W33 | Divisions improved, W115 |
|---|---:|---:|---:|---:|
| 2024 | 6,046 | 0.49% | 0.34% | 13/17 |
| 2025 | 5,929 | 0.53% | 0.31% | 10/17 |
| 2026 | 5,882 | 0.64% | 0.26% | 9/17 |
| 2027 partial | 2,440 | 0.17% | <0.01% | 9/17 |

W113 cleared the adjusted closing comparison in all three complete seasons. Its actual result scores worsened slightly in each. W115 cleared the closing comparison in the first two seasons. Delaying both new inputs 28 days reversed all four closing gains. The W33 benchmark itself stays fixed. W113's adverse simulated return ranged from +20% to −67% by period. The inputs lack observed order books for these tests.

## Reproduction and interpretation

These are exploratory replays. All times use reconstructed availability. Archive overlap, correlated observations and earlier model choices limit inference. The paired 95% bootstrap intervals adjust for the planned comparisons within each wave only. W98–107 and W114 cluster by Eastern date, W108 by week and W109–113 and W115 by circular four-week blocks. See the additional protocols for [W109–110](challenge.md), [W111–112](reference.md), [W113–114](increment.md) and [W115](embargo.md). Date and week samples overlap between studies. The 2025 tennis season previously supplied warm-up history.

From the repository root use the research environment and pinned caches from [W21–22](../universal/README.md), [W26–29](../trust/README.md), [W33–35](../fixtures/README.md), [W86–88](../linked/README.md) and [W90–96](../combinations/README.md). The fixtures documentation includes source attribution for Football-Data and minmaxxxer's CC BY 4.0 tennis data. Local responses and per-question arrays stay under the ignored `.data/signals` directory.

```sh
source .data/arena-env/bin/activate
research/signals/replay.sh
python -m pytest -q research/test_signals.py tests/test_residual.py
```

The script disables downloads and byte-compares 14 reports. Initial public read-only minute retrieval used `STATSEYE_OFFLINE=0 python -m research.signals.archive` and the same command with `research.signals.expanded`. Both require upstream caches. A changed vendor response or numerical environment can invalidate a checksum. Investigate before replacing any reference.
