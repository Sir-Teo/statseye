# Tennis confidence and experience

## Decision rule

Compare a fixed change to [v7](records.md) on the ATP and WTA tours
using the [existing competition splits](sports.py). Use 2025 only for
development. Require lower game-weighted half Brier and log loss on the
two tours combined in 2026 both with restarts and with history from 2025.
Preserve every top pick, including ties, on these winner-only games.
Check the tours separately and repeat the [three-day delay and paired
weekly resampling](opponents.md#dependence-on-calendar-weeks-and-reporting-delays)
as diagnostics. No further tuning on 2026 matches. The same archives
have been used for previous research. Results are retrospective.

In development, favorites with at least an 80% chance of winning
underperformed when at least one player had fewer than five matches.
In contrast, when both players had at least 20 previous matches,
favorites won more often than predicted on each tour. We compared
several adjustments including strength near even odds, high confidence
alone, individual appearance counts and the shorter of the two records.

Use only neutral matches with two returning players. With n the smaller
number of earlier appearances, z the existing decisive log odds and
s its sign, add the following amount, capped at ±0.30.

```
0.12 × z × (n − 10) / (n + 10) − 0.20 × s × max(0, |z| − 1.2)
```

This shifts confidence down for short histories and up for established
players, with additional restraint on high probabilities. Keep the draw
probability unchanged. Never feed this shift back into learning.

## 2026 results

**Keep the adjustment in experimental Blend.** Across both tours,
half Brier and log loss fell under both histories. Every top pick was
unchanged, including ties between favorites. Most of the improvement
came from the ATP. With continuous history, both scores rose slightly
on the WTA. The two histories overlap.

| History | Tour | Matches | Half Brier, v7 → v8 | Log loss, v7 → v8 | Correct |
|---|---|---:|---:|---:|---:|
| Restart | ATP | 2,808 | 0.228063 → 0.227771 | 0.647964 → 0.647119 | 62.29% |
| Restart | WTA | 2,702 | 0.219304 → 0.219294 | 0.627221 → 0.627212 | 64.16% |
| Restart | **Both** | **5,510** | **0.223768 → 0.223614** | **0.637792 → 0.637357** | **63.20%** |
| Continuous | ATP | 2,810 | 0.220240 → 0.220001 | 0.630935 → 0.630262 | 64.00% |
| Continuous | WTA | 2,705 | 0.213389 → 0.213399 | 0.613629 → 0.613681 | 65.82% |
| Continuous | **Both** | **5,515** | **0.216880 → 0.216763** | **0.622446 → 0.622129** | **64.90%** |

The other seven sports had identical scores in the [eight-sport replay](sports.py).
Over 33,720 restart games, half Brier moved from 0.2496939 to 0.2496688
and log loss from 0.7614187 to 0.7613476. Over 34,043 continuous games,
half Brier moved from 0.2460734 to 0.2460545 and log loss from 0.7527920
to 0.7527406. Neither the [433-season archive](archive.md) nor the
[additional first appearances](../entrants/promotion.md) includes tennis.

### When are favorites still too strong?

The table compares the favorite's mean win probability with the share
of correct picks. An exact tie for favorite splits the credit. The high
confidence subset uses v7 probabilities and overlaps the first group
in each history. The appearance count belongs to the player with less
history in the file. It can understate experience when coverage is partial.

| History | Earlier matches | Matches | v7 | v8 | Observed |
|---|---|---:|---:|---:|---:|
| Restart | Under 5 | 1,916 | 63.03% | 62.36% | 62.45% |
| Restart | Under 5 and favorite ≥80% | 201 | 85.92% | 83.98% | 77.61% |
| Restart | 5–19 | 2,127 | 63.95% | 63.83% | 63.05% |
| Restart | 20+ | 1,467 | 62.14% | 62.70% | 64.42% |
| Continuous | Under 5 | 819 | 69.87% | 68.82% | 68.38% |
| Continuous | Under 5 and favorite ≥80% | 188 | 85.65% | 83.46% | 82.45% |
| Continuous | 5–19 | 1,190 | 66.28% | 66.12% | 63.03% |
| Continuous | 20+ | 3,506 | 64.68% | 65.44% | 64.72% |

The high-confidence restart group still shows overconfidence. For the
longest records with continuous history, v7 already matched the observed
frequency closely and v8 moved away from it. Average calibration and
individual-game scores can move in different directions.

### Uncertainty and slower results

Resampling all 49 weeks 20,000 times with the two forecasts and both
tours paired gives a 95% interval for the change in half Brier of
−0.000348 to +0.000029 with restarts and −0.000362 to +0.000111 with
continuous history. Both log loss intervals also include zero.
Players recur across weeks and the gains may not persist.

In the usual replay a match can first be used on the following UTC date.
Waiting three dates instead, the pooled losses also fell. At a restart
this left 5,484 games, with half Brier moving from 0.224800 to 0.224598
and log loss from 0.640250 to 0.639606. Continuous history retained
5,515 games, with half Brier moving from 0.218016 to 0.217887 and log
loss from 0.625089 to 0.624611. The delay tests sensitivity to missing
recent results. Actual publication times can differ.

## Reproduce

Use the [local archive setup](sports.md#reproduce), including the pinned
[tour files](../universal/tour.json). Run the [paired check](confidence.py)
and compare the [v7](v7.csv) and [v8](v8.csv) benchmarks from the project root.

```sh
python -m research.league_blend.confidence --workers 4
python -m research.league_blend.sports --version v7 --check --workers 4
python -m research.league_blend.sports --version v8 --by-league --check --workers 4
```

The confidence check fits both versions independently, verifies identical
input forecasts, draw probabilities, debut probabilities and favorites,
and checks the pooled sample sizes and both standard loss comparisons.
