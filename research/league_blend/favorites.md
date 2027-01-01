# Basketball confidence and scoring margins

## Decision rule

Test one change to [v19](surprises.md). Keep the same NBA development
periods, seasons ending in 1990–2004 and 2017–22. Evaluate NBA 2023–26
and the pooled NBA 2005–15 and WNBA 2012–26 transfer sample, both with
season restarts and continuous histories from the start of development
(2012 for WNBA). Require lower game-weighted half Brier and log loss in
all four comparisons. Score after two earlier games including a win.
Exclude the 2026–27 NBA season.

The [wider basketball archive](archive.md#what-changed-in-v19) saw a
loss of correct picks with restarts in v19, concentrated in older games.
Also require both losses to fall in the full basketball archive with
each history. Keep every top pick unchanged in all six comparisons.
Retain v19 if any check fails. Score each whole date before updating.
These are overlapping historical samples including development games.
Do not retune on evaluation results.

## Development

We checked earlier opponents' results, differences in rest and venue
history, the two input forecasts and the existing [margin rating](sports.md).
The margin rating helped most when Blend was confident. Giving it more
influence in close games cost correct picks in the later development period.
We compared several weights, cutoffs and ways of accounting for schedule
effects. The chosen adjustment lowered both losses on both development
periods under both histories. Selection makes those gains optimistic.

## Fixed calculation

Use the v19 decisive home win log odds before consecutive-day and weekly
workload effects, including the current season's adjustment for earlier
forecast errors. Call these odds on the log scale z, the corresponding
log odds from opponent-adjusted margins m and the number of earlier
league games n. Once both teams have at least five earlier appearances,
add the following amount to z, then apply the usual schedule effects.

```
min(1, max(0, |z| − 0.40)) × clip(0.20 × n/(100 + n) × (m − z), −0.25, +0.25)
```

The 0.40 allowance covers the largest possible combined rest and workload
adjustment. The change is at most a quarter of the remaining gap from
even odds. It can move confidence in either direction while preserving
the favored team. Leave the draw probability, Quick, Adaptive and all
training unchanged, including the v18 expectations used to update form.

## Results

**Keep v19.** The trial passed the two transfer checks and both wider
archive checks. It failed both 2023–26 NBA checks. Half Brier and log
loss increased in three of the four recent seasons under each history.
All favorites stayed the same, so the rule could not recover any of
the [lost restart picks](switches.md).

| Sample | History | Games | Half Brier, v19 → trial | Log loss, v19 → trial |
|---|---|---:|---:|---:|
| NBA 2023–26 | Restart | 4,912 | 0.2133003 → 0.2133174 | 0.6144849 → 0.6145227 |
| NBA 2023–26 | Continuous | 4,920 | 0.2116042 → 0.2116553 | 0.6108838 → 0.6110253 |
| NBA 2005–15 | Restart | 13,253 | 0.2071676 → 0.2071285 | 0.6005523 → 0.6003979 |
| NBA 2005–15 | Continuous | 13,289 | 0.2049028 → 0.2048509 | 0.5954413 → 0.5952519 |
| WNBA 2012–26 | Restart | 3,212 | 0.2136090 → 0.2135793 | 0.6153757 → 0.6152748 |
| WNBA 2012–26 | Continuous | 3,262 | 0.2116476 → 0.2116602 | 0.6113573 → 0.6113606 |
| Pooled transfer | Restart | 16,465 | 0.2084242 → 0.2083869 | 0.6034441 → 0.6033001 |
| Pooled transfer | Continuous | 16,551 | 0.2062321 → 0.2061929 | 0.5985782 → 0.5984267 |
| Full basketball archive | Restart | 68,029 | 0.2053970 → 0.2053809 | 0.5964483 → 0.5963885 |
| Full basketball archive | Continuous | 68,431 | 0.2031224 → 0.2030856 | 0.5912230 → 0.5910931 |

The NBA 2005–15 sample improved on both measures in both histories. In
the WNBA both losses fell with restarts and rose with continuous history.
After a swing in form, recent NBA continuous forecasts had higher error
on both measures in all four seasons, across 1,338 games.

Paired 95% intervals for the change in half Brier in the recent NBA
were −0.000043 to +0.000060 with restarts and −0.000062 to +0.000116
with continuous history. In the pooled transfer sample they were
−0.000060 to −0.000011 and −0.000089 to +0.000014. The intervals
resample whole league-seasons 20,000 times and describe the available
seasons. The decision rule requires improvement in each comparison.

## Reproduction

Follow the [basketball setup](records.md#reproduction) and the
[archive setup](archive.md#reproduce-the-comparison). The [replay](favorites.py)
checks the [main scores](favorites.csv) and [archive breakdown](favorites-archive.csv)
against independent v19 fits and their published controls. The archive
starts continuous scoring at 20 earlier results, includes additional
seasons and starts the recent NBA history in 2022.

```sh
python -m research.league_blend.favorites --development --workers 4
python -m research.league_blend.favorites --check --workers 5
```

See the [source licenses](../owned/plan.md#licences).
