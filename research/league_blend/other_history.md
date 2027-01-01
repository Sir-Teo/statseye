# Automatic draws as league history grows

## Decision rule

Repeat the [scoring totals benchmark](other_steps.md) against v49.
Use Other with automatic draws and no promotion. Forecast each date
before learning any of its results. Require a previous win. Preserve
both input forecasts, training, named sports, explicit draw settings,
first appearances in the available history and predictions through the first
draw. Keep positive probabilities, conditional winner odds and every
favorite including ties. Freeze the calculation before evaluation.

* Require lower game-weighted half Brier, natural log loss and squared
  draw error on the [eight sports](sports.md) with season restarts and
  separately with continuous history from two earlier results. Check
  the [control scores by sport](v49-generic.csv).
* Require no increase in half Brier or log loss on the continuous
  213-season archive from 20 earlier results. Report paired seasons
  and the opening windows of 2–19 and 20–99 earlier results.
* Require lower half Brier and log loss on simulated leagues 600–647
  and 1200–1391 separately. Require both gains overall, in stable
  leagues and in the first five games after a strength change for
  those sets pooled and for each of 7200–7583, 8400–8783, 9600–9983,
  11000–11383, 13000–13383, 14400–14783, 16200–16583, 18400–18783,
  20400–20783 and 384 additional leagues on 24000–24383. Begin at
  20 earlier games.

The historical comparisons overlap previous studies. The earlier
trial's results informed this one. Every simulation set uses the
[same generator](../adaptive/simulation.py). The model receives no
sport, seed or change labels.

## Fixed calculation

