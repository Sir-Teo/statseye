# Choosing Soccer or Other in Blend

For a soccer league in which matches can end level, choose **Soccer**
with **Automatic** draws. In these 22 European divisions the benefit was
clearest when the file contained a single season. **Promotion and
relegation** made a difference only with more than one season of results.
Use it when teams enter from a lower division at season boundaries.
See the [forecast guide](../../docs/gui.md#adaptive-league) for setup.

## What changed on the same fixtures

The comparisons use Blend v13, before the [v14 draw adjustment](balance.md). Automatic draws stayed
on. The [proposed change to Other](pooling.md) was excluded. Each
block compares the same games with the same information available.
The two blocks share matches. Lower scores are better for all three
losses. Tied favorites split credit for correct picks.

| History | Sport | Promotion | Games | Half Brier | Log loss | Draw Brier | Correct picks |
|---|---|---|---:|---:|---:|---:|---:|
| Restart | Other | Off | 40,963 | 0.308051 | 1.027572 | 0.192097 | 19,869 |
| Restart | Soccer | Either | 40,963 | 0.307609 | 1.025503 | 0.191601 | 19,943 |
| Continuous | Other | Off | 41,529 | 0.304037 | 1.015377 | 0.191089 | 20,502 |
| Continuous | Soccer | Off | 41,529 | 0.303952 | 1.014982 | 0.190969 | 20,511 |
| Continuous | Soccer | On | 41,529 | 0.303932 | 1.014923 | 0.190967 | 20,518 |

**Season restarts.** Soccer lowered half Brier, log loss and draw
Brier in every division. It gained 74 correct picks overall, with
more correct picks in 13 divisions, fewer in seven and the same number
in two. Draws accounted for 26.0% of results. Other predicted an average
draw probability of 24.5% and Soccer predicted 24.8%. Switching promotion
on gave identical forecasts on every match.

**Continuous history.** Switching just the sport lowered half Brier
in 17 divisions and log loss in 19, with nine more correct picks overall.
Enabling promotion as well gave seven further correct picks. The two
main divisions lost seven correct picks versus Other when promotion
was on. The 20 additional divisions gained 23. See the [division scores](settings.csv)
for the separate results and average draw probabilities.

Resampling all 22 divisions 20,000 times, keeping every match and its
paired forecasts together, gave the following 95% intervals for the
change from Other to Soccer with promotion off.

| History | Half Brier | Correct picks, percentage points |
|---|---:|---:|
| Restart | −0.000560 to −0.000334 | +0.021 to +0.357 |
| Continuous | −0.000136 to −0.000037 | −0.060 to +0.115 |

For the additional effect of promotion with continuous history, the
intervals were −0.000054 to +0.000015 for half Brier and −0.056 to
+0.079 percentage points for picks. Neither establishes a reliable gain
from that option alone. The sport setting affects several estimates,
including conditional winner odds. The results cannot be attributed
entirely to the draw calculation.

## Reproduce

Use the [22-division draw study inputs and source terms](draws.md#reproduce).
The Premier League and Bundesliga start scoring in 2019–24 with
history available from 2010. The 20 other divisions start from their
first available seasons. These histories include incomplete seasons
and previously studied games. They are retrospective. No current
season, division or opponent is selected by its performance.

The [replay](settings.py) fits each setting separately, withholding
every game on the current date. Scoring starts after two earlier
results including a win. It checks Quick across all three fits,
Adaptive between the two fits with promotion off and the identical
single-season forecasts with promotion on or off. It also checks
coverage, the two primary divisions against the [Other](v13-generic.csv)
and [Soccer](v9.csv) benchmarks and the saved division scores.

```sh
python -m research.league_blend.settings --check --workers 4
```

Match sources include [openfootball](https://github.com/openfootball/football.json)
and [Football-Data](https://www.football-data.co.uk). See the
[registry](../owned/plan.md#licences) and [additional division notes](../entrants/README.md).
