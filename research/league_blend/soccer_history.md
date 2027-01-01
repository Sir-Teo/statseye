# Combining soccer forecasts as league and team histories grow

## Decision rule

Use the [existing soccer comparison](soccer_mix.md) against v22. Develop
on the English and German top divisions in seasons starting in 2010–18.
Fix the rule before evaluating 2019–24 starts in those two divisions.
Check transfer separately on all seasons from the other 20 divisions.
The games have appeared in earlier studies. Do not change the rule
after scoring them.

Require strictly lower game-weighted half Brier and log loss in both
samples and in the pooled 2–99 range under each history. Also require
no loss of correct picks across all 22 divisions under either history,
giving joint favorites equal credit. Report changes in individual
divisions and in each history range. Preserve Quick, Adaptive, the
v22 draw probability, learning, first appearances and other sports.

Use promotion, automatic draws, complete dates and at least two
earlier results including a win. Start fresh each season or keep
history from the start of the file. Fit both models independently.

## Calculation

The [earlier trial](soccer_mix.md) used the shorter team record to
shift from scoring margins to a combination of Quick and Adaptive.
Here the amount of league history governs that transition. The
shorter team record determines how much weight the margin estimate
receives when the league itself has little history.

Let N count earlier league results and n be the smaller number of
earlier appearances by either team. Skip n = 0. Use conditional home
win log odds Q from Quick and A from Adaptive, clipping each win
probability given a decisive result to 0.005–0.995. Let M be the
existing opponent-adjusted margin estimate in log odds and z the
v22 log odds conditional on a decisive result.

```text
early = (3 × A + n × M) / (3 + n)
target = (400 × early + N × (Q + A) / 2) / (400 + N)
shift = clip(0.15 × (target − z), −0.25, 0.25)
```

Use z + shift to split the original decisive probability between
home and away wins. The existing draw estimate stays fixed.

## Development

We compared individual models, the median and mean of all three log
odds, and mixtures that varied with the amount of league or team
history. Extra weight on margins helped with restarts but raised
continuous half Brier. On restart games with one to three prior
appearances for the less experienced team, Adaptive helped more
than margins. The new rule gives each equal weight in the early
estimate after three appearances. The league transition uses the
existing margin model's 400-game scale.

We varied the starting weight, the transition and the size of the
shift. Selection on these games makes the development gains optimistic.
Both losses fell in each of nine pooled development seasons with
restarts and seven with continuous history. Both also fell in each
division overall under either history. In England the restart forecast
lost two correct picks, and in Germany it gained four.

| History | Games | Half Brier, v22 → v23 | Log loss, v22 → v23 | Net correct picks |
| --- | ---: | ---: | ---: | ---: |
| Restart | 6,047 | 0.298641 → 0.298580 | 1.000740 → 1.000521 | +2 |
| Continuous | 6,159 | 0.292889 → 0.292866 | 0.984186 → 0.984090 | +2 |

## Evaluation

**Adopt v23 for experimental Soccer Blend.** Both probability losses
fell in all six required comparisons. Across the 22 divisions, correct
picks rose from 19,943 to 19,955 with restarts and from 20,521 to
20,542 with continuous history. These histories overlap.

| Divisions | History | Games | Half Brier, v22 → v23 | Log loss, v22 → v23 | Changed picks | Net correct |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| England and Germany | Restart | 4,034 | 0.300513 → 0.300465 | 1.005248 → 1.005099 | 19 | −2 |
| England and Germany | Continuous | 4,116 | 0.293588 → 0.293582 | 0.985822 → 0.985792 | 8 | +1 |
| Other 20 divisions | Restart | 36,929 | 0.308262 → 0.308237 | 1.027286 → 1.027217 | 114 | +14 |
| Other 20 divisions | Continuous | 37,413 | 0.304993 → 0.304964 | 1.017861 → 1.017775 | 131 | +20 |
| **All 22 divisions** | Restart | **40,963** | **0.307498 → 0.307472** | **1.025116 → 1.025039** | **133** | **+12** |
| **All 22 divisions** | Continuous | **41,529** | **0.303863 → 0.303836** | **1.014685 → 1.014605** | **139** | **+21** |

