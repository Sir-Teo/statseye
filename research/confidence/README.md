# Can a competition tell us how confident to be?

**Keep the existing winner forecasts.** Across nine additional competition histories the adjustment reduced mean half Brier error by 0.00059. It improved five of nine histories but made all three climbing samples worse. In a follow-up check, leaving out just the 73 kg snatch series reversed the average advantage. The result warrants further testing.

## Why we tried this

In 43 previously examined men’s World Cup bouldering events, StatsEye and Elo each picked seven winners. StatsEye gave its favourite an average chance of 27.56% and Elo gave its favourite 9.96%. The observed rate was 16.28%. StatsEye ranked the eventual winner fifth at the median and Elo ranked the winner seventh. Elo had lower half Brier error, 0.47216 versus 0.47732. Forecasts can put the right entrants near the top and still concentrate too much probability on the favourites.

We tested a single adjustment across sports. Each competition starts with three versions of the same forecast. One spreads the probability more evenly, one leaves it alone and one puts more weight on the favourites. We average the versions with weights that reward those that gave earlier winners higher probabilities. Every forecast on a date uses the same weights. A joint first place divides credit. A draw is one outcome. The adjustment preserves the order of the entrants and cannot make a zero probability positive.

[Evaluation plan](protocol.md) · [How the samples were selected](cohorts.md) · [Calculation](check.py)

## Additional historical samples

Each row uses ten earlier events for initial training. Every later event counts once. The values are mean half Brier errors, where smaller values indicate better probability forecasts. Results use revision `e993949` throughout. Refitting at the first non-finish left all nine samples unchanged.

| Competition | Events | StatsEye | Adjusted | Elo |
| --- | ---: | ---: | ---: | ---: |
| World Cup bouldering, women | 43 | 0.28152 | 0.28435 | 0.43891 |
| World Cup lead climbing, men | 15 | 0.46005 | 0.46314 | 0.47902 |
| World Cup lead climbing, women | 18 | 0.38645 | 0.39160 | 0.44839 |
| Dutch powerlifting, women 57 kg | 34 | 0.30085 | 0.29760 | 0.30953 |
| Dutch powerlifting, women 63 kg | 41 | 0.33472 | 0.33184 | 0.36592 |
| Dutch powerlifting, women 72 kg | 10 | 0.36646 | 0.36684 | 0.38848 |
| Snatch, men 67 kg | 26 | 0.38261 | 0.37975 | 0.40846 |
| Snatch, men 73 kg | 28 | 0.32608 | 0.31954 | 0.38465 |
| Snatch, men 81 kg | 27 | 0.35506 | 0.35384 | 0.39645 |

Giving each of the 242 events equal weight, the adjustment reduced mean half Brier error by 0.00105. Giving each sample equal weight, log loss fell by 0.00072. It met the preselected criteria for further validation. The experiment changes winner probabilities on their own. A production model would also need consistent place or score probabilities.

In the 26 previously examined histories, the adjustment improved half Brier scores in ten of 13 multi-entrant samples and two of 13 match samples. These earlier histories helped motivate the study. We kept them separate from the nine additional samples.

### Limits and attribution

The same meets and competitors can appear in several histories. We used archived starters, assumed results available the following day and applied consistency checks before scoring. Meet dates can differ from the actual event dates. The rank checks excluded 32 of 57 men’s lead fields and 30 of 58 women’s lead fields. This selection may affect the results. The Dutch 72 kg history ends in 2020. These results cannot establish how well future events will be predicted.

- Mikołaj Zakrzewski compiled [IFSC Climbing Event Results v6](https://www.kaggle.com/datasets/mikolajzakrzewski/ifsc-event-results-1991-2024/versions/6) from International Federation of Sport Climbing competitions. The archive lists CC0.
- [OpenPowerlifting](https://www.openpowerlifting.org/) supplies the public-domain Dutch OpenIPF records. We used the OpenIPF snapshot at revision [ff7206c5](https://gitlab.com/openpowerlifting/opl-data/-/tree/ff7206c5).
- [OpenWeightlifting v3.3.0](https://github.com/euanwm/OpenWeightlifting/blob/d84d5d567dbe958c7c154d59b5adf6c567a01113/README.md#data-licensing) supplies public-domain competition CSVs for IWF snatch results.

## Try the calculation on a file

From a checkout with the fit dependencies installed, run one competition at a time. Use a file that passes the [forecast checks](../../docs/gui.md#check-forecasts). This experiment leaves the app and its forecasts unchanged.

```sh
python -m research.confidence.check games.csv
python -m research.confidence.check swimming.csv --competition "100 m freestyle"
```

The command prints average errors and the differences obtained by subtracting the original error from the adjusted error. Negative differences favour the adjustment. The reported Elo and simple forecasts are the ordinary replay benchmarks.
