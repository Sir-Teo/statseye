# Winner confidence with fewer than 100 earlier results

**Keep v13 for Other.** Both probability losses fell in the
new simulations but rose in the additional historical seasons.
The full archive improved at 2–19 earlier results and lost ground
at 20–99. All top picks stayed the same.

## Decision rule

The [previous trial](decisive.md) missed its decision rule. Its change
helped in both existing opening windows in the eight-sport comparison
and the 213-season archive. These observations motivate a separate
transfer test. They cannot establish that the gain will carry over.

Keep the [same calculation](decisive.md#calculation) without changing
the coefficients. Apply both terms only when the league has fewer than
100 completed results on earlier dates, including at least one win and
two games in total. Skip a game if either team is making its debut.
Use **Other**, automatic draws and no promotion. Keep all forecasts
from 100 earlier games onward, draw probabilities, Quick, Adaptive
and training unchanged. Never use the sport, eventual season length,
future schedule, simulation labels or results from the current date.

The decision is based on the following criteria, set before evaluating
the transfer sample. Use game-weighted half Brier and natural log loss.
Divide credit for tied top choices.

* Require both losses to fall without losing correct picks on the 220
  additional seasons in the [433-season archive](archive.md), pooling
  the 122 American and 98 European soccer seasons. Use one independent
  restart per season. They were outside the previous trial. Report both
  sources separately and both opening windows. These are historical
  games used in other studies.
* Require the same improvements separately in the 2–19 and 20–99
  windows for the entire 433-season archive and in each of those
  windows of the original 213 seasons and the eight-sport restart
  benchmark. Check the controls against the [earlier results](decisive.csv).
  The samples overlap. Report uncertainty by resampling competitions.
* Use 384 more [simulated leagues](../adaptive/simulation.py), seeds
  12000–12383, with continuous history. Require both losses to fall
  with no loss in correct picks in the established 20–99 window.
  Check 2–19 separately as a diagnostic. Midseason changes occur
  after the adjustment has ended.
* Keep v13 if the trial fails. No tuning on transfer results.

## Results

Lower scores are better. The original and transfer rows together
make up the full archive. The eight-sport sample overlaps the archive.
See the [full scores](short.csv) for both windows in each sample.

| Sample | Games | Half Brier, v13 → trial | Log loss, v13 → trial |
|---|---:|---:|---:|
| Eight sports | 4,728 | 0.2650581 → 0.2650451 | 0.8300790 → 0.8299991 |
| Original 213 seasons | 20,384 | 0.2670423 → 0.2670343 | 0.8355085 → 0.8354688 |
| Additional American seasons | 11,530 | 0.2570662 → 0.2570586 | 0.8025331 → 0.8025343 |
| Additional soccer seasons | 9,423 | 0.3179132 → 0.3179671 | 1.0566535 → 1.0567401 |
| All 220 additional seasons | 20,953 | 0.2844304 → 0.2844504 | 0.9168164 → 0.9168559 |
| Full archive, 2–19 | 7,284 | 0.2823540 → 0.2823419 | 0.8993096 → 0.8992787 |
| Full archive, 20–99 | 34,053 | 0.2744661 → 0.2744762 | 0.8718905 → 0.8718977 |
| New simulations, 2–19 | 6,144 | 0.3155108 → 0.3154523 | 1.0554901 → 1.0553164 |
| New simulations, 20–99 | 30,720 | 0.2964052 → 0.2963319 | 0.9957577 → 0.9954055 |

The new simulations improved in both windows. In the 20–99 window,
half Brier fell in 210 of 384 leagues and log loss fell in 236.
In contrast, only eight of 26 transfer competitions improved half
Brier across both windows combined. American seasons improved slightly
on half Brier, with a small increase in log loss. The decline came
mainly from soccer. In the 20–99 window, half Brier rose by 0.000066
in soccer, with a paired 95% interval of +0.000005 to +0.000122.
The interval for the full transfer sample across both windows was
−0.000021 to +0.000074. These estimates resample whole competitions
20,000 times. A short record alone did not identify which competitions
would benefit.

## Reproduce

Use the [local archive setup](archive.md#reproduce-the-comparison) and
[eight-sport inputs](sports.md#reproduce). The [replay](short.py)
computes both approaches on the same inputs. It stops at the first
date with at least 100 earlier results. All later forecasts use v13
by definition. The command checks the prior opening scores, the
transfer results, agreement on every top pick and the decision.

```sh
python -m research.league_blend.short --check --workers 4
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
