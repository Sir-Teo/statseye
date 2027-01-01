# A month of Australian football fixtures

## Decision rule

Use the [AFL benchmark](afl_breaks.md) against [v28](v28.csv), with
automatic draws and promotion off. Develop on 2008–17, then evaluate
one fixed rule on 2018–24 with season restarts and separately with
history from 2008. These historical seasons have appeared in earlier
studies. Keep the calculation fixed after the evaluation.

Require lower game-weighted half Brier and natural log loss and at least
as many correct picks in **each** history, sharing credit among tied
favorites. Preserve the Quick and Adaptive forecasts, draw probabilities,
first appearances, updates to ratings and forecasts for other sports.
Withhold the entire fixture date. Start scoring after at least two
earlier results including a win. Report seasons and resample whole
seasons together. Show results separately for games where the adjustment
reaches its limit and where the adjustment is smaller.

## Calculation

The [earlier break trial](afl_breaks.md) penalized the team returning from
a long absence. Here both teams must have a recorded match in the
previous eleven days this season. Compare the number of matches in
a month, including earlier games before a break.

For each team count all earlier matches this season in the last 28
days, plus three quarters of a match for each result 29 days ago,
one half at 30 days and one quarter at 31 days. This is the mean of
counts over the last 28, 29, 30 and 31 days. Apply this shift to the
home team's log odds of winning conditional on a decisive result.

```text
0.15 × clip(away count − home count, −1, 1)
```

Keep the v28 draw probability, which already uses v28's final win
odds. An incomplete schedule can make a team appear less busy.
The counts do not measure travel or individual player workload.

## Development

We compared rest, recent results, ratings, venue and schedule effects
in the AFL and in the 2010–12 handball development seasons. Handball
showed a strong association with win records, a signal that failed
in the [earlier trial](handball.md). In Australian football the counts
over four weeks looked more promising than one or two weeks. We
compared several lookbacks, weights, the cap and exclusions for longer
breaks. The result was sensitive to the weekday at the boundary.
In a simple uncapped comparison at weight 0.10, counting 27 days
instead of 28 reversed the direction of both pooled loss changes.
Averaging the 28–31 day counts limits the effect of a single day.
The rule selected after these comparisons is likely to look better
on these games than on new ones.

Both losses fell in nine of ten seasons in each history. Over 1,875
restart games, half Brier fell from 0.203213 to 0.202659 and log loss
from 0.623893 to 0.622706, with three more correct picks. Over 1,900
continuous games, half Brier fell from 0.196221 to 0.195717 and log loss
from 0.606417 to 0.605324, with five more correct picks.

## Evaluation

**Adopt v29 for experimental Australian football Blend with automatic
draws.** Half Brier, log loss and the number of correct picks improved
in both histories. The two histories overlap. Each changed the winner
odds of 532 games and left all draw probabilities unchanged. Explicit
draw settings retain the earlier forecasts.

| AFL 2018–24 | Games | Half Brier, v28 → v29 | Log loss, v28 → v29 | Changed picks | Correct picks | Accuracy |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Restart | 1,345 | 0.216731 → 0.216384 | 0.654031 → 0.653338 | 23 | 872 → 879 | 64.83% → 65.35% |
| Continuous | 1,359 | 0.211550 → 0.211274 | 0.643611 → 0.643083 | 13 | 901 → 905 | 66.30% → 66.59% |

With restarts, v29 beat both [input models](error_parts.csv) on all
three measures. With continuous history, it closed the four-pick gap to
Adaptive and moved slightly ahead on half Brier (0.211274 vs 0.211336).
Adaptive still led on log loss (0.643063 vs 0.643083). Quick had
894 correct picks in that comparison.

The full adjustment produced most of the reduction in half Brier.
The smaller adjustments produced most of the extra correct picks.
Changes below are v29 minus v28, averaged per game for both losses.

