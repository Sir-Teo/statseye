# Soccer draws and earlier goal totals

## Decision rule

Follow the [soccer draw benchmark](draw_odds.md) against [v39](v39.csv).
Soccer predictions are unchanged since [v23](soccer_history.md).
Use 2010–18 season starts in the English and German top divisions for
development. Freeze the calculation before scoring the 2019–24 starts
in those two divisions and all seasons from the other 20 divisions in
the [local archive](../entrants/sources.py). These histories have also
appeared in previous studies.

Require lower match-weighted half Brier, natural log loss and squared
draw error for the primary divisions, transfer divisions and pooled
2–99 earlier league results. Require each improvement both with season
restarts and with continuous history. Report 2–19 and 20–99 separately.
Use automatic draws and promotion. Score after two earlier results
including a win. Forecast the entire date before reading its scores.

Keep Quick, Adaptive, rating updates, conditional winner odds and all
favorites including ties unchanged. Skip neutral games, first appearances,
predictions through the first draw and draw probabilities at or above
one third. Keep other sports and explicit no-draw forecasts unchanged.

## Fixed calculation

Count goals by **both** teams in each earlier match, regardless of
the winner. A 0–0 and a 3–3 share the same goal difference but provide
different information about scoring. Use this season at full weight
and the immediately preceding season at half weight. Let N and G be
the weighted match and total goal counts in the division. Use n and
g for the counts in matches involving a particular team.

```text
league = (G + 80 × 2.65) / (N + 80)
team adjustment = (g − n × league) / (n + 20)
goals = league + home adjustment + away adjustment
even draw rate = clip(0.29 − 0.05 × (goals − 2.65), 0.20, 0.32)
target = even draw rate × (1 − 0.80 × gap²)
new draw = draw + clip(0.25 × (target − draw), −0.025, 0.025)
```

Use the absolute difference between the two final v39 win probabilities
conditional on a decisive result for the gap. Split the remaining
probability in the original proportions. A draw below one third cannot
become the favorite. Treat the goal counts as an estimate of the
scoring environment. No event statistics or betting odds enter the rule.

## Development

We explored league and team totals, capped totals, margin spread,
prior draw rates, the equal-rate Poisson draw probability and linear
approximations. We varied the amount of history, shrinkage, matchup
balance and target draw rate. The linear rule gave similar results to
the Poisson estimate with an added three percentage points for evenly
matched teams. Those choices favor the development results.

All three losses fell in each division across the full development
period with each history. In the 2–99 range they fell with restarts
but rose on the 181 affected games with continuous history. The latter
group comes from just the start of the first season in each division.

## Evaluation

**Keep v39.** The trial passed five of six comparisons. With continuous
history in the two primary divisions, higher losses in Germany outweighed
the gains in England. Every favorite stayed the same. The 2–99 groups
overlap the division samples.

| Divisions or history range | History | Matches | Half Brier, v39 → trial | Log loss, v39 → trial | Draw error, v39 → trial |
|---|---|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | 0.3004652 → 0.3003724 | 1.0050990 → 1.0048491 | 0.1816966 → 0.1815939 |
| England and Germany | Continuous | 4,116 | 0.2935815 → 0.2936003 | 0.9857918 → 0.9858460 | 0.1801416 → 0.1801571 |
| Other 20 divisions | Restart | 36,929 | 0.3082372 → 0.3081235 | 1.0272170 → 1.0268542 | 0.1925200 → 0.1923836 |
| Other 20 divisions | Continuous | 37,413 | 0.3049643 → 0.3049115 | 1.0177745 → 1.0176043 | 0.1920594 → 0.1919948 |
| 2–99 earlier results | Restart | 11,328 | 0.3158138 → 0.3156906 | 1.0487565 → 1.0483272 | 0.1940323 → 0.1938766 |
| 2–99 earlier results | Continuous | 1,925 | 0.3209837 → 0.3207560 | 1.0629480 → 1.0622177 | 0.1990845 → 0.1988156 |

Half Brier fell in all 20 transfer divisions with restarts and 15
with continuous history. Across 20,000 paired resamples of those
divisions, the 95% interval for the change in mean half Brier was
−0.000138 to −0.000089 with restarts and −0.000089 to −0.000016 with
continuous history. In the 2–99 comparisons, gains from 20–99 results
outweighed increases in all three losses at 2–19 results.

### How much did goal totals contribute?

We separated the full change into three steps after evaluation.
First adjust for matchup balance while keeping the goal estimate
at 2.65. Then use the division's scoring average. Finally add both
teams' adjustments. Each entry below is the change in mean half
Brier from the previous step, in millionths. Lower is better. These
contributions depend on the order because of the caps and the nonlinear
loss. We kept the original calculation.

| Sample | History | Matchup balance | Division goals | Team goals | Total |
|---|---|---:|---:|---:|---:|
| Primary | Restart | −75.0 | +8.8 | −26.6 | −92.8 |
| Primary | Continuous | +7.7 | +31.2 | −20.1 | +18.8 |
| Germany | Continuous | −5.0 | +69.3 | −8.4 | +55.9 |
| England | Continuous | +18.0 | +0.4 | −29.6 | −11.1 |
| Transfer | Restart | −80.0 | −9.6 | −24.0 | −113.7 |
| Transfer | Continuous | −20.0 | +1.1 | −33.9 | −52.8 |
| 2–99 earlier results | Restart | −122.9 | −2.0 | +1.7 | −123.2 |
| 2–99 earlier results | Continuous | −129.2 | −52.2 | −46.3 | −227.6 |

Adding the team terms lowered half Brier in both primary divisions
and 16 of the 20 transfer divisions under each history. In Germany
with continuous history, using the division average raised mean
half Brier by 0.0000693. The team terms recovered only 0.0000084.
The division term also raised log loss and draw error in that sample.

The [initial slopes](paired.py) for mixing the trial probabilities
into v39 were negative for all three losses on the primary continuous
comparison. The mean half Brier change for a fraction f of the trial
is approximately −0.00000161 × f + 0.00002038 × f². Even a fraction
selected using these evaluation games could lower mean half Brier
here by at most 0.000000032. We did not use these results to change
the weight.

## Reproduction

Use the [local soccer records](../entrants/sources.py) and
[primary inputs](sports.md#reproduce). The [replay](soccer_totals.py)
reads the two score columns after forecasting each date. It verifies
the [v23 controls](soccer_history.csv), the [paired scores and
contributions](soccer_totals.csv) and the three failed loss checks.
The CSV reports contributions and slopes in ordinary loss units.

```sh
python -m research.league_blend.soccer_totals --development
python -m research.league_blend.soccer_totals --check --workers 5
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0.
See the [other source licenses](../owned/plan.md#licences).