England and Germany each lost one correct pick with restarts. With
continuous history, both losses fell in Germany and rose slightly in
England. The transfer sample accounted for most of the net gain in
correct picks. Half Brier fell in 15 of 20 transfer divisions with
restarts and 19 with continuous history.

Resampling the 20 transfer divisions 20,000 times with both forecasts
paired, the middle 95% interval for the change in half Brier was
−0.000041 to −0.000009 with restarts and −0.000038 to −0.000021
with continuous history. The corresponding intervals for correct
picks were +0.005 to +0.081 and +0.028 to +0.083 percentage points.
These intervals describe sensitivity to the mix of divisions. They
do not account for repeated use of these archives or show how the
forecasts will perform in future seasons.

Across all 22 divisions, nine gained correct picks with restarts, seven
broke even and six lost picks. With continuous history, 14 gained, seven
broke even and one lost picks. Applying the same resampling method to
all 22 divisions gave the following middle 95% intervals for v23 minus v22.

| History | Half Brier | Log loss | Correct picks, percentage points |
| --- | ---: | ---: | ---: |
| Restart | −0.000041 to −0.000012 | −0.000119 to −0.000035 | −0.002 to +0.069 |
| Continuous | −0.000036 to −0.000019 | −0.000106 to −0.000056 | +0.027 to +0.078 |

The restart gain in picks is less certain. Leaving any one division
out still gave at least eight more correct picks with restarts and
17 more with continuous history.

### Earlier results

The 2–99 benchmark includes the two shorter ranges. With continuous
history only transfer divisions contributed to that benchmark.
Negative loss differences favor v23. Both histories improved at
2–19 but lost ground on half Brier at 20–99.

| History | Earlier results | Games | Change in half Brier | Change in log loss | Net correct picks |
| --- | --- | ---: | ---: | ---: | ---: |
| Restart | 2–19 | 1,852 | −0.000128 | −0.000357 | +2 |
| Restart | 20–99 | 9,476 | +0.000003 | +0.000007 | +2 |
| Restart | **2–99** | **11,328** | **−0.000018** | **−0.000052** | **+4** |
| Restart | 100+ | 29,635 | −0.000030 | −0.000086 | +8 |
| Continuous | 2–19 | 315 | −0.000133 | −0.000327 | 0 |
| Continuous | 20–99 | 1,610 | +0.000013 | −0.000006 | −1 |
| Continuous | **2–99** | **1,925** | **−0.000011** | **−0.000059** | **−1** |
| Continuous | 100+ | 39,604 | −0.000028 | −0.000082 | +22 |

The paired 95% half Brier intervals for 2–99 included zero with both
histories. In the [eight-sport replay](v23.csv) only soccer changed.
With restarts, half Brier fell from 0.2495609 to 0.2495552 and log
loss from 0.7610674 to 0.7610496. With continuous history, half Brier
fell from 0.2459945 to 0.2459938 and log loss from 0.7525922 to
0.7525886. Its soccer games are the English and German evaluation
matches above. See also the [433-season comparison](archive.md).

## Reproduce

Use the [primary inputs](sports.md#reproduce) and [additional soccer
divisions](../entrants/README.md#reproduce). The [paired replay](soccer_history.py)
checks the [scores by division and history](soccer_history.csv) against
the [v22 control](draw_odds.csv). It requires identical Quick, Adaptive
and draw forecasts and compares each outcome probability with an
independent adjustment of v22 within 10⁻¹².

```sh
python -m research.league_blend.soccer_history --development --workers 4
python -m research.league_blend.soccer_history --check --workers 4
python -m research.league_blend.sports --version v23 --check --workers 4
python -m research.league_blend.sports --version v23 --generic --check --workers 4
```

The rule applies under every draw setting. The historical comparison
used automatic draws and promotion. Qualifying first appearances keep
the existing Debut forecast. [Saved rounds](../../docs/gui.md#track-forecasts)
use a new version for soccer.
