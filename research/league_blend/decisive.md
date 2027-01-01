# Confidence in the favorite after repeated surprises

**Keep v13.** The trial lowered both probability losses on the
213-season archive and across every large simulation sample overall.
It raised half Brier in both eight-sport comparisons. Log loss also
rose just after simulated changes on seeds 7200–7583 and 11000–11383.
All top picks stayed the same.

## Decision rule

Compare one rule for decisive odds in **Other** against [v13](width.md).
Use automatic draws, no promotion and results through the previous date
only. Keep draw probabilities, both input models, all learning updates
and all games involving a side making its first appearance unchanged.
Never supply the forecast with sport labels, simulation seeds or dates of
strength changes. Require lower game-weighted half Brier and log loss in
each of these comparisons.

* [Eight sports with names hidden](sports.md), with season restarts
  and continuous history separately from two earlier results including
  a win. Reproduce [v13 by sport](v13-generic.csv) and require no decline
  in correct picks on either history. Divide credit among tied favorites.
* [Original 213 seasons](README.md#reproduce-the-comparison) with sport
  names hidden and continuous history from 20 earlier results including
  a win. Require no loss of correct picks. Report the two-season blocks
  and 2–19 and 20–99 opening windows separately.
* [Simulated leagues](../adaptive/simulation.py) from 20 earlier results
  including a win. Check all games, stable leagues and the first five
  games after changes in strength separately on each of the following
  samples. Use seeds 600–647 and 1200–1391 pooled, 4800–5183,
  6000–6383, 7200–7583, 8400–8783, 9600–9983 and 384 new leagues
  on seeds 11000–11383. Report each constituent of the pool as well.

Only the complete rule is eligible. Show the contributions of the two
parts for diagnosis. No further tuning from evaluation results. The
histories overlap and the simulations share one generator.

## Development

The [margin gap trial](gap.md) found that most repeated surprises fell
outside the five-game window after a change. We checked whether to use
them for winner confidence. Development used the seasons before each
[evaluation cutoff](sports.py), seeds 0–47 and 192 more development
leagues on seeds 10400–10591. We compared unexpected margins over
two to eight dates, including a four-date version requiring three
distinct opponents. We also compared faster and slower rating filters,
different combinations of Quick and Adaptive, and the size of the
early confidence adjustment. Adding four-game surprises
directly to winner log odds helped just after simulated changes but
hurt both historical comparisons. We chose to use the existing trend
to weight the inputs, with less adjustment near even odds.

## Calculation

Let z be the v13 conditional home win log odds and B be twice the
conditional home win probability minus one. Use the current Adaptive
weight w and let T be the smaller of one and the absolute difference
between the teams' accumulated margin surprises above threshold. Mix
Quick and Adaptive conditional log odds using Adaptive weight
w + (1 − w)T. Bound the two input probabilities to [0.005, 0.995]
before taking log odds. Call this weighted mean M.

Use the [v11 share](shifts.md#fixed-calculation) S based on the
league's past ability to separate stronger and weaker teams. Given n
earlier results, add the following to z, limiting the total to ±0.25.

    0.20 × |B| × (M − z) + 0.10 × B × (S − 0.25) × 200 / (200 + n)

The first term pulls confidence toward that of the underlying forecasts.
The second sharpens early forecasts when previous predictions have
separated strong teams from weak ones, and softens them when the
evidence is poor. Both vanish at even odds.

## Historical results

Each row compares the same fixtures with v13 and the complete trial.
Lower scores are better. The histories overlap. See the
[summary by sport, history and simulation sample](decisive.csv)
for correct picks and results for each part of the calculation.

| History | Games | Half Brier, v13 → trial | Log loss, v13 → trial |
|---|---:|---:|---:|
| Eight sports, restart | 33,720 | 0.2505653 → 0.2505702 | 0.7644804 → 0.7644786 |
| Eight sports, continuous | 34,043 | 0.2464801 → 0.2464810 | 0.7536662 → 0.7536666 |
| Archive, 2–19 earlier games | 3,562 | 0.2738236 → 0.2737986 | 0.8576467 → 0.8575842 |
| Archive, 20–99 earlier games | 16,822 | 0.2656064 → 0.2656019 | 0.8308208 → 0.8307859 |
| Archive, two seasons | 150,712 | 0.2483274 → 0.2483214 | 0.7557785 → 0.7557515 |
| Archive, continuous | 153,053 | 0.2470590 → 0.2470536 | 0.7524974 → 0.7524746 |

On the eight-sport restart comparison, half Brier improved in four
sports. The largest gain came from handball. Both losses rose in
American football, basketball, soccer and ice hockey. Both eight-sport
95% intervals for the change in half Brier included zero, resampling
whole sports with all their games 20,000 times.

On the continuous archive, half Brier improved in nine of 13
competitions and log loss in ten. The 95% interval for the half Brier
change was −0.0000122 to −0.0000001 when resampling competitions.
The archive includes older seasons and covers a different mix of
competitions from the eight-sport comparison.

## Simulations

These are the seven required samples. Stable leagues have no midseason
change. Rows labeled “First five” include fixtures involving a team in the
first five games following a simulated change. The final set of 384
leagues was new.

| Seeds and sample | Games | Half Brier, v13 → trial | Log loss, v13 → trial |
|---|---:|---:|---:|
| 600–647 and 1200–1391 | 80,640 | 0.2797942 → 0.2796626 | 0.9470692 → 0.9465096 |
| Stable | 40,320 | 0.2838073 → 0.2837041 | 0.9586128 → 0.9581708 |
| First five | 2,157 | 0.2733931 → 0.2733336 | 0.9290972 → 0.9289485 |
| 4800–5183 | 129,024 | 0.2784068 → 0.2782744 | 0.9428430 → 0.9422419 |
| Stable | 64,512 | 0.2832663 → 0.2831570 | 0.9570499 → 0.9565496 |
| First five | 3,463 | 0.2695799 → 0.2694986 | 0.9170239 → 0.9168856 |
| 6000–6383 | 129,024 | 0.2799313 → 0.2798023 | 0.9472350 → 0.9466631 |
| Stable | 64,512 | 0.2843405 → 0.2842360 | 0.9601363 → 0.9596544 |
| First five | 3,461 | 0.2657956 → 0.2656062 | 0.9066590 → 0.9061975 |
| 7200–7583 | 129,024 | 0.2795909 → 0.2794636 | 0.9465127 → 0.9459698 |
| Stable | 64,512 | 0.2855155 → 0.2854281 | 0.9634908 → 0.9630769 |
| First five | 3,477 | 0.2681438 → 0.2680655 | 0.9151900 → 0.9153722 |
| 8400–8783 | 129,024 | 0.2790332 → 0.2788971 | 0.9450199 → 0.9444539 |
| Stable | 64,512 | 0.2841709 → 0.2840615 | 0.9598515 → 0.9593858 |
| First five | 3,447 | 0.2635568 → 0.2633744 | 0.9012772 → 0.9010564 |
| 9600–9983 | 129,024 | 0.2800980 → 0.2799740 | 0.9478606 → 0.9473189 |
| Stable | 64,512 | 0.2850700 → 0.2849780 | 0.9624296 → 0.9620012 |
| First five | 3,438 | 0.2705472 → 0.2704394 | 0.9200635 → 0.9199039 |
| 11000–11383 | 129,024 | 0.2788678 → 0.2787376 | 0.9444619 → 0.9439021 |
| Stable | 64,512 | 0.2831624 → 0.2830531 | 0.9569857 → 0.9565014 |
| First five | 3,456 | 0.2723501 → 0.2723287 | 0.9255298 → 0.9257675 |

Half Brier fell in 327 of the 384 new leagues, and log loss fell in 329.
The paired 95% interval for the overall change in half Brier was
−0.000142 to −0.000118, resampling whole leagues 20,000 times. The
first-five interval was −0.000127 to +0.000086. Log loss rose in
these first five games. Among the 750 where the trend was active,
log loss fell from 0.819394 to 0.817254. The other 2,706 lost more
than those 750 gained.

## Separating the two adjustments

The columns show half Brier for each term alone and for the complete
rule. “Pull” moves toward the weighted log odds of Quick and Adaptive.
“Early” changes confidence according to the evidence in the league.

| Sample | v13 | Pull | Early | Both |
|---|---:|---:|---:|---:|
| Eight sports, restart | 0.2505653 | 0.2505675 | 0.2505673 | 0.2505702 |
| Eight sports, continuous | 0.2464801 | 0.2464806 | 0.2464806 | 0.2464810 |
| Archive, continuous | 0.2470590 | 0.2470545 | 0.2470579 | 0.2470536 |
| New simulations | 0.2788678 | 0.2787945 | 0.2788043 | 0.2787376 |
| First five | 0.2723501 | 0.2722905 | 0.2723810 | 0.2723287 |

Both terms separately increased eight-sport restart half Brier. In the new
simulations, both lowered overall half Brier. In the first five games
after a change, only the pull toward the underlying forecasts helped.

## Did the adjustment move too far?

For a game with home and away probabilities H and A, let Y equal
+1 for a home win, −1 for an away win and 0 for a draw. If the draw
probability stays fixed and the home probability changes by x, the
exact change in half Brier is

    x² + x × (H − A − Y)

The first term is the cost of moving the probabilities. The second
measures whether the direction helps. When both averages are positive,
making the same move by a smaller fraction still raises half Brier.

| Eight sports | Games | Mean x² | Mean direction term |
|---|---:|---:|---:|
| Restart, 2–19 earlier games | 905 | 0.000000339 | −0.000017500 |
| Restart, 20–99 earlier games | 3,823 | 0.000005360 | −0.000017331 |
| Restart, 100+ earlier games | 28,992 | 0.000002055 | +0.000005739 |
| Continuous | 34,043 | 0.000000542 | +0.000000330 |

The direction helped early on. Once 100 results were available, even
a smaller fraction of the same change to the probabilities would
have hurt that group. This diagnostic does not test a different rule
for short histories.

## Reproduce

Use the [eight-sport setup](sports.md#reproduce) and the
[original archive](README.md#reproduce-the-comparison). The
[paired replay](decisive.py) computes all four forecasts from one
v13 fit because the adjustments do not feed back into training.
It checks every draw probability, debut forecast and half Brier
decomposition. The command verifies the recorded scores and rejection
of the trial.

```sh
python -m research.league_blend.decisive --check --workers 4
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
