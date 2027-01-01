# Soccer win probabilities as team histories grow

## Decision rule

Use the [soccer split](draws.md) with v19 as the control. Develop on
2010–18 starts in the top English and German divisions and evaluate on
2019–24 starts. Check transfer separately on all available seasons of
the other 20 divisions. Require lower game-weighted half Brier and log
loss in all four comparisons, crossing the two samples with season
restarts and continuous histories. Check the pooled 2–99 range under
both histories as in the [previous soccer study](draw_edge.md). Require
both losses to fall there too. Draw probabilities must be identical on
every game. Report correct picks with shared credit for tied favorites.

Use promotion and automatic draws. Score after two earlier results
including a win and withhold each complete date. Preserve Quick,
Adaptive, debuts, rating updates and all non-soccer forecasts. These
historical games have figured in earlier comparisons, including the
[breakdown against Quick](error_parts.md). Do not tune on evaluation
scores.

## Development and fixed calculation

In both development leagues, extra weight on the existing margin
rating helped with season restarts. The results were mixed with long
histories. Averaging the log odds from Quick and Adaptive helped more
with continuous history. We explored confidence, recent outcomes,
opponent ratings and different weights and rates of transition.
Selection on these games makes development gains optimistic.

Let n be the smaller of the two teams’ earlier appearance counts,
including previous seasons in continuous history. Skip games with
n = 0. Use the current opponent-adjusted margin estimate M in log
odds. Let Q and A be the log odds from Quick and Adaptive conditional
on a decisive result, clipping each conditional win probability to
0.005–0.995. For v19 decisive log odds z, apply the following shift.

```text
w = n / (n + 20)
target = (1 − w) × M + w × (Q + A) / 2
shift = clip(0.15 × (target − z), −0.25, +0.25)
```

Redistribute the existing decisive probability using z + shift. Keep
the original draw calculation and calibration history.

## Results

**Keep v19.** In development the trial gained one correct pick with
restarts and three with continuous history. It lowered both losses in
all four full evaluation samples, but log loss rose by 0.00000244 in the
required restart comparison with 2–99 previous results.

| Divisions | History | Games | Half Brier, v19 → trial | Log loss, v19 → trial | Changed picks | Net correct |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| England and Germany | Restart | 4,034 | 0.300525 → 0.300509 | 1.005288 → 1.005219 | 15 | −4 |
| England and Germany | Continuous | 4,116 | 0.293591 → 0.293583 | 0.985854 → 0.985825 | 7 | 0 |
| Other 20 | Restart | 36,929 | 0.308307 → 0.308287 | 1.027433 → 1.027378 | 82 | +5 |
| Other 20 | Continuous | 37,413 | 0.305019 → 0.304982 | 1.017944 → 1.017830 | 157 | +18 |

Both main leagues improved on half Brier with restarts. With continuous
history only Germany did. Across the other 20 divisions, half Brier fell
in 15 with restarts and 17 with continuous history. The paired 95%
intervals for the latter group of divisions were −0.000031 to −0.000008
and −0.000048 to −0.000024 respectively, resampling entire divisions
20,000 times. Draw probabilities stayed identical on every scored game.

### Earlier league results

Values below are trial minus v19 across the eligible divisions. The
2–99 subtotal combines the two shorter ranges. With continuous history
both main leagues already had at least 100 earlier results at evaluation.

| History | Earlier results | Games | Δ half Brier | Δ log loss | Net correct |
| --- | --- | ---: | ---: | ---: | ---: |
| Restart | 2–19 | 1,852 | +0.00002381 | +0.00007415 | 0 |
| Restart | 20–99 | 9,476 | −0.00000825 | −0.00001157 | −2 |
| Restart | **2–99** | 11,328 | −0.00000301 | +0.00000244 | −2 |
| Restart | 100+ | 29,635 | −0.00002606 | −0.00007917 | +3 |
| Continuous | 2–19 | 315 | +0.00009711 | +0.00029487 | 0 |
| Continuous | 20–99 | 1,610 | −0.00004107 | −0.00014118 | +1 |
| Continuous | **2–99** | 1,925 | −0.00001846 | −0.00006982 | +1 |
| Continuous | 100+ | 39,604 | −0.00003438 | −0.00010771 | +17 |

In the first range both losses rose with either history. With season
restarts, this outweighed the log loss gain at 20–99. The 95% interval
for the combined restart log loss difference was −0.000077 to +0.000082.
The direction is uncertain. Choosing a cutoff from these results would
require a separate evaluation.

## Reproduce

Use the [primary and transfer inputs](draw_edge.md#reproduce).
The [paired replay](soccer_mix.py) verifies v19 against the [previous
soccer scores](draw_edge.csv) for every division and range. It checks
both component forecasts, draw probabilities and the limit on the
change in log odds. The [paired scores](soccer_mix.csv) report one
shared draw Brier value for both models.

```sh
python -m research.league_blend.soccer_mix --development
python -m research.league_blend.soccer_mix --check --workers 5
```

See the [source registry](../owned/plan.md#licences) and
[additional soccer sources](../entrants/README.md).
