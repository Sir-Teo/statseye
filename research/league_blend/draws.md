# Soccer draw probabilities

## Decision rule

Use the [v4 comparison](schedule.md) as the control. Keep the conditional win
odds and change only how much probability goes to a draw in soccer. Use the
same point-in-time scores and promotion setting for both versions.

- Develop on English and German first divisions in the seasons starting in
  2010–18. Check the fixed rule on the [existing splits](sports.py) starting
  in 2019–24. These games have been used in other studies.
- Check transfer on all 20 other divisions in the [local soccer archive](../entrants/sources.py).
  Include all their seasons starting with the first available, with no overlap
  with the two primary leagues. Years in that archive refer to season end.
- Run each comparison with season restarts and with continuous history. Score
  the same dates starting after at least two results including a win. Compare
  game-weighted half Brier, log loss, fractional top-pick credit and squared
  error on the draw indicator. Report variation by division.
- Require both losses and draw error to fall in each of the four pooled
  comparisons before changing the optional Blend model. Check for any decline
  in top picks and report it. Keep all other forecasts and historical baselines
  unchanged. No further tuning on the evaluation seasons.

## Fixed calculation

Use the same balance factor as the existing league prior, with the same
normalization from earlier matchups. Estimate a second draw rate with 200
prior games at 25% instead of 32. Multiply this rate by the balance factor,
capping the result at 99%. Move the existing draw chance 75% toward that
estimate, halving this weight every 1,000 results. Scale the weight down
linearly from a historical draw rate of 10% to zero. This leaves a league
with no draws and the explicit no-draw rule unchanged.

During development I compared different prior strengths, estimates using
goal totals or margin spread, team-specific adjustments and different rates
of decay. The selected rule uses margins and outcomes only. It improved all
three losses in both development leagues and histories. This is a historical
development exercise. No prospective forecasts or live-study data are used.

## Results

**The soccer change passed all four comparisons.** The gains were largest
with season restarts. In the English and German leagues with continuous
history, the average change in half Brier was only −0.000008. The other
seven sports in the benchmark had identical scores.

The table shows v4 → v5. Each history uses the same games for both versions.
The two histories overlap and should be read separately. Lower values are
better for each loss. The last column counts extra correct picks.

| Divisions | History | Matches | Half Brier | Log loss | Draw Brier | Picks |
|---|---|---:|---:|---:|---:|---:|
| England and Germany | Restart | 4,034 | 0.301053 → 0.300629 | 1.007307 → 1.005688 | 0.182406 → 0.181847 | +2 |
| England and Germany | Continuous | 4,116 | 0.293603 → 0.293595 | 0.985904 → 0.985874 | 0.180173 → 0.180162 | 0 |
| 20 other divisions | Restart | 36,929 | 0.308668 → 0.308371 | 1.028803 → 1.027668 | 0.193085 → 0.192667 | +42 |
| 20 other divisions | Continuous | 37,413 | 0.305154 → 0.305069 | 1.018446 → 1.018119 | 0.192277 → 0.192155 | +5 |

Half Brier fell in both primary divisions. Among the 20 others it fell in
18 with restarts and 19 with continuous history. Italy's second division
had higher error with restarts and Spain's second division had higher error
in both histories. Correct picks fell in Greece and Portugal with restarts
and in Portugal and Spain's second division with continuous history.
Changing only the draw chance can switch the most likely outcome between
a win and a draw. It cannot switch which team is favoured.

Resampling the 20 divisions 20,000 times with all their matches and both
forecasts together gave a paired 95% interval for the change in half Brier
of −0.000388 to −0.000205 with restarts and −0.000117 to −0.000052 with
continuous history. The corresponding intervals for correct picks were
+0.038 to +0.216 and −0.011 to +0.057 percentage points. These describe
variation among historical divisions. The data include incomplete seasons
and leagues from the same countries. The intervals do not establish how
the model will perform on future matches.

Across all eight sports, half Brier moved from 0.249815 to 0.249764 with
restarts and from 0.246122 to 0.246121 with continuous history. Only soccer
changed, so intervals resampling all eight sports include zero.

## Reproduce

Use the [benchmark archive setup](sports.md#reproduce) and the local
[soccer archives](../entrants/README.md#reproduce). The transfer check uses
all available seasons of the other 20 divisions, including seasons used by
older studies. It excludes the two primary divisions by name. These commands
do not download files or export individual match records.

```sh
python -m research.league_blend.draws --development
python -m research.league_blend.draws --check
python -m research.league_blend.sports --version v5 --check --workers 4
```

The second command checks coverage and requires lower half Brier, log loss
and draw Brier in all four comparisons. The last command checks the
[v5 benchmark](v5.csv) at seven decimal places
and prints the paired comparison with v4. To reproduce the earlier comparisons,
use `--version v4` or `--version v3` with the sports command. Saved soccer
rounds use a separate model identifier so that older rounds remain gradable
without pooling versions.

Data sources include [openfootball](https://github.com/openfootball/football.json)
and the local [Football-Data archives](https://www.football-data.co.uk).
See the [registry and terms](../owned/plan.md#licences) and the
[additional soccer source notes](../entrants/README.md).
