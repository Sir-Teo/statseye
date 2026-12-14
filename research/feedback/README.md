# W18 · Does learning immediately from each miss help?

December 14, 2026 · [Plan](plan.md) · [Distribution replay](replay.json) · [Prices and costs](market.json)

**Keep [W17](../possessions/README.md) in the prospective trial.** Faster updates showed a small improvement over weekly feedback on average. The extra layer failed the 0.1% player forecast hurdle and slightly worsened the pooled score on one-cent lines. No change to live forecasts.

## Autoregressive backtest

Generate the original W17 probability distribution 30 minutes before each tip. For each previously released appearance, calculate the standardized difference between the observed count and the W17 prediction, clipped to ±4. Track both the signed miss and its absolute size minus 0.8. Use the latest value and a moving average with 20% weight on each new observation, initialized at zero and reset after 90 days.

Track three histories per stat. The player carries their own errors across teams. Team production averages the errors over appearances once per team and game. Opponent concessions record that same average against the defending team, allowing us to ask whether players facing that opponent systematically exceed forecasts. Six archived games have forecast candidates on only one side. Use scheduled opponent identities for those games. No absent side is treated as a zero.

The base W17 procedure stays fixed. A second ridge regression learns to shift the location and spread of its distribution using these histories. Each observation contributes after tip plus 12 hours, an approximation to historical result availability. At each decision time release eligible observations, refit if anything changed after the first 5,000 appearances, and forecast all simultaneous games together. The slower versions restrict both new history updates and refits to Monday UTC or delay both by an additional 48 hours. The weekly version uses Monday for the 90-day reset as well.

Reconstruct W17 scores and archived distributions to absolute tolerance 1e−10. With W17 held fixed, change pending participation and counts at January 12, 2026 UTC, including games already predicted. All 90,300 earlier candidate adjustments stayed identical, including 178 pending. Each statistic changed for 29,911 subsequent candidates. The model never learns from results before their scheduled release in this test. Earlier versions of the archive may have differed.

## Player results

After a 2023–24 warm-up, measure mean relative change in ranked probability score across five stats on 51,195 appearances in 2024–25 and 2025–26. Negative values mean lower error than W17. Refit counts cover the whole replay, including warm-up and partial 2026–27.

| Extra feedback | Refits | Relative change |
| --- | ---: | ---: |
| Intercept control | 496 | −0.0017% |
| Player | 496 | +0.0037% |
| Own team | 496 | −0.0038% |
| Opponent | 496 | −0.0105% |
| All three | 496 | −0.0059% |
| All three weekly | 78 | +0.0065% |
| All three with two extra days of delay | 467 | −0.0005% |

All seven simultaneous 95% intervals included zero across 4,000 paired resamples of 51 weeks within seasons. The all-history change was +0.0028% in the first season, −0.0147% in the second and −0.0113% in the partial season. Its combined interval ran from −0.0233% to +0.0108%. Weekly feedback scored 0.0124% worse than immediate feedback with a simultaneous interval from −0.0030% to +0.0276%. The opponent result is exploratory.

## Prices and costs

The original [W17 price replay](../possessions/market.py) accepts an additional distribution and checks all original decision identifiers, times and prices. The online layer was chosen for this comparison before seeing the results. The earlier and recent samples both contributed to prior research.

| Probability forecast | Earlier 1,209 | Recent 5,209 | Combined 6,418 |
| --- | ---: | ---: | ---: |
| Midpoint | 0.243460 | 0.239168 | 0.239976 |
| W17 with prices | 0.242825 | 0.238550 | 0.239355 |
| W18 with prices | 0.242993 | 0.238525 | 0.239367 |

Lower Brier is better. The simultaneous game and week intervals include zero for both W18 comparisons. Without prices, W17 scored 0.241958 and W18 scored 0.241983. The execution replay retains another 48 settlement outcomes for nonparticipants. It uses the same [single contract and fee assumptions](../possessions/README.md#what-happened-at-actual-lines) and original ask limit.

| W18 simulated net after costs | 1 minute | 3 minutes | 5 minutes |
| --- | ---: | ---: | ---: |
| Whole-cent rounding, 919 signals | +$8.48 | −$0.47 | −$0.68 |
| Also require positive bar volume | −$0.05 | −$4.81 | −$1.18 |
| Restrict to 213 matched at every delay | −$5.19 | −$5.14 | −$4.95 |
| $0.0001 rounding, 1,165 signals | +$14.50 | +$5.14 | +$4.73 |
| Also require positive bar volume | −$0.11 | −$2.59 | +$2.80 |
| Restrict to 269 matched at every delay | −$1.32 | −$1.24 | −$0.93 |

These scenarios overlap. Matching at every delay is a retrospective diagnostic. A minute bar with volume provides no guarantee that our order would have executed. The conclusion depends on which quotes we assume could be matched.

## Reproduce

Run after the [W17 replay](../possessions/README.md#local-forward-test-and-reproduction) with its pinned artifacts in place. This CPU replay checks both JSON reports byte for byte. It does not read or rewrite live forecasts.

```sh
source .data/arena-env/bin/activate
bash research/feedback/replay.sh
python -m pytest -q research/test_feedback.py
```
