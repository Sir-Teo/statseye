# Draw estimates from scoring totals and the gap in win chances

## Decision rule

Compare one fixed rule against [v45](other_pace.md) for Other with
automatic draws and no promotion. Keep the same [historical inputs](sports.md),
date cutoffs and decision rule. Predict the entire date before learning it.
Start after a decisive result and at least two prior games. Keep Quick,
Adaptive, rating updates, named sports, explicit draw settings, first
appearances and predictions through the first draw unchanged. Preserve
positive probabilities, conditional winner odds and every favorite.

* Require lower game-weighted half Brier, natural log loss and squared
  draw error with season restarts and continuous history across eight
  sports. Reproduce the [per-sport control](v45-generic.csv).
* Require no increase in half Brier or log loss on the continuous
  213-season archive from 20 earlier results. Report the same two scores
  for paired seasons from 20 earlier results and the opening windows of
  2–19 and 20–99 earlier results.
* Require lower half Brier and log loss on [simulations](../adaptive/simulation.py)
  600–647 and 1200–1391 separately. Require both gains overall, on stable
  leagues and in the first five games after a change on those sets pooled
  and on each of 7200–7583, 8400–8783, 9600–9983, 11000–11383, 13000–13383,
  14400–14783, 16200–16583, 18400–18783 and 384 additional leagues on
  20400–20783. Start at 20 earlier results.

The historical samples overlap earlier studies. The new simulated leagues
share the same assumptions as earlier simulations. The forecast cannot see
sport labels, seeds or known strength changes.

## Fixed calculation

