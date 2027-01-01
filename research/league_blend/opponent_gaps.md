# Tennis confidence and earlier opponents’ time between matches

## Decision rule

Use the [tennis confidence benchmark](confidence.md) with v19 as the
control. Develop on ATP and WTA matches in 2025. Evaluate on 2026 with
season restarts and separately with continuous history from 2025.
Require lower game-weighted half Brier and natural log loss across the
tours combined in each history, with all top picks unchanged. Hold
out the whole current UTC date and start after two earlier results
including a win. Verify the input forecasts, learning, draws, matches
with a debut, non-neutral matches and other sports stay unchanged.

Report each tour, repeat with a three-day delay in the availability of
results and resample calendar weeks as in the [opponent study](opponents.md).
These are diagnostics. The 2026 archive has appeared in earlier studies,
including the [comparison of first appearances](field.md). This test is
retrospective. Keep the rule fixed after scoring the evaluation games.

## Calculation

When a player faces an opponent, record how long it has been since that
opponent’s last match in the file. Use days divided by 60, capped at one.
Record one if there was no earlier match. Use a shared snapshot for
all matches on a date. An opponent’s later matches never change this
number. A long gap can reflect incomplete coverage.

Sum these numbers over the player’s matches in the previous 365 days
and divide by the number of those matches plus two. Call the two
players’ estimates G1 and G2. A smaller value means the player tended
to face opponents who had played recently.

For neutral matches between returning players, let z be v19’s log odds
of the first player winning conditional on a decisive result. Add

```text
0.15 × (G2 − G1) × min(1, |z| / 0.30)
```

The correction shrinks near even odds. Its magnitude cannot exceed half
the original absolute log odds. Keep forecasts with draw probability
at least one third unchanged to protect draw favorites as well.

## Development

We compared earlier opponents’ ratings, appearances, match counts over
60 days and time since last play. We checked windows of 10, 60 and
365 days and several weights. The year of opponent gaps improved both
losses on both tours in each half of 2025. At the chosen weight, applying
the full correction near even odds cost four correct picks across the
tours. Reducing it gradually kept the favorites unchanged. The selection
process can inflate estimated gains.

Across 5,865 development matches half Brier fell from 0.226120 to
0.225977 and log loss from 0.643146 to 0.642808.

## 2026 results

**Adopt v20 for tennis in experimental Blend.** Half Brier and log loss
fell on each tour with both histories. The adjustment changed 4,770 of
5,510 restart probabilities and 5,262 of 5,515 continuous probabilities.
Every top pick stayed the same, including ties.

| History | Tour | Matches | Half Brier, v19 → v20 | Log loss, v19 → v20 | Correct |
| --- | --- | ---: | ---: | ---: | ---: |
| Restart | ATP | 2,808 | 0.227771 → 0.227650 | 0.647119 → 0.646843 | 62.29% |
| Restart | WTA | 2,702 | 0.219294 → 0.219126 | 0.627212 → 0.626745 | 64.16% |
| Restart | Both | 5,510 | 0.223614 → 0.223470 | 0.637357 → 0.636987 | 63.20% |
| Continuous | ATP | 2,810 | 0.220001 → 0.219922 | 0.630262 → 0.630108 | 64.00% |
| Continuous | WTA | 2,705 | 0.213399 → 0.213277 | 0.613681 → 0.613340 | 65.82% |
| Continuous | Both | 5,515 | 0.216763 → 0.216663 | 0.622129 → 0.621884 | 64.90% |

In 20,000 paired resamples of the 49 calendar weeks, the middle 95%
of half Brier differences ranged from −0.000241 to −0.000044 with
restarts and −0.000180 to −0.000016 with continuous history. Log loss
differences ranged from −0.000585 to −0.000148 and −0.000439 to
−0.000046 respectively. Both tours stay together within each week.
Players recur across weeks, the two histories overlap and these
intervals do not account for repeated study of this archive.

### How often the favorite won

Group by the smaller number of earlier appearances. The 80% subset uses
v19 to identify strong favorites and overlaps the under-five group.
Tied favorites split credit. Each difference below is v20 minus v19.

| History | Appearances | Games | Mean favorite, v19 → v20 | Observed | Δ half Brier |
| --- | --- | ---: | ---: | ---: | ---: |
| Restart | Under 5 | 1,916 | 62.36% → 62.36% | 62.45% | −0.000101 |
| Restart | Under 5 and ≥80% | 172 | 84.85% → 84.88% | 79.07% | −0.000191 |
| Restart | 5–19 | 2,127 | 63.83% → 64.00% | 63.05% | −0.000112 |
| Restart | 20+ | 1,467 | 62.70% → 62.88% | 64.42% | −0.000249 |
| Continuous | Under 5 | 819 | 68.82% → 68.76% | 68.38% | −0.000188 |
| Continuous | Under 5 and ≥80% | 152 | 84.61% → 84.59% | 83.55% | −0.000141 |
| Continuous | 5–19 | 1,190 | 66.12% → 66.26% | 63.03% | −0.000048 |
| Continuous | 20+ | 3,506 | 65.44% → 65.60% | 64.72% | −0.000097 |

Both losses fell in every row, yet average confidence still exceeded
the observed rate by 5.81 percentage points among strong favorites
with short records and season restarts. With continuous history the
5–19 group showed a 3.24 point gap. These descriptive comparisons use
the same matches as the main evaluation.

### Reporting delay

With results withheld for three days, half Brier and log loss still
fell on both tours. Picks were unchanged. The continuous intervals
included zero for both probability scores.

| History | Matches | Half Brier, v19 → v20 | Log loss, v19 → v20 | 95% interval for Δ half Brier |
| --- | ---: | ---: | ---: | ---: |
| Restart | 5,484 | 0.224598 → 0.224477 | 0.639606 → 0.639294 | −0.000216 to −0.000023 |
| Continuous | 5,515 | 0.217887 → 0.217810 | 0.624611 → 0.624428 | −0.000156 to +0.000007 |

### Eight sports

Across the [eight-sport split](sports.md#reproduce), half Brier fell
from 0.2496054 to 0.2495818 with restarts and from 0.2460167 to 0.2460005
with continuous history. The other seven sports and the Other setting
kept all their forecasts. The [433-season archive](archive.md) excludes
tennis. The [separate NFL trial](nfl_form.md) failed its benchmarks.

## Reproduce

Use the [pinned local tour inputs](sports.md#reproduce). The
[replay](opponent_gaps.py) checks the [paired results](opponent_gaps.csv),
the [previous tour scores](field.csv), the bound on each shift, and
agreement with an independent calculation from the v19 forecasts within
10⁻¹² per probability. The [v20 scores](v20.csv) use the same game counts
as [v19](v19.csv).

```sh
python -m research.league_blend.opponent_gaps --development
python -m research.league_blend.opponent_gaps --check --workers 4
python -m research.league_blend.confidence --version v20 --workers 5
python -m research.league_blend.sports --version v20 --check --workers 5
python -m research.league_blend.sports --version v20 --generic --check --workers 4
```
