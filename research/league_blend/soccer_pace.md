# Soccer draw probability and team scoring relative to the league

Follow the [earlier goal totals study](soccer_totals.md) with the same
dates, six samples, three required improvements per sample and favorite
safeguards. Compare against v39. The previous study suggested that
adjusting for scoring across the entire league could hurt predictions
with long histories. These data have informed earlier work, so this
is a historical comparison on reused games.

## Fixed rule

Use goals by **both** sides in earlier games, weighting the current
season fully and the immediately preceding season by half. Divide
the league's goals by its games to get L. For a team with g goals
in n games by the same counting method, use its scoring relative
to L after adding 20 games at the league mean. For the match, use
the geometric mean of those ratios as an estimate of relative pace.
A higher pace lowers the chance of level scores.

Let D be the original draw probability, gap the difference between
the two win probabilities conditional on a decisive result and K
the number of earlier league results across the full history.

```text
team ratio = (g + 20 × L) / ((n + 20) × L)
pace = sqrt(home ratio × away ratio)
balance = 0.29 × (1 − 0.80 × gap²) − D
shift = 0.25 × (D × (1 / pace − 1) + 100 / (100 + K) × balance)
new draw = D + clip(shift, −0.025, min(0.025, (1/3 − D) / 2))
```

Skip games without a positive league mean, first appearances, neutral
sites, draws disabled, histories without a draw and D ≥ 1/3. Preserve
conditional win odds and the set of favorites. Keep learning unchanged.
Only use complete dates before the forecast date.

## Development

In England and Germany in 2010–18, the relative adjustment alone lowered
half Brier by 0.000025 with season restarts and 0.000042 with continuous
history. We also checked the balance term alone and both terms together
with and without the weight that decreases with history. The unweighted
combination helped most overall on development. We chose the decreasing
weight before evaluation to limit the effect of a fixed draw target in
leagues with many results. It halves after 100 results, the end of the
early benchmark. The first 185 continuous-history predictions in
development come from only the opening part of one season per league.
All three losses rose there.

| Sample | History | Games | Half Brier, v39 → v40 | Log loss, v39 → v40 | Draw Brier, v39 → v40 |
|---|---|---:|---:|---:|---:|
| Development | Restart | 6,047 | 0.298580 → 0.298504 | 1.000521 → 1.000297 | 0.183174 → 0.183099 |
| Development | Continuous | 6,159 | 0.292866 → 0.292817 | 0.984090 → 0.983939 | 0.182154 → 0.182103 |
| 2–99 earlier | Restart | 1,697 | 0.309476 → 0.309382 | 1.031065 → 1.030735 | 0.188188 → 0.188080 |
| 2–99 earlier | Continuous | 185 | 0.314663 → 0.314786 | 1.044904 → 1.045317 | 0.185051 → 0.185219 |

## Results

**Adopt v40 for experimental Soccer with automatic or allowed draws.**
All 18 required losses fell. The [paired replay](soccer_pace.py)
matched the fixed calculation within 1e-12 on every scored game.
Every favorite stayed the same, including ties, across 40,963 forecasts
with restarts and 41,529 with continuous history. These samples overlap.

The English and German top divisions each improved on all three
measures in the 2019–24 season starts. Half Brier fell in 18 of the
20 other divisions in each history. The exceptions in both were
`SC0` and `en.3`. The rows for all 22 divisions weight each match equally.
See [scores by division](soccer_pace.csv).

