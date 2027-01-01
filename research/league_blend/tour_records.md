# Tennis forecasts with one to four earlier matches

## Decision rule

Compare [v20](opponent_gaps.md) with one fixed adjustment for returning
players. Develop on the 2025 ATP and WTA matches. Use the [tennis
benchmark](confidence.md) on the two tours combined in 2026. Require
strictly lower game-weighted half Brier and log loss with season restarts
and separately with history from 2025. Keep every favorite, including
ties. Preserve both input forecasts, learning, draws, first appearances,
non-neutral matches and other sports.

Withhold the entire UTC match date. Start scoring after at least two
earlier results including a win. Report each tour, resample calendar
weeks in pairs and repeat with results delayed three days as diagnostics.
The previous study identified overconfidence among some strong favorites
in this same 2026 archive. Treat this as retrospective and keep the
calculation fixed after seeing the comparison.

## Calculation

For neutral matches, let h and a count the two players’ earlier matches
in the available record. Use the adjustment only when the smaller count
is one to four and the draw probability is below one third. Let z be
v20’s log odds of the first player winning given a decisive result.
Add the following to z, leaving the draw probability unchanged.

```text
target = (h − a) / (h + a + 1)
weight = 0.15 × min(1, max(h, a) / 10) × min(1, |z| / 0.30)
shift  = weight × clip(target − z, −1, 1)
```

Players who advance at tournaments get more opportunities to play.
The target uses that signal while limiting the influence of a short
record. It can raise confidence in an experienced player in a close
match or temper confidence in a strong favorite. The adjustment fades
when both records are short and near even odds. The shift is bounded
by both 0.15 and half the absolute starting log odds.

## Development

In 2025, among favorites given at least an 80% chance, those facing
a first appearance or making one averaged 84.2% and won 76.5% of 51
matches. In 65 matches with a shorter record of one to four, the
corresponding figures were 84.0% and 81.5%. In the latter group,
favorites below 60% averaged 54.2% and won 58.8% of 706 matches.
This argues against reducing confidence across the board.

We compared damping only strong favorites, changing the influence of
Quick and Adaptive and using the difference in prior match counts.
We varied the strength of the target, how quickly the weight faded and
which records qualified. The selected adjustment lowered both losses
on both tours and in both halves of 2025 pooled across tours. Across
5,865 matches, half Brier fell from 0.225977 to 0.225884 and log loss
from 0.642808 to 0.642582. The search can inflate these gains.

## 2026 results

**Adopt v21 in experimental tennis Blend.** Both probability losses fell
across the two tours combined with either history. The adjustment changed
1,206 restart forecasts and 577 continuous forecasts. All top picks stayed
the same, including ties. The continuous gain came from ATP. Both losses
rose slightly on WTA with continuous history.

| History | Tour | Matches | Half Brier, v20 → v21 | Log loss, v20 → v21 | Correct |
| --- | --- | ---: | ---: | ---: | ---: |
| Restart | ATP | 2,808 | 0.227650 → 0.227521 | 0.646843 → 0.646525 | 62.29% |
| Restart | WTA | 2,702 | 0.219126 → 0.219016 | 0.626745 → 0.626512 | 64.16% |
| Restart | Both | 5,510 | 0.223470 → 0.223350 | 0.636987 → 0.636711 | 63.20% |
| Continuous | ATP | 2,810 | 0.219922 → 0.219824 | 0.630108 → 0.629853 | 64.00% |
| Continuous | WTA | 2,705 | 0.213277 → 0.213308 | 0.613340 → 0.613449 | 65.82% |
| Continuous | Both | 5,515 | 0.216663 → 0.216628 | 0.621884 → 0.621807 | 64.90% |

We resampled the 49 Monday–Sunday weeks 20,000 times, keeping the two
forecasts and both tours together. The middle 95% of v21 minus v20
differences included zero for both continuous scores.

| History | Δ half Brier | Δ log loss |
| --- | ---: | ---: |
| Restart | −0.000206 to −0.000033 | −0.000500 to −0.000063 |
| Continuous | −0.000112 to +0.000038 | −0.000277 to +0.000114 |

Players recur across weeks, the histories overlap and these intervals
omit the effect of earlier experiments on this archive. The results
cannot establish that future matches will improve.

### Where confidence improved

The table uses v20 to select favorites at 80% or higher among changed
forecasts. The adjustment brought confidence closer to the observed
rate with restarts. With continuous history, v20 already underestimated
this group and the adjustment increased that gap.

| History | Matches | Mean favorite probability, v20 → v21 | Observed |
| --- | ---: | ---: | ---: |
| Restart | 101 | 84.63% → 83.09% | 81.19% |
| Continuous | 96 | 84.57% → 83.09% | 86.46% |

With continuous history, half Brier rose by 0.000920 per match in
those 96 games. The 158 matches with one to four prior appearances
on the shorter side and a v20 favorite below 60% more than offset
this increase. In those matches half Brier fell by 0.001473 and log
loss by 0.002981. Their mean favorite probability moved from 54.84%
to 55.02%, still below the observed 61.39%.

The largest remaining gap among strong favorites with short records
involved a first appearance. With restarts the 73 such favorites
averaged 85.09% and won 76.71%. With continuous history the 52 favorites
averaged 85.00% and won 80.77%. These small groups are unchanged in v21.

### Reporting delay

With results withheld for three days, both scores fell on each tour
under both histories. The continuous weekly interval for log loss
included zero. Every favorite stayed the same.

| History | Matches | Half Brier, v20 → v21 | Log loss, v20 → v21 |
| --- | ---: | ---: | ---: |
| Restart | 5,484 | 0.224477 → 0.224337 | 0.639294 → 0.638934 |
| Continuous | 5,515 | 0.217810 → 0.217717 | 0.624428 → 0.624196 |

### Other sports

Across the [eight-sport comparison](sports.md#reproduce), half Brier fell
from 0.2495818 to 0.2495624 with restarts and from 0.2460005 to 0.2459949
with continuous history. The other seven named sports and Other kept
their forecasts. The [433-season archive](archive.md) excludes tennis.

## Reproduce

Use the [pinned inputs](sports.md#reproduce). The [replay](tour_records.py)
checks the [paired scores](tour_records.csv), [previous tour results](opponent_gaps.csv)
and the shift limits. It compares v21 with an independent calculation
from v20 to within 10⁻¹² per probability. The [v21 scores](v21.csv) use
the same coverage as [v20](v20.csv).

```sh
python -m research.league_blend.tour_records --development
python -m research.league_blend.tour_records --check --workers 4
python -m research.league_blend.confidence --version v21 --workers 4
python -m research.league_blend.sports --version v21 --check --workers 4
python -m research.league_blend.sports --version v21 --generic --check --workers 4
```
