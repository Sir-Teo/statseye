# Do score margins improve the estimate of a draw between close teams?

**Keep v13.** The candidate helped in both eight-sport histories
and in the first five games after a simulated strength change. It
raised half Brier across the broader continuous archive and on all
four pooled or large simulation samples. The changes were small.

## Decision rule

Compare one change against [v13](width.md) for Other with automatic
draws. Use the same chronological benchmarks, with no sport labels,
no promotion, and no adjustment before the first draw. Do not change
Quick, Adaptive, learning, or the relative chances of the two winners.
The shift labels are for reporting only.

* Require lower half Brier, log loss and squared draw error with no
  loss of correct picks in each of the two [eight-sport histories](sports.md).
  Check [v13 by sport](v13-generic.csv) and share credit for tied top picks.
* Require lower half Brier and log loss overall on seeds 600–647
  and separately on 1200–1391. Also require improvement in both
  measures overall, in stable leagues and in the first five games
  after a strength change on each of four samples. Use those two sets
  pooled, 7200–7583, 8400–8783, and 384 new leagues on seeds 9600–9983.
* Check the original 213 seasons with the sport labels withheld.
  Require no increase in either loss or decrease in correct picks on
  the continuous history. Report the two-season blocks and opening
  windows separately. The samples overlap. The new simulation seeds
  use the [same generator](../adaptive/simulation.py) as earlier work.

Use the complete rule or keep v13. Show the two parts separately for
diagnosis. Do not choose a variant or tune the rule on evaluation data.

## Development and formula

On seasons before the [evaluation cutoffs](sports.py) and seeds 0–47,
reducing draws after surprising results helped after simulated changes
but hurt stable leagues. We compared several measures of the strength
gap using Quick, Adaptive, blended odds, recent results and the existing
margin ratings. Using the margin ratings helped on short histories.
Their slow response to changes made it useful to reduce their influence
after repeated surprises.

Use v13's draw probability D. Define balance as 1 − 0.65 × (2p − 1)²
for a conditional home win probability p. Let G be the balance from
the margin ratings minus the balance used by v13 for its draw estimate.
Set G to zero when margin ratings are unavailable. Use the same trend
as v13 with T = min(1, |trend|). For d earlier draws in n games, add

    D × (1 − D) × min(1, 10d/n) × [8G(1 − T)/(32 + d) − 0.075T]

to the draw probability. Scale both team probabilities proportionally.
The D × (1 − D) factor keeps all three outcomes possible. The first
term alone still includes the taper (1 − T).

## Historical results

All paired results below go from v13 to the candidate. Lower scores
are better. The final column is the change in correct picks. The two
eight-sport histories and the 213-season archive overlap.

| Sample | Games | Half Brier | Log loss | Squared draw error | Picks |
|---|---:|---:|---:|---:|---:|
| Eight sports, restart | 33,720 | 0.2505653 → 0.2505614 | 0.7644804 → 0.7644728 | 0.0485738 → 0.0485699 | 0 |
| Eight sports, continuous | 34,043 | 0.2464801 → 0.2464783 | 0.7536662 → 0.7536616 | 0.0484318 → 0.0484299 | 0 |
| Archive, 2–99 earlier games | 20,384 | 0.2670423 → 0.2670329 | 0.8355085 → 0.8354716 | 0.0796999 → 0.0796903 | 0 |
| Archive, two seasons | 150,712 | 0.2483274 → 0.2483313 | 0.7557785 → 0.7557905 | 0.0515506 → 0.0515549 | 0 |
| Archive, continuous | 153,053 | 0.2470590 → 0.2470628 | 0.7524974 → 0.7525065 | 0.0516979 → 0.0517020 | 0 |

In the eight-sport comparison, both losses fell in soccer and handball
but rose in ice hockey under both histories. On the continuous archive,
the 1,282 games with 20–99 earlier results improved from 0.277029 to
0.277001 in half Brier. The other 151,771 games went from 0.246806 to
0.246810. Resampling the 13 competitions together with all their games
20,000 times gave a paired 95% interval of −0.000002 to +0.000018 for
the overall change. Both eight-sport half Brier intervals included zero.

## Simulations

The first five games include only fixtures involving a team in its
first five appearances after a known change. Stable leagues have no
such changes. All simulations use at least 20 prior results including
a win. The last 384 leagues were new to this trial.