| Sample | History | Games | Half Brier, v39 → v40 | Log loss, v39 → v40 | Draw Brier, v39 → v40 |
|---|---|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | 0.300465 → 0.300387 | 1.005099 → 1.004857 | 0.181697 → 0.181609 |
| England and Germany | Continuous | 4,116 | 0.293582 → 0.293549 | 0.985792 → 0.985684 | 0.180142 → 0.180108 |
| Other 20 divisions | Restart | 36,929 | 0.308237 → 0.308171 | 1.027217 → 1.027005 | 0.192520 → 0.192440 |
| Other 20 divisions | Continuous | 37,413 | 0.304964 → 0.304917 | 1.017775 → 1.017624 | 0.192059 → 0.192001 |
| **All 22 divisions** | Restart | **40,963** | 0.307472 → 0.307404 | 1.025039 → 1.024824 | 0.191454 → 0.191373 |
| **All 22 divisions** | Continuous | **41,529** | 0.303836 → 0.303790 | 1.014605 → 1.014458 | 0.190878 → 0.190823 |
| 2–99 earlier | Restart | 11,328 | 0.315814 → 0.315735 | 1.048756 → 1.048470 | 0.194032 → 0.193929 |
| 2–99 earlier | Continuous | 1,925 | 0.320984 → 0.320882 | 1.062948 → 1.062622 | 0.199085 → 0.198967 |

Resampling the 20 transfer divisions together with all their games
20,000 times gave paired 95% intervals for the change in half Brier
of −0.000091 to −0.000042 with restarts and −0.000075 to −0.000021
with continuous history. These intervals describe the historical
divisions and omit uncertainty from choosing rules on related data.

### Where the change hurt

All three measures worsened at 2–19 earlier games under both histories.
The larger 20–99 group more than offset those losses. Only transfer
divisions contribute to 2–99 with continuous history, since the two
primary divisions already have nine seasons of results.

| Sample | History | Games | Half Brier, v39 → v40 | Log loss, v39 → v40 | Draw Brier, v39 → v40 |
|---|---|---:|---:|---:|---:|
| 2–19 earlier | Restart | 1,852 | 0.321034 → 0.321140 | 1.062732 → 1.063061 | 0.187351 → 0.187473 |
| 20–99 earlier | Restart | 9,476 | 0.314794 → 0.314679 | 1.046025 → 1.045619 | 0.195338 → 0.195191 |
| 2–19 earlier | Continuous | 315 | 0.320347 → 0.320388 | 1.061485 → 1.061675 | 0.178870 → 0.178940 |
| 20–99 earlier | Continuous | 1,610 | 0.321108 → 0.320979 | 1.063234 → 1.062807 | 0.203040 → 0.202886 |

### Why the first games worsened

The early balance estimate accounts for most of the increase. With
restarts at 2–19, the original 25.03% mean draw forecast was already
close to the observed 24.95%. Adding the balance term raised the
forecast to 25.36%. At 20–99, the observed draw rate was 26.59%
and the same upward adjustment helped.

The table adds balance first and then relative scoring. Each column
shows the change in mean half Brier from the preceding step, in
millionths. A negative value means lower error. The order matters
because the adjustment has a cap. This breakdown followed evaluation
and did not change the rule.

| History | Earlier games | Balance | Relative scoring | Total |
|---|---:|---:|---:|---:|
| Restart | 2–19 | +82.8 | +23.4 | +106.2 |
| Restart | 20–99 | −110.4 | −4.2 | −114.6 |
| Continuous | 2–19 | +53.5 | −12.7 | +40.8 |
| Continuous | 20–99 | −117.3 | −12.0 | −129.3 |

## Reproduce

Use the local [historical inputs](README.md). The soccer check compares
[the v39 control](v39.csv) and [v40](v40.csv) on identical dates and
requires unchanged Quick and Adaptive outputs, conditional winner odds
and favorites. The [archive](archive.md) separately compares Blend
with the release across 433 league-seasons.

```sh
python -m research.league_blend.soccer_pace --development
python -m research.league_blend.soccer_pace --check
python -m research.league_blend.soccer_pace --openings
python -m research.league_blend.sports --version v40 --check
python -m research.league_blend.archive --version v40 --check
```

For direct Python use, `Played.total` is the optional sum of both scores.
Existing constructors still work. Code unpacking a `Played` tuple into
six variables should use named fields or accept the seventh value.
The league CSV reader supplies it for completed nonnegative scores.
A margin alone supplies no total. If no usable earlier totals remain,
the forecast uses the previous draw calculation. Saved v23 rounds remain
gradable separately. Soccer with draws disabled retains v23.