Let L be the mean total points scored by both teams per game, divided
by the smallest observed winning margin. Count the current season at
full weight and the previous one at half weight for the mean total.
Use the [same relative team scoring measure](other_pace.md#fixed-calculation)
P as v45. Let G be the difference in win chances conditional on a decisive
result, D the v45 draw chance and n the number of earlier games. Let r
be the observed tie rate and s the smallest winning margin divided by
the root mean square margin in decisive games. Both use the full history.

When scores are low, allow a greater drop in draw probability for uneven
games. With high totals use an inverse square root estimate similar to
the [hockey rule](hockey_pace.md). Interpolate between the two over
three to six scoring steps. Write u for clipping to [0, 1], and c for
clipping to [−0.10, 0.10]. For Z take the larger absolute value of the
two teams' accumulated, decayed margin surprises before this fixture.
One game contributes at most 1.8. Only repeated surprises can increase
the discount.

```text
weight = u((r − 0.04) / 0.06) × u((s − 0.20) / 0.10)
f = 400 / (400 + n)
x = u((6 − L) / 3)
low = (0.29 − 0.04 × f) × (1 − 0.85 × G²) / √P
high = clip(0.4 / √L, 0.10, 0.20) × (1 − 0.25 × G²) / √P
discount = 0.15 × D × u((Z − 1.8) / 1.2)
move = weight × f × (x × (0.25 × c(low − D) − discount)
                     + (1 − x) × 0.25 × c(high − D))
```

Skip missing scoring estimates, draw probabilities at or above one third
and win chances within 1e-15 of each other. Cap the move at 2.5 percentage
points in either direction and half the distance to zero or one third.
Rescale both win probabilities by the same factor.

## Development

Use only seasons before the [evaluation cutoffs](sports.py) and seeds
0–47 and 12600–12791 for development. In hockey the draw frequency
changed little with the gap in win chances. Soccer draws became much
less common as that gap grew. We explored fixed targets for evenly
matched teams, scaling by scoring totals, different responses to the gap
and several discounts based on earlier margin surprises. Giving large
surprises more weight tended to help just after simulated changes while
reducing gains in stable leagues.

We selected a single rule before evaluation. On development games the
three pooled losses fell under both histories. With restarts they also
fell at 2–19 and 20–99 prior results. Half Brier increased in English
soccer under both histories. Both probability losses fell on stable
simulated leagues and after changes in the development runs. Selection
makes these scores optimistic.

## Historical decision

**Keep v45.** Both probability losses rose on the two continuous
comparisons. Squared draw error also rose. With restarts all three
scores improved, including the two short histories that had been a
weakness for v45. No favorite changed.

| History | Games | Half Brier, v45 → trial | Log loss, v45 → trial | Squared draw error, v45 → trial |
|---|---:|---:|---:|---:|
| Eight sports, restart | 33,720 | 0.250544199 → 0.250517060 | 0.764419961 → 0.764321373 | 0.048551838 → 0.048523525 |
| Eight sports, 2–19 prior results | 905 | 0.272827089 → 0.272585212 | 0.851128605 → 0.850135924 | 0.061718658 → 0.061407530 |
| Eight sports, 20–99 prior results | 3,823 | 0.263231550 → 0.263164871 | 0.825158419 → 0.824869249 | 0.075259691 → 0.075183051 |
| Eight sports, continuous | 34,043 | 0.246473492 → 0.246474634 | 0.753636412 → 0.753639009 | 0.048422455 → 0.048423692 |
| Archive, continuous | 153,053 | 0.247043022 → 0.247048259 | 0.752442972 → 0.752455764 | 0.051678164 → 0.051683636 |
| Archive, paired seasons | 150,712 | 0.248308189 → 0.248307540 | 0.755720692 → 0.755709224 | 0.051528909 → 0.051527764 |
| Archive, 2–19 prior results | 3,562 | 0.273834729 → 0.273656082 | 0.857680992 → 0.856873135 | 0.071507269 → 0.071268746 |
| Archive, 20–99 prior results | 16,822 | 0.265600691 → 0.265527026 | 0.830792082 → 0.830441591 | 0.081428330 → 0.081332762 |

With restarts, the eight-sport improvements came from soccer, hockey
and a small change in handball. With continuous history, hockey still
improved but both soccer divisions lost ground. In the continuous
archive the largest increases in half Brier came from the third and
fourth English divisions. The paired 95% intervals for the change in
mean half Brier were −0.00000085 to +0.00000489 across eight sports
and −0.00000257 to +0.00002507 across the archive. Both use 20,000
resamples of whole sports or archive competitions. These differences
are small and sensitive to the competitions included.

### Could a smaller change pass?

No fixed positive weight on the trial can lower either probability
loss in the continuous eight-sport comparison. On the line from v45
to the trial, the [initial slopes](paired.py) of total half Brier
and log loss were +0.03568 and +0.07578. Both losses are convex along
that line. The realized probabilities stayed above the log loss
floor of 1e-9 on all changed predictions.

| Continuous comparison | Changed forecasts | Draws | Expected draws, v45 → trial | Change in total half Brier | Change in total log loss |
|---|---:|---:|---:|---:|---:|
| English soccer | 2,274 | 524 | 520.61 → 520.06 | +0.01538 | +0.04091 |
| German soccer | 1,831 | 454 | 435.44 → 434.47 | +0.03503 | +0.10134 |
| Hockey | 7,024 | 922 | 911.41 → 913.02 | −0.01154 | −0.05383 |

The 1,247 soccer fixtures that received the new surprise discount
accounted for about 81% of the increase in soccer half Brier. In those
fixtures the model already underestimated draws. There were 303 ties
against 284.96 expected by v45 and 283.30 by the trial. This subgroup
comparison includes the simultaneous change to the scoring target.
It cannot isolate the discount's effect.

## Simulation results

The trial passed every required simulation comparison, including
stable leagues and the first five games after strength changes.
In the 384 additional leagues, half Brier fell in 250 and
log loss fell in 249. The paired 95% interval for the change in
mean half Brier across those leagues was -0.000083 to -0.000044.
These comparisons describe one scoring process.

| Seeds | Games | Half Brier, v45 → trial | Log loss, v45 → trial |
|---|---:|---:|---:|
| 600–647 | 16,128 | 0.278673863 → 0.278599785 | 0.944412830 → 0.944057277 |
| 1200–1391 | 64,512 | 0.279898648 → 0.279841520 | 0.947251279 → 0.947064644 |
| First two sets pooled | 80,640 | 0.279653691 → 0.279593173 | 0.946683589 → 0.946463170 |
| 7200–7583 | 129,024 | 0.279458474 → 0.279398949 | 0.946102632 → 0.945869439 |
| 8400–8783 | 129,024 | 0.278905920 → 0.278852090 | 0.944637871 → 0.944450656 |
| 9600–9983 | 129,024 | 0.279946127 → 0.279899642 | 0.947397343 → 0.947215229 |
| 11000–11383 | 129,024 | 0.278738058 → 0.278676456 | 0.944051344 → 0.943801530 |
| 13000–13383 | 129,024 | 0.279821341 → 0.279766095 | 0.947034744 → 0.946803746 |
| 14400–14783 | 129,024 | 0.280200220 → 0.280134579 | 0.948247105 → 0.948009296 |
| 16200–16583 | 129,024 | 0.278589372 → 0.278530342 | 0.943684298 → 0.943456350 |
| 18400–18783 | 129,024 | 0.279001422 → 0.278941285 | 0.944812562 → 0.944573945 |
| 20400–20783 | 129,024 | 0.279084700 → 0.279021440 | 0.945246657 → 0.944994776 |
| 20400–20783, stable | 64,512 | 0.283932946 → 0.283892635 | 0.959199912 → 0.959035804 |
| 20400–20783, first five after a change | 3,432 | 0.274353502 → 0.274100238 | 0.930868244 → 0.930119978 |

## Reproduction

Use the [local league inputs](README.md#reproduce-the-comparison)
and [eight-sport setup](sports.md#reproduce). The [replay](other_steps.py)
checks coverage, the [paired scores](other_steps.csv), previous trial
scores as the v45 control and the decisions. The second command prints
the continuous breakdown and the derivatives at v45.

```sh
python -m research.league_blend.other_steps --workers 8 --check
python -c 'from research.league_blend.other_steps import diagnose; diagnose()'
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
