# Soccer winner probabilities before a team has played both home and away

## Decision rule

Use the [soccer winner benchmark](soccer_history.md) with
[v40](soccer_pace.md) as the control. Develop on 2010–18 season
starts in the top English and German divisions. Freeze the rule
before evaluating the 2019–24 starts there and all historical seasons
from the other 20 divisions. The [previous venue study](soccer_venue.md)
informed this trial. All comparisons reuse historical games.

Require lower match-weighted half Brier and natural log loss in
the primary divisions, transfer divisions and the pooled 2–99 range
of earlier league results. Also require no loss of correct picks
across all 22 divisions, splitting credit between tied favorites.
Apply each requirement with season restarts and with continuous
history. Report 2–19 and 20–99 separately. Keep Quick, Adaptive,
draw probabilities, rating updates, first appearances, neutral
fixtures and all other sports unchanged.

Use automatic draws and promotion. Score after at least two results
including a win. Learn from each date only after forecasting every
match on that date. Do not change the rule after evaluation.

## Calculation

Use a non-neutral fixture where both teams have played this season.
For each team separately, use a venue code V of +1 if it has only
played at home this season and −1 if it has only played away.
Any mix of venues or a neutral appearance gives zero.

Use the experience count N from that team's existing margin rating.
It counts matches up to 30. On the first appearance in a new season,
the rating carries over half its previous count, rounded down, and
then counts that appearance. The soccer margin rating uses a penalty
of six games. Use the same denominator to reduce the influence of
venue as evidence accumulates.

```text
team adjustment = 0.35 × V / (6 + N)
shift = home team adjustment − away team adjustment
```

Add the shift to the final v40 home win log odds conditional on a
decisive result. Split the non-draw probability using these odds.
A team with a single result contributes at most 0.05. A team with
30 previous games followed by one game this season contributes at
most 0.016. When both teams have played in both roles, use v40.

## Development

We compared the last venue, the difference between home and away
counts, and whether a team has played in only one role. We also
compared experience from the current season, the full history and
the margin model's discounted counts. The full history gave weaker
results in England under continuous replay. We chose the margin
count because it discounts older evidence and uses a rule already
available in Blend. The trial improved both losses in all nine
development seasons pooled across the two divisions with restarts,
and in eight with continuous history. Development gains reflect
selection on those games.

| Sample | History | Games | Half Brier, v40 → v41 | Log loss, v40 → v41 | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| Development | Restart | 6,047 | 0.2985044 → 0.2984260 | 1.0002974 → 1.0000762 | 12 | +3 |
| Development | Continuous | 6,159 | 0.2928173 → 0.2927806 | 0.9839393 → 0.9838383 | 2 | +1 |

## Results

**Adopt v41 for experimental Soccer under all draw settings.**
Both losses fell in all six required samples. Across 22 divisions,
correct picks increased by four with season restarts and five with
continuous history. The histories overlap. The [paired replay](soccer_roles.py)
verified the implementation against the fixed rule to within 1e-12
on every scored fixture. See [all division scores](soccer_roles.csv).

| Sample | History | Games | Half Brier, v40 → v41 | Log loss, v40 → v41 | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | 0.3003875 → 0.3003720 | 1.0048568 → 1.0048121 | 10 | 0 |
| Other 20 divisions | Restart | 36,929 | 0.3081706 → 0.3081643 | 1.0270048 → 1.0269921 | 62 | +4 |
| All 22 divisions | Restart | 40,963 | 0.3074042 → 0.3073970 | 1.0248237 → 1.0248078 | 72 | +4 |
| England and Germany | Continuous | 4,116 | 0.2935486 → 0.2935431 | 0.9856843 → 0.9856778 | 4 | +4 |
| Other 20 divisions | Continuous | 37,413 | 0.3049166 → 0.3049149 | 1.0176235 → 1.0176173 | 20 | +1 |
| All 22 divisions | Continuous | 41,529 | 0.3037899 → 0.3037878 | 1.0144580 → 1.0144517 | 24 | +5 |

The improvement was small. Germany's probability gains outweighed
higher losses in England in both histories. Half Brier fell in 12
of the 20 transfer divisions with restarts and ten with continuous
history. Resampling all 22 divisions 20,000 times with forecasts
paired, the middle 95% intervals for the change in half Brier were
−0.000030 to +0.000012 and −0.000015 to +0.000009. The corresponding
intervals for the change in pick accuracy were −0.019 to +0.038 and
−0.009 to +0.034 percentage points. All include zero, and these
historical comparisons do not establish gains on future fixtures.

### Earlier league results

With 2–19 previous results, the trial improved both losses and
gained five correct picks with restarts and two with continuous
history. With 20–99 results, it lost one correct pick with restarts.

| Sample | History | Games | Half Brier, v40 → v41 | Log loss, v40 → v41 | Changed picks | Net correct |
|---|---|---:|---:|---:|---:|---:|
| 2–19 earlier | Restart | 1,852 | 0.3211404 → 0.3210330 | 1.0630608 → 1.0628539 | 69 | +5 |
| 20–99 earlier | Restart | 9,476 | 0.3146789 → 0.3146688 | 1.0456186 → 1.0455905 | 3 | −1 |
| 2–99 earlier | Restart | 11,328 | 0.3157353 → 0.3157093 | 1.0484702 → 1.0484128 | 72 | +4 |
| 100+ earlier | Restart | 29,635 | 0.3042196 → 0.3042196 | 1.0157848 → 1.0157848 | 0 | 0 |
| 2–19 earlier | Continuous | 315 | 0.3203882 → 0.3202836 | 1.0616754 → 1.0614218 | 9 | +2 |
| 20–99 earlier | Continuous | 1,610 | 0.3209788 → 0.3209770 | 1.0628068 → 1.0627992 | 0 | 0 |
| 2–99 earlier | Continuous | 1,925 | 0.3208822 → 0.3208635 | 1.0626217 → 1.0625738 | 9 | +2 |
| 100+ earlier | Continuous | 39,604 | 0.3029591 → 0.3029578 | 1.0121169 → 1.0121127 | 15 | +3 |

### How often the rule applied

Across the 20 transfer divisions, the [previous venue trial](soccer_venue.md)
changed 27,870 forecasts in each history. The new adjustment changed
1,037 with restarts and 1,056 with continuous history. For example,
if one team played only at home and its opponent played only away,
the rule raises the home side’s probability of winning. Once a team
has played both at home and away, its contribution stays at zero for
the rest of that season.

In the 498 adjusted transfer games between teams that both appeared
in the preceding season of the file, the continuous forecast still
lost two correct picks and both losses rose. Gains on the first season
and on games with at least one team absent in the preceding season
offset those losses. These groups describe the results. The model
does not look up whether a team appeared in the preceding season.

## Reproduce

Use the [local historical inputs](README.md). The soccer replay checks
the v40 control in each division and history range. It also checks
Quick, Adaptive, draws and the 0.10 bound on the change in conditional
log odds. The [eight-sport replay](v41.csv) checks the other sports and
the [archive](archive.md) compares Blend with the release.

```sh
python -m research.league_blend.soccer_roles --development
python -m research.league_blend.soccer_roles --check
python -m research.league_blend.sports --version v41 --check
python -m research.league_blend.archive --version v41 --check
```
