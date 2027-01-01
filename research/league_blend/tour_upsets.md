# Tennis forecasts after recent upsets

## Decision rule

Use the [tennis confidence benchmark](tour_activity.md) against
[v39](v39.csv). Develop on 2025 ATP and WTA matches and freeze one
calculation for the 2026 comparison. Require lower match-weighted half
Brier and log loss across both tours combined with a season restart
and separately with history from 2025. Keep every favorite including
ties, draws, Quick, Adaptive, earlier ratings, first appearances,
non-neutral games and other sports unchanged.

Score after two earlier results including a decisive outcome. Withhold
the entire UTC date. Report ATP and WTA separately, resample calendar
weeks in pairs and repeat with a three-day reporting delay. Also
report scores excluding retirements from evaluation only. Both seasons
have appeared in earlier studies. Keep the rule fixed after evaluation.

## Fixed calculation

Identify an upset when a player wins a neutral match despite having
less than a 35% chance of winning given a decisive result. Use the
v39 forecast immediately before the match date. Never feed the new
adjustment back into these labels. Both players receive the same
label. Skip draws and matches before v39 can forecast.

For each player count upsets in the last 21 calendar days and divide
by four plus the number of eligible matches in that window. Include
day 21, across seasons when available. Use the original match date
for late reports. Let R1 and R2 be these fractions and z the v39 log
odds for the first player to win given a decisive result. Add

```text
clip(0.50 × (R2 − R1), −0.15, 0.15) × min(1, |z| / 0.30)
```

to z for neutral matches between returning players. Leave the draw
probability untouched and skip the adjustment when it reaches one
third or when the win probabilities differ by at most 10⁻¹⁵. The
adjustment can remove at most half the distance to even log odds.

## Development

We compared earlier forecast errors, win and loss streaks, differences
between model estimates, the probability of earlier winners and
separate results as a favorite and an underdog. For each tour we
examined games before 1 July 2025 and replayed the rest twice,
retaining the full history or starting again on 1 July. This let us
check how the signal changed with the amount of earlier history.
The two views of July onward overlap.

We tried different lookbacks, cutoffs and weights. With a 21-day
lookback and a 35% cutoff, both probability scores fell on each
tour in each period and history. Counting only upset wins or only
upset losses also reduced half Brier across those six groups. A
weight of 0.75 improved more on the full year. We chose 0.50 given
the number of alternatives explored. Development gains are optimistic.

Across the full 2025 season, 2,062 of 5,865 forecasts changed.
Pooled half Brier fell from 0.2236684 to 0.2233884 and log loss
from 0.6376431 to 0.6370446. The [development breakdown](tour_upsets_development.csv)
records the July restart separately. Each player had to appear
again before their forecast could change.

## 2026 evaluation

**Keep v39.** Both probability losses rose for each tour under each
history, including with delayed reporting. No favorites changed.

| History | Tour | Matches | Affected | Half Brier, v39 → trial | Log loss, v39 → trial |
|---|---|---:|---:|---:|---:|
| Restart | ATP | 2,808 | 1,122 | 0.2266794 → 0.2268874 | 0.6447159 → 0.6451890 |
| Restart | WTA | 2,702 | 1,008 | 0.2179732 → 0.2181115 | 0.6237489 → 0.6240991 |
| Restart | Both | 5,510 | 2,130 | 0.2224100 → 0.2225839 | 0.6344341 → 0.6348469 |
| Continuous | ATP | 2,810 | 1,354 | 0.2197860 → 0.2200656 | 0.6300184 → 0.6307077 |
| Continuous | WTA | 2,705 | 1,204 | 0.2123681 → 0.2127793 | 0.6112459 → 0.6122344 |
| Continuous | Both | 5,515 | 2,558 | 0.2161477 → 0.2164918 | 0.6208109 → 0.6216469 |
| Restart, delayed | Both | 5,484 | 1,843 | 0.2235695 → 0.2237897 | 0.6370378 → 0.6375580 |
| Continuous, delayed | Both | 5,515 | 2,255 | 0.2170909 → 0.2173959 | 0.6226300 → 0.6233222 |

Excluding retirements from scoring left 5,370 matches with restarts
and 5,375 with continuous history. Both scores still worsened. The
paired 95% interval for the mean half Brier change from 20,000 weekly
resamples was −0.000023 to +0.000361 with a restart and +0.000119 to
+0.000566 with continuous history.

### Where the signal reversed

When the underdog had the higher recent upset rate, the rule raised
confidence in the favorite. With continuous history this accounted
for 1,240 matches and more than 99% of the increase in total half
Brier. Those favorites were already overestimated on average.

| Sample | Change in confidence | Matches | Favorite probability, v39 → trial | Favorite won |
|---|---|---:|---:|---:|
| 2025 development | Higher | 968 | 65.07% → 66.32% | 67.05% |
| 2025 development | Lower | 1,094 | 65.10% → 63.82% | 61.33% |
| 2026 restart | Higher | 1,031 | 65.81% → 66.99% | 63.72% |
| 2026 restart | Lower | 1,099 | 65.32% → 64.10% | 65.88% |
| 2026 continuous | Higher | 1,240 | 68.37% → 69.59% | 64.19% |
| 2026 continuous | Lower | 1,318 | 67.18% → 65.95% | 66.39% |

For both main comparisons the [initial derivatives](paired.py) of
half Brier and log loss were positive when moving along the line
from the original probabilities to the trial. Both losses are convex
on that line, so any positive fraction of the trial up to the full
change would have worsened them. Scaling the final log-odds shift
also gave a positive initial log loss derivative in both cases.
The latter check applies after clipping and tapering. We did not
change the rule in response to evaluation results.

## Reproduction

Use the [local inputs](sports.md#reproduce) and the [pinned tennis
results](../universal/tennis.md). The [replay](tour_upsets.py) checks
the six development views, the [2026 scores](tour_upsets.csv), the
[previous comparison](tour_activity.csv) and the [v39 control](v39.csv).

```sh
python -m research.league_blend.tour_upsets --development --check
python -m research.league_blend.tour_upsets --check
```
