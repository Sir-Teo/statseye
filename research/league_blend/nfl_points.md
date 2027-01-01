# American football points scored and allowed

## Decision rule

Use the [NFL benchmark](nfl_breaks.md) against [v42](v42.csv).
Develop on the 1999–2014 regular seasons. Freeze one adjustment
before scoring 2015–25. Require strictly lower game-weighted half
Brier and natural log loss under **each** of three histories.

* Restart every season and score after two earlier results.
* Restart every second season from 2015 and score after 20 results.
* Carry history from 1999 and score after two results.

Require at least one earlier decisive result. Withhold the entire
forecast date and use automatic draws. Preserve every favorite including
ties, draw estimates, Quick, Adaptive, rating updates, season debuts
and other sports. Report early samples and uncertainty from paired
resamples of whole seasons. The evaluation seasons have informed
previous studies. Keep the rule fixed after evaluation.

Report the partial 2026 regular season through December 10 separately
using only that season, once after two results and once after 20.
Check the 133 playoff games in 2015–25 separately under each history.
Learn earlier playoff and regular season games together for that check.
Neither additional sample enters the decision.

## Calculation

Let L be the league average points scored per team this season. Use
earlier games with both scores available. For each team compute mean
points scored and mean points conceded, adding four games at L to
both averages. Estimate the host's points as its scoring average times
the visitor's conceding average divided by L. Exchange sides for the
visitor. If L is zero, either team has no scored games this season or
the margin scale is unavailable, make no change.

Let M be the estimated home points minus estimated away points.
Let S be Adaptive's earlier root mean square margin. Use the final
decisive home win log odds z from v42.

```text
target = 2M / S + (0.30 at home or zero on neutral ground)
shift = clip(0.10 × (target − z), −0.20, +0.20) × min(1, |z| / 0.40)
```

Add the shift to z and preserve the draw chance. Skip draw estimates
of at least one third and win probabilities within 1e-15 of one another.
The change cannot remove more than half of the original absolute log
odds. This uses scores to adjust confidence and cannot change the pick.

## Development

We compared relative scoring rates, scoring variability, the frequency
of high and low scores, and estimates based on points scored and
allowed. The matchup estimate above reduced both losses in each half
of development (1999–2006 and 2007–14) with all three histories. We
also considered carrying earlier seasons into the scoring averages,
giving the league average more weight, requiring agreement on the
favorite and varying the weight with experience. The selected formula
kept the largest overall half Brier gains among the variants that
improved both losses in each half and history. Selection on these
games makes the results optimistic.

| History | Games | Half Brier, v42 → trial | Log loss, v42 → trial |
|---|---:|---:|---:|
| Restart | 3,857 | 0.220263 → 0.220165 | 0.638518 → 0.638280 |
| Two seasons | 3,830 | 0.218757 → 0.218642 | 0.635223 → 0.634930 |
| Continuous | 4,058 | 0.218166 → 0.218032 | 0.632919 → 0.632644 |

## Evaluation

**Keep v42.** Both probability losses rose with season restarts.
They fell in two-season blocks and with continuous history. In the
continuous comparison, the trial still trailed [Quick](error_parts.csv)
on half Brier (0.224650) and log loss (0.658335). Every favorite
stayed the same. The histories overlap.

| History | Games | Changed | Half Brier, v42 → trial | Log loss, v42 → trial | Correct |
|---|---:|---:|---:|---:|---:|
| Restart | 2,763 | 2,718 | 0.228330 → 0.228378 | 0.663274 → 0.663360 | 61.56% |
| Two seasons | 2,712 | 2,632 | 0.226894 → 0.226781 | 0.663280 → 0.663042 | 62.72% |
| Continuous | 2,895 | 2,718 | 0.224813 → 0.224755 | 0.658667 → 0.658482 | 63.87% |

The [paired scores](nfl_points.csv) show lower half Brier in four of
11 seasons with restarts, eight with two-season blocks and seven with
continuous history. Paired 95% intervals from 20,000 resamples of whole
seasons include zero in all three comparisons.

