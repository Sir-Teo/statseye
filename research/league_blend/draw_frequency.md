# Draw forecasts in leagues with frequent ties

## Decision rule

Use the [cross-sport draw benchmark](other_odds.md) against v39.
The control for **Other** with automatic draws is unchanged since
[v13](v13-generic.csv). Turn promotion off. Keep Quick, Adaptive,
learning, named sports, explicit draw modes, first appearances,
predictions through the first draw and conditional winner odds
unchanged. Preserve positive probabilities and every favorite,
including ties. Learn each complete date together after forecasting
every game on it. Require at least one earlier decisive result.

* Require lower game-weighted half Brier, natural log loss and squared
  draw error on the [eight-sport comparison](sports.md) under both
  histories. Score after two earlier results.
* Require no increase in half Brier or log loss on the 213-season
  continuous archive from 20 earlier results. Also report two-season
  blocks from 20 earlier results and the two opening windows from
  two prior results.
* Require lower half Brier and log loss on simulated leagues 600–647
  and 1200–1391 separately. Require both improvements overall, in
  stable leagues and in the first five games after a known change
  for those two sets pooled and for each of 7200–7583, 8400–8783,
  9600–9983, 11000–11383, 13000–13383, 14400–14783 and 384 additional
  leagues on 16200–16583. Score after 20 earlier games.

Fix one rule after development. Keep labels for sports, simulation
seeds and strength changes out of the forecasts. These historical
comparisons overlap each other and earlier studies. The new simulations
share the [same assumptions](../adaptive/simulation.py) as the others.

## Fixed calculation

Use the final home win probability conditional on a decisive result w,
the current draw estimate D, the number of prior results n and the
number of ties t. Skip D at or above one third. Divide the smallest
nonzero absolute margin by the running root mean square margin and
multiply by √(1 − t/n) to get the [relative scoring step](spacing.md)
r. Use T for the absolute [trend in margin surprises](width.md),
capped at one. Write u for clipping to [0, 1].

```text
weight = u((t/n − 0.15) / 0.05) × u((r − 0.35) / 0.10)
history = n / (n + 400)
target = w × (1 − w) + 0.04 × history
change = 0.25 × clip(target − D, −0.10, 0.10)
         − 0.20 × (1 − history) × D × T
new draw = D + weight × change
```

Divide the remaining probability in the previous proportions.
The target is a heuristic. It reaches at most 29% for evenly matched
teams and falls as the teams diverge. The extra discount for recent
surprises fades with more results. Even with both terms reducing the
estimate, the rule leaves at least 55% of the starting draw probability.

## Development

Use the seasons before each [evaluation cutoff](sports.py) and simulated
leagues 0–47 and 12600–12791. The earlier trial reduced draw chances in
long soccer histories where they were already too low on average.
In development we examined the relationship between draw rates and
matchup balance. In the two soccer divisions the old forecasts tended
to underestimate draws in close contests and overestimate them in
uneven contests. In hockey the relationship was much weaker.

We compared fixed and history-dependent targets, mixtures with the
league draw rate, different thresholds for the scoring step and tie
frequency, and changes in the size of the trend adjustment. Restricting
the change to draw rates above 15% limited the losses on hockey games.
Allowing the target to rise by four points over long histories helped
the soccer divisions. A stronger initial discount on surprises also
reduced simulated losses just after strength changes in both development
sets. These choices favor the development results.

In the development games the rule changed 5,920 forecasts with restarts
and 6,062 with continuous history. All three losses fell in England and
Germany under each history. The 58 changed hockey forecasts with restarts
worsened on all three scores. The rule improved both probability losses
on stable and recently shifted simulated teams in both development sets.

## Historical decision

**Keep v39.** The trial failed the continuous eight-sport comparison.
It reduced squared draw error very slightly, but increased both half
Brier and log loss. With season restarts, improvements in soccer
outweighed losses in hockey. The six other sports were unchanged.
No favorites changed in either comparison.

| History | Games | Half Brier, v13 → trial | Log loss, v13 → trial | Squared draw error, v13 → trial |
|---|---:|---:|---:|---:|
| Eight sports, restart | 33,720 | 0.250565327 → 0.250551418 | 0.764480432 → 0.764441689 | 0.048573837 → 0.048558985 |
| Eight sports, continuous | 34,043 | 0.246480140 → 0.246481936 | 0.753666198 → 0.753666818 | 0.048431839 → 0.048431817 |
| Archive, continuous | 153,053 | 0.247058991 → 0.247053480 | 0.752497445 → 0.752474333 | 0.051697931 → 0.051689208 |
| Archive, two-season blocks | 150,712 | 0.248327376 → 0.248317469 | 0.755778497 → 0.755744952 | 0.051550594 → 0.051537178 |
| Archive, 2–19 prior results | 3,562 | 0.273823620 → 0.273836454 | 0.857646745 → 0.857687686 | 0.071489355 → 0.071509360 |
| Archive, 20–99 prior results | 16,822 | 0.265606414 → 0.265602585 | 0.830820819 → 0.830804294 | 0.081438411 → 0.081430584 |

