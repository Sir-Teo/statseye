# Confidence after facing first-time tennis opponents

## Decision rule

Use the [tennis confidence benchmark](confidence.md). Develop on ATP and
WTA in 2025 and compare one fixed rule with [v27](v27.csv) in 2026.
Require lower game-weighted half Brier and log loss across both tours
combined with season restarts and separately with continuous history
from 2025. Preserve every top pick including ties, both input forecasts,
draw probabilities, learning, current debuts, non-neutral matches and
other sports. Withhold the whole UTC date and start scoring after two
earlier results including a win. Report each tour, resample whole weeks
and repeat with results delayed three dates as diagnostics.

The [earlier trial](field.md) improved probability scores but lost
correct picks in both histories on these same evaluation games. The
baseline has since added [opponent gaps](opponent_gaps.md) and
[short records](tour_records.md). This is a retrospective check for
remaining value beyond those changes. Keep the calculation fixed after
the comparison.

## Calculation

For each returning player, count matches over the previous 365 days
against opponents making their first recorded appearance on that date.
Divide by all of the player's matches in that window plus two. Call
these fractions F1 and F2. A break of 60 days already counts as a
full gap in v27. This measure distinguishes an opponent without any
previous record from a returning opponent after a long gap. Incomplete
coverage can cause an apparent first appearance.

For neutral matches between returning players with draw probability
below one third, add the following to v27's decisive log odds z for the
first player. Leave the draw probability alone.

```text
(F2 − F1) × min(0.15, |z| / 2)
```

The weight matches the earlier field trial away from close calls.
The shift can never exceed half of the original distance to even odds.

## Development

In the 2025 replay, updating opponents' ratings through the last
available date gave mixed results. We also examined opponents' records
against other players, repeat appearances, experience at the time of
play, head-to-head results and shorter windows. First appearances
showed a consistent association with forecast errors. The correction
lowered both losses on each tour in both chronological halves of
matches between returning players at weights of 0.10, 0.15 and 0.25.
We kept the original 0.15 weight and applied the same limit near
even odds as for opponent gaps. These choices favor the development
results.

Across all 5,865 scored matches, 4,493 probabilities changed. Half
Brier fell from 0.225884 to 0.225778 and log loss from 0.642582 to
0.642334. Every top pick stayed the same.

## 2026 results

**Adopt v28 in experimental Blend for tennis.** All four pooled
probability comparisons passed. The gain with continuous history came
mostly from the ATP. WTA half Brier rose by 0.000005 in that comparison.
Every favorite, including ties, stayed the same. The two histories
overlap.

| History | Tour | Matches | Changed | Half Brier, v27 → v28 | Log loss, v27 → v28 | Correct |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Restart | ATP | 2,808 | 2,237 | 0.227521 → 0.227429 | 0.646525 → 0.646306 | 62.29% |
| Restart | WTA | 2,702 | 2,156 | 0.219016 → 0.218950 | 0.626512 → 0.626334 | 64.16% |
| Restart | Both | 5,510 | 4,393 | 0.223350 → 0.223271 | 0.636711 → 0.636512 | 63.20% |
| Continuous | ATP | 2,810 | 1,705 | 0.219824 → 0.219768 | 0.629853 → 0.629747 | 64.00% |
| Continuous | WTA | 2,705 | 1,812 | 0.213308 → 0.213313 | 0.613449 → 0.613446 | 65.82% |
| Continuous | Both | 5,515 | 3,517 | 0.216628 → 0.216602 | 0.621807 → 0.621752 | 64.90% |

The [weekly resampling](opponents.md#dependence-on-calendar-weeks-and-reporting-delays)
kept both tours and forecasts together in each of 49 weeks. In 20,000
paired resamples, the 95% intervals for changes in half Brier were
−0.000177 to +0.000018 with restarts and −0.000081 to +0.000022 with
continuous history. For log loss they were −0.000413 to +0.000014 and
−0.000179 to +0.000053. All include zero. Repeated use of the archive
and players recurring across weeks add uncertainty about future gains.

With results delayed three dates, pooled half Brier fell from 0.224337
to 0.224263 over 5,484 restart games and from 0.217717 to 0.217700
over 5,515 continuous games. Log loss fell from 0.638934 to 0.638748
and from 0.624196 to 0.624162 respectively. Both tours improved on
both scores in each delayed replay.

### Player experience

The largest drop in half Brier per game came when the shorter record
was one to four matches. With continuous history this group accounted
for about 95% of the net drop in half Brier, despite making up only
10% of games. Both losses rose in the five to nineteen group in that
history. These are diagnostics from the [confidence replay](confidence.py).
Negative changes favor v28.

| Shorter record | Restart games | Δ half Brier | Δ log loss | Continuous games | Δ half Brier | Δ log loss |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 667 | 0 | 0 | 242 | 0 | 0 |
| 1–4 | 1,249 | −0.000152 | −0.000377 | 577 | −0.000237 | −0.000536 |
| 5–19 | 2,127 | −0.000047 | −0.000126 | 1,190 | +0.000012 | +0.000040 |
| 20 or more | 1,467 | −0.000101 | −0.000243 | 3,506 | −0.000006 | −0.000013 |

### Other sports

Across the [eight sports](v28.csv), half Brier fell from 0.2495204 to
0.2495075 with restarts and from 0.2459715 to 0.2459673 with continuous
history. All seven other sports and the generic setting retained the
same forecasts. The [433-season archive](archive.md) excludes tennis.

## Reproduce

Use the [pinned files](sports.md#reproduce). The [study](tour_field.py)
checks [paired results](tour_field.csv) against the [previous tennis
scores](tour_records.csv) and [v27](v27.csv). It verifies every v28
probability against a separate calculation from v27 to within 10⁻¹²
in the standard and delayed evaluation replays.

```sh
python -m research.league_blend.tour_field --development
python -m research.league_blend.tour_field --check --workers 4
python -m research.league_blend.confidence --version v28 --workers 4
python -m research.league_blend.sports --version v28 --check --workers 4
python -m research.league_blend.sports --version v28 --generic --check --workers 4
```
