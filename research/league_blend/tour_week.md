# Tennis opponents who played in the preceding week

## Decision rule

Compare one adjustment with [v30](v30.csv) under the [tennis confidence
benchmark](confidence.md). Use the 2025 ATP and WTA matches for development.
Evaluate on 2026 with season restarts and separately with history from
2025. Require lower game-weighted half Brier and natural log loss across
the two tours combined in each history. Preserve every top pick including
ties, Quick and Adaptive, training, draws, first appearances, non-neutral
matches and other sports. Withhold the entire UTC date and score after at
least two earlier results including a win.

Report each tour, resample whole weeks in pairs and repeat with three days
of reporting delay as diagnostics. These seasons have been studied before.
Keep the rule fixed once evaluation starts.

## Calculation

For each match, record whether each player had appeared in the preceding
seven days, measured before anyone played that date. A player with no
earlier matches does not qualify. Retain this information for the
opponent. Later matches cannot change that flag.

Look back 60 days from the fixture to forecast. For each player count
how many opponents in that window had played in the week before they
met, counting each meeting once. Divide by the player's match count in
the window plus two. Let the two fractions be F1 and F2.

For neutral matches between returning players with draw probability
below one third, add the following to the first player's decisive win
log odds z. Keep the draw probability fixed.

```text
(F1 − F2) × min(0.15, |z| / 2)
```

The adjustment favors the player who faced more recently active
opponents. It cannot close more than half the gap to even odds.
Both the current match and the earlier meetings use only scores and
dates available in the file. This measure can reflect tournament
progress or incomplete coverage. It cannot identify the round played.

## Development

We explored runs of wins, recent losses, earlier forecasts, opponent
ratings, time between matches and previous opponents' results. A loss
after a break followed by another match within five days stood out in
a small sample, but the pattern weakened when the window grew to a week.
Opponent activity gave a more consistent signal over several windows.
We used a week for the opponent and the [existing 60-day activity
window](schedule.md) for the player. The weight follows the earlier
[opponent gap correction](opponent_gaps.md). Without the limit near even
odds, a 0.15 weight cost six correct picks across the tours. Selection
can overstate the development gains.

Across 5,865 development matches, 4,658 probabilities changed. Half
Brier fell from 0.225778 to 0.225513 and log loss from 0.642334 to
0.641719. Both losses fell on each tour. All favorites stayed the same.

## 2026 results

**Keep v30.** Both losses fell with season restarts and rose with
continuous history. The continuous loss came from the ATP. All favorites
and ties stayed unchanged. The samples overlap.

| History | Tour | Matches | Changed | Half Brier, v30 → trial | Log loss, v30 → trial | Correct |
|---|---|---:|---:|---:|---:|---:|
| Restart | ATP | 2,808 | 2,325 | 0.227429 → 0.227356 | 0.646306 → 0.646218 | 62.29% |
| Restart | WTA | 2,702 | 2,184 | 0.218950 → 0.218698 | 0.626334 → 0.625607 | 64.16% |
| Restart | Both | 5,510 | 4,509 | 0.223271 → 0.223110 | 0.636512 → 0.636110 | 63.20% |
| Continuous | ATP | 2,810 | 2,450 | 0.219768 → 0.219973 | 0.629747 → 0.630405 | 64.00% |
| Continuous | WTA | 2,705 | 2,315 | 0.213313 → 0.213299 | 0.613446 → 0.613316 | 65.82% |
| Continuous | Both | 5,515 | 4,765 | 0.216602 → 0.216700 | 0.621752 → 0.622023 | 64.90% |

The paired 95% intervals for the half Brier change were −0.000404 to
+0.000099 with restarts and −0.000150 to +0.000361 with continuous
history. The log loss intervals were −0.000975 to +0.000209 and
−0.000333 to +0.000918. These intervals resample 49 whole weeks
20,000 times, keeping both tours together. Each includes zero.

With results released three days after the match date, the pooled losses
still fell with restarts and rose with continuous history. The restart
half Brier change was −0.000052 across 5,484 matches. The continuous
change was +0.000180 across 5,515. With this delay, both tours lost
ground in the continuous replay.

## Why did the histories disagree?

After the first 67 days of 2026, both the 60-day lookback and the
opponents' preceding weeks fell within 2026. The two histories scored
the same 4,199 matches from then on. In 3,649 matches, both adjustments
changed the probabilities. They favored the same player in every case.
These players won 2,277 times (62.4%).

| History | Mean probability for those players, v30 → trial | Half Brier change | Log loss change |
|---|---:|---:|---:|
| Restart | 61.24% → 61.98% | −0.000159 | −0.000416 |
| Continuous | 62.94% → 63.65% | +0.000130 | +0.000368 |

With continuous history the baseline already overestimated this group's
average win rate. The extra confidence made that gap larger. These
averages describe one selected group. They do not establish individual
player calibration.

We also checked whether a smaller uniform adjustment could pass the
continuous test. Over all 5,515 matches the [mean log loss derivative](paired.py)
at v30 was +0.0000921 when scaling the final log odds adjustment and
+0.0000911 when mixing the two probability forecasts. Log loss is convex
along both paths with the draw probability fixed. All observed probabilities
stayed above the scoring floor. No positive fraction of this rule can
improve continuous log loss on these matches. We made no further changes
on the evaluation data.

## Reproduce

Use the [pinned files](sports.md#reproduce). The [study](tour_week.py)
checks Quick and Adaptive, probability bounds, draws, first appearances,
favorites, [previous tennis scores](tour_field.csv), the [v30 control](v30.csv)
and the [paired results](tour_week.csv). The three-day delay changes when
results become available. The earlier meetings retain their original dates.

```sh
python -m research.league_blend.tour_week --development
python -m research.league_blend.tour_week --check --workers 4
```