| Seeds and sample | Games | Half Brier | Log loss | Picks |
|---|---:|---:|---:|---:|
| 0–47, development | 16,128 | 0.2786073 → 0.2786079 | 0.9436881 → 0.9436465 | 0 |
| 600–647 | 16,128 | 0.2788309 → 0.2788035 | 0.9448928 → 0.9447502 | 0 |
| 1200–1391 | 64,512 | 0.2800350 → 0.2800441 | 0.9476133 → 0.9476055 | 0 |
| 600–647 and 1200–1391 | 80,640 | 0.2797942 → 0.2797960 | 0.9470692 → 0.9470344 | 0 |
| Stable | 40,320 | 0.2838073 → 0.2838018 | 0.9586128 → 0.9585501 | 0 |
| First five | 2,157 | 0.2733931 → 0.2732798 | 0.9290972 → 0.9288044 | 0 |
| 7200–7583 | 129,024 | 0.2795909 → 0.2795959 | 0.9465127 → 0.9464880 | 0 |
| Stable | 64,512 | 0.2855155 → 0.2855172 | 0.9634908 → 0.9634509 | 0 |
| First five | 3,477 | 0.2681438 → 0.2680496 | 0.9151900 → 0.9149240 | 0 |
| 8400–8783 | 129,024 | 0.2790332 → 0.2790476 | 0.9450199 → 0.9450315 | −1 |
| Stable | 64,512 | 0.2841709 → 0.2841808 | 0.9598515 → 0.9598498 | 0 |
| First five | 3,447 | 0.2635568 → 0.2635089 | 0.9012772 → 0.9012043 | 0 |
| 9600–9983 | 129,024 | 0.2800980 → 0.2801054 | 0.9478606 → 0.9478469 | −1 |
| Stable | 64,512 | 0.2850700 → 0.2850712 | 0.9624296 → 0.9623830 | 0 |
| First five | 3,438 | 0.2705472 → 0.2705147 | 0.9200635 → 0.9200206 | 0 |

In the new sample, half Brier fell in 177 of 384 leagues and log loss
fell in 204. Paired 95% intervals from 20,000 resamples of leagues
spanned zero for both overall losses and both losses in the first
five games. The small improvements after strength changes are uncertain.

## What caused the tradeoff?

These separate calculations were for diagnosis. Neither was eligible
to replace v13.

| Sample | v13 half Brier | Balance only | Extra trend only | Both |
|---|---:|---:|---:|---:|
| Restart | 0.2505653 | 0.2505622 | 0.2505646 | 0.2505614 |
| Continuous | 0.2464801 | 0.2464798 | 0.2464787 | 0.2464783 |
| Continuous archive | 0.2470590 | 0.2470586 | 0.2470632 | 0.2470628 |
| New simulations | 0.2800980 | 0.2801035 | 0.2801002 | 0.2801054 |
| Stable | 0.2850700 | 0.2850631 | 0.2850783 | 0.2850712 |
| First five | 0.2705472 | 0.2706114 | 0.2704512 | 0.2705147 |

In stable simulations, adjusting for balance helped, while reducing
the draw estimate after repeated surprises hurt. In games just after
a change, the effects went in opposite directions. On the continuous
archive the larger reduction after surprises more than offset the
small gain from balance.

## When does the extra trend adjustment apply?

This follow-up splits the new leagues by whether the extra trend
term changed the forecast. Each row compares the full candidate with
v13. The model sees neither the change dates nor the affected teams.

| Games on seeds 9600–9983 | Games | Observed draws | Mean predicted draws | Half Brier |
|---|---:|---:|---:|---:|
| First five, trend active | 704 | 15.77% | 19.40% → 18.86% | 0.236534 → 0.236118 |
| First five, trend inactive | 2,734 | 16.39% | 21.25% → 21.37% | 0.279306 → 0.279372 |
| Outside first five, trend active | 8,417 | 20.41% | 19.64% → 19.23% | 0.266232 → 0.266295 |

The extra trend term activated in 20.5% of games in the first five,
compared with 6.7% outside that window. Yet only 7.7% of the 9,121
activations fell in the first five. Elsewhere v13 already predicted
too few draws in games with repeated surprises. Across those 8,417
games, the additional error accounted for about 57% of the net increase
in half Brier in the new simulations. Outside the first five includes
games later in the same leagues as well as stable leagues.

The 2,734 games without a trend in the first five had a large draw
overestimate too. Increasing the trend penalty cannot reach those
games. A future test should check whether earlier results can identify
persistent changes more selectively.

## Reproduce

Use the [eight-sport setup](sports.md#reproduce) and the
[original 213-season archive](README.md#reproduce-the-comparison).
The [trial](gap.py) uses one v13 fit for all four estimates because
the adjustment changes only the output probabilities. The
[replay](width.py) checks probability bounds, conditional winner odds
and all forecasts before the first draw. The first command reports the
failed samples. The second checks the existing v13 implementation.

```sh
python -m research.league_blend.gap --workers 4
python -m research.league_blend.width --check --workers 4
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
