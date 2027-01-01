# Team scoring and automatic draws for Other

## Decision rule

Repeat the [frequent draws comparison](draw_frequency.md) against v44.
The control for Other with automatic draws is unchanged since
[v13](v13-generic.csv). Use no promotion, score a whole date before
learning it and require an earlier decisive game. Preserve the two
component predictions, fitting, conditional winner odds, positive
probabilities and every favorite including ties. Leave named sports,
explicit draw settings, first appearances and forecasts through the
first tie alone.

* Require lower game-weighted half Brier, log loss and squared draw
  error across [eight sports](sports.md) with season restarts and with
  continuous history. Start at two earlier results.
* Require no increase in half Brier or log loss on the continuous
  213-season archive from 20 earlier results. Also report paired seasons
  from 20 earlier results and the opening windows of 2–19 and 20–99.
* Require lower half Brier and log loss after 20 earlier results on
  seeds 600–647 and 1200–1391 separately. Require both gains overall,
  in stable leagues and in the first five games after a change for
  those two sets pooled and for each of 7200–7583, 8400–8783,
  9600–9983, 11000–11383, 13000–13383, 14400–14783, 16200–16583 and
  384 additional leagues on 18400–18783.

All historical comparisons are retrospective. They overlap earlier
research. The [simulations](../adaptive/simulation.py) use the same
scoring process in every set. Neither seeds nor change labels enter
the forecast.

## Fixed calculation

