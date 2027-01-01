# Baseball season records

## Decision rule

Use the [close baseball benchmark](close.md) against v24. Develop on
MLB 2004–13 and 2020–22. Evaluate once on 2014–19 and 2023–25
separately. Restart each season and also carry history forward from
the corresponding development period. Start after two earlier games
including a win. Withhold the entire date, including doubleheaders.
Keep the forecast fixed on evaluation seasons. These are historical
comparisons on games already used in other studies.

Require lower game-weighted half Brier and natural log loss in all four
comparisons. Require no net loss of correct picks overall or after a
[swing in form](swing.md) across periods for each history. Also require
unchanged favorites on every game, including ties. Hold draw forecasts,
Quick, Adaptive, ratings and debuts fixed. Report losses separately after
swings and estimate uncertainty by resampling whole seasons.

## Calculation

A large run margin can dominate the strength estimate for several games.
We tested season margins, capped margins, wins, and different weights for
earlier seasons, the two input models and the margin rating. Wins gave
more consistent improvements across both development periods when the
previous season counted at reduced weight. The unrestricted version lost
correct picks after swings in continuous histories. We limited the change
near even odds. Selection makes the development results optimistic.

For each team count wins minus losses, subtracting 0.08 for every home
game and adding 0.08 for every away game. Neutral games have no venue
adjustment. Divide by the game count plus 60. Give the preceding season
one third weight in both totals. Use only the current season in restart
histories. Skip a team without results in either season.

Take twice the home minus away difference in these rates and add the
existing home advantage of 0.16, or zero at a neutral venue. Move
decisive home win log odds one quarter of the way toward this estimate.
Limit the change to 0.20 and half the magnitude of the original log
odds. Keep the original forecast if the set of favorites would change.

## Results

**Adopt v25 for experimental baseball forecasts.** Both probability
losses fell in all four comparisons and every favorite stayed the same.
The improvements were small. The two histories overlap and should be
read separately. Across both evaluation periods the 21,809 restart
forecasts had mean half Brier of 0.244549, down from 0.244623. The
21,866 continuous forecasts averaged 0.243553, down from 0.243619.

| MLB seasons | History | Games | Half Brier, v24 → v25 | Log loss, v24 → v25 |
|---|---|---:|---:|---:|
| 2023–25 | Restart | 7,270 | 0.244761 → 0.244671 | 0.682562 → 0.682371 |
| 2023–25 | Continuous | 7,289 | 0.243601 → 0.243499 | 0.680118 → 0.679908 |
| 2014–19 | Restart | 14,539 | 0.244554 → 0.244489 | 0.682827 → 0.682695 |
| 2014–19 | Continuous | 14,577 | 0.243628 → 0.243579 | 0.680873 → 0.680774 |

In 2023–25, both losses fell in all three seasons under each history.
Resampling whole seasons 20,000 times with the two forecasts paired
gave middle 95% intervals for the change in half Brier of −0.000169 to
−0.000042 with restarts and −0.000190 to −0.000049 with continuous
history. In 2014–19 only three of six seasons improved on each loss.
The corresponding intervals were −0.000162 to +0.000010 and
−0.000157 to +0.000051. These intervals describe sensitivity to the
mix of seasons.

### After a swing in form

The rule uses every game in the season. The swing label is for
reporting only. In this subset the gains in development did not
consistently repeat. Negative changes favor v25.

| MLB seasons | History | Games | Half Brier change | Log loss change |
|---|---|---:|---:|---:|
| 2023–25 | Restart | 2,365 | −0.000079 | −0.000169 |
| 2023–25 | Continuous | 2,365 | −0.000067 | −0.000145 |
| 2014–19 | Restart | 4,742 | +0.000010 | +0.000018 |
| 2014–19 | Continuous | 4,742 | +0.000057 | +0.000105 |

All four paired season intervals included zero for both losses.
Pooling the 7,107 swing games across both periods, half Brier fell from
0.245344 to 0.245325 with restarts but rose from 0.244628 to 0.244644
with continuous history. The adjustment leaves the
[earlier gap in correct picks](swing.md) unchanged.

### Development results

In the development periods, overall restart half Brier fell
from 0.245216 to 0.245153 in 2004–13 and from 0.242132 to 0.241999 in
2020–22. Continuous half Brier fell from 0.244491 to 0.244390 and from
0.241327 to 0.241211 respectively.

## Reproduction

Use the [local MLB files](records.md#reproduction). The
[replay](baseball_records.py) compares the implementation with a
separate calculation within 10⁻¹² on every scored outcome. It verifies
the [paired scores](baseball_records.csv) and earlier control, including
the number of eligible games. The [eight-sport comparison](v25.csv)
includes 2023–25. The [433-season comparison](archive.md#what-changed-in-v25)
also includes development games.

```sh
python -m research.league_blend.baseball_records --development --workers 4
python -m research.league_blend.baseball_records --check --workers 4
python -m research.league_blend.sports --version v25 --check --workers 4
python -m research.league_blend.sports --version v25 --generic --check --workers 4
```

The information used here was obtained free of charge from and is copyrighted by Retrosheet. Interested parties may contact Retrosheet at "www.retrosheet.org".
