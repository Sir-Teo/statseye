# College football confidence and longer histories

## Decision rule

Use [v17](coverage.md) as the control on the [college football benchmark](football.md).
Develop on 2017–23. Evaluate once on 2024–26 through December 10, 2026 UTC,
including postseason games available then. Score from two earlier results
including a win, keeping a whole Eastern date together. Fit each history
independently, restarting each season or continuing from 2017. Require
lower game-weighted half Brier and natural log loss in both histories.
Review correct picks with tied credit, each season and the two parts of
the rule separately. Keep Quick, Adaptive, training, draw probabilities
and other sports unchanged. Do not retune on evaluation scores. We have
used these seasons in other comparisons, including the observation that
Quick had a lower continuous half Brier than v17.

## Development and fixed rule

A uniform move toward Quick hurt forecasts with season restarts in
development. Increasing confidence in the favorite helped there but
hurt continuous forecasts. For longer records Quick added information
after taking account of Blend's prediction. We explored several scales,
mixtures and appearance thresholds. The chosen rule improved both losses
in six of seven development seasons under each history. Correct picks
were unchanged with restarts and rose by 12 with continuous history.
The selection process makes these estimates optimistic.

Use the existing college history weight s = 400 / (400 + G), where G
counts all earlier results in previous seasons. Let n be the shorter
of the teams' two records in the file, including this season. Start
with v17 decisive home win log odds z. Let q be Quick's decisive home
win log odds, with its conditional win probability clipped to the
range 0.005–0.995. Add the following sum to z, bounded to ±0.40.

```
0.15 × s × z + 0.40 × (1 − s) × n / (n + 6) × (q − z)
```

With no history from prior seasons, the first term increases the
magnitude of decisive log odds by up to 15%. As earlier seasons
accumulate the second term moves the estimate toward Quick. It is
zero on a team's first appearance. Neither part uses later fixtures.

## Results

**Adopt v18 for college football.** Half Brier and log loss fell in
each of the three evaluation seasons under both histories. All 2,823
restart favorites were unchanged. On 2,840 continuous-history games,
30 favorites changed and four fewer picks were correct than in v17.
Compared with Quick, v18 made four more correct picks with restarts
and seven more with continuous history. Tied favorites split credit.

| Season | History | Games | Half Brier, v17 → v18 | Log loss, v17 → v18 | Correct picks gained |
|---|---|---:|---:|---:|---:|
| All | Restart | 2,823 | 0.1832885 → 0.1824143 | 0.5459162 → 0.5432941 | 0 |
| 2024 | Restart | 961 | 0.1864548 → 0.1860280 | 0.5529017 → 0.5516051 | 0 |
| 2025 | Restart | 953 | 0.1752192 → 0.1739583 | 0.5259947 → 0.5218095 | 0 |
| 2026 (partial) | Restart | 909 | 0.1884010 → 0.1874592 | 0.5594169 → 0.5570324 | 0 |
| All | Continuous | 2,840 | 0.1641066 → 0.1636776 | 0.4884216 → 0.4875098 | −4 |
| 2024 | Continuous | 965 | 0.1686726 → 0.1682150 | 0.4973112 → 0.4964354 | −4 |
| 2025 | Continuous | 958 | 0.1590740 → 0.1587784 | 0.4767957 → 0.4759590 | +2 |
| 2026 (partial) | Continuous | 917 | 0.1645591 → 0.1640209 | 0.4912124 → 0.4901841 | −2 |

Paired 95% intervals for the change in half Brier were −0.001261 to
−0.000427 with restarts and −0.000538 to −0.000296 with continuous
history. The continuous change in correct-pick rate ranged from
−0.415 to +0.209 percentage points. Intervals resample whole seasons
20,000 times. Only three seasons contribute, and the histories overlap.
The estimates describe variation in this sample. They do not account
for repeated use of this archive or establish future gains.

### What each part contributed

The first term alone produces the restart result. With continuous
history, increasing confidence alone raised both losses slightly.
Moving toward Quick alone had the lowest continuous losses in this
diagnostic. We kept the rule fixed across histories.

| Forecast | Restart half Brier | Restart log loss | Continuous half Brier | Continuous log loss |
|---|---:|---:|---:|---:|
| Quick | 0.1883084 | 0.5570475 | 0.1639592 | 0.4890935 |
| Adaptive | 0.2009673 | 0.5867679 | 0.1729894 | 0.5189958 |
| Confidence only | 0.1824143 | 0.5432941 | 0.1641538 | 0.4885589 |
| Quick weight only | 0.1832885 | 0.5459162 | 0.1636398 | 0.4874127 |
| Both (v18) | 0.1824143 | 0.5432941 | 0.1636776 | 0.4875098 |

## Reproduction

Use the [pinned calendar files](football.md#reproduce) and the project
environment. The [replay](college_mix.py) checks the [v17 scores](coverage.csv),
requires identical Quick, Adaptive and draw probabilities, and independently
computes the expected v18 forecast from each v17 prediction. The
[paired scores](college_mix.csv) list the number of changed favorites for
the v18 comparison. The additional diagnostic rows compare each alternative
against v17 and omit this count. College football is outside the eight-sport
sample. Its checks require exactly the same forecasts as v17 for every
other sport in that sample.

```sh
python -m research.league_blend.college_mix --development
python -m research.league_blend.college_mix --check
python -m research.league_blend.sports --version v18 --check --workers 4
python -m research.league_blend.sports --version v18 --generic --check --workers 4
```

College schedules from [SportsDataverse](https://github.com/sportsdataverse/sportsdataverse-data)
(ESPN college football schedules, CC BY 4.0 for SportsDataverse's own work).
Underlying provider terms apply separately. The replay converts kickoff times
to calendar dates, filters completed games and summarizes forecast errors.
