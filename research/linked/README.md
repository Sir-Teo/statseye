# W77–89 · Predicting several outcomes for one player

December 14, 2026 · [API and examples](../../docs/events.md) · [Historical replay](replay.sh) · [Local paper protocol](pilot.md)

**Use the joint model for research on related outcomes. Keep the existing individual forecasts.** The strongest result was a reduction in whole-player log loss when market probabilities were linked using historical player performance. The effect remained on player-games outside our original selection. We have no combined executable quote for those outcomes. The individual trading tests failed their cost and delay requirements.

## W87 · What was the probability of the actual combination?

[Protocol](replication.md) · [Code](replication.py) · [Results](replication.json)

We used the [W42 archive](../bridge/README.md) of 84,855 NBA player contracts across 355 games. At 30 minutes before scheduled tip, 21,116 had a one-cent spread and a two-sided price at most two minutes old. For each player and stat we selected the available tight strike closest to a 50% midpoint, breaking ties by lower strike and then ticker. This left 12,447 thresholds. We could verify 3,365 multi-stat outcomes across 341 games. Another 190 multi-stat groups lacked a complete grade.

For a player with three thresholds, each model forecasts all eight possible hit and miss combinations. Score the probability assigned to the actual combination using negative natural log probability. Each player-game gets one vote. Compare models within a row because the number of questions varies.

| Player-games | Independent midpoints | Legal outcomes only | Sports tree | Market tree |
| --- | ---: | ---: | ---: | ---: |
| All 3,365 | 2.07312 | 2.05387 | 1.92257 | **1.90759** |
| 1,494 outside W25 | 1.80463 | 1.79638 | 1.71095 | **1.69149** |

The market tree lowered loss by 7.12% versus the legal-outcome baseline. The difference was −.14628 with game bounds [−.16889, −.12376] and week bounds [−.17653, −.10612]. Outside W25 it improved 5.84%, with game bounds [−.13123, −.07937] and week bounds [−.13033, −.05953] in log loss units. The market tree also beat the sports tree by .01498 overall. The comparison is against synthetic combinations of single-contract midpoints. No actual joint-market price was available.

The outside group excludes any player-game in W25, even when the strikes differ. Its dates still overlap earlier research. Eight weeks of observations and repeated exploration limit inference. The five contrasts are adjusted within each panel separately.

## W77–80 · Learning dependencies and withholding prices

[Plan](plan.md) · [W25 inputs](panel.json) · [Joint scores](space.json) · [Residual and execution results](corrections.json)

* **W77** starts with the [W24 distributions](../universal/README.md) conditional on an appearance. Historical dependence comes from [W72–73](../joint/README.md), learned only from earlier released results. Link points to made threes and the three PRA components to PRA whenever both questions exist. Form the exact tree distribution, then remove outcomes inconsistent with the integer counts. At most five questions require 32 cells. The W87 market tree replaces the starting probabilities with market midpoints and retains the same dependence rule. Conditioning moved W87 market marginals by .079 percentage points on average.
* **W77 on W25** had 2,980 player-games, 1,807 with multiple quoted stats and 1,794 with multiple graded stats. Log loss fell from 1.97958 for the independent sports model to 1.96752 with legal outcomes and 1.83044 with the tree. Improvement over independence was .02504 in the previous archive and .16613 in the recent one. The previous archive had no PRA questions.
* **W78** hid each target price and softly updated the tree from the other prices. All 12,932 direct price substitutions preserved the held-out estimates. Selection of the questions still uses prices. On 6,418 graded contracts, Brier fell from .242079 to .241130. The game interval for the difference [−.001936, +.000011] included zero. The week interval [−.001781, −.000561] did not. The actual midpoint scored .239976.
* **W79** used released results to learn a correction to the current price. The control scored .239862, adding the linked feature scored .239865 and the previous W17 scored .239355. Adding the linked feature to W17 scored .239360. None of the five comparisons cleared both interval tests.
* **W80** retained all 6,466 contracts, including 48 without a graded appearance. A W17 update produced 884 signals. At one minute 545 matches showed +$10.00. Requiring observed volume left 96 matches totaling −$1.05. At three and five minutes the volume totals were −$4.50 and −$0.31. The other model produced just 50 signals. Neither passed.

## W81–83 and W88 · Predicting the next midpoint

[Protocols](movement.md) · [Ablations and round trips](movement.json) · [Earlier decision](ladder.json) · [Stronger controls](replication.json)

After the W80 five-minute result, we compared a static price model with one adding the discrepancy between W24 and the price. Include pooled and per-stat terms. Refit on the past using ridge penalty 10, no intercept and a maximum change of eight percentage points. Every tied decision uses the same earlier information. A future midpoint enters feedback one minute after its bar. Never fill a missing outcome in the primary score.

Across the two W25 archives, 4,160 of 6,466 five-minute midpoints were observed. Adding the sports discrepancy reduced mean squared error 1.59% against the price-only regression. Almost all of that came from the recent archive. Freezing coefficients after the older archive made sports slightly worse on recent games. Including the linked feature produced no reliable additional gain. None of the four forecasts covered the projected spread and modeled fees on a round trip.

