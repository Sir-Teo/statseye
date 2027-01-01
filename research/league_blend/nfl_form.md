# Recent margins and confidence in American football

## Decision rule

Use the [NFL comparison](openings.md) against v19. Develop on 1999–2014.
Evaluate on 2015–25, scoring after at least two earlier results including
a win with season restarts and continuous history from 1999. Also score
two-season blocks starting in 2015, 2017 and so on from 20 earlier
results including a win. Group each complete date and learn its results
only after all predictions for that date. Use automatic draws.

Require lower game-weighted half Brier and natural log loss under all
three histories. Keep every top pick, both input forecasts and each
draw probability unchanged. Report seasons, early league histories and
the separate partial 2026 archive through December 10. Keep all other
sports, including college football, unchanged. The historical benchmark
has appeared in other studies including the [comparison with Quick](error_parts.md).
Do not reselect the rule using evaluation games.

## Development

We compared recent wins and margins over one to 16 appearances, errors
relative to earlier forecasts, venue, breaks in the schedule, weights on
Quick and Adaptive, and adjustments to favorite confidence. Results for
single games varied. Capped margins relative to expectations over ten
games reduced both losses in each history, including the earlier and
later halves of development. Applying the full change near even odds
cost correct picks with season restarts. We explored smaller weights and
a gradual reduction near even odds. Selection makes the development
results optimistic.

## Fixed calculation

Take the home margin divided by the earlier root mean square margin
and cap it at ±1. Subtract v19’s home win probability minus away win
probability. Give this difference to the host and its negative to the
visitor. Use only results for which a forecast could be made. Use
the original forecast even when the adjusted probabilities differ.

Keep each team’s last ten such results from this season. Divide their
sum by their count plus four to shrink short records toward zero.
Subtract the visiting team’s estimate from the host’s to obtain F.
Skip debuts. For v19 conditional home win log odds z, add

```text
clip(0.30 × F, −0.30, +0.30) × min(1, |z| / 0.40)
```

This changes the magnitude of the win odds while preserving the favored
team. Keep draw probability fixed. Leave forecasts with draw probability
at least one third alone so a draw cannot gain or lose favorite status.

## Results

**Keep v19.** All three histories improved in development, then lost
ground on both probability scores in 2015–25. Every top pick stayed
the same.

| Sample | History | Games | Half Brier, v19 → trial | Log loss, v19 → trial |
| --- | --- | ---: | ---: | ---: |
| 1999–2014 | Restart | 3,857 | 0.220370 → 0.220062 | 0.638769 → 0.637933 |
| 1999–2014 | Two seasons | 3,830 | 0.218884 → 0.218510 | 0.635505 → 0.634532 |
| 1999–2014 | Continuous | 4,058 | 0.218236 → 0.218009 | 0.633072 → 0.632446 |
| 2015–25 | Restart | 2,763 | 0.228411 → 0.228561 | 0.663486 → 0.663795 |
| 2015–25 | Two seasons | 2,712 | 0.227009 → 0.227031 | 0.663531 → 0.663601 |
| 2015–25 | Continuous | 2,895 | 0.224834 → 0.225015 | 0.658725 → 0.659228 |

Half Brier improved in three of 11 evaluation seasons with restarts and
four each with two-season blocks and continuous history. Resampling whole
seasons 20,000 times with both forecasts together, the middle 95% of
half Brier changes ranged from −0.000091 to +0.000401 with restarts,
−0.000281 to +0.000335 with two-season blocks and −0.000086 to +0.000470
with continuous history. The overlapping histories and repeated use of
the archive limit what we can infer about future performance.

With restarts both losses fell in the 205 games with 2–19 earlier results
and the 1,736 games with 100 or more. The 822 games with 20–99 earlier
results outweighed those gains. Half Brier rose from 0.242713 to 0.243423
and log loss from 0.701295 to 0.702786 in that group.

The [broader archive](archive.md) treats partial 2026 as a separate
history. Half Brier fell from 0.233038 to 0.232985 across 192 games
starting after two earlier results and from 0.227830 to 0.227273 across
163 games starting after 20. Log loss fell in both. These overlapping
checks sit outside the evaluation sample.

## Reproduce

Follow the [local setup](sports.md#reproduce). The [replay](nfl_form.py)
checks the [v19 scores](v19.csv), the probability and pick constraints
and the [paired scores by season and history](nfl_form.csv).

```sh
python -m research.league_blend.nfl_form --development
python -m research.league_blend.nfl_form --check
```

See the [source licenses](../owned/plan.md#licences).
