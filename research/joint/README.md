# W66–76 · Joint scores and paired NBA props

December 14, 2026 · [Forecast APIs](../../docs/joint.md) · [Offline replay](replay.sh) · [Prospective test](pilot.md)

**The strongest NBA result came from modeling overlap between a player's stats.** Among 5,859 pairs of one-cent quotes in 321 games, a rule chosen after inspecting the data improved four-outcome log loss from 1.35039 to 1.31716. That comparison is against multiplying the two individual midpoint probabilities. We had no quoted price for the combined bet. It cannot establish a return after costs.

## W66–69 · Can we predict both teams' scores?

[Plan](plan.md) · [Replay](replay.py) · [Results](report.json) · [Follow-up protocol](controls.md) · [Controls](controls.json)

Joint basketball score modeling has a precedent in [bivariate Gaussian NBA forecasting](https://www.cs.toronto.edu/~gdahl/papers/dpmfNBA.pdf). Our model constructs a discrete table of two scores, keeping the issued margin probabilities fixed. For each possible margin we separately normalize total probabilities over feasible integer scores. This preserves the draw convention, excludes negative scores and requires the same parity for margin and total. There is no sampling error from simulation.

* NBA uses W15 margin and W1 autoregressive total forecasts at T−30 with W55 expanding margin scales. NFL uses W56 margins and a running league total with team adjustments learned from earlier released lines, falling back to earlier scores. Each competition has its own state. Earlier outcomes go into the variance estimate only after their release.
* The dependence model shifts the projected total using a regression on each hypothetical margin. The frequency model also reweights individual team scores using past observed versus expected counts. It leaves every margin probability unchanged.
* Replacing later scores changed 3,056 later NBA and 908 later NFL adjustments. It left all earlier parameters untouched, including six NBA and seven NFL games still pending. This tests the new model with upstream forecasts held fixed.

Lower scores are better. RPS measures the error across cumulative total thresholds. Exact loss is the negative natural logarithm of the probability of the observed pair of scores. The first eight comparisons use simultaneous 95% intervals from 10,000 paired weekly resamples within season.

| Games | Model | Exact loss | Total RPS |
| --- | --- | ---: | ---: |
| NBA 8,289 | Base | 7.64652 | 10.46833 |
| | Dependence | 7.64584 | 10.47328 |
| | Frequency | 7.64909 | 10.46934 |
| NFL 1,359 | Base | 7.16037 | 7.47750 |
| | Dependence | 7.16194 | 7.48097 |
| | Frequency | 6.87706 | 7.47914 |

NBA dependence worsened total RPS by .00495 [+.00038, +.00955]. NFL frequency improved exact score loss by −.28331 [−.33301, −.23519] and improved every evaluation season. On 1,348 regular-season decisions excluding pushes, over Brier was .25436 versus .24980 for normalized archive prices.

W68 compared the model with a simple histogram of prior team scores, using the same forecast margin. That control already scored 6.89732. The incremental improvement was −.02026 [−.04397, +.00314]. Dropping the dependence shift scored 6.87689. The stronger comparison failed.

W69 excluded postseason games from all updates and verified that all regular-season forecasts stayed identical. The [NFL postseason overtime rules](https://operations.nfl.com/media/gsaaatbb/2023-rulebook.pdf#page=71) require a winner, so playoff draws received zero probability. Across 122 games in ten playoff runs the base, histogram and frequency models scored 7.11511, 6.85606 and 6.84563. The change against the histogram was −.01044 [−.08234, +.05182] using seasons as clusters. The score grid imposes integer constraints but does not encode every legal NFL scoring sequence.

## W70–71 · Does overtime help explain NBA totals?

[Protocol](overtime.md) · [Overtime results](overtime.json) · [Event comparison](pairs.md) · [Results](pairs.json)

Learn two total-error distributions using previously released games with and without overtime. The duration check accepts clock discrepancies up to 30 seconds against 48 minutes plus five minutes per extra period. Verify both teams' durations and the official point total. Estimate overtime frequency in six absolute-margin bands. Compute the mixture over **all** possible margins before tipoff. The league-rate control uses the same two residual distributions.

Among 8,289 games, 435 went to overtime. The conditional approach predicted 5.16% on average against an observed 5.25%. For games with projected margin below three points, the corresponding rates were 5.78% and 6.48%. For seven or more they were 4.29% and 4.46%.

* Exact loss improved in all seven seasons ending 2020–26. It fell to 7.64081, a change of −.00572 [−.01054, −.00162] against W66 base and −.00294 [−.00559, −.00037] against the league-rate mixture. The separate partial 2026–27 change against base was −.00707 [−.01806, +.00767].
* Neither total RPS nor the separate overtime Brier comparison was conclusive. W71 paired the over with a home win, home cover, margin within five and margin at least twenty. After removing pushes, the product of the same marginal probabilities scored slightly better in all eight comparisons. All intervals included zero. The closing thresholds serve as diagnostics applied after forecasting.

## W72–74 · Dependence between two player stats

[Protocol](players.md) · [Count results](players.json) · [Market scope](quoted.md) · [Quoted results](quoted.json)

The [count copula literature](https://www.cambridge.org/core/services/aop-cambridge-core/content/view/B1857CBA9F03491F6CD41B85A553E977/S0515036100014963a.pdf/div-class-title-a-primer-on-copulas-for-count-data-div.pdf) and [checkerboard approach](https://www.sciencedirect.com/science/article/pii/S0047259X17301896) motivated a small rank table. In our implementation each discrete outcome occupies a probability interval. Split one observation fractionally over the 6 × 6 table, then alternate row and column scaling to preserve the marginal forecasts. Each pair learns from earlier appearances only. Results enter by release time. Inputs and player distributions come from [W24](../universal/README.md).

All six same-player exact-count comparisons favored the joint model across 25,775 appearances in 2025–26. All simultaneous intervals excluded zero, and the signs persisted with two extra days of feedback delay and on 7,328 later appearances. The largest change, points with made threes, reflects a direct scoring relationship. The model can still assign probability to impossible exact counts. The W75 repair below addresses binary thresholds only.

| Count pair | 2025–26 exact loss change | Partial 2026–27 |
| --- | ---: | ---: |
| Points and rebounds | −.04093 | −.04031 |
| Points and assists | −.01727 | −.01579 |
| Points and threes | −.22968 | −.24463 |
| Rebounds and assists | −.02174 | −.02427 |
| Rebounds and threes | −.00696 | −.00808 |
| Assists and threes | −.00539 | −.00607 |

Next evaluate at actual quoted thresholds using the same 6,466 W25 quotes. Add points + rebounds + assists (PRA) as a fifth stat. Use the two observed midpoints as marginals. Only pairs with two graded outcomes enter probability scores. Average pairs within game and give each eligible game equal weight. The four-category loss evaluates both hits, either hit alone, or neither. Brier here evaluates both hits together.

* **Same player.** In 5,859 pairs across 321 games, exact loss changed by −.02539 [−.04542, +.00964] and Brier by −.00287 [−.00615, +.00178]. The earlier archive supplied 276 pairs across 161 games, compared with 5,583 pairs across 160 recent games. The recent period covers only four weekly clusters. Removing all pairs with overlapping counts left 3,487 pairs, with exact loss change +.00751 [−.00291, +.02551].
* **Different players.** For the 84,307 pairs across 414 games, learn from previously released binary quote outcomes, pooling by stat pair and whether the players are teammates. Each game contributes one total unit of training weight within each group. Log loss worsened by +.00085 [−.00042, +.00214]. Both-hit Brier was essentially flat. The reported W24 sensitivity here uses the same learned dependence with W24 individual probabilities.

## W75 · Enforce scoring constraints

[Follow-up](logic.md) · [Changes for each affected pair](logic.json)

For example, three made threes guarantee nine or more points. Across 26 threshold pairs with a logical implication, multiplying midpoints put an average of 12.82% on the impossible cell. W73 reduced that to 3.58%. The explicit constraint removed it entirely. None required a change to either quoted probability.

| Same-player policy | Four-category log loss | Both-hit Brier |
| --- | ---: | ---: |
| Product of quoted midpoints | 1.350394 | .194025 |
| W73 learned dependence on every pair | 1.325003 | .191152 |
| Exact implications only | 1.349900 | .193982 |
| Exact implications and dependence on overlapping counts only | 1.317159 | .189863 |

For the last row, the changes versus independence were −.03323 [−.05479, −.00068] and −.00416 [−.00835, −.00004]. The differences against W73 were inconclusive. The special treatment of overlapping counts was chosen after W73. The intervals adjust for eight W75 comparisons and cannot undo that selection. The earlier archive alone had an inconclusive −.01660 log loss change. No simultaneous combined-contract prices, order priority or fills were observed.

## W76 · December 14 prospective test

[Trial rules](pilot.md) · [Export](export.json) · [Recorder](pilot.py)

Freeze the ten dependence tables on 33,103 prior appearances. Pair the W11 recorded snapshots at T−30 with the frozen model. Compare independence, W73 and W75. Require fresh quotes and a matching final parent decision. Keep a separate append-only SQLite ledger. Score only after results have arrived and at least 12 hours have passed since tipoff. This is a delivery and scoring test on one slate. No orders. The local process stops December 15 at 19:00 UTC. Its status and scores are in `.data/joint/status.json` and `.data/joint/grade.json`.

Run `research/joint/replay.sh` from the repository root in the research environment with the W1, W11, W17, W24–25, W55–56 and earlier pinned caches. It checks seven reports and the frozen export offline. The bounded local recorder is a separate process. Running the historical replay does not start it.
