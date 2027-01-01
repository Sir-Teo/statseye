# Draw estimates across different scoring systems

**Keep v13 for Other.** Both eight-sport comparisons and all the
required simulations passed. The trial gained two correct picks on
the continuous 213-season archive, but both probability losses rose.
Results varied even among leagues in the same sport.

## Decision rule

Compare one fixed rule with [v13](width.md) for **Other** with automatic
draws and promotion disabled. Use the [draw comparison](gap.md).
Keep the odds of the two winners relative to each other, Quick, Adaptive,
all training, all named sports and explicit draw rules unchanged. Assign
positive probability to all three outcomes. Use earlier dates only.
Do not pass sport names, seeds or labels for changes in team strength
to either forecast. Score games equally and split credit for tied picks.

* Require lower half Brier, log loss and squared draw error without fewer
  correct picks on each [eight-sport history](sports.md). Verify coverage
  and the [control by sport](v13-generic.csv). Start at two earlier games
  including at least one win.
* Check the [original 213 seasons](README.md#reproduce-the-comparison).
  Require no increase in half Brier or log loss and no loss of correct
  picks with continuous history. Report the two-season blocks and the
  two opening windows separately. The opening check starts at two
  previous games. Other archive checks start at 20. Require an earlier
  win for all three.
* In the [simulations](../adaptive/simulation.py), score from 20 earlier
  games including a win. Require both probability losses to fall on
  seeds 600–647 and separately 1200–1391. Also require both losses to
  fall overall, in stable leagues, and in the first five games after a
  known strength change for each of five samples. Use the preceding
  sets pooled, 7200–7583, 8400–8783, 9600–9983 and 384 new leagues
  on seeds 13000–13383. Check the earlier winner trial's additional
  seeds 11000–11383 separately under the same requirements.

Use the entire rule or keep v13. No tuning on evaluation results.
The historical comparisons reuse games across studies. All simulations
share a generator. Report first draws separately.

## Development

We used the seasons before the [evaluation cutoffs](sports.py) and
simulated leagues 0–47 and 12600–12791. We explored estimates using
earlier draw rates and residuals, margin spread, differences between
Quick and Adaptive, matchup balance and recent surprises. With season
restarts, v13 predicted about 46 draws across 23,216 games without a
previous tie. There were 23. At two to four earlier results it predicted
about 14 across 138 games and there were two. Some competitions showed
the reverse problem, especially ice hockey. We compared fixed discounts,
different windows and discounts limited to margins suggesting few ties.

After a tie, pooling toward a common draw rate helped in simulations
and in some leagues with a large minimum winning margin relative to the
typical margin. We tried targets from 20% to 25%, multiple rates of
decay, and ways of adjusting for recent surprises. Additional discounts
after surprises by themselves hurt stable simulations. These comparisons
make the development gains optimistic.

## Fixed calculation

Let D be v13's draw forecast, n the number of earlier games and d the
number of draws. Use the [existing ratio](spacing.md) r of the smallest
winning margin to the root mean square decisive margin. Clamp each
quantity called clip to the interval [0, 1].

* Before the first draw, multiply D by
  1 − 0.50 × clip(1 − n/20) × (1 − clip((r − 0.20)/0.15) × clip((1 − r)/0.15)).
  This protects intermediate ratios from 0.35 through 0.85. A ratio
  near one can indicate winner-only results.
* After a draw, use the [same balance factor and trend](width.md) as
  v13. Let G equal 0.225 times that normalized balance factor minus D,
  limited to ±0.10. Let T be the smaller of one and the absolute trend.
  Add clip(10d/n) × clip((r − 0.35)/0.10) ×
  (0.25 × 500/(500 + n) × G − 0.10 × D × T) to D.

Distribute the remaining probability between the two winners in the
same proportions as v13.

## Historical results

Each row compares v13 with the trial on the same games. The final
column counts the change in correct picks. Lower scores are better.
See the [full scores](pooling.csv), including all eight sports, games
before the first draw and individual simulation samples. Histories
overlap and should be read separately.

| Sample | Games | Half Brier | Log loss | Draw Brier | Picks |
|---|---:|---:|---:|---:|---:|
| Eight sports, restart | 33,720 | 0.250565 → 0.250543 | 0.764480 → 0.764370 | 0.048574 → 0.048549 | 0 |
| Eight sports, continuous | 34,043 | 0.246480 → 0.246476 | 0.753666 → 0.753654 | 0.048432 → 0.048428 | 0 |
| Archive, 2–19 earlier games | 3,562 | 0.273824 → 0.273658 | 0.857647 → 0.855359 | 0.071489 → 0.071282 | 0 |
| Archive, 20–99 earlier games | 16,822 | 0.265606 → 0.265615 | 0.830821 → 0.830817 | 0.081438 → 0.081447 | +2 |
| Archive, two-season blocks | 150,712 | 0.248327 → 0.248331 | 0.755778 → 0.755794 | 0.051551 → 0.051555 | +2 |
| Archive, continuous | 153,053 | 0.247059 → 0.247067 | 0.752497 → 0.752522 | 0.051698 → 0.051706 | +2 |

With season restarts, probability scores improved in six of the eight
sports and worsened in handball and ice hockey. In the continuous
eight-sport comparison, all the gain came from soccer. All top picks
remained unchanged in both histories. Across the 19,667 restart games
with no earlier draw, log loss fell from 0.656881 to 0.656792. On the
20 actual first draws it rose from 4.163 to 4.195. In the two archive
opening windows combined, log loss rose from 3.476 to 3.503 on the
45 first draws. Each first draw still had positive probability.

The broader continuous comparison starts at 20 earlier games, so the
entire loss came after an observed draw. The trial lowered both losses
in the Premier League, Bundesliga, Eredivisie and NHL. Both losses
rose in League One, League Two and Ligue 1. Six other competitions
had identical scores. The increases in League One and League Two
alone added 1.35 to total half Brier, more than the net increase of
1.20. Both additional correct picks came from League Two.

Resampling whole competitions together with both forecasts 20,000
times gave a paired 95% interval for the change in average half Brier
of −0.000004 to +0.000036 on the continuous archive. The observed
increase missed the adoption rule even though uncertainty includes
both improvement and deterioration.

## Simulations

Both losses fell in every required simulation comparison. The table
shows the newest 384 leagues. First five covers matches involving a
team within five appearances of a known shift. Stable leagues have no
midseason shift. Those groups are subsets of all games.

| New leagues, seeds 13000–13383 | Games | Half Brier | Log loss | Picks |
|---|---:|---:|---:|---:|
| All | 129,024 | 0.279950 → 0.279847 | 0.947428 → 0.947041 | +6 |
| Stable | 64,512 | 0.284402 → 0.284321 | 0.960370 → 0.960060 | +6 |
| First five | 3,463 | 0.269058 → 0.268590 | 0.916751 → 0.915131 | 0 |

Half Brier fell in 299 leagues and log loss in 276. Correct picks
rose by five on the pooled earlier seeds. They fell by two each on
8400–8783 and 11000–11383. Simulations start scoring at 20 earlier
games and cannot test the opening discount.

## Reproduce

Use the [eight-sport setup](sports.md#reproduce) and [original archive](README.md#reproduce-the-comparison).
The [replay](pooling.py) applies the adjustment after the forecast.
Both forecasts use the same fit. The check verifies historical controls,
conditional winner odds, coverage, paired score rows and the decision.
The only required comparison expected to fail is the continuous archive
(`full`).

```sh
python -m research.league_blend.pooling --check --workers 4
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