The archive includes earlier seasons used for development. With continuous
history, both scores fell in four competitions, rose in two and stayed
flat in six. England’s fourth division had higher half Brier and lower
log loss. Each of the three main comparisons has a 95% interval for the
half Brier difference that includes zero, based on 20,000 paired resamples
of sports or archive competitions. Treat the small differences cautiously.

### What changed in the continuous comparison

Only the two soccer leagues changed. In the 2019–24 evaluation seasons,
the expected number of draws rose from 956.94 to 958.36 across the
4,105 changed forecasts, against 978 actual draws. The breakdown below
uses the absolute gap between conditional win probabilities. Close games
have gaps below 35 percentage points and uneven games have gaps of at
least 55 points. These groups help explain the result after evaluation.

| Division and matchup | Games | Draws | Expected, v13 → trial | Change in total half Brier | Change in total log loss |
|---|---:|---:|---:|---:|---:|
| England, close | 1,105 | 275 | 283.65 → 289.04 | −0.00629 | −0.00834 |
| England, middle | 529 | 140 | 123.41 → 123.72 | +0.00223 | −0.04494 |
| England, uneven | 640 | 109 | 111.82 → 109.15 | +0.02007 | −0.08928 |
| Germany, close | 907 | 241 | 241.29 → 243.17 | −0.02884 | −0.09183 |
| Germany, middle | 457 | 125 | 110.86 → 110.04 | +0.02261 | +0.07839 |
| Germany, uneven | 467 | 88 | 85.91 → 83.25 | +0.05136 | +0.17711 |

Both scores improved in close games. In uneven German games, the trial
cut draw probabilities where the control already expected too few draws.
In uneven English games it came closer to the actual number of draws
and improved log loss, yet raised half Brier.

The [initial slope](paired.py) of total half Brier along the line from
the control to the trial was −0.00035631. Total half Brier rose by
0.06114650 at the full weight. Because half Brier is quadratic, even
the best constant fraction of the trial on this sample could reduce
mean half Brier by less than 0.00000000002. We kept the fixed rule.

### Simulated leagues

All required simulation comparisons passed, including stable leagues
and the first five games after a change in the pooled and larger sets.
In the 384 additional leagues, half Brier improved in 277 and log loss
in 259. The paired 95% interval across these leagues for the change in
mean half Brier was −0.000141 to −0.000099. None of these checks changed
the favorite. The simulations share a scoring process, so repeated
gains here do not resolve the historical failure.

| Seeds | Games | Half Brier, v13 → trial | Log loss, v13 → trial |
|---|---:|---:|---:|
| 600–647 | 16,128 | 0.278831 → 0.278635 | 0.944893 → 0.944269 |
| 1200–1391 | 64,512 | 0.280035 → 0.279909 | 0.947613 → 0.947293 |
| First two sets pooled | 80,640 | 0.279794 → 0.279654 | 0.947069 → 0.946688 |
| 7200–7583 | 129,024 | 0.279591 → 0.279466 | 0.946513 → 0.946140 |
| 8400–8783 | 129,024 | 0.279033 → 0.278902 | 0.945020 → 0.944625 |
| 9600–9983 | 129,024 | 0.280098 → 0.279958 | 0.947861 → 0.947431 |
| 11000–11383 | 129,024 | 0.278868 → 0.278732 | 0.944462 → 0.944030 |
| 13000–13383 | 129,024 | 0.279950 → 0.279825 | 0.947428 → 0.947050 |
| 14400–14783 | 129,024 | 0.280339 → 0.280200 | 0.948672 → 0.948242 |
| 16200–16583 | 129,024 | 0.278707 → 0.278587 | 0.944038 → 0.943678 |
| 16200–16583, stable only | 64,512 | 0.282427 → 0.282296 | 0.954962 → 0.954591 |
| 16200–16583, first five after a change | 3,462 | 0.269649 → 0.269467 | 0.918093 → 0.917512 |

## Reproduction

Use the [local league inputs](README.md#reproduce-the-comparison) and
[eight-sport setup](sports.md#reproduce). The [replay](draw_frequency.py)
checks the [paired scores](draw_frequency.csv), the previous controls
and which comparisons failed. The second command prints the continuous
soccer breakdown.

```sh
python -m research.league_blend.draw_frequency --workers 6 --check
python -c 'from research.league_blend.draw_frequency import diagnose; diagnose()'
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
