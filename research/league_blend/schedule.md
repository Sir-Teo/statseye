# Testing schedule and opponent information in Blend

## Development protocol

Use the [eight-sport splits](sports.py) and the same [scoring and exclusions](sports.md).
Compare each change against the version with the margin rating, tennis appearance
counts and basketball rest (round model set v3). Use only the existing archives.
Keep Quick, Adaptive, the draw model and all other sports fixed. The evaluation
seasons have appeared in earlier work. This is retrospective development.

The earlier seasons suggested three changes to decisive win log odds.

- Ice hockey adds 0.16 to the rested team’s log odds if the other team played yesterday and the rested side last played 2–9 days ago. Both results must be in the same season as the fixture.
  In the NHL seasons starting in 1980–91 this reduced half Brier in all 12
  seasons in both histories. Across 2,195 affected games with continuous history
  the score moved from 0.271569 to 0.269827. Correct picks were unchanged.
- Baseball averages the old log odds and the margin estimate on eligible games.
  The new weight on margins is `0.5 + 120 / (400 + earlier games)`.
  The development sample covers just three seasons.
- Neutral tennis matches between returning players use activity and recent
  opponents. Add 0.015 per match over the last 60 days plus 0.20 times the
  mean pre-match Elo of opponents over the last ten days, including one
  average opponent. Take the difference between players and subtract 15% of
  the previous log odds. Cap the adjustment at ±0.30. Elo starts at zero,
  uses logistic odds and an update of 0.35 times the day's mean residual,
  bounded to ±4. Development used 2025 on both tours.

I also explored broader changes to margin weighting, a dynamic rating with
season carry, draw shrinkage and several schedule windows. Results varied
with the sport and history. These searches make the development gains optimistic.

For each change require lower game-weighted half Brier and log loss in both
evaluation histories to include it in the experimental Blend. Show top picks
including regressions and the paired intervals across all eight sports.
Keep changes that miss either history out of the model. Report them here.
Do not tune on the evaluation results. No change to the default forecast or
the live study.

## Results

All three sports met the rule. The table compares v3 → v4. Each match counts
equally and tied favourites split credit. A positive change in picks means more
correct predictions. The two histories overlap.

| History | Sport | Games | Half Brier | Log loss | Change in correct picks |
|---|---|---:|---:|---:|---:|
| Season restarts | Ice hockey | 6,982 | 0.290115 → 0.289760 | 0.961283 → 0.960401 | +8 |
| | Baseball | 7,270 | 0.245003 → 0.244761 | 0.683076 → 0.682562 | −4 |
| | Tennis | 5,510 | 0.224572 → 0.224075 | 0.639631 → 0.638444 | +8 |
| | **All eight sports** | **33,720** | **0.250022 → 0.249815** | **0.762261 → 0.761773** | **+12** |
| Continuous | Ice hockey | 7,029 | 0.288147 → 0.287843 | 0.956173 → 0.955408 | +9 |
| | Baseball | 7,289 | 0.243729 → 0.243601 | 0.680399 → 0.680118 | −13 |
| | Tennis | 5,515 | 0.217409 → 0.217110 | 0.623589 → 0.622919 | +1 |
| | **All eight sports** | **34,043** | **0.246260 → 0.246122** | **0.753223 → 0.752897** | **−3** |

The other five sports had identical scores. Tennis combines the ATP and WTA.
With continuous history ATP log loss rose by 0.000033 and correct picks fell
by eight. WTA log loss fell by 0.001400 and correct picks rose by nine.
Partial tour records can distort both activity and opponent estimates.

Resampling whole sports 20,000 times gave paired 95% intervals for the change
in half Brier of −0.000335 to −0.000052 with restarts and −0.000231 to
−0.000027 with continuous history. Top-pick accuracy moved from 58.252% to
58.287% and from 59.319% to 59.310% respectively. Both accuracy intervals
included zero. Only three of eight sports changed. These intervals describe
sensitivity to the sports included and do not account for model selection.
The gains are small and future performance remains uncertain.

### Other NHL seasons

We repeated the comparison on three more blocks from the same local archive,
starting each block with no earlier results. Years are season start years.
These games are separate from the table above. Hockey half Brier and log loss
fell in all six comparisons. The latest block lost correct picks.

| Seasons | Restart games | Half Brier | Picks | Continuous games | Half Brier | Picks |
|---|---:|---:|---:|---:|---:|---:|
| 1970–79 | 6,687 | 0.274783 → 0.274383 | +6 | 6,735 | 0.270022 → 0.269742 | 0 |
| 1999–2003 | 6,051 | 0.290465 → 0.289821 | +39 | 6,066 | 0.288676 → 0.288012 | +39 |
| 2005–15 | 12,962 | 0.244025 → 0.243666 | −3 | 13,005 | 0.242103 → 0.241728 | −10 |

## Reproduce and check future revisions

Follow the [archive setup](sports.md#reproduce). Use the earlier seasons to
develop a change. Fix the rule before evaluating it. Record comparisons on
reused seasons as development evidence even when the numbers improve.

```sh
python -m research.league_blend.sports --version v4 --development --workers 4
python -m research.league_blend.sports --version v4 --check --workers 4
```

The second command compares v4 with v3 and checks the
candidate against the [v4 snapshot](v4.csv). It exits unsuccessfully on a
coverage mismatch, invalid probabilities or higher half Brier or log loss in
any sport or history at seven decimal places. It flags lower top-pick accuracy
for review. It never updates the snapshot or selects a model automatically.

For the additional hockey blocks, run the following from the project root.

```sh
python - <<'PY'
from research.league_blend.sports import evaluate, inputs

for first, last in [(1970, 1979), (1999, 2003), (2005, 2015)]:
    sport, seasons = inputs("nhl", first, last)
    for restart in (True, False):
        scores = evaluate(sport, seasons, first, restart, version="v4")
        print(first, last, restart, len(scores), scores.mean(0))
        print("Change in picks", (scores[:, 1, 2] - scores[:, 0, 2]).sum())
PY
```

Data from OpenLigaDB (www.openligadb.de), licensed under ODbL 1.0.
The information used here was obtained free of charge from and is copyrighted
by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
