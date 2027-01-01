# Basketball picks changed by v19

With season restarts, [v19](surprises.md) changed the favorite in 785
of 68,029 games. It got 377 of those picks right (48.0%), down from
408 for v18. With continuous history, v19 got 402 of 790 changed picks
right (50.9%), up from 388. **Neither overall difference in accuracy was
clear across seasons.**

| Basketball history | Games | Changed picks | v18 correct on changes | v19 correct on changes | Net correct | Paired 95% interval for change in overall accuracy |
|---|---:|---:|---:|---:|---:|---:|
| Restart | 68,029 | 785 | 408 | 377 | −31 | −0.132 to +0.038 percentage points |
| Continuous | 68,431 | 790 | 388 | 402 | +14 | −0.053 to +0.092 percentage points |

## How close were the calls?

The new model itself assigned little advantage to the replacement
picks. On the 785 switches with restarts, the average v19 probability
gap between the new and former favorites was 1.23 percentage points.
If the probabilities had been accurate on those particular games,
that would imply about 9.7 more correct picks. The corresponding figures
with continuous history were 1.35 points and 10.6 picks. These expectations
come from v19 itself and provide no independent evidence of improvement.

| Archive block | Restart switches | Net correct | Continuous switches | Net correct |
|---|---:|---:|---:|---:|
| NBA 1947–89 | 306 | −22 | 259 | −13 |
| ABA 1968–76 | 45 | +1 | 36 | −2 |
| NBA 1990–2015 | 339 | +1 | 369 | +25 |
| WNBA 2012–26 | 31 | −9 | 35 | +1 |
| NBA 2022–26 | 64 | −2 | 91 | +3 |

With restarts, WNBA picks fell from 20 to 11 correct across 31 switches.
The interval for the change over all 3,212 games was −0.527 to −0.063
percentage points. Only 15 seasons contribute, and this is one of several
subgroups inspected after scoring. The WNBA lost no picks overall with
continuous history. This evidence is too limited to select a separate
forecast based on league or date.

## Where the probability gains came from

Games where the favorite stayed the same accounted for all of the net
half Brier improvement. With continuous history the switches gained 14
correct picks but raised half Brier. The size of the probability changes
matters even when the two models pick different winners.

| History | Contribution from switches | Contribution from other games | Total half Brier change |
|---|---:|---:|---:|
| Restart | +0.000002350 | −0.000004292 | −0.000001942 |
| Continuous | +0.000001104 | −0.000016270 | −0.000015166 |

For each group, sum the game-level half Brier differences and divide
by the number of games in the entire history. Negative values mean
lower error. Keeping v18 only where v19 changed the pick would be a
rule selected after seeing these scores. This breakdown does not test
that strategy on new games.

## Reproduction

Use the [archive setup](archive.md#reproduce-the-comparison). The
[paired replay](switches.py) checks both versions against the published
basketball scores. Versions 17 and 18 changed only college football,
so the v18 comparison uses the v16 basketball reference. The
[results](switches.csv) include the two model scores, the change in
correct picks and the contributions to half Brier for each block.

```sh
python -m research.league_blend.switches --check --workers 5
```

Score both models on the same dates, updating after the whole date.
Start with two earlier results for restarts and 20 for continuous
history, including a win in either case. A change means any difference
in the set of most probable outcomes. Divide credit equally among
joint favorites. For the expected gain, weight each model's pick credit
for each possible outcome by the v19 probability of that outcome and
sum the differences. Intervals resample the 98 league-seasons in the
pooled archive 20,000 times with all games in a season paired. They
use each block's own seasons for the individual rows. Adjacent seasons
can share team histories, and these data include development games.

See the [source licenses](../owned/plan.md#licences).
