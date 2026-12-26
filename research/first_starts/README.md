# Should a new name get different odds?

**Keep the current forecasts.** The experiment reduced mean half Brier error in seven of nine additional histories. It also increased log loss in seven, including all four snatch divisions. The [test plan](protocol.md) required both measures to improve on average when each history counts once.

The two measures capture different mistakes. Half Brier measures squared errors across all outcomes. Log loss penalizes assigning very little probability to the actual winner. Improving the average chance assigned to a group can still make individual forecasts worse.

## The test

A name was new if it had no appearance on an earlier date in that competition. A new pairing counted as a new side. In each event containing new and returning competitors, the [experiment](check.py) compared how often new names won on earlier dates with the probability the original model had given them. It could raise or lower the odds for new names by up to a factor of two. No information passed between competitions. A draw left the adjustment unchanged and joint winners split the evidence.

We fixed the rule, histories and decision criteria in revision `4b58e33` before evaluating the rule. The replay used the model in revision `31cd00e`. The proposed change affected 216 of 306 scored events. Both methods issued the same forecast when there was no earlier usable evidence, or when all names were new or all had appeared before.

## Nine additional histories

Lower scores are better. Each change is the adjusted score minus the original score, averaged over all checked events in that history. The mixed column counts events with both new and returning names.

| History | Checked | Mixed | Original half Brier | Adjusted half Brier | Log loss change |
| --- | ---: | ---: | ---: | ---: | ---: |
| Powerlifting, men 66 kg | 33 | 23 | 0.28280 | 0.28170 | +0.00583 |
| Powerlifting, men 120 kg | 43 | 34 | 0.33042 | 0.32722 | −0.01624 |
| Powerlifting, women 52 kg | 18 | 13 | 0.25087 | 0.25064 | +0.00628 |
| Powerlifting, women 84 kg | 43 | 33 | 0.30507 | 0.30075 | −0.01309 |
| Snatch, men 89 kg | 23 | 21 | 0.36184 | 0.35885 | +0.00016 |
| Snatch, men 96 kg | 26 | 25 | 0.35186 | 0.34821 | +0.00461 |
| Snatch, women 71 kg | 26 | 24 | 0.37852 | 0.37987 | +0.01531 |
| Snatch, women 76 kg | 28 | 24 | 0.36459 | 0.36204 | +0.00057 |
| Speed climbing, men’s medal races | 66 | 28 | 0.23653 | 0.23894 | +0.00577 |

With one vote per history, mean half Brier fell from 0.31806 to 0.31647. Mean log loss rose from 1.40045 to 1.40148. Half Brier stayed lower after leaving out any one history, by 0.00125 to 0.00209. It improved on average in both lifting sports and worsened in speed climbing.

With one vote per event, half Brier fell by 0.00132 and log loss fell by 0.00012. These averages put more weight on larger samples. The result for log loss depends on that choice.

Of the 306 events, 225 had both new and returning names. In those events new names earned 32.30% of wins. The original and adjusted probabilities averaged 40.29% and 37.01%. In speed climbing alone the average for new names moved from 33.31% to 35.93%, closer to their 39.29% win rate. Both event-level error measures got worse there.

## Where the idea came from

The 35 previously inspected histories were kept separate. In 660 mixed ranked events, new names earned 20.83% of wins against 27.11% forecast. The adjustment reduced their average forecast to 24.22% and reduced mean half Brier by 0.00235. In 566 mixed matches, mean half Brier increased by 0.00180. Tennis supplied 524 of these matches.

These data motivated the experiment. A competitor’s first recorded appearance also depends on when the file began, name changes and which events it covers. The result does not justify a blanket penalty for a new name. Any change to live winner probabilities would also need to agree with the model’s place forecasts and match margins.

## Try it

Use a checkout with the fit dependencies installed. Select one competition per run. The command prints scores for all checked events and for the mixed subset. A file without mixed events returns `null` for that subset.

```sh
uv run --locked python -m research.first_starts.check results.csv
uv run --locked python -m research.first_starts.check meets.csv --competition "100 m freestyle"
uv run --locked python -m pytest -q research/first_starts
```

The app's [New and returning names](../../docs/gui.md#new-and-returning-names) comparison shows the original model, Elo and a simple forecast on your own data. You can reproduce each displayed rate using the event CSV.

## Sources and limitations

The nine additional histories cover distinct divisions in familiar archives. The same dates and people can recur. In particular, 104 Dutch lifters and 123 IWF lifters also appeared in earlier divisions at other meets under the same source names. The trial contains one head-to-head history. The supplied starters are assumed known, and results become available on the following date.

- [OpenPowerlifting](https://www.openpowerlifting.org/) supplies the public-domain OpenIPF records for Dutch raw Open SBD, 2012–2024, from revision [ff7206c5](https://gitlab.com/openpowerlifting/opl-data/-/tree/ff7206c5).
- [OpenWeightlifting v3.3.0](https://github.com/euanwm/OpenWeightlifting/blob/d84d5d567dbe958c7c154d59b5adf6c567a01113/README.md#data-licensing) supplies the public-domain IWF snatch results from 39 preselected senior meets in 2018–2024. The [preparation rules](../confidence/cohorts.md) cover both lifting sports.
- Mikołaj Zakrzewski compiled [IFSC Climbing Event Results v6](https://www.kaggle.com/datasets/mikolajzakrzewski/ifsc-event-results-1991-2024/versions/6) from International Federation of Sport Climbing results. The archive lists CC0. Of 104 possible gold and bronze pairs at 52 World Cups, 12 involved a false start or wildcard and five had incomplete or duplicate ranks. We kept 87 pairs with 23 falls, including 21 pairs used for initial training. Opponents are inferred from the medal ranks. The meet end date can differ from the actual final date.
