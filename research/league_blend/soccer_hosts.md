# Soccer win probabilities after a run of home wins

## Decision rule

Use the [soccer winner benchmark](soccer_history.md) against
[v44](soccer_spread.md). Develop on the top English and German
divisions in seasons starting in 2010–18. Fix the rule before scoring
2019–24 starts there and all available seasons of the other 20
divisions in the historical archive. These matches have been used
in earlier studies. Keep the rule fixed throughout evaluation.

Require lower match-weighted half Brier and natural log loss for
the two primary divisions combined, the 20 transfer divisions combined
and the pooled group with 2–99 earlier results. Require at least as
many correct picks across all 22 divisions, sharing credit between
joint favorites. Apply each requirement with season restarts and with
continuous history. Report 2–19 and 20–99 separately and resample
whole divisions in pairs.

Use promotion and automatic draws. Score after two earlier results
including a win. Withhold each date until all its forecasts have
been made. Preserve Quick, Adaptive, draws, training, season debuts,
neutral fixtures and other sports. This rule also keeps each favorite.

## Calculation

Compare the division's recent home win rate minus away win rate to
a longer average. When the recent difference is unusually large, trim
the home advantage. When it is unusually small, raise it.

Count all previous non-neutral games N and home wins minus away wins
H, including draws in N. For the recent counts n and h, multiply both
by 0.5 raised to the power of today's non-neutral match count divided
by 50, then add today's counts. All matches on the same date get
the same weight. Carry both records across seasons when the history
is continuous.

Use a long-run reference of 15 extra home wins per 100 games with
the weight of 200 games. Let z be the v44 log of home probability
divided by away probability. Apply the following change to z and
redistribute the decisive probability in the new proportions.

    reference = (H + 30) / (N + 200)
    shift = 0.40 × (n × reference − h) / (n + 60)
    change = clip(shift, −0.10, 0.10) × min(1, |z| / 0.30)

Skip games with draw probability at least one third or win probabilities
within 1e−15 of each other. Both teams must have played this season.
Neutral games count as appearances but do not affect the home record.
The change cannot exceed a third of the original absolute log odds.

## Development

Increasing home advantage after strong home results usually worsened
the scores. We compared home wins, margins and differences relative to
earlier forecasts over fixed and exponentially weighted windows. Some
short windows lost correct picks when allowed to reverse the favorite.
We compared several ways of reducing the shift near even odds.

Using the long-run record helps distinguish variation in recent results
from persistent differences between leagues. With half-lives of 30, 50
and 80 games and multipliers of 0.20, 0.40 and 0.60, all nine choices
improved both scores in both divisions and histories. We selected the
middle settings. Both scores fell in eight of nine pooled seasons in
each history. The [development scores](soccer_hosts_development.csv)
reflect this selection. The 185 early games with continuous history
come from just the first season in each division.

## Evaluation

**Keep v44.** Across England and Germany combined both losses rose
under both histories. The 20 transfer divisions together improved
on both scores under both histories, as did both early windows.
Every favorite stayed the same. See the [full comparison](soccer_hosts.csv)
for each division. The histories overlap.

| History | Sample | Games | Half Brier, v44 → trial | Log loss, v44 → trial |
|---|---|---:|---:|---:|
| Restart | England and Germany | 4,034 | 0.300300 → 0.300304 | 1.004587 → 1.004611 |
| Restart | Transfer | 36,929 | 0.308146 → 0.308131 | 1.026956 → 1.026915 |
| Restart | All | 40,963 | 0.307373 → 0.307360 | 1.024753 → 1.024719 |
| Restart | 2–19 earlier | 1,852 | 0.321025 → 0.320999 | 1.062831 → 1.062752 |
| Restart | 20–99 earlier | 9,476 | 0.314627 → 0.314616 | 1.045462 → 1.045425 |
| Restart | 2–99 earlier | 11,328 | 0.315673 → 0.315659 | 1.048302 → 1.048257 |
| Continuous | England and Germany | 4,116 | 0.293502 → 0.293572 | 0.985528 → 0.985785 |
| Continuous | Transfer | 37,413 | 0.304897 → 0.304887 | 1.017576 → 1.017543 |
| Continuous | All | 41,529 | 0.303768 → 0.303766 | 1.014399 → 1.014395 |
| Continuous | 2–19 earlier | 315 | 0.320281 → 0.320262 | 1.061398 → 1.061364 |
| Continuous | 20–99 earlier | 1,610 | 0.320963 → 0.320912 | 1.062762 → 1.062589 |
| Continuous | 2–99 earlier | 1,925 | 0.320851 → 0.320806 | 1.062539 → 1.062389 |

Half Brier fell in 14 of 20 transfer divisions with restarts and
12 with continuous history. In 20,000 paired resamples of whole
divisions, the 95% intervals for the transfer half Brier change were
−0.000029 to −0.000002 and −0.000026 to +0.000006, respectively.
For 2–99 earlier results across all divisions the corresponding
intervals were −0.000040 to +0.000014 and −0.000098 to +0.000010.
The intervals for log loss included zero in all four cases.

## When home wins stayed scarce

With continuous history, the two largest losses came in the seasons
starting in 2020 and 2024. In each, home teams won fewer games than
v44 expected and the correction raised the estimated home advantage.
The table sums home probabilities conditional on a decisive result
only for games that ended with a winner. Half Brier changes include
every game in both primary divisions.

| Start | Decisions | Home wins | Expected, v44 → trial | Half Brier change |
|---|---:|---:|---:|---:|
| 2019 | 526 | 295 | 309.4 → 310.4 | +0.000068 |
| 2020 | 522 | 273 | 301.9 → 304.2 | +0.000227 |
| 2021 | 525 | 306 | 299.7 → 300.1 | −0.000063 |
| 2022 | 524 | 329 | 305.2 → 304.7 | +0.000061 |
| 2023 | 523 | 309 | 305.2 → 305.0 | −0.000077 |
| 2024 | 516 | 273 | 303.0 → 304.2 | +0.000205 |

Removing any one start year from scoring while keeping all past
results in training still raised both continuous losses. With
restarts, dropping either 2020 or 2024 reversed the overall loss
in both metrics. All years remain in the decision.

The initial log loss slopes with continuous history in the primary
divisions were positive toward both the trial probabilities
(+0.000231) and the adjusted log odds (+0.000233). By convexity
a smaller positive share on either path cannot pass. The
[scoring patterns trial](soccer_attack.md) also had positive slopes
with the same control on these games. Any fixed average of v44
and the two trial probability vectors that puts positive weight
on either trial has a positive slope. That rules out a gain in
continuous primary log loss from such an average.

## Reproduction

Use the [same inputs](soccer_spread.md) as the prior draw study.
The [replay](soccer_hosts.py) checks both component forecasts,
draw probabilities, favorites, the v44 control and the saved scores.
It prints the seasonal breakdown and losses excluding each year.

```sh
python -m research.league_blend.soccer_hosts --development --check
python -m research.league_blend.soccer_hosts --check
python -m pytest -q research/test_league_blend_study.py -k soccer_hosts
```
