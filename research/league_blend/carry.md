# What a soccer team's previous season adds

## Protocol

Use the [same 22 divisions and time splits as the draw study](draws.md).
The English and German first divisions in seasons starting in 2010–18
supply development games. Compare with [v7](records.md) on seasons
starting in 2019–24 in those two divisions and separately on the other 20
divisions. Check both season restarts and continuous history. Require
lower game-weighted half Brier and log loss on both continuous samples,
and identical predictions on restarts. Inspect picks and individual
divisions. Keep the old model if the change misses these criteria. These
are retrospective checks, with no tuning on the evaluation results.

Calculate each side's goal difference in the immediately preceding season
in the file, divided by its appearances that season plus six. An absent team
has zero. Divide the difference between these averages by the league's
root mean square margin over all prior matches. Multiply by 0.20 and
by 8 / (8 + mean appearances so far this season). Limit the adjustment to
±0.25 in decisive home win log odds. Apply only after both teams have
appeared at least once in the file. Never use a future fixture to roll
the season forward. Keep draws and both input models fixed.

Development compared several rates of fading, single- and two-team
eligibility, win records, stronger margin weighting and Elo-style updates.
Season carry gave the clearest repeated gain on both leagues. The chosen
adjustment allows a modest contribution even if only one team was in the
previous season. It does not classify any team as newly promoted.

## Results

**Keep the existing forecasts.** The change gained four correct picks
and reduced half Brier in the two main divisions, but log loss increased.
England and Germany each gained two correct picks. Both losses rose in
England and fell in Germany. This misses the decision rule despite better
transfer results. All 40,963 season restart forecasts were identical,
and draw probabilities were unchanged on every fixture.

| Continuous sample | Games | Half Brier, v7 → trial | Log loss, v7 → trial | Change in correct picks |
|---|---:|---:|---:|---:|
| Development | 6,159 | 0.293078 → 0.292960 | 0.984862 → 0.984544 | +3 |
| England and Germany | 4,116 | 0.293595 → 0.293583 | 0.985874 → 0.985893 | +4 |
| 20 other divisions | 37,413 | 0.305069 → 0.305011 | 1.018119 → 1.017943 | +12 |

Among the 20 transfer divisions, half Brier fell in 15. The paired 95%
interval for the change ranged from −0.000097 to −0.000023 for half Brier
and −0.000292 to −0.000065 for log loss. The interval for correct picks
ranged from −0.024 to +0.087 percentage points. These intervals resample
whole divisions 20,000 times, retaining all their games and both predictions.
The archives include unequal season lengths and incomplete records. The
results do not establish performance on future matches.

## Reproduce

Use the [division archives and setup](draws.md#reproduce). The
[trial](carry.py) uses the same calendar cutoffs and a separate fit of each
model. Run from the repository root in the project environment.

```sh
python -m research.league_blend.carry --development --workers 4
python -m research.league_blend.carry --workers 4
```

See the [source registry](../owned/plan.md#licences) and [additional divisions](../entrants/README.md#reproduce).