| History | Absolute shift | Games | Δ half Brier | Δ log loss | Net correct picks |
| --- | --- | ---: | ---: | ---: | ---: |
| Restart | 0.15 | 92 | −0.003060 | −0.006398 | +1 |
| Restart | 0.0375–0.1125 | 440 | −0.000421 | −0.000779 | +6 |
| Continuous | 0.15 | 92 | −0.003476 | −0.007232 | 0 |
| Continuous | 0.0375–0.1125 | 440 | −0.000124 | −0.000117 | +4 |

### How much depended on one season?

In 2023, both losses rose in both histories, even as Blend gained
five correct picks with restarts and three with continuous history.
In 2021, both losses fell but Blend lost two correct picks with
restarts. Half Brier improved in six of seven seasons in each history.
Log loss improved in six seasons with restarts and five with continuous
history. The [scores by season](afl_month.csv) include all games.

After evaluation, we omitted each season in turn from scoring, keeping
the normal history for training. All 14 comparisons still improved on
both losses and gained correct picks. Omitting 2023 left gains of two
and one correct picks respectively. Omitting 2019 did the most to
reduce the improvements on both losses.

The paired 95% intervals below use 20,000 resamples of seven whole
seasons. Both pick intervals include zero. With so few seasons and
repeated use of the same archive, future gains remain uncertain.

| History | Δ half Brier | Δ log loss | Δ accuracy, percentage points |
| --- | ---: | ---: | ---: |
| Restart | −0.000699 to −0.000104 | −0.001491 to −0.000084 | −0.217 to +1.329 |
| Continuous | −0.000528 to −0.000066 | −0.001194 to +0.000045 | 0 to +0.726 |

### Wider checks

Across [eight sports](v29.csv), half Brier fell from 0.2495075 to
0.2494936 with restarts and from 0.2459673 to 0.2459563 with
continuous history. The seven other sports and Other kept their
forecasts. The [433-season replay](archive.md#what-changed-in-v29)
includes AFL development and evaluation seasons. It gained ten correct
picks with restarts and nine with continuous history, but lost one in
the group with 2–19 prior league results. Both losses rose slightly in
that group.

### How often did the schedule matter at the start?

We checked the earliest games after seeing the small regression in
the wider archive. The count is the number of league results before
the forecast date, with a fresh start each season.

| Seasons | Earlier results | Games | Forecasts changed | Half Brier, v28 → v29 | Log loss, v28 → v29 | Net correct picks |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 2008–17 | 2–19 | 200 | 1 | 0.226326 → 0.226404 | 0.681559 → 0.681760 | 0 |
| 2018–24 | 2–19 | 133 | 6 | 0.236513 → 0.236506 | 0.697160 → 0.697072 | −1 |
| 2018–24 | 20–99 | 555 | 228 | 0.217090 → 0.216571 | 0.655235 → 0.654205 | +2 |
| 2018–24 | 100+ | 657 | 298 | 0.212422 → 0.212152 | 0.644283 → 0.643753 | +6 |

Only seven of the 333 games in the 2–19 group changed. One 2011
game accounted for the net increase in both losses across all 17
seasons. The six evaluation games all came from 2024. Both losses
fell over those six games, despite the loss of one correct pick.
The evidence for a separate early-season rule is weak. Keep the
original adjustment.

## Reproduce

Use the [local inputs](sports.md#reproduce). The [paired study](afl_month.py)
checks v28 against the [v26 AFL scores](afl_draw_odds.csv). Only ice
hockey and tennis changed between v26 and v28. It checks the shipped
forecast against a separate calculation from v28 within 10⁻¹² per
probability and verifies the full and partial shifts, seasons and totals.

```sh
python -m research.league_blend.afl_month --development
python -m research.league_blend.afl_month --check
python -m research.league_blend.sports --version v29 --check --workers 4
python -m research.league_blend.sports --version v29 --generic --check --workers 4
python -m research.league_blend.archive --version v29 --check --workers 4
```

See the [source licenses](../owned/plan.md#licences).
