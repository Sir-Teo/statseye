# Does agreement on the favorite justify a bigger adjustment?

**Keep v11 for Other.** The agreement rule recovered 37 of the 68 picks
lost in the earlier stable simulations and gained 32 correct picks in
new stable leagues. Both historical comparisons missed the probability
criteria. With continuous history it also lost ten correct picks.

## Decision rule

Compare [v11](shifts.md) with one candidate for **Other**. Preserve
v11's calibration target, draw estimate, debut forecasts and training.
Use the same ±0.25 limit on the log odds adjustment. Replace the
fixed 20% weight with 10% when Quick and Adaptive disagree on the
decisive favorite. When they agree, increase that weight linearly
to 30% as the smaller absolute conditional log odds goes from 0 to
0.05. At that point the less confident model gives the favorite
about 51.25% of the chance of a decisive result. Use v11's clipping
of probabilities before converting to log odds.

Require lower game-weighted half Brier and natural log loss in
**every** comparison below. Require at least as many correct picks
in each historical comparison and a gain in each stable simulation
sample. Divide credit equally among joint favorites. Report all
outcomes regardless of the decision.

* Reproduce [v11 by sport](v11-generic.csv) on the [eight sports](sports.md)
  with labels withheld, automatic draws and no promotion. Score with
  restarts and continuous history separately from two earlier results
  including a win.
* Pool evaluation seeds 600–647 and 1200–1391. Test all games, stable
  leagues and the first five appearances after a strength change
  separately. Repeat those checks on seeds 4800–5183.
* Repeat on 384 new leagues, seeds 6000–6383. This is the only new
  sample. The [simulator](../adaptive/simulation.py) is unchanged.
  Score from 20 earlier results including a win. Withhold the entire
  date before scoring. Never supply shift labels or seeds to a model.

## Development

On the previously reported stable seeds from 4800–5183, v11 reversed
the favorite in 426 games relative to v10 and lost 68 correct picks.
The losses spanned short and long team records. We used this observation
to choose the question. We compared candidates on seeds 0–47 and the
historical seasons preceding each [cutoff](sports.py). These included
longer scoring records, opponent adjustments, slower Adaptive filters,
changes in confidence and weights based on team experience or how
closely the models agreed. Longer records helped stable simulations but
hurt predictions after changes. We chose the continuous agreement rule
above on development results. No further tuning on evaluation scores.

## Historical results

| History | Games | Half Brier, v11 → trial | Log loss, v11 → trial | Change in correct picks |
|---|---:|---:|---:|---:|
| Restart | 33,720 | 0.2506049 → 0.2506218 | 0.7649389 → 0.7649771 | +1 |
| Continuous | 34,043 | 0.2464816 → 0.2464819 | 0.7536853 → 0.7536872 | −10 |

The losses rose only slightly. The paired 95% intervals for the
half Brier changes include zero in both comparisons, from −0.000004
to +0.000044 with restarts and −0.000018 to +0.000021 with continuous
history. Only three of eight sports improved on both losses with
restarts and four with continuous history. Baseball gained nine correct
picks with restarts and lost two with continuous history. The two
histories overlap. See the [full results by sport and seed range](stability.csv).

## Simulated leagues

| Sample | Games | Half Brier, v11 → trial | Log loss, v11 → trial | Change in correct picks |
|---|---:|---:|---:|---:|
| Pooled evaluation | 80,640 | 0.2800726 → 0.2800160 | 0.9484773 → 0.9482270 | +2 |
| Pooled, stable | 40,320 | 0.2840613 → 0.2840402 | 0.9599099 → 0.9597901 | +18 |
| Pooled, after shifts | 2,157 | 0.2737763 → 0.2736201 | 0.9305072 → 0.9301009 | −2 |
| 4800–5183 | 129,024 | 0.2786858 → 0.2786365 | 0.9442615 → 0.9440093 | +29 |
| 4800–5183, stable | 64,512 | 0.2835320 → 0.2835180 | 0.9584455 → 0.9583213 | +37 |
| 4800–5183, after shifts | 3,463 | 0.2697776 → 0.2695400 | 0.9176654 → 0.9170158 | −4 |
| 6000–6383 | 129,024 | 0.2801981 → 0.2801546 | 0.9485462 → 0.9483224 | +34 |
| 6000–6383, stable | 64,512 | 0.2846019 → 0.2845834 | 0.9614869 → 0.9613500 | +32 |
| 6000–6383, after shifts | 3,461 | 0.2660437 → 0.2658624 | 0.9074318 → 0.9069518 | −6 |

In the new stable leagues, accuracy rose from 55.25% to 55.30%.
The paired 95% interval for the gain was +0.016 to +0.085 percentage
points. Correct picks fell just after a shift in each of the three
comparisons, even though both probability losses improved. Within the
pooled sample, the smaller 600–647 range lost one stable pick and
both losses increased after shifts. All simulations share assumptions
about schedules, team strengths and how those strengths change.

## Reproduce

Use the [local archives and compiled filters](sports.md#reproduce).
The [comparison](stability.py) calculates both forecasts on the same
pregame state and checks the recorded scores, game counts and decision.
It resamples whole sports or seeds 20,000 times for paired intervals.

```sh
python -m research.league_blend.stability --check --workers 4
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