Use the [earlier calculation](other_steps.md#fixed-calculation) on
v49's final conditional odds. Change two terms for low-scoring leagues.
Let n be the number of earlier games, f = 400 / (400 + n), P the
relative pace, G the conditional home minus away win chance, D the
current draw chance and Z the larger absolute margin surprise of
the two teams. Clip u to the interval [0, 1].

    low = (0.30 − 0.05 × f) × (1 − 0.85 × G²) / √P
    discount = 0.15 × D × u((Z − 1.8) / 1.2) × min(1, 200 / n)²

The peak for even teams at average pace still starts at 25% and now
approaches 30% instead of 29%. With 400 prior results the surprise
discount is a quarter of its former size. With 1,000 it is 4%.
The high-scoring calculation, interpolation and caps stay unchanged.

## Development

We used historical seasons before the [cutoffs](sports.py) and seeds
0–47 and 12600–12791. We compared forecasts based on how frequently
teams won by the smallest scoring step, the league margin scale,
scoring totals and several responses to uneven odds. Narrow wins gave
inconsistent gains. The earlier trial reduced draws even after many
games in leagues that already underestimated draws. We compared
peaks from 29% to 33%, linear and squared reductions in the surprise
discount and reductions starting after 100, 200 or 400 games. Higher
peaks helped historical scores but gave up gains after simulated
strength changes. We chose 30% and a squared reduction after 200 games.

In development, mean half Brier fell by 0.0000154 over 41,366 games
with restarts and 0.0000022 over 41,821 with continuous history. Log
loss and squared draw error also fell. The English top division lost
ground under both histories. In simulations, half Brier fell by 0.000076
in stable leagues and 0.000196 just after changes. Selection on these
samples can overstate the benefits.

## Evaluation

**Adopt v50 for experimental Blend with Other and automatic draws.**
All required losses fell. The change kept every favorite and left
the odds of one team winning relative to the other intact. Across
eight sports, correct picks remained at 58.06% with restarts and
59.26% with continuous history. The [full scores](other_history.csv)
include all earlier windows and simulation sets. A separate
[snapshot](v50-generic.csv) gives the adopted forecasts by sport.

| Sample | Games | Half Brier, v49 → v50 | Log loss, v49 → v50 | Squared draw error, v49 → v50 |
|---|---:|---:|---:|---:|
| Eight sports, restart | 33,720 | 0.25049447 → 0.25046437 | 0.76429415 → 0.76418242 | 0.04855184 → 0.04851913 |
| Eight sports, continuous | 34,043 | 0.24646719 → 0.24646691 | 0.75362208 → 0.75362037 | 0.04842246 → 0.04842208 |
| Archive, continuous | 153,053 | 0.24703942 → 0.24703608 | 0.75243245 → 0.75241595 | 0.05167816 → 0.05167318 |
| Archive, two-season blocks | 150,712 | 0.24829567 → 0.24828412 | 0.75568806 → 0.75563421 | 0.05152891 → 0.05151337 |
| Archive, 2–19 prior results | 3,562 | 0.27377532 → 0.27359594 | 0.85753697 → 0.85672680 | 0.07150727 → 0.07126802 |
| Archive, 20–99 prior results | 16,822 | 0.26551507 → 0.26544068 | 0.83053401 → 0.83017949 | 0.08142833 → 0.08133122 |

### Where the gains came from

With restarts, soccer accounted for 58% of the reduction in summed
half Brier and hockey for almost all of the remainder. The handball
gain was under 0.00000003 per game. With continuous history, hockey
improved enough to outweigh a slight decline in soccer. The other
six sports had unchanged scores. These comparisons use the Other
setting with sport labels withheld.

| Sport | History | Games | Half Brier, v49 → v50 | Log loss, v49 → v50 |
|---|---|---:|---:|---:|
| Soccer | Restart | 4,034 | 0.30079233 → 0.30064607 | 1.00748939 → 1.00691790 |
| Ice hockey | Restart | 6,982 | 0.29050882 → 0.29044794 | 0.96268302 → 0.96247365 |
| Soccer | Continuous | 4,116 | 0.29352003 → 0.29352080 | 0.98561460 → 0.98561510 |
| Ice hockey | Continuous | 7,029 | 0.28808163 → 0.28807983 | 0.95596137 → 0.95595281 |

In the continuous archive five competitions improved on half Brier,
two worsened and six stayed level. The largest gains came from the
NHL and the Dutch top division. Half Brier rose in the first and
fourth English divisions. This archive overlaps the eight-sport
comparison. Read each sample separately.

Paired 95% intervals for the change in mean half Brier from 20,000
resamples of whole sports ran from −0.00007055 to just below zero
with restarts and −0.00000100 to +0.00000029 with continuous history.
For the continuous archive, resampling whole competitions gave
−0.00001132 to +0.00000040. The gains are small and sensitive to
which sports are included.

### Simulated leagues

All 4,080 evaluation leagues used the same scoring process. Both
probability losses fell in every required comparison, including
the first five games after changes in strength. Of the 384 additional
leagues, 243 improved on half Brier and 243 on log loss. The paired
95% interval for the change in half Brier across those leagues was
−0.0000883 to −0.0000520.

| Seeds | Sample | Games | Half Brier, v49 → v50 | Log loss, v49 → v50 |
|---|---|---:|---:|---:|
| 600–647 and 1200–1391 | All | 80,640 | 0.279182 → 0.279108 | 0.945296 → 0.945005 |
| 600–647 and 1200–1391 | Stable | 40,320 | 0.283134 → 0.283063 | 0.956625 → 0.956345 |
| 600–647 and 1200–1391 | After changes | 2,157 | 0.272354 → 0.271821 | 0.925494 → 0.923728 |
| 24000–24383 | All | 129,024 | 0.279978 → 0.279908 | 0.947373 → 0.947084 |
| 24000–24383 | Stable | 64,512 | 0.285081 → 0.285023 | 0.962273 → 0.962026 |
| 24000–24383 | After changes | 3,469 | 0.264040 → 0.263665 | 0.901411 → 0.900147 |

## Reproduce

Use the [local inputs](sports.md#reproduce). The [study](other_history.py)
fits v49 and v50 independently, checks the two input forecasts and
compares the implementation with the fixed trial on each scored game.

```sh
python -m research.league_blend.sports --version v50 --generic --development --workers 5
python -m research.league_blend.other_history --check --workers 6
python -m research.league_blend.sports --version v50 --generic --check --workers 5
python -m research.league_blend.sports --version v50 --check --workers 5
python -m research.league_blend.archive --version v50 --check --workers 5
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0. The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org". See the [other source licenses](../owned/plan.md#licences).
