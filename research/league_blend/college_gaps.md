# Opponent game counts and scoring gaps in college football

## Decision rule

Use the [college football benchmark](football.md) against v53, whose
college forecasts date to [v32](college_home.md). Develop on 2017–23
and evaluate once on 2024–26 through December 10, 2026 UTC, including
available postseason games. Withhold each Eastern date together.
Use automatic draws and no promotion. Score after at least two prior
results including a win.

Require lower game-weighted half Brier and natural log loss with both
season restarts and continuous history from 2017. For this winner trial
also require more correct picks in each history, with equal credit for
tied favorites. Report results by season and direction of change. These
historical seasons have been used before. Do not fit to evaluation scores.

## Fixed rule

For each team's n earlier games this season, look up how many games k
the opponent has played this season as of yesterday. For each meeting
count max(0, n − k) times (1 + absolute scoring margin / scale). Sum
these terms and divide by n + 2. Use Adaptive's pregame root mean square
margin as the scale. Count every meeting, including neutral games.

Subtract the host's value from the visitor's. Multiply by 0.05, clip to
±0.25 and add to the final home win log odds conditional on a decisive
outcome. Skip neutral fixtures, season debuts and forecasts without a
positive scale. Preserve Quick, Adaptive, draw chances, rating updates
and other sports.

## Development

The [existing coverage adjustment](coverage.md) discounts teams that
hosted opponents with shorter records. We tested whether large margins
against such opponents deserve extra caution regardless of venue.
Short records can reflect byes or missing games. They do not establish
that a team faced weaker competition.

We compared relative and absolute game counts, opponent records and
ratings, venues, shared opponents, scoring totals, signed and absolute
margins, and several weights. A weight of 0.10 on the game count
shortfall alone lost three picks with continuous history. We chose an
equal split between that term and its product with the scaled absolute
margin. Both losses fell and more picks were correct in each history.
Selection makes these development gains optimistic.

| History | Games | Half Brier, v53 → trial | Log loss, v53 → trial | Changed picks | Net correct |
|---|---:|---:|---:|---:|---:|
| Restart | 5,892 | 0.180634 → 0.180364 | 0.537658 → 0.536997 | 37 | +13 |
| Continuous | 5,923 | 0.167207 → 0.167136 | 0.499224 → 0.499014 | 49 | +9 |

## Results on 2024–26

**Adopt v54 for experimental college football with automatic draws.**
Across the evaluation games, the rule reduced both losses and gained
correct picks with each history. Accuracy rose from 72.19% to 72.41%
with restarts and from 74.89% to 75.04% with continuous history.
The two replays cover many of the same games. Their gains cannot be
added together.

| Season | History | Games | Half Brier, v53 → v54 | Log loss, v53 → v54 | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| All | Restart | 2,823 | 0.1817377 → 0.1812490 | 0.5415691 → 0.5401034 | 20 | +6 |
| 2024 | Restart | 961 | 0.1844286 → 0.1836123 | 0.5476408 → 0.5452464 | 9 | +3 |
| 2025 | Restart | 953 | 0.1742029 → 0.1738147 | 0.5226283 → 0.5214062 | 8 | +2 |
| 2026 (partial) | Restart | 909 | 0.1867923 → 0.1865447 | 0.5550076 → 0.5542683 | 3 | +1 |
| All | Continuous | 2,840 | 0.1633035 → 0.1631973 | 0.4868720 → 0.4863652 | 28 | +4 |
| 2024 | Continuous | 965 | 0.1672132 → 0.1668110 | 0.4940815 → 0.4928388 | 11 | +1 |
| 2025 | Continuous | 958 | 0.1591894 → 0.1592789 | 0.4771224 → 0.4770151 | 10 | +2 |
| 2026 (partial) | Continuous | 917 | 0.1634872 → 0.1634880 | 0.4894706 → 0.4893209 | 7 | +1 |

Log loss fell and correct picks rose in each season under both histories.
With continuous history the half Brier improvement came entirely from
2024. The score rose in 2025 and by less than 0.000001 in partial 2026.

### Games where the forecast changed

The rule moved the home probability in 1,989 games under each history.
The scale depends on the available seasons, so the direction can
differ between histories. Both losses fell and picks improved in each
direction. With continuous history the mean estimate slightly overshot
the observed home win rate in both groups.

| History | Home chance | Games | Mean home chance, v53 → v54 | Hosts won | Net correct |
|---|---|---:|---:|---:|---:|
| Restart | Raised | 998 | 52.84% → 53.58% | 55.01% | +3 |
| Restart | Lowered | 991 | 64.56% → 63.90% | 62.26% | +3 |
| Continuous | Raised | 1,004 | 54.55% → 55.30% | 55.18% | +2 |
| Continuous | Lowered | 985 | 62.81% → 62.10% | 62.13% | +2 |

### How often did a switch help?

With restarts v54 corrected 13 mistakes and introduced seven. With
continuous history it corrected 16 and introduced 12. Every switch
was between two unique favorites, one of which won.

As a sensitivity check, suppose each switch independently has an
equal chance of helping or hurting. The two-sided exact binomial
p-values are 0.263 with restarts and 0.572 with continuous history.
The observed advantage could plausibly arise by chance. Games can
share teams, so independence is an approximation. This check counts
individual switches while the intervals below vary the mix of seasons.

### Sensitivity to the seasons

These paired 95% intervals resample whole seasons together 20,000 times.
Only three seasons contribute, one incomplete. The intervals primarily
show how much the result depends on the mix of years. With just 20 and
28 changed picks and repeated use of these seasons, the historical gains
give limited evidence about future games.

| History | Half Brier change | Log loss change | Accuracy change, percentage points |
|---|---:|---:|---:|
| Restart | −0.000816 to −0.000248 | −0.002394 to −0.000739 | +0.110 to +0.312 |
| Continuous | −0.000402 to +0.000089 | −0.001243 to −0.000107 | +0.104 to +0.209 |

## Reproduce

Use the [pinned calendar setup](football.md#reproduce). The [replay](college_gaps.py)
checks the implementation against an independent calculation for every
scored fixture, preserves both controls and draw chances, and verifies
the [paired scores](college_gaps.csv) against the [v32 control](college_home.csv).
The eight-sport and [433-season](archive.md) comparisons exclude college football.

```sh
python -m research.league_blend.college_gaps --development
python -m research.league_blend.college_gaps --check
python -m research.league_blend.sports --version v54 --check --workers 4
python -m research.league_blend.sports --version v54 --generic --check --workers 4
python -m research.league_blend.archive --version v54 --check --workers 5
```