| History | Half Brier change | Log loss change |
|---|---:|---:|
| Restart | −0.000129 to +0.000232 | −0.000316 to +0.000507 |
| Two seasons | −0.000255 to +0.000050 | −0.000589 to +0.000153 |
| Continuous | −0.000241 to +0.000141 | −0.000607 to +0.000257 |

### Earlier results

Both losses rose before 100 results in the restart and two-season
comparisons. All continuous evaluation games had at least 100 earlier
results. The same pattern appeared in the [earlier season margin
adjustment](nfl_experience.md#short-histories). These groups describe
where the trial failed. They did not determine when to apply the rule.

| History | Prior league games | Games | Half Brier, v42 → trial | Log loss, v42 → trial |
|---|---|---:|---:|---:|
| Restart | 2–19 | 205 | 0.247652 → 0.248232 | 0.707156 → 0.708513 |
| Restart | 20–99 | 822 | 0.242918 → 0.243328 | 0.701673 → 0.702511 |
| Restart | 100+ | 1,736 | 0.219141 → 0.218955 | 0.639910 → 0.639491 |
| Two seasons | 20–99 | 448 | 0.240091 → 0.240326 | 0.686252 → 0.686632 |
| Two seasons | 100+ | 2,264 | 0.224283 → 0.224101 | 0.658734 → 0.658374 |

### Additional samples

With only the pinned 2026 games, both losses fell under both cutoffs.
The [playoff replay](nfl_points_postseason.csv) improved with season
restarts and two-season blocks but worsened with continuous history.
These small samples share teams with the regular season comparison.

| Sample | Games | Half Brier, v42 → trial | Log loss, v42 → trial |
|---|---:|---:|---:|
| Partial 2026 after two results | 192 | 0.232768 → 0.232561 | 0.685484 → 0.684892 |
| Partial 2026 after 20 results | 163 | 0.227444 → 0.227014 | 0.678712 → 0.677619 |
| Playoffs, restart | 133 | 0.217453 → 0.217342 | 0.627488 → 0.627247 |
| Playoffs, two seasons | 133 | 0.217203 → 0.217121 | 0.626697 → 0.626485 |
| Playoffs, continuous | 133 | 0.217033 → 0.217157 | 0.625024 → 0.625297 |

### Would a smaller adjustment help?

No smaller positive weight on this rule can lower restart half Brier
on these games. A direct blend of the original and trial probabilities
has a positive starting slope of +0.00001192 and nonnegative curvature.
Scaling the log odds shift needs a separate check because half Brier
can have negative curvature in log odds. The [restart calculation](nfl_points_bounds.py)
gives a lower bound of +0.00000736 per unit of trial weight on the
mean half Brier change, both before and after clipping. Six games
reached the cap.

For the [bound](paired.py), let p be the conditional home win probability,
m the probability of a decisive outcome and y equal to +1, 0 or −1
for a home win, draw or away win. For half Brier B as a function of
the decisive home log odds, write u = p(1 − p) and e = m(2p − 1) − y.

```text
B′ = m × u × e
B″ = m × u × [2m × u − (2p − 1) × e]
```

The bracket is concave in p and reaches its minimum at an endpoint
of the probability interval. Take the smaller of zero and that minimum,
then multiply by m/4 to obtain a nonpositive lower bound K on B″.
Let D be the full final log odds change and d the change at weight
w between zero and one. Since d lies between zero and D, the change
in B is at least (B′ at baseline + K × D/2) × d. This bound is linear
between the weights at which games reach the cap. Divide its average
by w and check the breakpoints and weight one. For scaling after the
cap, d simply equals w × D. This calculation describes only these
fixtures and this direction of adjustment.

## Reproduce

Use the [local inputs](sports.md#reproduce). The [regular season replay](nfl_points.py)
checks the [prior forecast](nfl_experience.csv), saved scores, favorites,
draw estimates and both component predictions. The [playoff replay](nfl_postseason.py)
checks coverage and controls against the [earlier sample](nfl_postseason.csv).

```sh
python -m research.league_blend.nfl_points --development
python -m research.league_blend.nfl_points --check
python -m research.league_blend.nfl_points_bounds
python -m research.league_blend.nfl_postseason --points --check
```
