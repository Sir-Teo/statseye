# First appearances against established tennis players

## Decision rule

The [v21 study](tour_records.md) identified some overconfident favorites
in 2026 matches involving a first appearance. This separate trial uses
2025 for development. Keep the rule fixed after evaluating it in 2026.
These archives have been studied repeatedly. The results are retrospective.

Use the [tennis benchmark](confidence.md). Require both game-weighted
half Brier and natural log loss to fall across ATP and WTA combined
in 2026, with season restarts and separately with 2025 history. Preserve
all Blend favorites including ties, Quick, Adaptive, learning, draw
probabilities and every forecast outside neutral tennis matches between
a first appearance and a player with at least five earlier matches.

[Debut](../entrants/README.md) gives half its weight to Blend in exactly
these matches. Run Debut with each version of Blend on the same qualifying
games. Require both Debut losses to fall and no net loss in correct Debut
picks in each pooled history as an additional safeguard. The promotion
study and the 433-season comparison exclude these tours.

Hold out the entire UTC date, scoring only after at least two earlier
results including a win. Report each tour separately, resample calendar
weeks in pairs and repeat with a three-day delay as diagnostics.

## Calculation

For the first and second players, let h and a count earlier matches in
the file. A missing record can reflect coverage. It need not be a career
debut. When one count is zero and the other at least five, set a target
for the first player's log odds of winning a decisive match.

```text
target = clip((h − a) / 10, −1, 1)
limit  = min(0.30, |z| / 2)
shift  = clip(0.25 × (target − z), −limit, limit)
```

Here z is the conditional log odds in v21. Add the shift to z and
retain the draw probability. Skip matches with draw probability at
least one third. The target favors the established player but stops
growing at ten matches. The limit keeps even odds unchanged and
prevents reversals.

## Development

In 2025 established players won 163 of 226 qualifying matches. When
Blend gave them at least 80%, they won 76.5% of 51 against an average
forecast of 84.2%. In the same matches Debut predicted 76.7%. Below
70%, the established player often won more than expected. We compared
damping all odds, accounting for the gap since the established player's
last match, and moving toward several fixed and experience-based targets.
The selected weight and ten-match cap improved both losses for both
models in development without changing a pick. Selection can inflate
those gains.

Across the 226 matches Blend half Brier fell from 0.208776 to 0.206806
and log loss from 0.614117 to 0.606966. Debut half Brier fell from
0.211412 to 0.210763 and log loss from 0.614818 to 0.613103.

## 2026 results

**Keep v21.** The trial lowered both Blend losses in each pooled history.
It raised both Debut losses with continuous history. The same comparison
failed with a three-day reporting delay.

Across all 5,510 restart matches, Blend half Brier fell from 0.223350
to 0.223227 and log loss from 0.636711 to 0.636401. In 5,515 continuous
matches, half Brier fell from 0.216628 to 0.216602 and log loss from
0.621807 to 0.621756. No Blend favorites changed. Below are the scores
restricted to eligible first appearances.

| History | Forecast | Matches | Half Brier, v21 → trial | Log loss, v21 → trial | Correct, both |
| --- | --- | ---: | ---: | ---: | ---: |
| Restart | Blend | 241 | 0.200254 → 0.197435 | 0.589534 → 0.582439 | 72.61% |
| Restart | Debut | 241 | 0.200412 → 0.199493 | 0.587692 → 0.586042 | 72.61% |
| Continuous | Blend | 156 | 0.165322 → 0.164379 | 0.510289 → 0.508495 | 79.49% |
| Continuous | Debut | 156 | 0.171950 → 0.172089 | 0.526597 → 0.527556 | 79.49% |

Both forecasts improved on both tours with restarts. Debut switched two
favorites, gaining one correct pick on ATP and losing one on WTA.
With continuous history, both forecasts improved on the 82 WTA matches
and worsened on the 74 ATP matches. Neither changed a favorite.

### Strong favorites

Use the same player for all four forecasts, selected by v21 Blend
at 80% or higher. With continuous history, the adjustment brought
Blend closer to the observed rate. Debut already assigned a lower
probability than the observed rate, and moved further away.

| History | Matches | Blend, v21 → trial | Debut, v21 → trial | Observed |
| --- | ---: | ---: | ---: | ---: |
| Restart | 73 | 85.09% → 82.76% | 77.76% → 76.60% | 76.71% |
| Continuous | 52 | 85.00% → 82.72% | 76.64% → 75.49% | 80.77% |

### Uncertainty and delay

Resample the 37 Monday–Sunday weeks with eligible matches in each history
20,000 times, keeping both methods and both tours together. These are
the middle 95% of the paired differences, trial minus v21. Players can
appear in multiple weeks, both histories overlap and these intervals
omit the effect of earlier studies on the same archive.

| History | Forecast | Δ half Brier | Δ log loss |
| --- | --- | ---: | ---: |
| Restart | Blend | −0.004939 to −0.001098 | −0.014006 to −0.001504 |
| Restart | Debut | −0.002045 to +0.000047 | −0.004590 to +0.000849 |
| Continuous | Blend | −0.002580 to +0.000867 | −0.006947 to +0.003969 |
| Continuous | Debut | −0.000727 to +0.001145 | −0.001216 to +0.003502 |

With results delayed three days, 332 matches qualified with restarts
and 185 with continuous history. In the continuous group, Blend half
Brier fell from 0.170268 to 0.169526. Debut half Brier rose from
0.175809 to 0.176117 and log loss rose from 0.533773 to 0.535193.
Both scores fell for both forecasts with restarts. Debut gained one
correct pick with restarts. All other picks stayed the same.

## Reproduce

Use the [pinned tour inputs](sports.md#reproduce). The [replay](tour_debuts.py)
checks the [paired results](tour_debuts.csv) against the [v21 control](tour_records.csv)
on both tours and under both delays. It checks that the peer estimate
stays fixed by verifying that the change in each Debut probability is
half the change in Blend. Rows marked `all` cover all scored matches.
Rows marked `blend` or `debut` cover the same eligible first appearances.

```sh
python -m research.league_blend.tour_debuts --development
python -m research.league_blend.tour_debuts --check --workers 4
```