In the recent archive alone, we reconciled all 5,253 initial prices and ages to their W42 histories and restarted from zero adjustments. W88 adds one- and three-minute movement at the target and neighboring strikes plus interpolation discrepancies. The sports model also has a simpler variant that only uses price, age, stat and W24.

| W88, 3,538 observed targets | Five-minute squared error change vs unchanged price |
| --- | ---: |
| Ladder features | −0.19% |
| Simple sports model | −2.47% |
| Ladder and sports | −2.48% |

The combined model beat the ladder model by 2.30%, improving in all four weeks. Removing the single largest game contribution retained 91% of the gain. The combined model did not reliably beat the simple sports model. Assuming all missing targets were unchanged reduced the advantage vs carry to 2.04%. The four-week sample makes time-based uncertainty especially fragile.

W83 moved the decision to T−35, before W24 is available. Across all tight strikes, 9,638 exact targets were observed from 21,123 decisions. The ladder regression raised error .26% versus unchanged price. A one-minute input lag raised it .11% on 9,505 observations. These are different contracts, dates and features from W88.

## W84–86 · All tight strikes and the settlement clock

[Plan](history.md) · [Replay](history.py) · [Results and timing audit](history.json)

At T−35 we formed a simple sports estimate for every strike using previous positive-minute player appearances, a half-life of 12 appearances and four prior observations at the current midpoint. Changing future player results left all 10,611 earlier estimates unchanged. Adding this feature to the ladder model raised movement error .29% against unchanged price. We then trained directly on payouts, including fractional settlement. At T−30 we also tested the W24 disagreement feature, assigning zero disagreement to 957 unavailable W24 rows.

| Payout mean squared error | T−35, 21,123 contracts | T−30, 21,116 contracts |
| --- | ---: | ---: |
| Midpoint | .188259 | .187583 |
| Ladder | .188377 | .187753 |
| Player history | .188333 | .187587 |
| Ladder and player history | .188450 | .187757 |
| W24 adjustment | unavailable | .187485 |
| Ladder and W24 | unavailable | .187664 |

The apparent gain for W24 had game bounds of [−.000308, +.000112] and week bounds of [−.000393, +.000186]. At T−35 the combined strategy signaled 1,015 times. Simulated net totals at one, three and five minutes were −$2.60, −$0.41 and −$0.48. Requiring positive volume left 18, 15 and 11 matches. No model passed all conditions.

**Timing correction to the original plan.** At T−35 three selected contracts settled after scheduled tip plus 12 hours and 21 had later metadata updates. At T−30 those counts were one and 20. For payout training we waited until the latest of the 12-hour rule, reported settlement timestamp and metadata update timestamp. The largest forecast change across all arms was .003863. The report includes the original assumed-clock error for comparison. Historical timestamps still cannot prove local receipt. Player performance uses the independent historical box-score release convention.

We found 18 discrepancies between 20,193 verified player outcomes and payouts at T−35, and 16 among 20,036 at T−30. We kept both labels without substituting one for the other. Their cause is unresolved. W86 has incomplete post-decision price coverage and no execution simulation.

## Interpretation and verification

All results above are retrospective. Intervals use 20,000 paired draws, clustering separately by game and by UTC week, stratified by archive when two archives are present. Each family uses Bonferroni-adjusted 95% intervals. Adjustments do not cover earlier exploration, the entire research program or the choice of archives. Closely related outcomes on one player are dependent. The W25 and W42 samples overlap.

Paper execution holds side and limit fixed. A one-contract signal requires at least one cent of forecast surplus after the modeled fee. The main fee assumption rounds the debit including 0.07 × price × (1 − price) up to cents. W80 also tests finer precision. Each delay is a separate scenario. W82 includes a second crossing and fee and holds through settlement when an exit is missing. Bar prices and reported volume do not establish a fill, available quantity or priority.

Use the pinned W14, W17, W24–25, W42 and W72–73 caches in the original numerical environment. Raw archives and per-question arrays stay local. The offline replay verifies seven reports byte for byte. It never starts a live worker.

```sh
source .data/arena-env/bin/activate
./research/linked/replay.sh
python -m pytest -q research/test_linked.py tests/test_events.py tests/test_threshold.py
```

## W89 · December 14 prospective check

[Protocol](pilot.md) · [Model identity](pilot.json) · [Local worker](pilot.py)

The separate local recorder uses the read-only W11 ledger and W76 dependence tables frozen on 33,103 historical appearances. It covers the 11 scheduled NBA games, records forecasts before the T−30 deadline, checks each against the final eligible parent and grades player-games only after label receipt and at least 12 hours after scheduled tip. The model is fixed. A missed final parent counts as missed. This one-slate exercise tests delivery and scoring. It cannot establish profitability.

The computer must remain awake and logged in with the upstream collector operating. The recorder ends December 15 at 19:00 UTC. It has no exchange connection. Check `.data/linked/status.json` for collection and `.data/linked/grade.json` for grading.
