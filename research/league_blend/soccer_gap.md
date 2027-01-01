# Soccer draws after the final winner adjustment

## Decision rule

Use the [soccer draw benchmark](draw_odds.md) against [v33](v33.csv).
Develop on seasons starting in 2010–18 in the top English and German
divisions. Freeze one rule before evaluating 2019–24 starts in those
two divisions and testing transfer separately on all available seasons
from the other 20 divisions. These historical matches have been used
before. Do not retune the rule on evaluation games.

Require strictly lower match-weighted half Brier, natural log loss and
squared draw error in each sample with season restarts and continuous
histories. Require all three improvements in the pooled 2–99 range of
earlier results under each history too. Report each division, separate
history ranges and paired resampling of entire divisions. Preserve the
set of favorites including ties, conditional winner odds, Quick,
Adaptive, learning, first appearances, neutral games, the no-draw
setting and other sports.

Use promotion and automatic draws. Score after at least two earlier
matches including a win. Withhold all results on the forecast date.
Keep the original draw chance through the first date with a draw.

## Fixed calculation

The [v22 draw adjustment](draw_odds.md) uses win odds before the
[v23 history adjustment](soccer_history.md). Here we also use the
odds after the history adjustment. Let p be the final home win
probability given a decisive result, d the existing draw probability
and x the gap between the two conditional win probabilities.

```text
x = |2p − 1|
target = 0.30 × (1 − x²)
weight = 0.10 × clip((x − 0.10) / 0.20, 0, 1)
new draw = d + clip(weight × (target − d), −0.015, 0.015)
```

Apply only for two returning teams at a non-neutral venue after a
previous draw, with draws enabled and d below one third. Divide the
remaining probability between home and away in the same proportions
as before. The weight is zero through a 55% conditional favorite and
reaches 10% at 65%. The target never exceeds 30%, so the adjustment
cannot make a draw the favorite.

## Development

Among eligible games with a conditional favorite of at least 90%,
184 matches with season restarts averaged 11.92% predicted draws
against 8.15% observed. With continuous history, 318 matches averaged
12.24% predicted and 9.43% observed. The trial reduced the means to
11.53% and 11.78%. The 90% cutoff describes the pattern only.

We compared draw estimates from the individual models, league margins
and matchup balance, varying the curve, weight and taper near even
odds. We also examined changes in decisive odds. All three draw
benchmark scores fell in each division under both histories and in the
pooled 2–99 range. The latter group has only 185 continuous forecasts.
Selection makes development gains optimistic.

| History | Matches | Half Brier, v33 → trial | Log loss, v33 → trial | Draw error, v33 → trial |
|---|---:|---|---|---|
| Restart | 6,047 | 0.298580 → 0.298539 | 1.000521 → 1.000399 | 0.183174 → 0.183134 |
| Continuous | 6,159 | 0.292866 → 0.292826 | 0.984090 → 0.983946 | 0.182154 → 0.182112 |

## Evaluation

**Keep v33.** The trial failed five of 18 required comparisons.
It raised log loss under both histories in the two main divisions
and under continuous history in the other 20 divisions. It also raised
squared draw error with restarts and half Brier with continuous
history in the main divisions. In Germany all three losses rose
under both histories.

All favorites stayed the same across 40,963 matches with restarts
and 41,529 with continuous history. The samples overlap. The table
shows trial minus v33 in millionths, with negative changes favoring
the trial. See [all scores by division](soccer_gap.csv).

| Divisions | History | Matches | Half Brier change | Log loss change | Draw error change |
|---|---|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | −0.7 | +8.2 | +2.6 |
| England and Germany | Continuous | 4,116 | +5.7 | +12.6 | −0.5 |
| Other 20 | Restart | 36,929 | −8.0 | −19.5 | −10.1 |
| Other 20 | Continuous | 37,413 | −2.0 | +1.1 | −1.7 |

Half Brier fell in 12 of the 20 transfer divisions with restarts and
11 with continuous history. Resampling the 20 divisions 20,000 times
with all games and both forecasts together gave paired 95% intervals
of −0.000019 to +0.000003 for the half Brier change with restarts
and −0.000012 to +0.000008 with continuous history. All three transfer
intervals included zero under each history.

## Short histories

All six checks passed with 2–99 earlier results. The pooled change
masks worse forecasts on all three scores with 2–19 earlier results
and season restarts. Only transfer divisions contribute to the short
continuous sample. Changes are again in millionths.

| History | Earlier results | Matches | Half Brier change | Log loss change | Draw error change |
|---|---|---:|---:|---:|---:|
| Restart | 2–19 | 1,852 | +19.8 | +54.1 | +19.0 |
| Restart | 20–99 | 9,476 | −21.8 | −73.3 | −31.8 |
| Restart | 2–99 | 11,328 | −15.0 | −52.5 | −23.5 |
| Continuous | 2–19 | 315 | −9.6 | −38.3 | −15.1 |
| Continuous | 20–99 | 1,610 | −6.9 | −30.2 | −13.9 |
| Continuous | 2–99 | 1,925 | −7.3 | −31.6 | −14.1 |

## Did the pattern for heavy favorites hold?

Only in the two main divisions with season restarts. In the other
three comparisons v33 already predicted too few draws among affected
matches with a conditional favorite of at least 90%. The trial moved
the expected count farther from the observed count in all three.

| Divisions | History | Matches | Draws | Expected draws, v33 → trial |
|---|---|---:|---:|---:|
| England and Germany | Restart | 112 | 10 | 13.64 → 13.21 |
| England and Germany | Continuous | 230 | 28 | 26.94 → 26.04 |
| Other 20 | Restart | 773 | 100 | 94.29 → 91.03 |
| Other 20 | Continuous | 1,189 | 153 | 146.63 → 140.94 |

Across the 20 transfer divisions with continuous history, total log
loss fell by 0.592 among the other 29,130 affected matches. It rose
by 0.632 in the 1,189 matches with heavy favorites, enough to erase
the improvement.

A smaller fixed share of the trial probabilities cannot meet the
benchmark either. In the main divisions with continuous history,
the [initial derivatives](paired.py) of mean half Brier and log loss
along that mixture are both positive (+0.00000318 and +0.00000148).
Both losses are convex along this path and all observed probabilities
stay above the log loss floor.

## Reproduction

Use the [soccer archives](../entrants/README.md#reproduce) and
[primary seasons](sports.md#reproduce). The [replay](soccer_gap.py)
checks the baseline by division and earlier result count against
[the previous soccer scores](soccer_history.csv), reproduces the
[full comparison](soccer_gap.csv) and verifies the five failed checks.

```sh
python -m research.league_blend.soccer_gap --development --workers 4
python -m research.league_blend.soccer_gap --check --workers 4
```
