# W44–48 · How many points will separate the teams?

December 14, 2026 · [CPU API](../../docs/margins.md) · [Original plan](plan.md) · [Replay](replay.sh)

**The NFL margin correction improved forecasts in all five evaluation seasons.** It predicted the probability of landing exactly on an integer spread more accurately than a fitted Gaussian. On the question of which side would cover, market probabilities were stronger. We found no reliable NBA spread advantage after costs. Live forecasts remain unchanged.

## W44 · Combining NBA markets

[Source](market.py) · [Results](market.json)

Use 11,977 earlier NBA results with released closing lines to learn one multiplier per absolute margin. We fit before the first 2026–27 decision. Current closing lines never enter the forecast. Join 355 W39 games and 14 W40 games by verified source order, event and start time. Check every payout against the recorded margin. At T−30 use two winner books in home terms and up to 33 spread books. The W39 rules carry a quote through at most two missing minutes and clear it on a one-sided update.

Find the location on a 0.05-point grid that minimizes squared disagreement with observed spread midpoints. Give more weight to newer and narrower quotes. For the joint version give that entire family the same weight as the mean winner price. Fall back to the winner-implied distribution when fewer than three spreads are usable. Forecasts remain monotone across lines. Each game has equal weight. Lower Brier scores are better.

| Target | Input lag | Books or games | Raw | Joint | Joint minus raw, simultaneous 95% interval |
| --- | ---: | ---: | ---: | ---: | --- |
| Winner | 0 min | 369 | .207294 | .207617 | [−.000036, +.000684] |
| Winner | 1 min | 369 | .207340 | .207650 | [−.000047, +.000678] |
| Spread | 0 min | 9,073 | .166205 | .166087 | [−.000487, +.000266] |
| Spread | 1 min | 8,672 | .167558 | .167325 | [−.000643, +.000159] |

The joint forecast did slightly worse on winners in both windows. It improved point estimates on 5,126 one-cent spreads (.195677 vs .196007) and 1,936 near-even spreads (.247643 vs .248273) at zero lag. The winner-only distribution was numerically better on both subsets. Those comparisons motivated W48.

## W45–46 · Separate the winner forecast from the margin

[W45 replay](transfer.py) · [Results](transfer.json) · [W46 plan](condition.md) · [Replay](condition.py) · [Results](condition.json)

Start with the [W15](../impact/README.md) NBA team and rotation model and the [W21](../universal/README.md) adaptive ratings for NFL and five soccer leagues. Verify W15's saved file, event order and times. Rebuild W21 predictions and require the original forecast hashes. The ratings learn autoregressively. We refit the margin distribution once per season on earlier seasons with released outcomes. W45 changed future results while holding the upstream forecasts fixed and verified previous distributions stayed identical.

With fixed sport scales, exact-margin log loss improved from 3.99313 to 3.86931 for NFL and 1.88035 to 1.87015 in pooled soccer. NBA went from 4.02966 to 4.03060. The alternative NBA lagged model also showed no reliable gain. Corrections are estimated independently by competition. Soccer pools evaluation only.

W46 estimates slope and residual scale on each training window and preserves all original away/draw/home probabilities in both arms. The exact-margin log loss measures probability assigned to the observed score difference. Ranked probability score (RPS) sums squared cumulative probability errors across all thresholds. Compare within a sport. Negative changes favor learned weights.

| Competition | Games | Fitted Gaussian log loss | Corrected log loss | Change, simultaneous 95% interval | RPS change, simultaneous 95% interval |
| --- | ---: | ---: | ---: | --- | --- |
| NBA | 2,815 | 4.02840 | 4.02922 | +.00082 [−.00761, +.00919] | +.00315 [−.00763, +.01414] |
| NFL | 1,359 | 3.97127 | 3.86706 | −.10421 [−.13597, −.07171] | −.03477 [−.05115, −.01661] |
| Five soccer leagues | 5,256 | 1.87410 | 1.87123 | −.00287 [−.00570, +.00010] | −.00045 [−.00107, +.00015] |

All five NFL seasons improved on both measures. Using just historical absolute-margin frequencies and the same outcome probabilities scored 3.91078 and 7.43964 in NFL. That is a useful control because the common score differences alone explain part of the gain. Soccer's improvement is uncertain under the stronger comparison. When conditioning on NBA winner quotes, learned weights scored .166035 on the same W44 spreads. The interval against raw midpoints still spans zero.

