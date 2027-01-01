# Match balance and soccer draws

On the 2010–18 development seasons, the Soccer setting overestimated draws
in both top divisions when it gave the favorite at least an 87.5% chance
of winning a decisive match before applying the margin ratings. With
restarts the predicted and observed rates were 14.9% and 13.2% in England
and 15.1% and 12.8% in Germany.
Continuous histories showed the same pattern. This threshold is a diagnostic
only. We explored recent scoring totals, prior strengths, different powers
of the existing balance factor and different weights on the new estimate.

## Fixed trial

Start from v13 Soccer with promotion enabled. Let f be the existing matchup
balance factor, normalized by the earlier schedule. After d draws in n
previous results, move the draw forecast toward 0.25 × f^1.5. Clip the gap
to ±0.10 and multiply it by 0.25 × min(1, 10d/n) × 1000/(1000+n).
This limits the change to 2.5 percentage points and lets long histories
take over. Preserve conditional winner odds and leave no-draw games alone.

Apply the [soccer draw decision rule](draws.md) without further tuning.
Require strictly lower game-weighted half Brier, log loss and draw Brier in
each of four comparisons. Score 2019–24 starts in the two development
divisions and separately all available seasons in the 20 other divisions,
both with restarts and with continuous histories. Report changes in picks
separately. These are reused historical benchmarks. All games on a date are
predicted before learning any scores from that date.

## Results

**Use v14 for Soccer with automatic or allowed draws.** All 12 required
loss comparisons improved. The gains were small, especially in the two
primary divisions with continuous history. No top picks changed there.

| Sample | History | Games | Half Brier, v13 → v14 | Log loss, v13 → v14 | Draw Brier, v13 → v14 | Picks changed | Net correct |
|---|---|---:|---:|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | 0.300629 → 0.300560 | 1.005688 → 1.005426 | 0.181847 → 0.181753 | 0 | 0 |
| England and Germany | Continuous | 4,116 | 0.293595 → 0.293591 | 0.985874 → 0.985854 | 0.180162 → 0.180156 | 0 | 0 |
| Other 20 divisions | Restart | 36,929 | 0.308371 → 0.308353 | 1.027668 → 1.027590 | 0.192667 → 0.192632 | 11 | 0 |
| Other 20 divisions | Continuous | 37,413 | 0.305069 → 0.305029 | 1.018119 → 1.017976 | 0.192155 → 0.192101 | 41 | +3 |

Pooling the 22 divisions by game, half Brier fell from 0.307609 to
0.307586 across 40,963 restart forecasts and from 0.303932 to 0.303895
across 41,529 continuous forecasts. These two histories overlap.

Half Brier improved in both primary divisions and in 12 of 20 transfer
divisions with restarts, 15 of 20 with continuous history. Resampling the
20 whole transfer divisions 20,000 times gave paired 95% intervals for the
change in half Brier of −0.000073 to +0.000042 with restarts and −0.000072
to −0.000009 with continuous history. Intervals for correct picks included
zero in both cases. These repeated historical checks leave future gains
uncertain.

All pick changes were in the second divisions of Italy and Spain. With
restarts Italy lost two correct picks and Spain gained two. With continuous
history Italy gained five and Spain lost two. Both divisions had higher
losses on all three measures in both histories. See the
[division scores](balance.csv) for every result.

Across the [eight named sports](v14.csv), half Brier fell from 0.2496624
to 0.2496541 with restarts and from 0.2460545 to 0.2460540 with continuous
history. The other seven sports and the [Other setting](v13-generic.csv)
were unchanged. The [433-season comparison](archive.md) includes development
games and uses a longer warmup for continuous history. In that archive the
first two history ranges had slightly higher losses than v13.

## Reproduce

Use the [local archives](../entrants/README.md#reproduce) and
[historical sport inputs](sports.py) from the project root.

```sh
python -m research.league_blend.balance --development
python -m research.league_blend.balance --check
python -m research.league_blend.sports --version v14 --check
python -m research.league_blend.sports --version v14 --generic --check
```

The [paired replay](balance.py) checks the [v13 controls](settings.csv),
game counts, conditional odds, all division scores, changed picks and the
decision rule. It starts scoring after two earlier games including a win.
The first draw retains its previous forecast. The comparison uses automatic
draws. After a draw, the allowed setting uses the same calculation. The
explicit no-draw rule retains its earlier forecasts and round identifiers.

See the [source registry](../owned/plan.md#licences) and
[additional soccer sources](../entrants/README.md).