Retain the [previous trial’s](draw_frequency.md#fixed-calculation)
target and discount for recent surprises. Let n be the number of
earlier matches, r the fraction drawn and s the smallest winning
margin divided by the root mean square margin among decisive games.
The adjustment starts when the draw rate exceeds 15% and the relative
scoring step exceeds 0.35. It reaches full weight at 20% and 0.45.

Add two signals from earlier scores, both relative to the league
average. Count the current season in full and the immediately preceding
season at half weight. For each team, add 20 matches at the league
average before dividing its average by the league average.

* For total points by both teams use the geometric mean of the two
  team ratios P. A high pace lowers the probability of a tie.
* For squared margins use the away ratio minus the home ratio M.
  Wider margins for the favorite reduce the chance of a tie, as in
  the [soccer comparison](soccer_spread.md).

Let D be the current draw forecast, w the conditional home win chance
given a decisive result, and G the conditional home minus away win
chance. T is the absolute [trend in margin surprises](width.md),
capped at one. The function u clips a value to the interval [0, 1].

```text
weight = u((r − 0.15) / 0.05) × u((s − 0.35) / 0.10)
history = n / (n + 400)
target = w × (1 − w) + 0.04 × history
base change = 0.25 × clip(target − D, −0.10, 0.10)
              − 0.20 × (1 − history) × D × T
team change = D × (0.10 × G × M − 0.25 × (P − 1))
move = weight × (base change + team change)
```

Skip missing pace estimates, draw chances of at least one third and
win probabilities within 1e-15 of each other. Cap the move at 2.5
percentage points in either direction and at half the distance to zero
or one third. Split the remaining probability in the old proportions.

## Development

Use seasons before the [evaluation cutoffs](sports.py) and seeds 0–47
and 12600–12791. We compared relative team totals, squared margins,
their differences weighted by the gap in win chances, and variants of
the earlier trial's target and trend discount. Increasing the weight on
team features helped soccer but reduced gains in stable simulations.
We kept the earlier target and discount, used the soccer coefficient
for squared margins and a quarter of the relative pace deviation.

All three losses fell in both soccer divisions under each history.
They rose in the 58 affected hockey games with restarts. Both probability
losses fell in the two development simulation sets and after changes.
We fixed the rule before running the evaluation.

## Decision

**Adopt v45 for Other with Automatic draws.** The change passed every
required comparison. It improved the pooled probability estimates
slightly. No favorite changed and the probability of each team winning
conditional on a decisive result stayed the same. With restarts 58.03%
of picks were correct and with continuous history 59.26% were correct,
including shared credit for tied favorites.

| History | Games | Half Brier, v13 → v45 | Log loss, v13 → v45 | Squared draw error, v13 → v45 |
|---|---:|---:|---:|---:|
| Eight sports, restart | 33,720 | 0.250565327 → 0.250544199 | 0.764480432 → 0.764419961 | 0.048573837 → 0.048551838 |
| Eight sports, continuous | 34,043 | 0.246480140 → 0.246473492 | 0.753666198 → 0.753636412 | 0.048431839 → 0.048422455 |
| Archive, continuous | 153,053 | 0.247058991 → 0.247043022 | 0.752497445 → 0.752442972 | 0.051697931 → 0.051678164 |
| Archive, two-season blocks | 150,712 | 0.248327376 → 0.248308189 | 0.755778497 → 0.755720692 | 0.051550594 → 0.051528909 |
| Archive, 2–19 prior results | 3,562 | 0.273823620 → 0.273834729 | 0.857646745 → 0.857680992 | 0.071489355 → 0.071507269 |
| Archive, 20–99 prior results | 16,822 | 0.265606414 → 0.265600691 | 0.830820819 → 0.830792082 | 0.081438411 → 0.081428330 |

### Where the difference came from

Soccer accounted for all the improvement across the eight sports.
In the restart comparison, the gain in soccer outweighed a loss in
ice hockey. The six remaining sports had identical predictions. The
[per-sport scores](v45-generic.csv) are for the Other setting. Use
the named sport when it is available.

| Sport as Other | Games | Half Brier, v13 → v45 | Log loss, v13 → v45 | Squared draw error, v13 → v45 |
|---|---:|---:|---:|---:|
| Soccer, restart | 4,034 | 0.301170391 → 0.300951565 | 1.008689503 → 1.007981396 | 0.182613542 → 0.182367902 |
| Ice-hockey, restart | 6,982 | 0.290488296 → 0.290512685 | 0.962565406 → 0.962682482 | 0.113840917 → 0.113876595 |
| Soccer, continuous | 4,116 | 0.293610811 → 0.293555827 | 0.985951315 → 0.985704959 | 0.180140005 → 0.180062389 |
| Ice-hockey, continuous | 7,029 | 0.288083170 → 0.288083170 | 0.955965427 → 0.955965427 | 0.113914362 → 0.113914362 |

The total number of expected draws moved **farther from the observed
count** in soccer even as the individual probabilities improved on
average. The table sums draw probabilities only where the two forecasts
differ. It also shows why the hockey results merit caution. In games
where the rule activated, the earlier forecast already expected too
many draws. The new adjustment increased that overestimate.

| Changed forecasts | Games | Draws | Expected, v13 | Expected, v45 |
|---|---:|---:|---:|---:|
| English soccer, restart | 2,145 | 492 | 485.78 | 481.08 |
| German soccer, restart | 1,742 | 432 | 394.05 | 391.23 |
| Hockey, restart | 1,340 | 190 | 226.14 | 229.55 |
| English soccer, continuous | 2,274 | 524 | 518.88 | 520.61 |
| German soccer, continuous | 1,831 | 454 | 438.07 | 435.44 |

With restarts both losses rose in the eight-sport sample below 100
prior results. Among the 225 changed hockey forecasts in that window,
24 games ended level while the expected count rose from 42.96 to 43.70.
Across the 213 seasons both losses rose at 2–19 prior results
and fell at 20–99. With continuous archive history both losses fell
in four competitions and rose in three, including the third and fourth
English soccer divisions. Six competitions were unchanged.

The historical gains are uncertain. Paired 95% intervals for the half
Brier change were −0.000087 to +0.000013 with restarts, −0.000022 to
zero with continuous history and −0.000063 to +0.0000001 on the
continuous archive. Each interval uses 20,000 draws of whole sports or
archive competitions with replacement. A small number of groups drive
the result.

### Simulated leagues

Both losses fell in every required comparison, including stable
leagues and the five games after a strength change. In the additional
384 leagues, 270 improved on half Brier and 260 on log loss. The
paired 95% interval for the change in half Brier across those leagues
was −0.000164 to −0.000119.

| Seeds | Games | Half Brier, v13 → v45 | Log loss, v13 → v45 |
|---|---:|---:|---:|
| 600–647 | 16,128 | 0.278830895 → 0.278673863 | 0.944892836 → 0.944412830 |
| 1200–1391 | 64,512 | 0.280035026 → 0.279898648 | 0.947613293 → 0.947251279 |
| First two sets pooled | 80,640 | 0.279794200 → 0.279653691 | 0.947069202 → 0.946683589 |
| 7200–7583 | 129,024 | 0.279590912 → 0.279458474 | 0.946512715 → 0.946102632 |
| 8400–8783 | 129,024 | 0.279033249 → 0.278905920 | 0.945019894 → 0.944637871 |
| 9600–9983 | 129,024 | 0.280098044 → 0.279946127 | 0.947860574 → 0.947397343 |
| 11000–11383 | 129,024 | 0.278867850 → 0.278738058 | 0.944461933 → 0.944051344 |
| 13000–13383 | 129,024 | 0.279949681 → 0.279821341 | 0.947428417 → 0.947034744 |
| 14400–14783 | 129,024 | 0.280339447 → 0.280200220 | 0.948672469 → 0.948247105 |
| 16200–16583 | 129,024 | 0.278707473 → 0.278589372 | 0.944037537 → 0.943684298 |
| 18400–18783 | 129,024 | 0.279142585 → 0.279001422 | 0.945268668 → 0.944812562 |
| 18400–18783, stable | 64,512 | 0.282747329 → 0.282646421 | 0.955701414 → 0.955377765 |
| 18400–18783, first five after a change | 3,452 | 0.265644361 → 0.265302723 | 0.907556902 → 0.906344702 |

## Reproduction

Use the [local league inputs](README.md#reproduce-the-comparison) and
[eight-sport setup](sports.md#reproduce). The [replay](other_pace.py)
checks the two inputs and v45 against the trial for every forecast.
It verifies the [paired scores](other_pace.csv), control coverage and
decisions. The second command prints the draw counts for changed
forecasts. The last two commands check the eight sports with Other
and with their original sport settings.

```sh
python -m research.league_blend.other_pace --workers 9 --check
python -c 'from research.league_blend.other_pace import diagnose; diagnose()'
python -m research.league_blend.sports --version v45 --generic --check --workers 4
python -m research.league_blend.sports --version v45 --check --workers 4
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