## W47 · Pushes and covers

[Plan](lines.md) · [Replay](lines.py) · [Results](lines.json) · [nflverse source](https://nflreadr.nflverse.com/reference/load_schedules.html) · [Closing spread definition](https://sportsdataverse-py.sportsdataverse.org/docs/0.2.0/nfl/reference/additional/nflverse-data-releases-5)

Match each pregame distribution to the archived closing threshold **after** prediction. On 605 integer lines, 33 games pushed. The fitted Gaussian expected 17.70, the corrected model 27.77 and the historical-frequency control 29.08. On the 263 lines at ±3 and ±7 points, those counts were 7.72, 18.24 and 19.18 against 22 actual pushes.

* Push Brier improved from .052208 to .050647. The paired change was −.001561 [−.003257, −.000104]. The frequency control scored a slightly better .050591.
* For 1,326 decisions excluding pushes, condition each cover probability on no push. Normalize the reciprocal decimal prices of both spread sides to sum to one. Market Brier was .249777, Gaussian .257083 and corrected .258315. The correction trailed the market by +.008538 [+.001862, +.015312]. The quote pair does not price the push separately.

## W48 · NBA robustness and execution

[Plan](anchor.md) · [Replay](anchor.py) · [Results by date and delay](anchor.json)

A longer check trained on 10,747 previous lines and margins, then inferred location from paired T−30 winner quotes on 1,584 W7 games. Plain, learned and grouped weights scored 4.02992, 4.03177 and 4.03068 on exact margins. Neither alternative reliably improved exact margin or RPS. These games overlap W44.

On the 369-game spread archive, the winner-only mapping scored .166064 against .166205 for the current spread price. The difference interval was [−.000820, +.000575]. Across the eight comparisons including one-cent spreads, the blended forecast and both information delays, all intervals included zero.

The replay selects at most one contract per game with estimated surplus at least one cent after the [W39 fee assumptions](../bridge/README.md). It locks side, route and ask, requires a fresh ask at or below the limit after the chosen delay and charges the original limit plus fee. Hold to settlement. Results below are **total cents** on one contract per matched game. The final column additionally requires positive volume in the entry minute. Bar volume could represent other orders at different prices.

| Forecast, current inputs | Signals | Delay | Matches | Net cents | With volume, matches / cents |
| --- | ---: | ---: | ---: | ---: | ---: |
| W44 joint | 45 | 1 min | 31 | +1 | 3 / +78 |
| W44 joint | 45 | 3 min | 21 | +61 | 1 / −46 |
| W44 joint | 45 | 5 min | 14 | +261 | 0 / 0 |
| W48 winner only | 74 | 1 min | 53 | +159 | 9 / +67 |
| W48 winner only | 74 | 3 min | 33 | −101 | 5 / −125 |
| W48 winner only | 74 | 5 min | 29 | +129 | 3 / +58 |

Removing the best game takes W44's one-minute total to −55 cents. On one-cent spreads only, W48 totals were +155, −118 and +125 cents. With one-minute-old inputs across all widths, they were +198, −18 and +155 cents. Qualification changes by delay. The small samples and unstable signs fail the proposed robustness check. Historical quotes cannot verify executable size or fills.

## Reproduction and limits

Run `sh research/margins/replay.sh` from the project root with the research environment active and the pinned W7, W15, W21, W39 and W40 caches present. It disables network use, limits numerical threads, writes to `.data/margins` and compares the five JSON reports. Binary floating-point differences are possible across platforms. Run `python -m pytest -q research/test_margins.py tests/test_margin.py` for synthetic tests requiring no archives.

Each family uses 10,000 paired resamples of entire Eastern game dates for short NBA market studies or UTC weeks within seasons for longer evaluations. The Bonferroni adjustments cover four W44 comparisons, three W45 exact-margin comparisons, six W46 comparisons, three W47 comparisons, and separate sets of eight and four in W48. They do not cover the project-wide experiment history. W45 RPS and winner intervals and league breakouts are descriptive. Historical receipt clocks are reconstructed. The repeated use of these seasons makes these results exploratory. No live systems or orders were changed.
